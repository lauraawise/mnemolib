"""Bounded recovery for remembered book topics, with no API calls."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_core import Agent
from symbolic import plan_search


def action(name, args=None, claims=None):
    return json.dumps({'action': name, 'arguments': args or {}, 'claims': claims or []})


def test_fragment_search_gets_one_more_chance_after_two_empty_queries():
    decisions = iter([
        action('plan_search', {'context': True, 'story': True}),
        action('search_books', {'query': 'machine learning python iris dataset'}),
        action('search_books', {'query': 'machine learning python iris'}),
        action('refuse'),
        action('search_books', {'query': 'machine learning python'}),
        action('final', claims=[{'text': 'Kandidat buku; isi belum terverifikasi.', 'evidence': ['E1']}]),
    ])
    class LLM:
        async def decide(self, query, observations, evidence):
            if len(observations) == 4:
                assert 'topik inti' in observations[-1]['message']
            return next(decisions)
    calls = []
    async def tools(name, args):
        if name == 'plan_search':
            return plan_search(args)
        calls.append(args['query'])
        return {'source': 'Mock catalog', 'books': ([{'book_id': 'T1', 'title': 'Candidate'}]
                if args['query'] == 'machine learning python' else [])}
    result = asyncio.run(Agent(LLM(), tools).run('Lupa judul, ingat Python dan Iris'))
    assert result['status'] == 'OK'
    assert len(calls) == 3
    assert [t['status'] for t in result['trace']] == ['OK', 'NO_RESULTS', 'NO_RESULTS', 'ERROR', 'OK', 'OK']


def test_fragment_recovery_stays_bounded_if_catalog_is_empty():
    decisions = iter([
        action('plan_search', {'context': True, 'story': True}),
        action('search_books', {'query': 'machine learning python iris dataset'}),
        action('search_books', {'query': 'machine learning python iris'}),
        action('refuse'),
        action('search_books', {'query': 'machine learning python'}),
        action('refuse'),
    ])
    class LLM:
        async def decide(self, *args):
            return next(decisions)
    async def tools(name, args):
        if name == 'plan_search':
            return plan_search(args)
        return {'source': 'Mock catalog', 'books': []}
    result = asyncio.run(Agent(LLM(), tools).run('Lupa judul, ingat Python dan Iris'))
    assert result['status'] == 'REFUSED'
    assert len(result['trace']) == 6
    assert 'belum menemukan buku' in result['answer']
    assert 'lokasi rak' not in result['answer']
