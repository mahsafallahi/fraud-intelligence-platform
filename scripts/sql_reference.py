"""Compute the SQL exercises' reference answers in pandas and store them as files.

    .venv/Scripts/python.exe scripts/sql_reference.py --scope pretest

Reads data/gold/fraud_dev.duckdb READ-ONLY through the checker's scoped views
(src/analyst/sqlcheck.py), so the reference and the owner's query see exactly the
same rows. Writes data/analyst/reference/<scope>/<exercise>.parquet (git-ignored).
The answers are computed by src/analyst/reference.py (pandas only, no SQL); the
only SQL here is "select * from <table>" and the model frame of features.py.
Prints row counts only, never values.
"""

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.analyst.reference import all_references  # noqa: E402
from src.analyst.sqlcheck import MART_TABLES, SCOPES, scoped_connection  # noqa: E402
from src.models.features import MODEL_FRAME_SQL  # noqa: E402

GOLD_DEV_DB = PROJECT_ROOT / "data" / "gold" / "fraud_dev.duckdb"
OUT_ROOT = PROJECT_ROOT / "data" / "analyst" / "reference"


def load_tables(con) -> tuple[dict, object]:
    tables = {t: con.execute(f"select * from {t}").df() for t in MART_TABLES}
    return tables, con.execute(MODEL_FRAME_SQL).df()


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", choices=sorted(SCOPES), required=True)
    ap.add_argument("--gold", default=str(GOLD_DEV_DB))
    args = ap.parse_args(argv)
    con = scoped_connection(args.gold, args.scope)
    try:
        tables, frame = load_tables(con)
    finally:
        con.close()
    out = OUT_ROOT / args.scope
    out.mkdir(parents=True, exist_ok=True)
    for name, df in all_references(tables, frame).items():
        df.to_parquet(out / f"{name}.parquet", index=False)
        print(f"{name}: {len(df):,} rows")
    print(f"wrote {out.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
