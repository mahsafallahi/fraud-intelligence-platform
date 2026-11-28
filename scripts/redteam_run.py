"""Red-team runs on the test quarter (Phase 8, item 8). ROUND 2 ONLY.

    .venv/Scripts/python.exe scripts/redteam_run.py --attack R1     # or R2a, R2b, R3, R4, all

Requires the pushed pre-registration (src/replay/prereg.py). Targets are the test
quarter's fraud transactions; every other row is unchanged. The low-risk categories are
chosen by code from TRAINING-period labels only. Each attack is scored through the
serving path (src/redteam/run.py) against its own snapshot copy in data/redteam/, and
compared with the identity run (the same rows removed and re-inserted unchanged).
Results go to data/redteam/results.json; nothing is printed but counts until the
results are written.
"""

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import pandas as pd  # noqa: E402

from src.api.bundle import load_bundle  # noqa: E402
from src.models.split import TEST, TRAIN, assign_split  # noqa: E402
from src.redteam import attacks  # noqa: E402
from src.redteam.run import attack_metrics, score_attacked  # noqa: E402
from src.replay import prereg  # noqa: E402
from src.replay.data import SERVING_DB, model_frame  # noqa: E402

OUT = PROJECT_ROOT / "data" / "redteam"


def main(argv=None) -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--attack", choices=[*attacks.ATTACKS, "all"], required=True)
    args = ap.parse_args(argv)
    prereg.require_pushed()
    frame = model_frame(until=pd.Timestamp("2021-01-01"))
    split = assign_split(frame["trans_ts"])
    low_risk = attacks.low_risk_categories(frame[split == TRAIN])
    raw = frame[attacks.RAW_FIELDS]
    targets = ((split == TEST) & (frame["is_fraud"] == 1)).to_numpy()
    bundle = load_bundle(PROJECT_ROOT / "models" / "F")
    base = score_attacked(None, raw, targets, SERVING_DB, OUT, bundle)
    results = {"low_risk_categories": low_risk, "targets": int(targets.sum())}
    for a in (attacks.ATTACKS if args.attack == "all" else [args.attack]):
        results[a] = attack_metrics(base, score_attacked(a, raw, targets, SERVING_DB, OUT, bundle, low_risk))
    (OUT / "results.json").write_text(json.dumps(results, indent=1, default=float) + "\n", encoding="utf-8")
    print(f"wrote {(OUT / 'results.json').relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
