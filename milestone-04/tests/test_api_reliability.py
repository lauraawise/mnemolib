import asyncio
import sys
from pathlib import Path
from types import SimpleNamespace
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from api_usage import UsageMeter, LocalRateLimit
from api_reliability import RequestDispatcher, ProviderRateLimit, RequestQueueBusy
from agent_core import Agent


class HTTPError(Exception):
    def __init__(self, code, retry_after=None):
        self.code = code
        self.response = SimpleNamespace(headers={} if retry_after is None else {'Retry-After': str(retry_after)})


async def no_sleep(seconds):
    pass


def dispatcher(tmp_path, **kw):
    return RequestDispatcher(UsageMeter(tmp_path/'usage.db'), sleep=no_sleep, jitter=lambda: 0, **kw)


def test_transient_retry_counted(tmp_path):
    d = dispatcher(tmp_path)
    calls = []
    async def call():
        calls.append(1)
        if len(calls) < 3:
            raise HTTPError(503)
        return SimpleNamespace()
    asyncio.run(d.call('test', call))
    assert d.meter.stats()['outcomes_last_24h'] == {'ERROR':2, 'OK':1}


def test_429_long_retry_hint_no_retry(tmp_path):
    d = dispatcher(tmp_path)
    async def call():
        raise HTTPError(429, 60)
    with pytest.raises(ProviderRateLimit) as exc:
        asyncio.run(d.call('test', call))
    assert exc.value.retry_after == 60
    assert d.meter.stats()['requests_last_24h'] == 1


def test_429_bounded_attempts(tmp_path):
    d = dispatcher(tmp_path)
    async def call():
        raise HTTPError(429)
    with pytest.raises(ProviderRateLimit):
        asyncio.run(d.call('test', call))
    assert d.meter.stats()['requests_last_24h'] == 3


def test_auth_failure_no_retry(tmp_path):
    d = dispatcher(tmp_path)
    async def call():
        raise HTTPError(401)
    with pytest.raises(HTTPError):
        asyncio.run(d.call('test', call))
    assert d.meter.stats()['requests_last_24h'] == 1


def test_local_limit_blocks_retry(tmp_path):
    d = RequestDispatcher(UsageMeter(tmp_path/'usage.db',rpm=1),sleep=no_sleep)
    async def call():
        raise HTTPError(503)
    with pytest.raises(LocalRateLimit):
        asyncio.run(d.call('test',call))
    assert d.meter.stats()['requests_last_24h'] == 1


def test_timeout_is_metered_and_bounded(tmp_path):
    d = dispatcher(tmp_path, request_timeout=.01)
    async def call():
        await asyncio.sleep(1)
    with pytest.raises(TimeoutError):
        asyncio.run(d.call('test',call))
    assert d.meter.stats()['outcomes_last_24h'] == {'ERROR':3}


def test_serial_queue(tmp_path):
    async def run():
        d = dispatcher(tmp_path)
        active = 0
        async def call():
            nonlocal active
            active += 1
            assert active == 1
            await asyncio.sleep(.01)
            active -= 1
            return SimpleNamespace()
        await asyncio.gather(*(d.call('test', call) for _ in range(3)))
        assert d.meter.stats()['requests_last_24h'] == 3
    asyncio.run(run())


def test_queue_timeout_no_dispatch(tmp_path):
    async def run():
        d = dispatcher(tmp_path,queue_timeout=.01)
        await d.lock.acquire()
        try:
            with pytest.raises(RequestQueueBusy):
                await d.call('test', lambda: None)
            assert d.meter.stats()['requests_last_24h'] == 0
        finally:
            d.lock.release()
    asyncio.run(run())


def test_agent_reports_provider_rate_limit():
    class LLM:
        async def decide(self,*args):
            raise ProviderRateLimit(60)
    async def tools(*args):
        raise AssertionError('no tool expected')
    r = asyncio.run(Agent(LLM(),tools).run('uji'))
    assert r['status'] == 'RATE_LIMITED' and r['trace'][0]['http_code'] == 429
