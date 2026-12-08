"""Rate limits in memory (docs/phase9_design.md §3).

- Token bucket per (key, route) and per route globally: `rate` tokens per second, at most
  `burst` tokens; monotonic clock (injectable).
- Daily quota per (key, route), reset at 00:00 UTC (wall clock).
- Unauthenticated callers: a bucket per client address (memory only, never logged),
  30 failed key checks per minute.
- /ask: one generation at a time plus at most two waiting (AskGate); the next caller gets
  503 `busy` at once.

Everything resets on restart, and limits are per process: the API runs exactly one
uvicorn worker (the Dockerfile test enforces it), otherwise every limit would multiply.
"""

import math
import threading
from contextlib import contextmanager
from dataclasses import dataclass

DAY = 86400


@dataclass(frozen=True)
class Limit:
    rate: float          # tokens per second
    burst: int           # bucket size


class TokenBucket:
    def __init__(self, limit: Limit, now: float):
        self.limit, self.tokens, self.last = limit, float(limit.burst), now

    def _refill(self, now: float) -> None:
        self.tokens = min(self.limit.burst, self.tokens + (now - self.last) * self.limit.rate)
        self.last = now

    def available(self, now: float) -> bool:
        self._refill(now)
        return self.tokens >= 1

    def take(self) -> None:
        self.tokens -= 1

    def retry_after(self) -> int:
        """Whole seconds (rounded up) until one token is back."""
        return max(1, math.ceil((1 - self.tokens) / self.limit.rate - 1e-9))

    def reset_in(self) -> int:
        """Whole seconds until the bucket is full again."""
        return max(0, math.ceil((self.limit.burst - self.tokens) / self.limit.rate - 1e-9))


@dataclass(frozen=True)
class Decision:
    ok: bool
    code: str | None = None            # "rate_limited" | "quota_exceeded"
    retry_after: int = 0
    headers: dict | None = None        # RateLimit-* for the response


class RateLimiter:
    """Buckets and quotas for every (key, route) and route; thread-safe."""

    def __init__(self, clock):
        self.clock = clock
        self._lock = threading.Lock()
        self._key_buckets: dict = {}
        self._global_buckets: dict = {}
        self._daily: dict = {}           # (key_id, route) -> (utc day number, count)
        self._addr_buckets: dict = {}

    def _bucket(self, table: dict, name, limit: Limit, now: float) -> TokenBucket:
        bucket = table.get(name)
        if bucket is None:
            bucket = table[name] = TokenBucket(limit, now)
        return bucket

    def check(self, key_id: str, route: str, per_key: Limit, daily: int, global_: Limit | None) -> Decision:
        with self._lock:
            mono, wall = self.clock.monotonic(), self.clock.time()
            day = int(wall // DAY)
            kb = self._bucket(self._key_buckets, (key_id, route), per_key, mono)
            gb = self._bucket(self._global_buckets, route, global_, mono) if global_ else None
            used_day, used = self._daily.get((key_id, route), (day, 0))
            used = used if used_day == day else 0
            headers = lambda: {"RateLimit-Limit": per_key.burst, "RateLimit-Remaining": int(kb.tokens),
                               "RateLimit-Reset": kb.reset_in()}
            if used >= daily:
                until_midnight = max(1, math.ceil((day + 1) * DAY - wall))
                kb.available(mono)
                return Decision(False, "quota_exceeded", until_midnight, headers())
            if not kb.available(mono):
                return Decision(False, "rate_limited", kb.retry_after(), headers())
            if gb is not None and not gb.available(mono):
                return Decision(False, "rate_limited", gb.retry_after(), headers())
            kb.take()
            if gb is not None:
                gb.take()
            self._daily[(key_id, route)] = (day, used + 1)
            return Decision(True, headers=headers())

    def address_blocked(self, address: str, limit: Limit) -> bool:
        """True when this address has used up its failed-key-check budget."""
        with self._lock:
            return not self._bucket(self._addr_buckets, address, limit, self.clock.monotonic()) \
                .available(self.clock.monotonic())

    def address_failed(self, address: str, limit: Limit) -> None:
        with self._lock:
            bucket = self._bucket(self._addr_buckets, address, limit, self.clock.monotonic())
            if bucket.available(self.clock.monotonic()):
                bucket.take()


class Busy(Exception):
    """/ask: one generation running and two already waiting."""


class AskGate:
    """Concurrency 1 with a queue of `queue` waiting callers; the next one is refused at once.

    enter() runs on the event loop (refuse or count in); slot() is taken by the worker
    thread and released when the work really ends, also after the caller got a 504, so a
    hung LLM call can never be overrun by new ones; leave() is called by the thread last.
    """

    def __init__(self, concurrency: int = 1, queue: int = 2):
        self.capacity = concurrency + queue
        self._slots = threading.Semaphore(concurrency)
        self._lock = threading.Lock()
        self.inside = 0                 # running + waiting

    def enter(self) -> None:
        with self._lock:
            if self.inside >= self.capacity:
                raise Busy()
            self.inside += 1

    def leave(self) -> None:
        with self._lock:
            self.inside -= 1

    @contextmanager
    def slot(self):
        self._slots.acquire()
        try:
            yield
        finally:
            self._slots.release()
