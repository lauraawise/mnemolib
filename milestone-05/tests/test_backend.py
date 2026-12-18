"""Network-free tests for the M5 bridge; T04 agent/provider tests remain separate."""
import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from backend import Runtime, run_backend


class FakeMCP:
    async def list_tools(self):
        return [SimpleNamespace(name="search_books"), SimpleNamespace(name="check_availability")]

    async def call_tool(self, name, args):
        return SimpleNamespace(data={"status": "OK", "name": name, "args": args})


def runtime_for(agent, mcp=None):
    @asynccontextmanager
    async def factory():
        yield Runtime(SimpleNamespace(model="mock", reported_model="mock"),
                      mcp or FakeMCP(), agent,
                      lambda query: {"status": "OK", "query": query},
                      lambda features: {"status": "OK", "features": features})
    return factory


class AgentStub:
    def __init__(self, llm, tools):
        self.tools = tools

    async def run(self, query):
        rag = await self.tools("rag_search", {"query": query})
        plan = await self.tools("plan_search", {"context": True})
        mcp = await self.tools("search_books", {"query": query, "limit": 2})
        assert rag["query"] == query
        assert plan["features"] == {"context": True}
        assert mcp["name"] == "search_books"
        return {"answer": "mock answer [E1]", "status": "OK",
                "trace": [{"step": 1, "action": "final", "evidence": ["E1"]}],
                "latency_ms": 1.0}


def test_routes_tools_and_returns_m5_contract():
    response = asyncio.run(run_backend(" machine learning ", runtime_factory=runtime_for(AgentStub)))
    assert response["status"] == "OK"
    assert response["answer"] == "mock answer [E1]"
    assert response["trace"][0]["evidence"] == ["E1"]
    assert response["mcp_connected"] is True
    assert response["mcp_tools"] == ["check_availability", "search_books"]
    assert response["reported_model"] == "mock"
    assert response["latency_ms"] >= 0


def test_invalid_query_does_not_open_runtime():
    @asynccontextmanager
    async def fail_if_called():
        raise AssertionError("must not open runtime")
        yield
    for query in (None, "  ", "a" * 2001):
        response = asyncio.run(run_backend(query, runtime_factory=fail_if_called))
        assert response["status"] == "REFUSED"
        assert response["mcp_connected"] is False


def test_startup_failure_hides_secret():
    @asynccontextmanager
    async def failing():
        raise RuntimeError("private-test-secret")
        yield
    result = asyncio.run(run_backend("buku", runtime_factory=failing))
    assert result["status"] == "ERROR"
    assert "private-test-secret" not in str(result)
    assert result["mcp_connected"] is False


def test_deadline_and_context_cleanup():
    closed = []
    @asynccontextmanager
    async def slow():
        try:
            await asyncio.sleep(1)
            yield None
        finally:
            closed.append(True)
    result = asyncio.run(run_backend("buku", runtime_factory=slow, timeout_seconds=0.01))
    assert result["status"] == "ERROR"
    assert result["trace"][0]["error_type"] == "TimeoutError"
    assert closed == [True]


def test_unknown_tool_not_dispatched():
    class Unknown(AgentStub):
        async def run(self, query):
            await self.tools("not_registered", {})
    response = asyncio.run(run_backend("buku", runtime_factory=runtime_for(Unknown)))
    assert response["status"] == "ERROR"


def test_provider_status_preserved():
    class Limited(AgentStub):
        async def run(self, query):
            return {"answer": "Kuota habis", "status": "RATE_LIMITED", "trace": []}
    response = asyncio.run(run_backend("buku", runtime_factory=runtime_for(Limited)))
    assert response["status"] == "RATE_LIMITED"
    assert response["mcp_connected"] is True


def test_malformed_mcp_payload_not_accepted():
    class BadMCP(FakeMCP):
        async def call_tool(self, name, args):
            return SimpleNamespace(data="not an object")
    response = asyncio.run(run_backend("buku", runtime_factory=runtime_for(AgentStub, BadMCP())))
    assert response["status"] == "ERROR"


def test_requests_do_not_share_trace():
    class Echo(AgentStub):
        async def run(self, query):
            await asyncio.sleep(0)
            return {"answer": query, "status": "OK", "trace": [{"query": query}]}
    async def both():
        return await asyncio.gather(*(run_backend(q, runtime_factory=runtime_for(Echo))
                                      for q in ("first", "second")))
    a, b = asyncio.run(both())
    assert a["trace"] == [{"query": "first"}]
    assert b["trace"] == [{"query": "second"}]


