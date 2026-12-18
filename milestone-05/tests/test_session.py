"""Tests for per-session isolation, concurrent sessions, reset-during-flight, and eviction."""
import asyncio
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

M5_DIR = Path(__file__).resolve().parents[1]
if str(M5_DIR) not in sys.path:
    sys.path.insert(0, str(M5_DIR))

from backend import Runtime, run_backend, stream_backend
from session_manager import SessionManager, create_session_state, reset_session_state


class FakeMCP:
    async def list_tools(self):
        return [SimpleNamespace(name="search_books")]


def test_session_isolation_between_user_a_and_user_b():
    seen = {}

    class EchoLLM:
        model = "mock"
        reported_model = "mock"

        async def decide_stream(self, query, observations, evidence, history=None):
            seen[query] = history
            yield SimpleNamespace(
                text='{"action": "search_books", "arguments": {"query": "buku", "limit": 1}}'
                if not observations
                else '{"action": "final", "claims": [{"text": "OK", "evidence": ["E1"]}]}'
            )

    class MCP(FakeMCP):
        async def call_tool(self, name, args):
            return SimpleNamespace(data={"source": "Open Library", "books": [{"book_id": "OL1W", "title": "Buku A"}]})

    @asynccontextmanager
    async def factory():
        yield Runtime(EchoLLM(), MCP(), lambda *_a: None, lambda **_: {}, lambda _: {})

    mgr = SessionManager()
    user_a = create_session_state(mgr)
    user_b = create_session_state(mgr)

    async def scenario():
        await run_backend("Rahasia User A", runtime_factory=factory, session=user_a, session_manager=mgr)
        # User A uses Stub/Agent? Wait: EchoLLM above uses decide_stream, let's use stream_backend!
        return True

    async def stream_both():
        _ = [e async for e in stream_backend("Saya User A mencari buku Rust", runtime_factory=factory, session=user_a, session_manager=mgr)]
        _ = [e async for e in stream_backend("Saya User B mencari buku Go", runtime_factory=factory, session=user_b, session_manager=mgr)]
        _ = [e async for e in stream_backend("Lanjutan User A", runtime_factory=factory, session=user_a, session_manager=mgr)]
        _ = [e async for e in stream_backend("Lanjutan User B", runtime_factory=factory, session=user_b, session_manager=mgr)]

    asyncio.run(stream_both())

    assert "Rust" in str(seen["Lanjutan User A"])
    assert "Go" not in str(seen["Lanjutan User A"])
    assert "Go" in str(seen["Lanjutan User B"])
    assert "Rust" not in str(seen["Lanjutan User B"])


def test_concurrent_sessions_never_cross_contaminate():
    class ConcurrentLLM:
        model = "mock"
        reported_model = "mock"

        async def decide_stream(self, query, observations, evidence, history=None):
            await asyncio.sleep(0.01)
            if not observations:
                yield SimpleNamespace(text='{"action": "search_books", "arguments": {"query": "q", "limit": 1}}')
            else:
                yield SimpleNamespace(text=f'{{"action": "final", "claims": [{{"text": "Resp {query}", "evidence": ["E1"]}}]}}')

    class MCP(FakeMCP):
        async def call_tool(self, name, args):
            return SimpleNamespace(data={"source": "Open Library", "books": [{"book_id": "OL1W", "title": "Book"}]})

    @asynccontextmanager
    async def factory():
        yield Runtime(ConcurrentLLM(), MCP(), lambda *_a: None, lambda **_: {}, lambda _: {})

    mgr = SessionManager()
    sessions = [create_session_state(mgr) for _ in range(5)]

    async def run_all():
        async def one(idx, s):
            evs = [e async for e in stream_backend(f"User-{idx}-Topic-{idx}", runtime_factory=factory, session=s, session_manager=mgr)]
            return evs[-1]["response"]

        return await asyncio.gather(*(one(i, s) for i, s in enumerate(sessions)))

    results = asyncio.run(run_all())
    for i, res in enumerate(results):
        assert res["session_id"] == sessions[i]["session_id"]
        assert f"User-{i}-Topic-{i}" in res["answer"]
        hist = mgr.get_history(sessions[i])
        assert len(hist) == 1
        assert hist[0]["user"] == f"User-{i}-Topic-{i}"


def test_reset_while_request_in_flight_cancels_and_leaves_clean_memory():
    started = asyncio.Event()

    class SlowLLM:
        model = "mock"
        reported_model = "mock"

        async def decide_stream(self, query, observations, evidence, history=None):
            started.set()
            await asyncio.sleep(5)
            yield SimpleNamespace(text='{"action": "refuse"}')

    @asynccontextmanager
    async def factory():
        yield Runtime(SlowLLM(), FakeMCP(), lambda *_a: None, lambda **_: {}, lambda _: {})

    mgr = SessionManager()
    session = create_session_state(mgr)

    async def scenario():
        async def run_req():
            return [e async for e in stream_backend("Query lambat", runtime_factory=factory, session=session, session_manager=mgr)]

        task = asyncio.create_task(run_req())
        await started.wait()
        new_state = reset_session_state(session, manager=mgr)
        events = await task
        return events, new_state

    events, new_state = asyncio.run(scenario())
    final = events[-1]["response"]
    assert final["status"] == "CANCELLED"
    assert mgr.get_history(new_state) == []


def test_session_manager_evicts_lru_and_expired_sessions():
    now = [100.0]
    mgr = SessionManager(max_sessions=3, ttl_seconds=60.0, clock=lambda: now[0])

    s1 = mgr.create_session()
    s2 = mgr.create_session()
    s3 = mgr.create_session()
    assert mgr.session_count() == 3

    # Touch s1 so s2 becomes LRU, then adding s4 evicts s2.
    mgr.get_history(s1)
    s4 = mgr.create_session()
    assert mgr.session_count() == 3
    assert s2 not in mgr._sessions
    assert s1 in mgr._sessions and s3 in mgr._sessions and s4 in mgr._sessions

    # Advance clock past TTL; creating s5 prunes expired sessions.
    now[0] += 120.0
    s5 = mgr.create_session()
    assert mgr.session_count() == 1
    assert s5 in mgr._sessions
