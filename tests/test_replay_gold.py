"""Replay on REAL pre-test rows (local only, marker gold): batch speed = the serving path.

One validation day (the one with the fewest transactions, chosen from row counts only)
is replayed twice, in batch speed and in demo speed through the serving snapshot; every
result column must be identical (stop condition S3, checked here on validation; the
pre-registered test-quarter equality days run in round 2). No label is used for the
comparison; no test-quarter row is loaded.
"""

import json

import pandas as pd
import pytest

from src.api.bundle import load_bundle
from src.api.history import SnapshotStore
from src.replay.config import Config
from src.replay.data import model_frame
from src.replay.engine import Replay
from src.replay.store import Store
from tests.conftest import BUNDLE_DIR, PROJECT_ROOT, SERVING_DB
from tests.test_replay_engine import COMPARE

pytestmark = pytest.mark.gold


@pytest.fixture(scope="module")
def setup():
    frame = model_frame()  # trans_ts < 2020-10-01 only
    day = pd.to_datetime(frame["trans_ts"]).dt.normalize()
    val = day[(day >= "2020-07-01") & (day <= "2020-09-23")]
    smallest = val.value_counts().sort_values(kind="stable").index[0]
    ref = json.loads((PROJECT_ROOT / "src/monitoring/reference/F_validation_psi.json").read_text(encoding="utf-8"))
    return frame, pd.Timestamp(smallest), load_bundle(BUNDLE_DIR), ref


def test_batch_equals_serving_path_on_a_real_validation_day(setup, tmp_path):
    frame, day, bundle, ref = setup
    cfg = Config().with_window(day, day + pd.Timedelta(days=1, seconds=-1))
    out = {}
    snap = SnapshotStore(SERVING_DB)
    try:
        for speed in ("batch", "demo"):
            store = Store(tmp_path / speed / "replay.duckdb")
            Replay(cfg=cfg, frame=frame, champion=bundle, store=store, references={bundle.bundle_id: ref},
                   speed=speed, snapshot=snap if speed == "demo" else None, sleep=lambda s: None).run()
            out[speed] = store.scores()[COMPARE]
            store.close()
    finally:
        snap.close()
    n = int((pd.to_datetime(frame["trans_ts"]).dt.normalize() == day).sum())
    print(f"\n[replay S3 on validation] day {day.date()}: {n} transactions, "
          f"{int(out['batch']['alert'].sum())} alerts")
    assert len(out["batch"]) == n
    pd.testing.assert_frame_equal(out["batch"], out["demo"], check_exact=True)
