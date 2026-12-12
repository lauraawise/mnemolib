import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api_usage import UsageMeter, LocalRateLimit, metered_call
from agent_core import Agent


def test_minute_budget_persists_across_instances(tmp_path):
    now = [100000.0]
    path = tmp_path / 'usage.db'
    a = UsageMeter(path, rpm=2, rpd=5, clock=lambda: now[0])
    a.reserve('model'); a.reserve('model')
    b = UsageMeter(path, rpm=2, rpd=5, clock=lambda: now[0])
    with pytest.raises(LocalRateLimit) as exc:
        b.reserve('model')
    assert exc.value.window == 'RPM' and exc.value.retry_after == 60
    now[0] += 60
    b.reserve('model')
    assert b.stats()['requests_last_24h'] == 3


def test_daily_budget(tmp_path):
    now = [100000.0]
    m = UsageMeter(tmp_path/'usage.db', rpm=3, rpd=2, clock=lambda: now[0])
    m.reserve('model'); m.reserve('model')
    now[0] += 60
    with pytest.raises(LocalRateLimit) as exc:
        m.reserve('model')
    assert exc.value.window == 'RPD'
    now[0] += 86400
    m.reserve('model')
    assert m.stats()['requests_last_24h'] == 1


def test_real_metadata_and_missing_metadata(tmp_path):
    m = UsageMeter(tmp_path/'usage.db')
    async def response():
        return SimpleNamespace(usage_metadata=SimpleNamespace(prompt_token_count=10,
            candidates_token_count=4,total_token_count=15))
    async def unknown():
        return SimpleNamespace()
    asyncio.run(metered_call(m,'model',response))
    asyncio.run(metered_call(m,'model',unknown))
    s = m.stats()
    assert s['requests_last_24h'] == 2 and s['known_total_tokens_last_24h'] == 15
    assert s['known_prompt_tokens_last_24h'] == 10 and s['requests_with_total_tokens'] == 1


def test_failed_request_counts_and_blocks_dispatch(tmp_path):
    m = UsageMeter(tmp_path/'usage.db',rpm=1)
    called = []
    async def fail():
        called.append(1)
        e = RuntimeError('not logged'); e.code = 429
        raise e
    with pytest.raises(RuntimeError):
        asyncio.run(metered_call(m,'model',fail))
    with pytest.raises(LocalRateLimit):
        asyncio.run(metered_call(m,'model',fail))
    assert called == [1] and m.stats()['outcomes_last_24h'] == {'ERROR':1}


def test_cancelled_request_counts(tmp_path):
    m = UsageMeter(tmp_path/'usage.db')
    async def cancel():
        raise asyncio.CancelledError()
    with pytest.raises(asyncio.CancelledError):
        asyncio.run(metered_call(m,'model',cancel))
    assert m.stats()['outcomes_last_24h'] == {'CANCELLED':1}


def test_agent_local_limit_status():
    class LLM:
        async def decide(self,*args):
            raise LocalRateLimit('RPM',12)
    async def tools(*args):
        raise AssertionError('tool must not run')
    r = asyncio.run(Agent(LLM(),tools).run('uji'))
    assert r['status'] == 'RATE_LIMITED' and r['trace'][0]['retry_after_seconds'] == 12
