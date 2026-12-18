"""CSP-constrained UCS regression tests using original M1/M2 code; no network."""
import asyncio
import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from agent_core import Agent
from symbolic import plan_search, MNEMOLIB_SEARCH_GRAPH


def features(**kw):
    return dict(title_author=False, context=False, story=False, filter=False) | kw


def test_context_story_route():
    result = plan_search(features(context=True, story=True))
    assert result['ucs_constrained'] == (['start', 'query_received', 'extract_context',
        'identify_story_elements', 'catalog_lookup', 'results_presented'], 130.0)
    assert result['ucs_baseline'][1] == 65.0
    assert result['ucs_status'] == 'OK'


def test_context_filter_route():
    result = plan_search(features(context=True, filter=True))
    assert result['ucs_constrained'][0] == ['start', 'query_received', 'apply_filters',
        'catalog_lookup', 'results_presented']
    assert result['ucs_constrained'][1] == 70.0
    assert result['active_modules_not_on_route'] == ['extract_context']


def test_context_only_no_route():
    result = plan_search(features(context=True))
    assert result['status'] == 'OK'
    assert result['ucs_status'] == 'NO_COMPATIBLE_PATH'
    assert result['ucs_constrained'] is None
    assert result['active_modules'] == ['extract_context']


def test_title_route_and_graph_unchanged():
    before = copy.deepcopy(MNEMOLIB_SEARCH_GRAPH)
    plan_search(features(context=True, story=True))
    result = plan_search(features(title_author=True))
    assert result['ucs_constrained'] == result['ucs_baseline']
    assert result['ucs_constrained'][1] == 65.0
    assert MNEMOLIB_SEARCH_GRAPH == before


def test_no_clues():
    result = plan_search(features())
    assert result['status'] == 'NEED_CLUES'
    assert result['csp_assignment'] is None
    assert result['ucs_constrained'] is None


def test_agent_receives_actual_constrained_plan():
    class FakeLLM:
        async def decide(self, query, observations, evidence):
            if not observations:
                return json.dumps({'action':'plan_search', 'arguments':features(context=True, story=True)})
            if len(observations) == 1:
                plan = observations[0]['result']
                assert plan['ucs_status'] == 'OK'
                assert 'extract_context' in plan['route_modules']
                assert not evidence  # plans must not become factual evidence
                return json.dumps({'action':'search_books', 'arguments':{'query':'Python iris classification'}})
            return json.dumps({'action':'final','claims':[{'text':'Kandidat buku','evidence':['E1']}]})
    async def tools(action, args):
        if action == 'plan_search':
            return plan_search(args)
        assert action == 'search_books'
        return {'source':'Mock catalog','books':[{'book_id':'T1','title':'Example'}]}
    r = asyncio.run(Agent(FakeLLM(), tools).run('Lupa judul; ingat Python dan contoh Iris'))
    assert r['status'] == 'OK'
    assert [s['action'] for s in r['trace']] == ['plan_search','search_books','final']
    assert r['trace'][0]['evidence_ids'] == []
