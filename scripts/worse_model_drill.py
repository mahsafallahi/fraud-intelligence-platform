"""Worse-model drill (Phase 8, item 7; stop condition S8). Round 2, after the champion replay.

    .venv/Scripts/python.exe scripts/worse_model_drill.py

The pre-registered recipe, but trained only on the 30 days before the gap, at C1's
retraining time of the primary run (2020-10-15, 14-day delay). It is scored offline on
the same shadow transactions as C1 (2020-10-15 up to the decision 2020-11-15 minus the
delay) and judged by the unchanged promotion rule against the champion's replay alerts.
It must NOT be promoted; if it is, the run stops (S8) and the rule is not changed.
Result: data/replay/results/worse_model_drill.json.
"""

import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402

from src.replay import prereg  # noqa: E402
from src.replay.config import from_prereg  # noqa: E402
from src.replay.data import model_frame  # noqa: E402
from src.replay.shadow import worse_model_drill  # noqa: E402
from src.replay.store import open_read_only  # noqa: E402

CHAMPION_STORE = PROJECT_ROOT / "data" / "replay" / "primary-batch-champion" / "replay.duckdb"
OUT = PROJECT_ROOT / "data" / "replay" / "drills" / "worse-model"
RESULT = PROJECT_ROOT / "data" / "replay" / "results" / "worse_model_drill.json"


def main() -> int:
    t0 = time.time()
    prereg.require_pushed()
    cfg = from_prereg(prereg.load(), "primary")
    retrain_at, decide_at = pd.Timestamp(cfg.retraining.dates[0]), pd.Timestamp(cfg.decision_dates[0])
    frame = model_frame(until=pd.Timestamp("2021-01-01"))
    con = open_read_only(CHAMPION_STORE)
    try:
        champ = con.execute("select trans_num, alert from scores where role = 'champion'").df()
    finally:
        con.close()
    alerts = frame[["trans_num"]].merge(champ, on="trans_num", how="left").set_index(frame.index)["alert"]
    decision = worse_model_drill(frame, retrain_at, decide_at, cfg, OUT, alerts)
    decision["retrain_at"], decision["decided_at"] = str(retrain_at), str(decide_at)
    decision["wall_seconds"] = round(time.time() - t0, 1)
    decision["S8"] = "FAIL: the weakened model would be promoted" if decision["promote"] else "PASS: not promoted"
    RESULT.write_text(json.dumps(decision, indent=1, default=float) + "\n", encoding="utf-8")
    print(json.dumps(decision, indent=1, default=float))
    return 1 if decision["promote"] else 0


if __name__ == "__main__":
    sys.exit(main())
