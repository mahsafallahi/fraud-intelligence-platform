"""Build the PSI reference of model F from the validation period (Phase 8, item 6).

    .venv/Scripts/python.exe scripts/build_drift_reference.py      # -> src/monitoring/reference/F_validation_psi.json

Pre-test rows only (trans_ts < 2020-10-01). Variables: F's raw probability and the
12 monitored features (src/monitoring/psi.py). The file is committed and its SHA-256
goes into the pre-registration, so the reference cannot change after the push.
"""

import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

from src.api.bundle import load_bundle  # noqa: E402
from src.models.features import build_features  # noqa: E402
from src.models.split import VALIDATION, assign_split  # noqa: E402
from src.monitoring.psi import build_reference, dumps  # noqa: E402
from src.replay.data import model_frame  # noqa: E402
from src.replay.prereg import sha256_lf  # noqa: E402

OUT = PROJECT_ROOT / "src" / "monitoring" / "reference" / "F_validation_psi.json"


def main() -> None:
    bundle = load_bundle(PROJECT_ROOT / "models" / "F")
    frame = model_frame().drop(columns=["merch_lat", "merch_long", "is_fraud", "gender"])
    feats = build_features(frame)
    val = (assign_split(frame["trans_ts"]) == VALIDATION).to_numpy()
    X = feats.loc[val]
    score = bundle.booster.predict(X[bundle.columns])
    ref = build_reference(score, X, {"bundle_id": bundle.bundle_id, "period": "validation",
                                     "first_day": "2020-07-01", "last_day": "2020-09-23",
                                     "rows": int(val.sum())})
    text = dumps(ref)
    OUT.write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {OUT.relative_to(PROJECT_ROOT)}: {int(val.sum()):,} rows, "
          f"{len(ref['variables'])} variables, sha256 {sha256_lf(text.encode())}")


if __name__ == "__main__":
    main()
