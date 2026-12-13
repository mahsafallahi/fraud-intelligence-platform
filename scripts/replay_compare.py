"""Stop condition S3: two replay stores must be identical on the given days.

    .venv/Scripts/python.exe scripts/replay_compare.py data/replay/primary-batch-champion data/replay/primary-demo-days \
        2020-10-01 2020-11-15 2020-12-31

Compares the champion rows (trans_num, bundle, status, raw score, both probabilities,
alert, reasons and the 16 features) with 0 tolerance. Prints row counts and the number
of mismatching rows per column only; exit code 1 on any difference.

Phase 9 (B3, B4): two whole stores, e.g. the Airflow run against the plain run:

    .venv/Scripts/python.exe scripts/replay_compare.py --full data/replay/primary-batch data/replay/airflow-primary \
        [--days 2020-10-01 2020-11-15 2020-12-31] [--expected-alerts 969] [--ignore-metric psi_bundle]

Every role's scores keyed by (trans_num, role), the champion alert set, the promotion
decisions (time, challenger, champion, promoted, details), the model registry, the
monitoring metrics and the alarms. For raw_score, probability_raw and
probability_calibrated it prints the maximum absolute difference and the number of
differing rows (stop condition S14: any nonzero difference is reported to the owner).
Counts only: no label, no outcome, no identifier is printed.
Exit codes: 0 identical; 1 stop condition S7 (alert set, row set, alert count or a
promotion decision differs); 4 no S7 difference, but other values differ (S14: pause).
"""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402

from src.models.features import FINAL_COLUMNS  # noqa: E402
from src.replay.store import open_read_only  # noqa: E402

COMPARE = ["bundle_id", "status", "raw_score", "probability_raw", "probability_calibrated", "alert",
           "reasons", *FINAL_COLUMNS]


def rows(folder, day):
    con = open_read_only(Path(folder) / "replay.duckdb")
    try:
        return con.execute("select * from scores where role = 'champion' and day = ? order by trans_num",
                           [pd.Timestamp(day).date()]).df().set_index("trans_num")
    finally:
        con.close()


PROB = ["raw_score", "probability_raw", "probability_calibrated"]


def _all(con, table, order, days=None, day_col="day"):
    q = f"select * from {table}"
    p = []
    if days:
        q += f" where {day_col} in ({', '.join('?' * len(days))})"
        p = [pd.Timestamp(d).date() for d in days]
    return con.execute(q + f" order by {order}", p).df()


def _drop_metrics(df, keys):
    if not keys or "metrics" not in df.columns:
        return df
    df = df.copy()
    df["metrics"] = [json.dumps({k: v for k, v in json.loads(m).items() if k not in keys}, sort_keys=True)
                     for m in df["metrics"]]
    return df


def threshold_margins(folder) -> dict:
    """Per bundle that scored rows in this store: its threshold and the smallest distance of any
    of its probability_raw values to it (rows of every role scored by that bundle)."""
    folder = Path(folder)
    con = open_read_only(folder / "replay.duckdb")
    try:
        df = con.execute("select bundle_id, probability_raw from scores where status <> 'unscored'").df()
    finally:
        con.close()
    out = {}
    for bid, g in df.groupby("bundle_id"):
        path = next((p for p in (PROJECT_ROOT / "models" / "F", folder / "bundles" / bid)
                     if (p / "manifest.json").exists()
                     and json.loads((p / "manifest.json").read_text(encoding="utf-8"))["bundle_id"] == bid), None)
        if path is None:
            out[bid[:12]] = {"threshold": None}
            continue
        thr = json.loads((path / "threshold.json").read_text(encoding="utf-8"))["value"]
        d = (g["probability_raw"].astype(float) - thr).abs()
        out[bid[:12]] = {"threshold": thr, "rows": int(len(g)), "min_distance": float(d.min())}
    return out


