"""Proof on pre-test data of the round-2 monitoring fix (drift after a promotion).

    .venv/Scripts/python.exe scripts/check_monitoring_promotion.py

Two validation replays (2020-08-01..2020-09-23, pre-test rows only): F alone, and F with a
pre-test challenger (dry retrain at 2020-08-15, labels before 2020-08-01) forced to
champion at 2020-09-01 00:00. Checks:
1. every day monitored before the switch has identical drift values in both runs;
2. 2020-08-31, monitored at 2020-09-01 00:05 (after the switch), is measured on F's rows
   against F's reference (equal to the F-only run), and the value the old code would have
   produced (F's rows against the challenger's reference) is printed for comparison;
3. from the switch, drift is measured for the challenger on its own rows and reference, and
   the 7-day value is absent until 7 challenger days exist (2020-09-07).
Result: data/replay/results/monitoring_promotion_check.json.
"""

import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402

from src.api.bundle import load_bundle  # noqa: E402
from src.monitoring.psi import SCORE, build_reference, psi  # noqa: E402
from src.replay.config import Config  # noqa: E402
from src.replay.data import model_frame  # noqa: E402
from src.replay.engine import Replay  # noqa: E402
from src.replay.retrain import export_bundle, train_challenger  # noqa: E402
from src.replay.store import Store  # noqa: E402

WORK = PROJECT_ROOT / "data" / "replay" / "drills" / "monitoring-promotion"
RESULT = PROJECT_ROOT / "data" / "replay" / "results" / "monitoring_promotion_check.json"
START, END, SWITCH = pd.Timestamp("2020-08-01"), pd.Timestamp("2020-09-23 23:59:59"), pd.Timestamp("2020-09-01")


def metrics(store) -> pd.DataFrame:
    m = store.monitoring()
    return pd.DataFrame([json.loads(x) for x in m["metrics"]]).set_index("day")


def main() -> int:
    t0 = time.time()
    frame = model_frame()
    f = load_bundle(PROJECT_ROOT / "models" / "F")
    ref_f = json.loads((PROJECT_ROOT / "src/monitoring/reference/F_validation_psi.json").read_text(encoding="utf-8"))
    t = train_challenger(frame, "2020-08-15", 14, k=329)
    ch = load_bundle(export_bundle(t, WORK / "bundles", "F_challenger_dry"))
    ref_ch = build_reference(t.w_scores, t.w_features, {"bundle_id": ch.bundle_id})
    cfg = Config().with_window(START, END)

    def promote(replay, now):
        replay.bundles[ch.bundle_id] = ch
        replay.references[ch.bundle_id] = ref_ch
        replay.champion = ch

    out = {}
    for name, jobs in [("f_only", []), ("promoted", [(SWITCH, "promote", promote)])]:
        store = Store(WORK / name / "replay.duckdb")
        store.con.execute("delete from scores; delete from monitoring_daily; delete from alarms; delete from replay_state")
        Replay(cfg=cfg, frame=frame, champion=f, store=store, references={f.bundle_id: ref_f}, jobs=jobs).run(resume=False)
        out[name] = metrics(store)
        if name == "promoted":
            rows = store.scores("champion", first_day="2020-08-25", last_day="2020-08-31")
            old_code_value = psi(ref_ch["variables"][SCORE], rows["probability_raw"])
        store.close()
    a, b = out["f_only"], out["promoted"]
    before = [d for d in a.index if pd.Timestamp(d) < SWITCH]
    cols = ["score_psi_daily", "score_psi_7d"]
    same_before = bool(a.loc[before, cols].equals(b.loc[before, cols]))
    aug31 = b.loc["2020-08-31"]
    after = b[[pd.Timestamp(d) >= SWITCH for d in b.index]]
    result = {
        "days_before_switch_identical": same_before, "days_before_switch": len(before),
        "2020-08-31_psi_bundle_is_F": aug31["psi_bundle"] == f.bundle_id,
        "2020-08-31_score_psi_7d": aug31["score_psi_7d"], "2020-08-31_f_only_run": a.loc["2020-08-31", "score_psi_7d"],
        "2020-08-31_old_code_value_F_rows_vs_challenger_reference": old_code_value,
        "after_switch_psi_bundle_is_challenger": bool((after["psi_bundle"] == ch.bundle_id).all()),
        "first_7day_value_after_switch": str(after["score_psi_7d"].first_valid_index()),
        "7day_absent_days_after_switch": int(after["score_psi_7d"].isna().sum()),
        "wall_seconds": round(time.time() - t0, 1),
    }
    result["pass"] = bool(same_before and result["2020-08-31_psi_bundle_is_F"]
                          and result["2020-08-31_score_psi_7d"] == result["2020-08-31_f_only_run"]
                          and result["after_switch_psi_bundle_is_challenger"]
                          and result["first_7day_value_after_switch"] == "2020-09-07")
    RESULT.write_text(json.dumps(result, indent=1, default=str) + "\n", encoding="utf-8")
    print(json.dumps(result, indent=1, default=str))
    return 0 if result["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
