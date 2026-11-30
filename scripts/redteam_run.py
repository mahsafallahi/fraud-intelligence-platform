"""Red-team runs on the test quarter (Phase 8, item 8). ROUND 2 ONLY.

    .venv/Scripts/python.exe scripts/redteam_run.py --attack R1     # or R2a, R2b, R3, R4, all

Requires the pushed pre-registration (src/replay/prereg.py). Targets are the test
quarter's fraud transactions; every other row is unchanged. The low-risk categories are
chosen by code from TRAINING-period labels only. Each attack is scored through the
serving path (src/redteam/run.py) against its own snapshot copy in data/redteam/, and
compared with the identity run (the same rows removed and re-inserted unchanged), which
must first equal the champion replay exactly (else nothing else runs). For each attack the
pre-registered drift expectation is checked: the champion's quarter with the targets
replaced by the attacked rows, 7-day score PSI against F's reference (A1 >= 0.02).
Results go to data/redteam/results.json; nothing is printed but counts until the
results are written.
"""

import argparse
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402

from src.api.bundle import load_bundle  # noqa: E402
from src.models.split import TEST, TRAIN, assign_split  # noqa: E402
from src.redteam import attacks  # noqa: E402
from src.monitoring.psi import SCORE, psi  # noqa: E402
from src.redteam.run import attack_metrics, score_attacked  # noqa: E402
from src.redteam.snapshot import history_difference  # noqa: E402
from src.replay import prereg  # noqa: E402
from src.replay.config import from_prereg  # noqa: E402
from src.replay.data import SERVING_DB, model_frame  # noqa: E402
from src.replay.store import open_read_only  # noqa: E402

OUT = PROJECT_ROOT / "data" / "redteam"
CHAMPION_STORE = PROJECT_ROOT / "data" / "replay" / "primary-batch-champion" / "replay.duckdb"
REFERENCE = PROJECT_ROOT / "src" / "monitoring" / "reference" / "F_validation_psi.json"
SCORE_COLUMNS = ["raw_score", "probability_raw", "probability_calibrated", "alert", "reasons"]


def champion_scores() -> pd.DataFrame:
    con = open_read_only(CHAMPION_STORE)
    try:
        return con.execute("select trans_num, day, raw_score, probability_raw, probability_calibrated, alert, reasons "
                           "from scores where role = 'champion'").df().set_index("trans_num")
    finally:
        con.close()


def identity_check(base: pd.DataFrame, champ: pd.DataFrame) -> dict:
    """Pre-registered: zero perturbation -> copy equals the snapshot, scores equal the champion replay."""
    diff_rows = history_difference(SERVING_DB, OUT / "identity" / "serving.duckdb")
    b = base.set_index("trans_num")
    c = champ.loc[b.index]
    mism = {k: int((b[k].astype(str) != c[k].astype(str)).sum()) for k in SCORE_COLUMNS}
    return {"rows": len(b), "copy_rows_differing_from_snapshot": diff_rows, "score_mismatches": mism,
            "pass": bool(diff_rows == 0 and not any(mism.values()))}


def drift_on_attacked_stream(champ: pd.DataFrame, attacked: pd.DataFrame, ref: dict, rules) -> dict:
    """The champion's quarter with the target rows replaced by the attacked rows: does A1 fire?"""
    legit = champ.drop(index=attacked["origin"].unique(), errors="ignore")[["day", "probability_raw"]]
    att = attacked.assign(day=pd.to_datetime(attacked["trans_ts"]).dt.normalize())[["day", "probability_raw"]]
    s = pd.concat([legit.assign(day=pd.to_datetime(legit["day"])), att], ignore_index=True)
    days = sorted(s["day"].unique())
    a1 = []
    for i in range(6, len(days)):
        w = s[(s["day"] >= days[i - 6]) & (s["day"] <= days[i])]
        v = psi(ref["variables"][SCORE], w["probability_raw"])
        if v >= rules.score_psi_7d_alarm:
            a1.append((str(pd.Timestamp(days[i]).date()), round(v, 4)))
    return {"A1_days": len(a1), "A1": a1}


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--attack", choices=[*attacks.ATTACKS, "all"], required=True)
    args = ap.parse_args(argv)
    t0 = time.time()
    prereg.require_pushed()
    rules = from_prereg(prereg.load(), "primary").alarms
    ref = json.loads(REFERENCE.read_text(encoding="utf-8"))
    frame = model_frame(until=pd.Timestamp("2021-01-01"))
    split = assign_split(frame["trans_ts"])
    low_risk = attacks.low_risk_categories(frame[split == TRAIN])
    raw = frame[attacks.RAW_FIELDS]
    targets = ((split == TEST) & (frame["is_fraud"] == 1)).to_numpy()
    bundle = load_bundle(PROJECT_ROOT / "models" / "F")
    champ = champion_scores()
    base = score_attacked(None, raw, targets, SERVING_DB, OUT, bundle)
    results = {"low_risk_categories": low_risk, "targets": int(targets.sum()),
               "target_cards": int(frame.loc[targets, "card_key"].nunique()),
               "identity": identity_check(base, champ), "drift_unattacked": drift_on_attacked_stream(
                   champ, base.assign(origin=base["trans_num"]), ref, rules)}
    if not results["identity"]["pass"]:
        results["stopped"] = "identity test failed: no attack was run"
    else:
        for a in (attacks.ATTACKS if args.attack == "all" else [args.attack]):
            ta = time.time()
            scored = score_attacked(a, raw, targets, SERVING_DB, OUT, bundle, low_risk)
            results[a] = attack_metrics(base, scored)
            results[a]["drift"] = drift_on_attacked_stream(champ, scored, ref, rules)
            results[a]["wall_seconds"] = round(time.time() - ta, 1)
    results["wall_seconds"] = round(time.time() - t0, 1)
    (OUT / "results.json").write_text(json.dumps(results, indent=1, default=float) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=1, default=float))
    return 0 if results["identity"]["pass"] else 1


if __name__ == "__main__":
    sys.exit(main())
