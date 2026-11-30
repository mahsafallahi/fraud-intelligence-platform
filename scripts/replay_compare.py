"""Stop condition S3: two replay stores must be identical on the given days.

    .venv/Scripts/python.exe scripts/replay_compare.py data/replay/primary-batch-champion data/replay/primary-demo-days \
        2020-10-01 2020-11-15 2020-12-31

Compares the champion rows (trans_num, bundle, status, raw score, both probabilities,
alert, reasons and the 16 features) with 0 tolerance. Prints row counts and the number
of mismatching rows per column only; exit code 1 on any difference.
"""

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


def main(argv) -> int:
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