def compare_full(a, b, days=None, expected_alerts=None, ignore_metrics=()) -> tuple[dict, int]:
    ca, cb = open_read_only(Path(a) / "replay.duckdb"), open_read_only(Path(b) / "replay.duckdb")
    try:
        sa = _all(ca, "scores", "trans_num, role", days).set_index(["trans_num", "role"])
        sb = _all(cb, "scores", "trans_num, role", days).set_index(["trans_num", "role"])
        tables = {}
        for t, order in (("promotions", "decided_at, challenger"), ("models", "since, role, bundle_id"),
                         ("monitoring_daily", "day"), ("alarms", "day, alarm, variable")):
            day_col = None if t in ("promotions", "models") else "day"
            x = _all(ca, t, order, days if day_col else None)
            y = _all(cb, t, order, days if day_col else None)
            tables[t] = (x, y)
    finally:
        ca.close()
        cb.close()
    out = {"rows_a": len(sa), "rows_b": len(sb), "roles_a": sa.index.get_level_values("role").value_counts().to_dict(),
           "roles_b": sb.index.get_level_values("role").value_counts().to_dict()}
    same_rows = sa.index.sort_values().equals(sb.index.sort_values())
    out["same_rows"] = bool(same_rows)
    s7, other = [], []
    if not same_rows:
        s7.append("row set differs")
    common = sa.index.intersection(sb.index)
    x, y = sa.loc[common], sb.loc[common]
    champ_a = sa.xs("champion", level="role") if "champion" in out["roles_a"] else sa.iloc[:0]
    champ_b = sb.xs("champion", level="role") if "champion" in out["roles_b"] else sb.iloc[:0]
    alerts_a = set(champ_a.index[champ_a["alert"].astype(bool)])
    alerts_b = set(champ_b.index[champ_b["alert"].astype(bool)])
    out["champion_alerts_a"], out["champion_alerts_b"] = len(alerts_a), len(alerts_b)
    out["champion_alert_sets_equal"] = alerts_a == alerts_b
    if alerts_a != alerts_b:
        s7.append("champion alert set differs")
    if expected_alerts is not None and (len(alerts_a) != expected_alerts or len(alerts_b) != expected_alerts):
        s7.append(f"champion alerts {len(alerts_a)} / {len(alerts_b)} != expected {expected_alerts}")
    mism = {}
    for c in COMPARE:
        if c in PROB:
            continue
        # pandas 3: astype(str) keeps NaN as missing and missing != missing, so rows where
        # both sides are missing are equal by definition (DuckDB: NOT IS DISTINCT FROM)
        both_missing = x[c].isna() & y[c].isna()
        n = int(((x[c].astype(str) != y[c].astype(str)) & ~both_missing).sum())
        if n:
            mism[c] = n
    out["mismatching_rows"] = mism
    if mism.get("alert") or mism.get("bundle_id") or mism.get("status"):
        s7.append("alert, bundle or status differs on some rows")
    elif mism:
        other.append("non-probability columns differ")
    probs = {}
    for c in PROB:
        d = (x[c].astype(float) - y[c].astype(float)).abs()
        probs[c] = {"max_abs_diff": float(d.max()) if len(d) else 0.0, "rows_differing": int((d > 0).sum())}
        if probs[c]["rows_differing"]:
            other.append(f"{c} differs (S14)")
    out["probability_differences"] = probs
    pa, pb = tables["promotions"]
    keys = ["decided_at", "challenger", "champion", "promoted"]
    out["promotions_a"] = [{k: (str(v) if k != "promoted" else bool(v)) for k, v in r.items()}
                           for r in pa[keys].to_dict("records")]
    same_decisions = pa[keys].astype(str).reset_index(drop=True).equals(pb[keys].astype(str).reset_index(drop=True))
    out["promotion_decisions_equal"] = bool(same_decisions)
    if not same_decisions:
        s7.append("promotion decisions differ")
    out["promotion_details_equal"] = bool(pa["details"].reset_index(drop=True).equals(pb["details"].reset_index(drop=True)))
    if not out["promotion_details_equal"]:
        other.append("promotion details differ")
    for t in ("models", "monitoring_daily", "alarms"):
        xa, xb = tables[t]
        if t == "monitoring_daily":   # e.g. psi_bundle: added to the metrics in Phase 8 round 2 (a5f9a5b)
            xa, xb = _drop_metrics(xa, ignore_metrics), _drop_metrics(xb, ignore_metrics)
        cols = [c for c in xa.columns if c != "as_of"] if t == "monitoring_daily" else list(xa.columns)
        eq = len(xa) == len(xb) and xa[cols].astype(str).reset_index(drop=True).equals(
            xb[cols].astype(str).reset_index(drop=True))
        out[f"{t}_equal"] = bool(eq)
        out[f"{t}_rows"] = [len(xa), len(xb)]
        if not eq:
            other.append(f"{t} differs")
    mx = max(v["max_abs_diff"] for v in probs.values())
    out["threshold_margins"] = {"a": threshold_margins(a), "b": threshold_margins(b)}
    for side in ("a", "b"):
        for v in out["threshold_margins"][side].values():
            if v.get("min_distance") is not None:
                v["distance_over_max_prob_diff"] = (v["min_distance"] / mx) if mx > 0 else None
    out["s7_failures"], out["other_differences"] = s7, other
    return out, (1 if s7 else 4 if other else 0)


def main(argv) -> int:
    if argv and argv[0] == "--full":
        ap = argparse.ArgumentParser()
        ap.add_argument("--full", nargs=2, metavar=("A", "B"), required=True)
        ap.add_argument("--days", nargs="*")
        ap.add_argument("--expected-alerts", type=int)
        ap.add_argument("--ignore-metric", nargs="*", default=[],
                        help="monitoring metric keys left out (reported in the output)")
        args = ap.parse_args(argv)
        out, code = compare_full(*args.full, days=args.days, expected_alerts=args.expected_alerts,
                                 ignore_metrics=tuple(args.ignore_metric))
        out["ignored_metrics"] = args.ignore_metric
        print(json.dumps(out, indent=1, default=str))
        return code
    a, b, days = argv[0], argv[1], argv[2:]
    out, bad = {}, 0
    for d in days:
        x, y = rows(a, d), rows(b, d)
        same_index = x.index.equals(y.index)
        mism = {c: int((x[c].astype(str) != y.loc[x.index, c].astype(str)).sum()) if same_index else None
                for c in COMPARE}
        out[d] = {"rows_a": len(x), "rows_b": len(y), "same_transactions": same_index,
                  "mismatching_rows": {k: v for k, v in mism.items() if v}}
        bad += (not same_index) or any(mism.values())
    print(json.dumps(out, indent=1))
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
