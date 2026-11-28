"""The simulated clock of the replay (Phase 8, item 5). Timestamps are never shifted.

Speeds:
- batch: no waiting; the clock jumps from event to event.
- demo:  real seconds per simulated day (`seconds_per_day`, None = as fast as the
         scorer allows); waiting is proportional to simulated time.
- live:  one simulated second per real second.
`sleep` and `wall` are injectable so tests never wait.
"""

import time

import pandas as pd

SPEEDS = ("batch", "demo", "live")


class SimClock:
    def __init__(self, start, speed: str = "batch", seconds_per_day: float | None = None,
                 sleep=time.sleep):
        if speed not in SPEEDS:
            raise ValueError(f"unknown speed {speed!r}; expected one of {SPEEDS}")
        self.now = pd.Timestamp(start)
        self.speed = speed
        self.seconds_per_day = seconds_per_day
        self._sleep = sleep
        self.slept = 0.0

    def factor(self) -> float:
        """Real seconds per simulated second."""
        if self.speed == "live":
            return 1.0
        if self.speed == "demo" and self.seconds_per_day:
            return self.seconds_per_day / 86400.0
        return 0.0

    def advance_to(self, ts) -> None:
        ts = pd.Timestamp(ts)
        if ts < self.now:
            raise ValueError(f"the clock cannot go back: {ts} < {self.now}")
        wait = (ts - self.now).total_seconds() * self.factor()
        if wait > 0:
            self._sleep(wait)
            self.slept += wait
        self.now = ts
