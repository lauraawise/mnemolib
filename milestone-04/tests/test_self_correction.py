"""Regression tests for bounded catalog recovery; no network or Gemini calls."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_core import Agent


def decision(action, arguments=None, claims=None):
    return json.dumps({"action": action, "arguments": arguments or {},
                       "claims": claims or [], "message": ""})


class ScriptedLLM:
    def __init__(self, decisions):
        self.decisions = iter(decisions)
        self.observations = []

    async def decide(self, query, observations, evidence):
        self.observations.append(list(observations))
        return next(self.decisions)


class FakeTools:
    def __init__(self, results):
        self.results = iter(results)
        self.calls = []

    async def __call__(self, action, args):
        self.calls.append((action, args))
        return next(self.results)


EMPTY = {"source": "Mock catalog", "books": [], "campus_stock": "Tidak diketahui"}
FOUND = {"source": "Mock catalog", "books": [{"book_id": "OL1W",
         "title": "Example book", "url": "https://example.org/book"}]}
UNAVAILABLE = {"status": "UNAVAILABLE", "message": "Data stok dan rak belum tersedia."}


def test_reformulate_then_check_availability():
    llm = ScriptedLLM([
        decision("search_books", {"query": "Example book author", "limit": 5}),
        decision("search_books", {"query": "Example book", "limit": 5}),
        decision("check_availability", {"book_id": "OL1W"}),
        decision("final", claims=[{"text": "Stok belum diketahui.", "evidence": ["E2"]}])
    ])
    tools = FakeTools([EMPTY, FOUND, UNAVAILABLE])
    result = asyncio.run(Agent(llm, tools).run("Apakah buku tersedia?"))
    assert result["status"] == "OK"
    assert [x["action"] for x in result["trace"]] == [
        "search_books", "search_books", "check_availability", "final"]
    assert result["trace"][0]["status"] == "NO_RESULTS"
    assert result["trace"][2]["status"] == "UNAVAILABLE"
    assert "[E2]" in result["answer"]


def test_premature_refusal_gets_recovery_feedback():
    llm = ScriptedLLM([
        decision("search_books", {"query": "Example book author"}),
        decision("refuse"),
        decision("search_books", {"query": "Example book"}),
        decision("final", claims=[{"text": "Example book ditemukan.", "evidence": ["E1"]}])
    ])
    tools = FakeTools([EMPTY, FOUND])
    result = asyncio.run(Agent(llm, tools).run("Cari buku"))
    assert result["status"] == "OK"
    assert result["trace"][1]["action"] == "validate"
    assert len(tools.calls) == 2
    assert "kata kunci berbeda" in llm.observations[2][-1]["message"]


def test_same_empty_query_with_different_limit_is_rejected():
    llm = ScriptedLLM([
        decision("search_books", {"query": "Example book", "limit": 5}),
        decision("search_books", {"query": " example BOOK ", "limit": 2}),
        decision("search_books", {"query": "Example"}),
        decision("refuse")
    ])
    tools = FakeTools([EMPTY, EMPTY])
    result = asyncio.run(Agent(llm, tools).run("Cari buku"))
    assert result["status"] == "REFUSED"
    assert result["trace"][1]["action"] == "validate"
    assert len(tools.calls) == 2
    assert "belum menemukan buku" in result["answer"]


def test_out_of_domain_still_refuses_without_tools():
    llm = ScriptedLLM([decision("refuse")])
    tools = FakeTools([])
    result = asyncio.run(Agent(llm, tools).run("Bagaimana memasak nasi goreng?"))
    assert result["status"] == "REFUSED"
    assert tools.calls == []


def test_repeated_refusal_is_bounded():
    llm = ScriptedLLM([
        decision("search_books", {"query": "Example book"}),
        decision("refuse"),
        decision("refuse")
    ])
    tools = FakeTools([EMPTY])
    result = asyncio.run(Agent(llm, tools).run("Cari buku"))
    assert result["status"] == "REFUSED"
    assert len(result["trace"]) == 3
    assert "belum menemukan buku" in result["answer"]