def test_dns_failure_returns_safe_error_without_secret():
    class ClientConnectorDNSError(OSError):
        pass

    class DNSErrorAgent(AgentStub):
        async def run(self, query):
            raise ClientConnectorDNSError("Cannot connect to host generativelanguage.googleapis.com:443 ssl:default [secret-token]")

    result = asyncio.run(run_backend("buku ml", runtime_factory=runtime_for(DNSErrorAgent)))
    assert result["status"] == "ERROR"
    assert result["trace"][0]["error_type"] == "ClientConnectorDNSError"
    assert "secret-token" not in str(result)
    assert "generativelanguage.googleapis.com" not in result["answer"]


def test_safe_rag_search_isolates_tool_failure_and_concurrent_calls(monkeypatch):
    import threading
    import backend as backend_mod

    active = 0
    max_active = 0
    state_lock = threading.Lock()

    def concurrent_rag_ok(query: str):
        nonlocal active, max_active
        with state_lock:
            active += 1
            max_active = max(max_active, active)
        try:
            import time
            time.sleep(0.01)
            return {"status": "OK", "sources": [{"source": "SOP.pdf", "chunk_index": 1, "text": query}]}
        finally:
            with state_lock:
                active -= 1

    import rag_engine
    monkeypatch.setattr(rag_engine, "rag_search", concurrent_rag_ok)

    async def run_concurrent():
        return await asyncio.gather(
            *(asyncio.to_thread(backend_mod.safe_rag_search, query=f"q{i}") for i in range(4))
        )

    results = asyncio.run(run_concurrent())
    assert all(r["status"] == "OK" for r in results)
    # _RAG_LOCK serializes unsafe torch/chromadb calls across worker threads
    assert max_active == 1

    def failing_rag(query: str):
        raise RuntimeError("chromadb internal path C:/secret/db")

    monkeypatch.setattr(rag_engine, "rag_search", failing_rag)
    err = backend_mod.safe_rag_search(query="peminjaman")
    assert err["status"] == "ERROR"
    assert err["error_type"] == "RuntimeError"
    assert "C:/secret/db" not in err["message"]


def test_preload_failure_does_not_crash_backend(monkeypatch):
    import backend as backend_mod

    monkeypatch.setitem(backend_mod._RAG_STATE, "preloaded", False)
    monkeypatch.setitem(backend_mod._RAG_STATE, "ready", False)

    def broken_preload(*, force=False):
        backend_mod._RAG_STATE.update(preloaded=True, ready=False, preload_ms=1.0, error_type="RuntimeError")
        return dict(backend_mod._RAG_STATE)

    monkeypatch.setattr(backend_mod, "preload_rag_sync", broken_preload)
    status = asyncio.run(backend_mod.warmup_backend())
    assert status["preloaded"] is True
    assert status["ready"] is False
    assert status["error_type"] == "RuntimeError"

    # Reset RAG state after monkeypatch test
    monkeypatch.setitem(backend_mod._RAG_STATE, "preloaded", False)
    monkeypatch.setitem(backend_mod._RAG_STATE, "ready", False)


def test_response_includes_desnita_grounding_and_status_fields():
    class GroundedAgent(AgentStub):
        async def run(self, query):
            return {
                "answer": "Gunakan KTM [E1]\n\nSumber:\n[E1] Korpus SOP | SOP.pdf | chunk 3",
                "status": "OK",
                "trace": [
                    {
                        "step": 1,
                        "action": "rag_search",
                        "arguments": {"query": "peminjaman"},
                        "status": "OK",
                        "evidence_ids": ["E1"],
                        "observation": {
                            "status": "OK",
                            "sources": [
                                {
                                    "organization": "Universitas Riau (korpus M3)",
                                    "source": "SOP.pdf",
                                    "chunk_index": 3,
                                    "text": "Siapkan KTM.",
                                }
                            ],
                        },
                        "latency_ms": 12.0,
                    },
                    {"step": 2, "action": "final", "status": "OK", "evidence": ["E1"]},
                ],
                "latency_ms": 15.0,
            }

    res = asyncio.run(run_backend("pinjam buku", runtime_factory=runtime_for(GroundedAgent)))
    assert res["sources"][0]["bukti"] == "E1"
    assert res["sources"][0]["dipakai_dalam_jawaban"] is True
    assert "**[E1]**" in res["sources_markdown"]
    assert res["trace_summary"][0]["aksi"] == "rag_search"
    assert "**RAG / ChromaDB:** OK" in res["system_status"]

