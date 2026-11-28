"""The ordered events of one simulated day (Phase 8, item 5). Pure.

Order within a day: scheduled jobs at their time (retraining, promotion decisions,
at 00:00), the daily monitoring of the previous day at 00:05, and the day's
transactions at their own trans_ts. At an equal timestamp jobs come first, then
monitoring, then transactions (trans_ts, trans_num). Labels are not events: a label
becomes visible when the clock passes trans_ts + delay (Store.labels_as_of).
"""

from dataclasses import dataclass, field

import pandas as pd

MONITORING_TIME = pd.Timedelta(minutes=5)
KIND_ORDER = {"job": 0, "monitoring": 1, "transaction": 2}


@dataclass(frozen=True, order=True)
class Event:
    ts: pd.Timestamp
    order: int
    key: str
    kind: str = field(compare=False)
    payload: object = field(compare=False, default=None)


def day_events(day, transactions: pd.DataFrame, jobs: list[tuple], monitor_previous: bool) -> list[Event]:
    """jobs: (timestamp, name, callable); transactions: rows of this day with trans_ts, trans_num."""
    day = pd.Timestamp(day).normalize()
    end = day + pd.Timedelta(days=1)
    events = [Event(pd.Timestamp(ts), KIND_ORDER["job"], name, "job", fn)
              for ts, name, fn in jobs if day <= pd.Timestamp(ts) < end]
    if monitor_previous:
        events.append(Event(day + MONITORING_TIME, KIND_ORDER["monitoring"], str((day - pd.Timedelta(days=1)).date()),
                            "monitoring", day - pd.Timedelta(days=1)))
    for r in transactions.itertuples():
        ts = pd.Timestamp(r.trans_ts)
        if not day <= ts < end:
            raise ValueError(f"transaction {r.trans_num} at {ts} is not on {day.date()}")
        events.append(Event(ts, KIND_ORDER["transaction"], r.trans_num, "transaction", r.Index))
    return sorted(events)
