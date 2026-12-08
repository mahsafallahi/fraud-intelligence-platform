"""Injectable clock: wall time (expiry, daily quotas) and monotonic time (buckets, reload checks).

Production code uses SystemClock; tests use FakeClock and advance it by hand, so no test
sleeps and every time boundary (1 s refill, 00:00 UTC, 24 h overlap) is exact.
"""

import time


class SystemClock:
    def time(self) -> float:          # seconds since the epoch (UTC)
        return time.time()

    def monotonic(self) -> float:
        return time.monotonic()


class FakeClock:
    def __init__(self, start: float = 1_796_083_200.0):   # 2026-12-01T00:00:00Z
        self.now = float(start)
        self.mono = 1000.0

    def time(self) -> float:
        return self.now

    def monotonic(self) -> float:
        return self.mono

    def advance(self, seconds: float) -> None:
        self.now += seconds
        self.mono += seconds
