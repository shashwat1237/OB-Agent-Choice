"""Async token-bucket RPM/TPM limiter and exponential backoff with jitter."""

from __future__ import annotations

import asyncio
import random
import time
from typing import Awaitable, Callable, TypeVar

import httpx

T = TypeVar("T")


class TokenBucketLimiter:
    """Async dual-bucket (requests-per-minute & tokens-per-minute) rate limiter."""

    def __init__(self, rpm: int = 24, tpm: int = 8000) -> None:
        self.rpm = max(1, rpm)
        self.tpm = max(100, tpm)
        self._req_tokens = float(self.rpm)
        self._tok_tokens = float(self.tpm)
        self._last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = max(0.0, now - self._last_refill)
        self._last_refill = now
        self._req_tokens = min(float(self.rpm), self._req_tokens + elapsed * (self.rpm / 60.0))
        self._tok_tokens = min(float(self.tpm), self._tok_tokens + elapsed * (self.tpm / 60.0))

    async def acquire(self, estimated_tokens: int = 1200) -> None:
        """Wait until both request and token capacities are available."""
        need_tok = min(float(estimated_tokens), float(self.tpm))
        while True:
            async with self._lock:
                self._refill()
                if self._req_tokens >= 1.0 and self._tok_tokens >= need_tok:
                    self._req_tokens -= 1.0
                    self._tok_tokens -= need_tok
                    return
                wait_req = (1.0 - self._req_tokens) / (self.rpm / 60.0) if self._req_tokens < 1.0 else 0.0
                wait_tok = (need_tok - self._tok_tokens) / (self.tpm / 60.0) if self._tok_tokens < need_tok else 0.0
                sleep_s = max(wait_req, wait_tok, 0.05)
            await asyncio.sleep(min(sleep_s, 10.0))


def parse_retry_after(headers: httpx.Headers | dict[str, str] | None) -> float | None:
    """Parse numeric Retry-After header seconds if present."""
    if not headers:
        return None
    val = headers.get("retry-after") or headers.get("Retry-After")
    if not val:
        return None
    try:
        return max(0.0, float(val.strip()))
    except ValueError:
        return None


async def call_with_backoff(
    fn: Callable[[], Awaitable[T]],
    max_retries: int = 5,
    base_delay: float = 1.0,
    max_delay: float = 30.0,
) -> T:
    """Execute async HTTP call with exponential backoff + jitter on transient errors."""
    last_exc: Exception | None = None
    for attempt in range(max_retries + 1):
        try:
            return await fn()
        except httpx.HTTPStatusError as exc:
            last_exc = exc
            status = exc.response.status_code
            if status not in (429, 500, 502, 503, 504) or attempt >= max_retries:
                raise
            retry_after = parse_retry_after(exc.response.headers)
            if retry_after is not None and retry_after > 90.0:
                raise
            exp = min(max_delay, base_delay * (2**attempt))
            delay = max(retry_after or 0.0, exp) + random.uniform(0.1, 0.75)
            await asyncio.sleep(delay)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if attempt >= max_retries:
                raise
            delay = min(max_delay, base_delay * (2**attempt)) + random.uniform(0.1, 0.75)
            await asyncio.sleep(delay)
    assert last_exc is not None
    raise last_exc
