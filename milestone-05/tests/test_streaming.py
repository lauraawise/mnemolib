"""Network-free tests for native async streaming, grounding gate, cancellation, and SDK wrapper."""
import asyncio
import json
import sys
from contextlib import asynccontextmanager
from pathlib import Path
from types import SimpleNamespace

import pytest

M5_DIR = Path(__file__).resolve().parents[1]
M4_DIR = M5_DIR.parent / "milestone-04"
for p in (M5_DIR, M4_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from api_reliability import ProviderRateLimit, RequestQueueBusy
from api_usage import LocalRateLimit, UsageMeter
from backend import Runtime, stream_backend
from streaming import IncrementalDecisionExtractor, M5Gemini


class FakeMCP:
    async def list_tools(self):
        return [SimpleNamespace(name="search_books"), SimpleNamespace(name="check_availability")]

    async def call_tool(self, name, args):
        return SimpleNamespace(
            data={
                "source": "Open Library",
                "books": [
                    {
                        "book_id": "OL1W",
                        "title": "Hands-On Machine Learning",
                        "authors": ["Aurélien Géron"],
                        "url": "https://openlibrary.org/works/OL1W",
                    }
                ],
            }
        )


def make_runtime(llm, mcp=None, rag_search=None, plan_search=None):
    @asynccontextmanager
    async def factory():
        yield Runtime(
            llm,
            mcp or FakeMCP(),
            lambda *_args: None,
            rag_search or (lambda **kwargs: {"status": "OK", "sources": [{"source": "SOP.pdf", "chunk_index": 3, "text": "Langkah peminjaman.", "organization": "Universitas Riau"}]}),
            plan_search or (lambda features: {"status": "OK", "active_modules": ["context"]}),
        )

    return factory


def test_incremental_extractor_only_emits_verified_claims_without_raw_json():
    evidence = {"E1": {"label": "SOP.pdf | chunk 3", "data": {}}}
    ext = IncrementalDecisionExtractor(evidence)

    # Chunk 1: partial JSON before first claim closes -> emits nothing (no raw JSON).
    assert ext.feed('{"action": "final", "claims": [{"text": "Siapkan KTM') == []
    # Chunk 2: claim 1 closes with valid E1 -> emitted immediately while claim 2 still incoming.
    c1 = ext.feed('.", "evidence": ["E1"]}, {"text": "Isi formulir')
    assert len(c1) == 1
    assert c1[0].text == "Siapkan KTM."
    assert c1[0].evidence == ["E1"]

    # Chunk 3: claim 2 closes with E1 -> emitted immediately.
    c2 = ext.feed('.", "evidence": ["E1"]}], "message": ""}')
    assert len(c2) == 1
    assert c2[0].text == "Isi formulir."


def test_incremental_extractor_rejects_ungrounded_claim_id():
    evidence = {"E1": {"label": "SOP.pdf | chunk 3", "data": {}}}
    ext = IncrementalDecisionExtractor(evidence)

    out = ext.feed('{"action": "final", "claims": [{"text": "Fakta palsu", "evidence": ["E99"]}]}')
    assert out == []
    assert ext.validation_failed is True


def test_incremental_extractor_holds_claims_until_action_final_when_keys_reordered():
    evidence = {"E1": {"label": "SOP.pdf | chunk 1", "data": {}}}
    ext = IncrementalDecisionExtractor(evidence)

    # Claims arrive before "action"
    assert ext.feed('{"claims": [{"text": "Buku ditemukan", "evidence": ["E1"]}], ') == []
    # If action is refuse, claims must never be emitted
    ext_refuse = IncrementalDecisionExtractor(evidence)
    assert ext_refuse.feed('{"claims": [{"text": "Jangan bocor", "evidence": ["E1"]}], "action": "refuse"}') == []

    # When action turns out to be final, pending verified claims flush immediately.
    flushed = ext.feed('"action": "final"}')
    assert len(flushed) == 1
    assert flushed[0].text == "Buku ditemukan"


def test_stream_backend_multi_chunk_native_streaming_and_desnita_compatibility():
    class ChunkedLLM:
        model = "gemini-3.5-flash-lite"
        reported_model = "gemini-3.5-flash-lite"

        def __init__(self):
            self.step = 0

        async def decide_stream(self, query, observations, evidence, history=None):
            self.step += 1
            if self.step == 1:
                yield SimpleNamespace(text='{"action": "rag_search", ')
                yield SimpleNamespace(text='"arguments": {"query": "peminjaman buku"}}')
                return
            yield SimpleNamespace(text='{"action": "final", "claims": [')
            yield SimpleNamespace(text='{"text": "Bawa KTM ke petugas.", "evidence": ["E1"]}, ')
            yield SimpleNamespace(text='{"text": "Catat tanggal kembali.", "evidence": ["E1"]}')
            yield SimpleNamespace(text='], "message": ""}')

    async def collect():
        events = []
        async for ev in stream_backend("cara pinjam buku", runtime_factory=make_runtime(ChunkedLLM())):
            events.append(ev)
        return events

    events = asyncio.run(collect())
    types_seen = [e["type"] for e in events]
    assert "status" in types_seen
    assert "trace_step" in types_seen
    assert types_seen.count("delta") >= 3  # 2 incremental claims + Sumber footer
    assert types_seen[-1] == "final"

    deltas = [e for e in events if e["type"] == "delta"]
    # Ensure no raw JSON leaked into streamed deltas
    assert all('"action"' not in d["delta"] and '"claims"' not in d["delta"] for d in deltas)
    assert "Bawa KTM ke petugas. [E1]" in deltas[0]["delta"]
    assert "Catat tanggal kembali. [E1]" in deltas[1]["delta"]

    final = events[-1]["response"]
    assert final["status"] == "OK"
    assert final["mcp_connected"] is True
    assert final["sources"] and final["sources"][0]["bukti"] == "E1"
    assert final["sources"][0]["dipakai_dalam_jawaban"] is True
    assert "**[E1]**" in final["sources_markdown"]
    assert "**LLM:** respons diterima" in final["system_status"]


def test_stream_backend_rolls_back_and_retries_if_trailing_claim_invalid():
    class BadThenGoodLLM:
        model = "gemini-3.5-flash-lite"
        reported_model = "gemini-3.5-flash-lite"

        def __init__(self):
            self.step = 0

        async def decide_stream(self, query, observations, evidence, history=None):
            self.step += 1
            if self.step == 1:
                yield SimpleNamespace(text='{"action": "search_books", "arguments": {"query": "ML", "limit": 1}}')
                return
            if self.step == 2:
                # First claim is valid E1, second claim hallucinates E99 -> must rollback!
                yield SimpleNamespace(text='{"action": "final", "claims": [')
                yield SimpleNamespace(text='{"text": "Buku ML ada.", "evidence": ["E1"]}, ')
                yield SimpleNamespace(text='{"text": "Rekaan.", "evidence": ["E99"]}]}')
                return
            yield SimpleNamespace(text='{"action": "final", "claims": [{"text": "Kandidat buku ditemukan.", "evidence": ["E1"]}]}')

    async def collect():
        return [ev async for ev in stream_backend("cari buku ML", runtime_factory=make_runtime(BadThenGoodLLM()))]

    events = asyncio.run(collect())
    types_seen = [e["type"] for e in events]
    assert "rollback" in types_seen
    final = events[-1]["response"]
    assert final["status"] == "OK"
    assert "Rekaan" not in final["answer"]
    assert "Kandidat buku ditemukan. [E1]" in final["answer"]


def test_stream_backend_handles_cancellation_and_closes_stream_and_runtime():
    closed = {"stream": False, "runtime": False}

    class SlowStreamLLM:
        model = "gemini-3.5-flash-lite"
        reported_model = None

        async def decide_stream(self, query, observations, evidence, history=None):
            try:
                yield SimpleNamespace(text='{"action": "final", ')
                await asyncio.sleep(5)
                yield SimpleNamespace(text='"claims": []}')
            finally:
                closed["stream"] = True

    @asynccontextmanager
    async def tracked_runtime():
        try:
            yield Runtime(
                SlowStreamLLM(),
                FakeMCP(),
                lambda *_a: None,
                lambda **_kw: {"status": "OK", "sources": []},
                lambda _f: {"status": "OK"},
            )
        finally:
            closed["runtime"] = True

    async def run_and_cancel():
        gen = stream_backend("uji cancel", runtime_factory=tracked_runtime)
        task = asyncio.create_task(gen.__anext__())
        await task  # connecting_mcp
        task2 = asyncio.create_task(gen.__anext__())
        await task2  # thinking
        next_ev = asyncio.create_task(gen.__anext__())
        await asyncio.sleep(0.05)
        next_ev.cancel()
        with pytest.raises(asyncio.CancelledError):
            await next_ev
        await gen.aclose()

    asyncio.run(run_and_cancel())
    assert closed["stream"] is True
    assert closed["runtime"] is True


def test_stream_backend_preserves_rate_limit_and_queue_busy():
    for exc_factory, expected_status in (
        (lambda: LocalRateLimit("RPM", 12), "RATE_LIMITED"),
        (lambda: ProviderRateLimit(30), "RATE_LIMITED"),
        (lambda: RequestQueueBusy("busy"), "BUSY"),
    ):
        class LimitedLLM:
            model = "gemini-3.5-flash-lite"
            reported_model = None

            async def decide_stream(self, *args, **kwargs):
                raise exc_factory()
                yield  # pragma: no cover

        async def run_one():
            return [ev async for ev in stream_backend("uji", runtime_factory=make_runtime(LimitedLLM()))]

        events = asyncio.run(run_one())
        final = events[-1]["response"]
        assert final["status"] == expected_status
        assert final["mcp_connected"] is True


def test_m5_gemini_decide_stream_uses_sdk_stream_meters_usage_and_closes(tmp_path):
    closed_stream = []

    class FakeSDKStream:
        def __init__(self, chunks):
            self._it = iter(chunks)

        def __aiter__(self):
            return self

        async def __anext__(self):
            try:
                return next(self._it)
            except StopIteration:
                raise StopAsyncIteration

        async def aclose(self):
            closed_stream.append(True)

    class FakeModels:
        async def generate_content_stream(self, **kwargs):
            return FakeSDKStream([
                SimpleNamespace(text='{"action": "final", ', model_version="gemini-3.5-flash-lite", usage_metadata=None),
                SimpleNamespace(
                    text='"claims": [{"text": "OK", "evidence": ["E1"]}]}',
                    model_version="gemini-3.5-flash-lite",
                    usage_metadata=SimpleNamespace(prompt_token_count=10, candidates_token_count=5, total_token_count=15),
                ),
            ])

    gemini = object.__new__(M5Gemini)
    gemini.model = "gemini-3.5-flash-lite"
    gemini.reported_model = None
    gemini.usage = UsageMeter(path=tmp_path / "usage.sqlite3", rpm=10, rpd=100)
    from api_reliability import RequestDispatcher
    gemini.dispatcher = RequestDispatcher(gemini.usage)
    gemini.client = SimpleNamespace(aio=SimpleNamespace(models=FakeModels()))

    async def run_stream():
        chunks = []
        async for ch in gemini.decide_stream("halo", [], {}, history=[{"user": "hi", "assistant_summary": "hello", "status": "OK"}]):
            chunks.append(ch.text)
        return "".join(chunks)

    full = asyncio.run(run_stream())
    assert json.loads(full)["action"] == "final"
    assert gemini.reported_model == "gemini-3.5-flash-lite"
    assert closed_stream == [True]
    stats = gemini.usage.stats()
    assert stats["requests_last_24h"] == 1
    assert stats["known_total_tokens_last_24h"] == 15


def test_stream_backend_invalid_input_and_timeout_cleanup():
    @asynccontextmanager
    async def fail_if_called():
        raise AssertionError("must not open runtime")
        yield

    async def invalid_run():
        return [ev async for ev in stream_backend("   ", runtime_factory=fail_if_called)]

    evs = asyncio.run(invalid_run())
    assert len(evs) == 1
    assert evs[0]["type"] == "final"
    assert evs[0]["response"]["status"] == "REFUSED"

    closed = []

    @asynccontextmanager
    async def slow_runtime():
        try:
            await asyncio.sleep(1)
            yield None
        finally:
            closed.append(True)

    async def timed_out():
        return [ev async for ev in stream_backend("buku", runtime_factory=slow_runtime, timeout_seconds=0.01)]

    evs_to = asyncio.run(timed_out())
    assert evs_to[-1]["type"] == "final"
    assert evs_to[-1]["response"]["status"] == "ERROR"
    assert evs_to[-1]["response"]["trace"][0]["error_type"] == "TimeoutError"
    assert closed == [True]


def test_m5_gemini_decide_stream_records_cancelled_in_usage_meter(tmp_path):
    closed_stream = []

    class HangingStream:
        def __aiter__(self):
            return self

        async def __anext__(self):
            await asyncio.sleep(5)
            return SimpleNamespace(text="")

        async def aclose(self):
            closed_stream.append(True)

    class FakeModels:
        async def generate_content_stream(self, **kwargs):
            return HangingStream()

    gemini = object.__new__(M5Gemini)
    gemini.model = "gemini-3.5-flash-lite"
    gemini.reported_model = None
    gemini.usage = UsageMeter(path=tmp_path / "usage_cancel.sqlite3", rpm=10, rpd=100)
    from api_reliability import RequestDispatcher
    gemini.dispatcher = RequestDispatcher(gemini.usage)
    gemini.client = SimpleNamespace(aio=SimpleNamespace(models=FakeModels()))

    async def cancel_mid_stream():
        gen = gemini.decide_stream("halo", [], {})
        task = asyncio.create_task(gen.__anext__())
        await asyncio.sleep(0.05)
        task.cancel()
        with pytest.raises(asyncio.CancelledError):
            await task
        await gen.aclose()

    asyncio.run(cancel_mid_stream())
    assert closed_stream == [True]
    stats = gemini.usage.stats()
    assert stats["outcomes_last_24h"].get("CANCELLED") == 1

