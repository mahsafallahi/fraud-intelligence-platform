"""Retraining recipe on REAL pre-test rows (local only, marker gold). No test-quarter row is loaded.

A dry retrain at R = 2020-09-15 with the 14-day delay (labels before 2020-09-01, W =
2020-08-04..2020-08-31, training before 2020-07-28), with F's stored parameters. Checks
the gates a real challenger must pass: the bundle loads (gate 1), the threshold gives
exactly k = 329 alerts on W (gate 3), and the serving path equals offline scoring on
the pre-registered 3,000 label-free rows after R (gate 2, the same call and sample size
the decision job uses). Prints only counts and the parity result, no metric.
"""

import numpy as np
import pandas as pd
import pytest

from src.api.bundle import load_bundle
from src.api.history import SnapshotStore
from src.replay.config import Config
from src.replay.data import model_frame
from src.replay.promotion import parity_gate
from src.replay.retrain import export_bundle, f_parameters, threshold_gate, train_challenger
from tests.conftest import SERVING_DB

pytestmark = pytest.mark.gold
R = pd.Timestamp("2020-09-15")


def test_dry_retrain_on_pretest_rows_passes_the_gates(tmp_path):
    frame = model_frame()                      # trans_ts < 2020-10-01
    t = train_challenger(frame, R, delay_days=14, k=329)
    assert t.info["parameters"] == f_parameters()
    assert t.info["windows"]["labels_before"] == "2020-09-01 00:00:00"
    path = export_bundle(t, tmp_path, "F_challenger_dry")
    b = load_bundle(path)
    threshold_gate(b, t.w_scores, 329)
    ts = pd.to_datetime(frame["trans_ts"])
    mask = ((ts >= R) & (ts < pd.Timestamp("2020-09-24"))).to_numpy()
    snap = SnapshotStore(SERVING_DB)
    try:
        rules = Config().promotion           # parity_rows = 3000, seed = 42 (pre-registered)
        res = parity_gate(b, frame, mask, snap, n=rules.parity_rows, seed=rules.seed)
    finally:
        snap.close()
    print(f"\n[dry retrain] train rows {t.info['train_rows']:,}, W rows {t.info['window_rows']:,}, "
          f"W alerts {t.w_alerts}, parity {res['rows']} rows, {res['mismatches']} mismatches")
    assert res["rows"] == 3000 and res["mismatches"] == 0 and t.w_alerts == 329
    assert np.isfinite(t.threshold) and 0 < t.threshold < 1
