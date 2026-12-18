"""End-to-end CLI wiring test with mocked Gemini, MCP, and RAG boundaries."""
import json
import sys
import asyncio
from pathlib import Path
from types import ModuleType, SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import main


def decision(action, arguments=None, claims=None):
    return json.dumps({
        "action": action,
        "arguments": arguments or {},
        "claims": claims or [],
    })


def test_combined_book_search_and_borrowing_procedure(monkeypatch, tmp_path, capsys):
    calls = []

    class FakeGemini:
        model = "gemini-3.5-flash-lite"
        reported_model = "gemini-3.5-flash-lite"

        def __init__(self):
            self.decisions = iter([
                decision("plan_search", {"context": True, "story": True}),
                decision("search_books", {"query": "machine learning", "limit": 2}),
                decision("rag_search", {"query": "prosedur peminjaman buku"}),
                decision("check_availability", {"book_id": "B-1"}),
                decision("final", claims=[
                    {"text": "Buku kandidat ditemukan.", "evidence": ["E1"]},
                    {"text": "SOP menjelaskan prosedur peminjaman.", "evidence": ["E2"]},
                    {"text": "Status ketersediaan belum diketahui.", "evidence": ["E3"]},
                ]),
            ])

        async def decide(self, query, observations, evidence):
            assert query == "Carikan buku machine learning dan jelaskan prosedur peminjaman."
            return next(self.decisions)

    class FakeMCP:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *exc_info):
            return False

        async def list_tools(self):
            return [SimpleNamespace(name="search_books"),
                    SimpleNamespace(name="check_availability")]

        async def call_tool(self, name, args):
            calls.append((name, args))
            if name == "search_books":
                return SimpleNamespace(data={
                    "source": "Mock catalog",
                    "books": [{"book_id": "B-1", "title": "Machine Learning"}],
                })
            assert name == "check_availability"
            return SimpleNamespace(data={
                "status": "UNAVAILABLE",
                "source": "Mock campus inventory",
                "message": "Data stok belum tersedia.",
            })

    class FakeTransport:
        def __init__(self, command, args):
            assert command == sys.executable
            assert args[-1].endswith("mcp_server.py")

    dotenv = ModuleType("dotenv")
    dotenv.load_dotenv = lambda *_args, **_kwargs: None
    fastmcp = ModuleType("fastmcp")
    fastmcp.Client = lambda _transport: FakeMCP()
    transport_module = ModuleType("fastmcp.client.transports")
    transport_module.StdioTransport = FakeTransport
    llm_module = ModuleType("llm_client")
    llm_module.Gemini = FakeGemini
    rag_module = ModuleType("rag_engine")
    rag_module.rag_search = lambda query: {
        "status": "OK",
        "sources": [{
            "source": "SOP-PEMINJAMAN.pdf",
            "organization": "Universitas Riau",
            "chunk_index": 3,
            "text": f"Prosedur terkait {query}.",
        }],
    }

    monkeypatch.setitem(sys.modules, "dotenv", dotenv)
    monkeypatch.setitem(sys.modules, "fastmcp", fastmcp)
    monkeypatch.setitem(sys.modules, "fastmcp.client", ModuleType("fastmcp.client"))
    monkeypatch.setitem(sys.modules, "fastmcp.client.transports", transport_module)
    monkeypatch.setitem(sys.modules, "llm_client", llm_module)
    monkeypatch.setitem(sys.modules, "rag_engine", rag_module)
    monkeypatch.setattr(main, "__file__", str(tmp_path / "main.py"))

    query = "Carikan buku machine learning dan jelaskan prosedur peminjaman."
    asyncio.run(main.run(query))

    output = capsys.readouterr().out
    assert "Model: gemini-3.5-flash-lite" in output
    assert "Status: OK" in output
    assert "Sumber:" in output
    assert calls == [
        ("search_books", {"query": "machine learning", "limit": 2}),
        ("check_availability", {"book_id": "B-1"}),
    ]

    trace_path = tmp_path / "logs" / "agent_trace.jsonl"
    trace = json.loads(trace_path.read_text(encoding="utf-8").splitlines()[0])
    assert trace["query"] == query
    assert trace["status"] == "OK"
    assert [item["action"] for item in trace["trace"]] == [
        "plan_search", "search_books", "rag_search", "check_availability", "final",
    ]
    assert "[E1]" in trace["answer"] and "[E2]" in trace["answer"] and "[E3]" in trace["answer"]
