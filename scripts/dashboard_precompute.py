"""Precompute the dashboard's tables (Phase 8 round 3).

    .venv/Scripts/python.exe scripts/dashboard_precompute.py

Reads the round-2 replay stores read-only (data/replay/dryrun-validation-batch for
validation, data/replay/primary-batch-champion for model F on the test quarter), the
cards' gender from data/gold/fraud_dev.duckdb (read-only; used only for the fairness
audit) and the pre-fix decision output; writes data/replay/dashboard/ (git-ignored).
Test-quarter outcomes were opened in round 2; this only reshapes them for display.
"""

import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import duckdb  # noqa: E402

from dashboard import precompute  # noqa: E402
from src.replay.data import GOLD_DEV_DB  # noqa: E402

REPLAY = PROJECT_ROOT / "data" / "replay"
VALIDATION = REPLAY / "dryrun-validation-batch" / "replay.duckdb"
TEST = REPLAY / "primary-batch-champion" / "replay.duckdb"
BEFORE_FIX = REPLAY / "results" / "before_monitoring_fix" / "rerun1_with_stale_registry_rows.txt"
OUT = REPLAY / "dashboard"


def main() -> None:
    t0 = time.time()
    OUT.mkdir(parents=True, exist_ok=True)
    with duckdb.connect(str(GOLD_DEV_DB), read_only=True) as con:
        gender = dict(con.execute("select card_key, gender from dim_card").fetchall())
    w = precompute.whatif(VALIDATION, TEST)
    w.to_parquet(OUT / "whatif.parquet", index=False)
    f = precompute.fairness({"validation": VALIDATION, "test": TEST}, gender)
    f.to_parquet(OUT / "fairness.parquet", index=False)
    d = precompute.decisions_before_fix(BEFORE_FIX)
    (OUT / "decisions_before_fix.json").write_text(json.dumps(d, indent=1) + "\n", encoding="utf-8")
    print(f"whatif {len(w)} rows, fairness {len(f)} rows, pre-fix decisions {len(d)}; "
          f"{time.time() - t0:.0f} s -> {OUT.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
