"""Bounded per-instance request queue and explicitly metered provider retries."""
import asyncio
import math
import random
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

import httpx
from api_usage import LocalRateLimit, metered_call


class ProviderRateLimit(Exception):
    def __init__(self, retry_after=None):
        self.retry_after = retry_after
        super().__init__('Provider rate limit')


class RequestQueueBusy(Exception):
    pass


def error_code(exc):
    code = getattr(exc, 'code', None)
    if not isinstance(code, int):
        code = getattr(getattr(exc, 'response', None), 'status_code', None)
    return code if isinstance(code, int) else None


def retry_delay(exc):
    """Read provider retry hints when exposed by the SDK; never log raw errors."""
    response = getattr(exc, 'response', None)
    headers = getattr(response, 'headers', {}) or {}
    hints = []
    value = headers.get('Retry-After') or headers.get('retry-after')
    if value is not None:
        try:
            hints.append(float(value))
        except (ValueError, TypeError):
            try:
                hints.append((parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds())
            except (ValueError, TypeError, OverflowError):
                pass
    details = getattr(exc, 'details', None)
    if isinstance(details, dict):
        details = details.get('error', details).get('details', [])
    if isinstance(details, list):
        for detail in details:
            if isinstance(detail, dict) and str(detail.get('@type', '')).endswith('RetryInfo'):
                raw = detail.get('retryDelay', '')
                if isinstance(raw, str) and raw.endswith('s'):
                    try:
                        hints.append(float(raw[:-1]))
                    except ValueError:
                        pass
    valid = [v for v in hints if math.isfinite(v) and v >= 0]
    return max(valid) if valid else None


class RequestDispatcher:
    """One API request sequence at a time per Gemini instance, not a global user queue."""
    def __init__(self, meter, *, attempts=3, queue_timeout=5, request_timeout=10,
                 max_delay=5, sleep=asyncio.sleep, jitter=random.random):
        if not 1 <= attempts <= 3:
            raise ValueError('attempts must be 1..3')
        self.meter = meter
        self.attempts = attempts
        self.queue_timeout = queue_timeout
        self.request_timeout = request_timeout
        self.max_delay = max_delay
        self.sleep, self.jitter = sleep, jitter
        self.lock = asyncio.Lock()

    async def call(self, model, call):
        try:
            await asyncio.wait_for(self.lock.acquire(), timeout=self.queue_timeout)
        except asyncio.TimeoutError as exc:
            raise RequestQueueBusy('API queue busy') from exc
        try:
            return await self._dispatch(model, call)
        finally:
            self.lock.release()

    async def _dispatch(self, model, call):
        for attempt in range(self.attempts):
            async def timed():
                return await asyncio.wait_for(call(), timeout=self.request_timeout)
            try:
                return await metered_call(self.meter, model, timed)
            except LocalRateLimit:
                # Never consume another provider request once the local budget is exhausted.
                raise
            except Exception as exc:
                code = error_code(exc)
                transient = code in {408, 429, 500, 502, 503, 504} or isinstance(
                    exc, (TimeoutError, httpx.TransportError, ConnectionError))
                hint = retry_delay(exc) if transient else None
                delay = max(2 ** attempt + self.jitter() * 0.25, hint or 0)
                if not transient or attempt + 1 >= self.attempts or delay > self.max_delay:
                    if code == 429:
                        raise ProviderRateLimit(math.ceil(hint) if hint is not None else None) from exc
                    raise
                await self.sleep(delay)
