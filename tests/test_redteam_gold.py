"""Red-team identity test on REAL pre-test rows (local only, marker gold).

Targets = every transaction of one validation day (2020-09-16, the day with the fewest
transactions; chosen without labels). They are deleted from a copy of the serving
snapshot and re-inserted unchanged through the resolver SQL. The copy must equal the
serving snapshot row for row, and the serving-path scores against the copy must equal
the champion's batch replay of that day exactly. No test-quarter row is loaded; labels
are not used.
"""

import json

import numpy as np
import pandas as pd
import pytest

from src.api.bundle import load_bundle
from src.redteam import attacks
from src.redteam.run import score_attacked
from src.redteam.snapshot import history_difference
from src.replay.config import Config
from src.replay.data import model_frame
from src.replay.engine import Replay
from src.replay.store import Store
from tests.conftest import BUNDLE_DIR, PROJECT_ROOT, SERVING_DB

pytestmark = pytest.mark.gold
DAY = pd.Timestamp("2020-09-16")


def test_identity_on_a_real_validation_day(tmp_path):
    frame = model_frame()
    bundle = load_bundle(BUNDLE_DIR)
    targets = (pd.to_datetime(frame["trans_ts"]).dt.normalize() == DAY).to_numpy()
    s = score_attacked(None, frame[attacks.RAW_FIELDS], targets, SERVING_DB, tmp_path, bundle)
    diff = history_difference(SERVING_DB, tmp_path / "identity" / "serving.duckdb")

    ref = json.loads((PROJECT_ROOT / "src/monitoring/reference/F_validation_psi.json").read_text(encoding="utf-8"))
    store = Store(tmp_path / "replay.duckdb")
    Replay(cfg=Config().with_window(DAY, DAY + pd.Timedelta(days=1, seconds=-1)), frame=frame, champion=bundle,
           store=store, references={bundle.bundle_id: ref}).run()
    rep = store.scores().set_index("trans_num")
    store.close()
    got = s.set_index("trans_num").loc[rep.index]
    mism = {k: int((got[k].to_numpy() != rep[k].to_numpy()).sum())
            for k in ("raw_score", "probability_raw", "probability_calibrated", "alert", "reasons")}
    print(f"\n[red-team identity] {int(targets.sum())} rows removed and re-inserted; copy differs from the "
          f"snapshot in {diff} rows; score mismatches vs replay {mism}")
    assert diff == 0 and len(s) == targets.sum() == len(rep)
    assert all(v == 0 for v in mism.values())
    assert np.array_equal(got["alert"].to_numpy(), (got["probability_raw"] >= bundle.threshold).to_numpy())
