"""Export the Gold star schema for the Power BI report (Phase 8, item 3).

    .venv/Scripts/python.exe scripts/export_powerbi.py --scope pretest   # round 1 check
    .venv/Scripts/python.exe scripts/export_powerbi.py --scope all       # the report (test labels included)

Reads data/gold/fraud_dev.duckdb READ-ONLY (through the checker's scoped views) and
writes Parquet (zstd) to git-ignored data/powerbi/<scope>/: the five tables without
personal columns (src/analyst/powerbi.py), state_risk.parquet (card-cluster bootstrap),
and reference_numbers.json. With --scope all it also writes fact_scores.parquet (F's
raw probability and alert for validation + test rows, plus the baseline rule flag);
test-quarter rows require the pushed pre-registration. Prints sizes only.
"""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402

from src.analyst.powerbi import export_tables, reference_numbers  # noqa: E402
from src.analyst.sqlcheck import MART_TABLES, scoped_connection  # noqa: E402
from src.api.bundle import load_bundle  # noqa: E402
from src.models.evaluate import rule_baseline  # noqa: E402
from src.models.features import build_features  # noqa: E402
from src.models.split import TEST, VALIDATION, assign_split  # noqa: E402
from src.replay import prereg  # noqa: E402
from src.replay.data import model_frame  # noqa: E402
from src.replay.scoring import score_matrix  # noqa: E402

GOLD_DEV_DB = PROJECT_ROOT / "data" / "gold" / "fraud_dev.duckdb"
OUT_ROOT = PROJECT_ROOT / "data" / "powerbi"


def fact_scores() -> pd.DataFrame:
    frame = model_frame(until=pd.Timestamp("2021-01-01")).drop(columns=["merch_lat", "merch_long"])
    split = assign_split(frame["trans_ts"])
    feats = build_features(frame)
    keep = split.isin([VALIDATION, TEST]).to_numpy()
    s = score_matrix(load_bundle(PROJECT_ROOT / "models" / "F"), feats.loc[keep])
    return pd.DataFrame({"trans_num": frame.loc[keep, "trans_num"].to_numpy(),
                         "probability_raw": s["probability_raw"].to_numpy(),
                         "alert": s["alert"].to_numpy(),
                         "rule_flag": rule_baseline(feats.loc[keep]).to_numpy().astype(bool)})


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", choices=["pretest", "all"], required=True)
    args = ap.parse_args(argv)
    if args.scope == "all":
        prereg.require_pushed()
    con = scoped_connection(GOLD_DEV_DB, args.scope)
    try:
        tables = {t: con.execute(f"select * from {t}").df() for t in MART_TABLES}
    finally:
        con.close()
    out = OUT_ROOT / args.scope
    out.mkdir(parents=True, exist_ok=True)
    tables_out = export_tables(tables)
    if args.scope == "all":
        tables_out["fact_scores"] = fact_scores()
    for name, df in tables_out.items():
        df.to_parquet(out / f"{name}.parquet", index=False, compression="zstd")
        print(f"{name}: {len(df):,} rows, {(out / f'{name}.parquet').stat().st_size:,} bytes")
    refs = reference_numbers(tables_out["fact_transactions"], tables_out["state_risk"])
    (out / "reference_numbers.json").write_text(json.dumps(refs, indent=1) + "\n", encoding="utf-8")
    print(f"wrote {out.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
