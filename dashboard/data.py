"""Read-only data access for the dashboard (all inputs are local and git-ignored).

Data root: the environment variable FRAUD_DASHBOARD_DATA, else data/replay/. Expected:
- primary-batch/replay.duckdb, sensitivity-batch/replay.duckdb: the round-2 replay stores
  (alerts, reasons, monitoring, alarms, promotion decisions), opened READ-ONLY;
- dashboard/whatif.parquet, dashboard/fairness.parquet, dashboard/decisions_before_fix.json:
  written by scripts/dashboard_precompute.py (bootstrap intervals are not computed per click);
- feedback.jsonl: the analysts' fraud / not-fraud clicks, appended by this module only.
No function returns a card_key: queries select the columns the pages show.
"""

import json
import os
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

from src.replay.store import open_read_only

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNS = ("primary", "sensitivity")
QUEUE_RUN = "primary"
FEEDBACK_KEYS = ("alert_id", "decision", "day", "model", "wall_time")


def root() -> Path:
    return Path(os.environ.get("FRAUD_DASHBOARD_DATA", PROJECT_ROOT / "data" / "replay"))


def store_path(run: str) -> Path:
    return root() / f"{run}-batch" / "replay.duckdb"


def precomputed(name: str) -> Path:
    return root() / "dashboard" / name


def available(run: str = QUEUE_RUN) -> bool:
    return store_path(run).is_file()


def _query(run: str, sql: str, params=None) -> pd.DataFrame:
    con = open_read_only(store_path(run))
    try:
        return con.execute(sql, params or []).df()
    finally:
        con.close()


def days(run: str = QUEUE_RUN) -> list:
    d = _query(run, "select distinct day from scores where role = 'champion' order by day")
    return [pd.Timestamp(x).date() for x in d["day"]]


def alerts_of_day(day, run: str = QUEUE_RUN) -> pd.DataFrame:
    """The champion's alerts of one day, highest probability first (no card_key selected)."""
    return _query(run, """
        select trans_num, trans_ts, probability_raw, probability_calibrated, reasons, bundle_id,
               amt, category, channel, hour, is_night, distance_km, secs_since_prev,
               amt_vs_card_median, card_txn_1h, card_txn_24h
        from scores where role = 'champion' and alert and day = ?
        order by probability_raw desc, trans_ts, trans_num""", [pd.Timestamp(day).date()])


def monitoring(run: str) -> pd.DataFrame:
    m = _query(run, "select day, metrics from monitoring_daily order by day")
    rows = []
    for d, js in zip(m["day"], m["metrics"]):
        x = json.loads(js)
        rows.append({"day": pd.Timestamp(d), "score_psi_7d": x.get("score_psi_7d"),
                     "score_psi_daily": x.get("score_psi_daily"), "alerts": x.get("alerts"),
                     "alerts_7d_mean": x.get("alerts_7d_mean"), "backlog": x.get("backlog"),
                     "oe": x.get("oe"), "oe_low": x.get("oe_low"), "oe_high": x.get("oe_high"),
                     "recall": x.get("recall"), "recall_low": x.get("recall_low"),
                     "recall_high": x.get("recall_high")})
    return pd.DataFrame(rows)


def alarms(run: str) -> pd.DataFrame:
    return _query(run, "select day, alarm, level, variable, value, threshold from alarms order by day, alarm, variable")


def alarm_runs(a: pd.DataFrame) -> pd.DataFrame:
    """One row per signal: consecutive days of the same alarm, level and variable are merged.

    Returns alarm, level, variable, start, end, days, max_value, threshold, ordered by start.
    A gap of one or more days without the signal starts a new row.
    """
    cols = ["alarm", "level", "variable", "start", "end", "days", "max_value", "threshold"]
    if a.empty:
        return pd.DataFrame(columns=cols)
    d = a.copy()
    d["day"] = pd.to_datetime(d["day"]).dt.normalize()
    d = d.sort_values(["alarm", "level", "variable", "day"])
    key = ["alarm", "level", "variable"]
    new_run = (d.groupby(key)["day"].diff() != pd.Timedelta(days=1))
    d["run"] = new_run.cumsum()
    out = d.groupby(key + ["run"], sort=False).agg(
        start=("day", "min"), end=("day", "max"), days=("day", "size"),
        max_value=("value", "max"), threshold=("threshold", "first")).reset_index()
    return out.drop(columns="run").sort_values(["start", "alarm", "variable"]).reset_index(drop=True)[cols]


def decisions(run: str) -> pd.DataFrame:
    """Official promotion decisions of a run (one row per decision)."""
    p = _query(run, "select decided_at, challenger, champion, promoted, details from promotions order by decided_at")
    rows = []
    for r in p.itertuples():
        d = json.loads(r.details)
        rule = d.get("rule", {})
        rows.append({"decided_at": pd.Timestamp(r.decided_at), "challenger": d.get("challenger"),
                     "promoted": bool(r.promoted), "rows": rule.get("rows"), "fraud": rule.get("fraud"),
                     "fraud_cards": rule.get("fraud_cards"), "days": rule.get("days"),
                     "recall_diff": rule.get("recall", {}).get("diff"),
                     "recall_low": rule.get("recall", {}).get("diff_low"),
                     "recall_high": rule.get("recall", {}).get("diff_high"),
                     "dollar_diff": rule.get("dollar_recall", {}).get("diff"),
                     "dollar_low": rule.get("dollar_recall", {}).get("diff_low"),
                     "dollar_high": rule.get("dollar_recall", {}).get("diff_high"),
                     "alerts_per_day": rule.get("checks", {}).get("challenger_alerts_per_day", {}).get("value"),
                     "gender_growth": rule.get("checks", {}).get("gender_gap_growth", {}).get("value"),
                     "failed": rule.get("failed", [])})
    return pd.DataFrame(rows)


def decisions_before_fix() -> pd.DataFrame | None:
    p = precomputed("decisions_before_fix.json")
    if not p.is_file():
        return None
    return pd.DataFrame(json.loads(p.read_text(encoding="utf-8")))


def whatif() -> pd.DataFrame | None:
    p = precomputed("whatif.parquet")
    return pd.read_parquet(p) if p.is_file() else None


def fairness() -> pd.DataFrame | None:
    p = precomputed("fairness.parquet")
    return pd.read_parquet(p) if p.is_file() else None


def feedback_path() -> Path:
    return root() / "feedback.jsonl"


def record_feedback(alert_id: str, decision: str, day, model: str) -> dict:
    """Append one analyst click; only these keys, never a card key, amount or time of the transaction."""
    if decision not in ("fraud", "not_fraud"):
        raise ValueError(f"unknown decision {decision!r}")
    row = {"alert_id": alert_id, "decision": decision, "day": str(pd.Timestamp(day).date()), "model": model,
           "wall_time": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    p = feedback_path()
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(row, sort_keys=True) + "\n")
    return row


def feedback() -> pd.DataFrame:
    p = feedback_path()
    if not p.is_file():
        return pd.DataFrame(columns=list(FEEDBACK_KEYS))
    return pd.DataFrame([json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()])
