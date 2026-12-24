"""Threshold curve of model F on the VALIDATION period only (Phase 9 D3b).

    .venv/Scripts/python.exe -m src.showcase.threshold_curve      # writes src/showcase/threshold_curve.json

Reads the git-ignored Power BI export (data/powerbi/all/, scripts/export_powerbi.py --scope all):
fact_transactions.parquet with a row filter on trans_ts inside 2020-07-01 .. 2020-09-23, then
fact_scores.parquet with a row filter on exactly those trans_num. Both reads are filtered by
pyarrow before rows reach pandas, and the code asserts that every row read is a validation row,
so no test-quarter row (2020-10-01 .. 2020-12-31) is loaded. Nothing is fitted: the scores are
the existing raw probabilities of the committed bundle; the frozen threshold is models/F/threshold.json.

The output (a few dozen points plus the frozen-threshold point) is committed, so the site, the
README chart and the dashboard never need the data; tests/test_charts.py recomputes it when the
export is present (marker gold) and checks the frozen point against docs/model_results.md.
"""

import json
from pathlib import Path

import pandas as pd
import pyarrow.compute as pc
import pyarrow.dataset as ds

from src.models.split import VALID_END, VALID_START

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXPORT = PROJECT_ROOT / "data" / "powerbi" / "all"
THRESHOLD_FILE = PROJECT_ROOT / "models" / "F" / "threshold.json"
OUT = Path(__file__).resolve().parent / "threshold_curve.json"
TEST_START = pd.Timestamp("2020-10-01")
VALID_DAYS = (VALID_END - VALID_START).days + 1          # 85
ALERTS_PER_DAY = (2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 16, 18, 20, 25, 30, 35, 40)


def load_validation(export: Path = EXPORT) -> pd.DataFrame:
    """Validation rows only: trans_ts, amt, is_fraud, probability_raw."""
    end = VALID_END + pd.Timedelta(days=1)
    tx = ds.dataset(export / "fact_transactions.parquet")
    ts = pc.field("trans_ts")
    tx_filter = (ts >= pd.Timestamp(VALID_START).to_pydatetime()) & (ts < end.to_pydatetime())
    t = tx.to_table(columns=["trans_num", "trans_ts", "amt", "is_fraud"], filter=tx_filter).to_pandas()
    assert len(t) and t["trans_ts"].min() >= VALID_START and t["trans_ts"].max() < end, "a non-validation row was read"
    assert t["trans_ts"].max() < TEST_START, "a test-quarter row was read"
    sc = ds.dataset(export / "fact_scores.parquet")
    s = sc.to_table(columns=["trans_num", "probability_raw"],
                    filter=pc.field("trans_num").isin(t["trans_num"].tolist())).to_pandas()
    assert len(s) == len(t) and s["trans_num"].is_unique, "scores must match the validation rows one to one"
    return t.merge(s, on="trans_num", how="inner", validate="one_to_one")


def frozen_threshold() -> float:
    return float(json.loads(THRESHOLD_FILE.read_text(encoding="utf-8"))["value"])


def point(df: pd.DataFrame, n_alerts: int) -> dict:
    """The top n_alerts rows by probability (the same as a threshold at the n-th highest score)."""
    top = df.nlargest(n_alerts, "probability_raw", keep="first")
    fraud = df["is_fraud"] == 1
    caught = int(top["is_fraud"].sum())
    return {"alerts": int(n_alerts), "alerts_per_day": round(n_alerts / VALID_DAYS, 4),
            "fraud_caught": caught, "recall": round(caught / int(fraud.sum()), 4),
            "dollar_recall": round(float(top.loc[top["is_fraud"] == 1, "amt"].sum()) / float(df.loc[fraud, "amt"].sum()), 4),
            "precision": round(caught / n_alerts, 4)}


def curve(df: pd.DataFrame) -> dict:
    thr = frozen_threshold()
    n_frozen = int((df["probability_raw"] >= thr).sum())
    frozen = point(df, n_frozen) | {"threshold": thr,
                                     "dollars_caught": round(float(df.loc[(df["probability_raw"] >= thr) & (df["is_fraud"] == 1), "amt"].sum()), 2)}
    return {"period": f"{VALID_START.date()} .. {VALID_END.date()}", "days": VALID_DAYS, "rows": int(len(df)),
            "fraud": int(df["is_fraud"].sum()), "frozen": frozen,
            "points": [point(df, round(a * VALID_DAYS)) for a in ALERTS_PER_DAY]}


def main() -> int:
    out = curve(load_validation())
    OUT.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8", newline="\n")
    f = out["frozen"]
    print(f"validation rows {out['rows']:,}, fraud {out['fraud']}; frozen threshold: {f['alerts']} alerts, "
          f"{f['fraud_caught']} caught, recall {f['recall']}, dollar recall {f['dollar_recall']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
