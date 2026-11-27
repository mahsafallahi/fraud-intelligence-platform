"""Time to detection of model F at its frozen threshold (Phase 8, item 2).

    .venv/Scripts/python.exe scripts/ttd_report.py --period validation
    .venv/Scripts/python.exe scripts/ttd_report.py --period test      # round 2, once

Scores the period offline with the committed bundle (alert = probability_raw >=
the frozen threshold), then applies the pre-registered definitions of
src/monitoring/ttd.py. `--period test` loads test-quarter rows and therefore
requires the pushed pre-registration (src/replay/prereg.py); it also stops unless
F gives exactly 969 test alerts (stop condition S4).
"""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402

from src.api.bundle import load_bundle  # noqa: E402
from src.monitoring.ttd import detection_table, summarise  # noqa: E402
from src.replay.data import model_frame  # noqa: E402
from src.replay.scoring import score_batch  # noqa: E402

BUNDLE_DIR = PROJECT_ROOT / "models" / "F"
LOOKBACK = pd.Timedelta(days=14)
PERIODS = {
    "validation": ("2020-07-01", "2020-09-23", pd.Timestamp("2020-10-01"), 1000),
    "test": ("2020-10-01", "2020-12-31", pd.Timestamp("2021-01-01"), 969),
}


def scored_period(period: str, bundle=None) -> pd.DataFrame:
    first, last, until, expected_alerts = PERIODS[period]
    bundle = bundle or load_bundle(BUNDLE_DIR)
    frame = model_frame(until=until)
    day = pd.to_datetime(frame["trans_ts"]).dt.normalize()
    # The period, the gap after it, and LOOKBACK days before it: an episode that starts
    # in the gap before the period (the 2020-06-30 card) must be seen starting there, or
    # it would be counted in the period (review fix a). Episodes last at most 2.89 days.
    rows = (day >= pd.Timestamp(first) - LOOKBACK).to_numpy()
    scores = score_batch(bundle, frame.drop(columns=["merch_lat", "merch_long"]), rows)
    out = frame.loc[rows, ["card_key", "trans_num", "trans_ts", "amt", "is_fraud"]].join(scores["alert"])
    out_day = pd.to_datetime(out["trans_ts"]).dt.normalize()
    in_period = (out_day >= pd.Timestamp(first)) & (out_day <= pd.Timestamp(last))
    n_alerts = int(out.loc[in_period, "alert"].sum())
    if n_alerts != expected_alerts:
        raise SystemExit(f"{period}: {n_alerts} alerts, expected {expected_alerts} (stop condition S4)")
    return out


def main(argv=None) -> dict:
    ap = argparse.ArgumentParser()
    ap.add_argument("--period", choices=sorted(PERIODS), required=True)
    args = ap.parse_args(argv)
    first, last, _, _ = PERIODS[args.period]
    table = detection_table(scored_period(args.period), first, last)
    result = {"period": args.period, **summarise(table)}
    print(json.dumps(result, indent=1))
    return result


if __name__ == "__main__":
    main()
