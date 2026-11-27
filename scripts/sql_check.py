"""Check the owner's hand-written SQL answers against the stored pandas references.

    .venv/Scripts/python.exe scripts/sql_check.py --scope pretest [q01 q05 ...]

Runs sql/answers/<exercise>.sql on the scoped, read-only Gold views
(src/analyst/sqlcheck.py) and compares the result with
data/analyst/reference/<scope>/<exercise>.parquet (made by scripts/sql_reference.py).
Prints PASS / FAIL (first differing row) / NOT ATTEMPTED / ERROR per exercise.
Exit code 0 only when every checked exercise passes.
"""

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402

from src.analyst.sqlcheck import EXERCISES, SCOPES, check_one, read_query, scoped_connection  # noqa: E402

GOLD_DEV_DB = PROJECT_ROOT / "data" / "gold" / "fraud_dev.duckdb"
ANSWERS = PROJECT_ROOT / "sql" / "answers"
REFERENCE_ROOT = PROJECT_ROOT / "data" / "analyst" / "reference"


def run(scope: str, exercises, gold=GOLD_DEV_DB, answers=ANSWERS, reference_root=REFERENCE_ROOT) -> dict:
    con = scoped_connection(gold, scope)
    results = {}
    try:
        for ex in exercises:
            ref_path = Path(reference_root) / scope / f"{ex}.parquet"
            if not ref_path.is_file():
                raise SystemExit(f"no reference for {ex}: run scripts/sql_reference.py --scope {scope}")
            results[ex] = check_one(con, read_query(Path(answers) / f"{ex}.sql"), pd.read_parquet(ref_path))
    finally:
        con.close()
    return results


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scope", choices=sorted(SCOPES), required=True)
    ap.add_argument("exercises", nargs="*", default=list(EXERCISES))
    args = ap.parse_args(argv)
    unknown = sorted(set(args.exercises) - set(EXERCISES))
    if unknown:
        raise SystemExit(f"unknown exercises: {unknown}")
    results = run(args.scope, args.exercises)
    for ex, r in results.items():
        print(f"{ex}: {r.status}" + (f"  {r.detail}" if r.detail else ""))
    return 0 if all(r.status == "PASS" for r in results.values()) else 1


if __name__ == "__main__":
    sys.exit(main())
