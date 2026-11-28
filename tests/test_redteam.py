"""Red-team transforms and the identity test on the synthetic snapshot (item 8)."""

import json

import numpy as np
import pandas as pd
import pytest

from src.api.bundle import load_bundle
from src.redteam import attacks
from src.redteam.run import attack_metrics, score_attacked
from src.redteam.snapshot import RedTeamError, build_attacked_snapshot, history_difference
from src.replay.scoring import score_batch
from tests.conftest import BUNDLE_DIR
from tests.test_replay_engine import frame as _frame  # noqa: F401  (fixture reuse)

frame = _frame


def raw_rows():
    return pd.DataFrame({
        "trans_num": ["t1", "t2", "t3", "t4"], "card_key": ["A", "A", "B", "B"],
        "trans_ts": pd.to_datetime(["2020-10-01 02:13:07", "2020-10-01 23:59:00", "2020-10-02 01:00:00",
                                    "2020-10-02 12:00:00"]),
        "amt": [300.0, 136.33, 40.0, 1000.01], "category": ["shopping_net", "grocery_pos", "misc_net", "travel"],
        "merch_lat": [1.0, 2.0, 3.0, 4.0], "merch_long": [5.0, 6.0, 7.0, 8.0]})


def test_only_raw_request_fields_are_accepted():
    with pytest.raises(ValueError, match="exactly"):
        attacks.apply("R1", raw_rows().assign(is_night=1), [True] * 4)
    with pytest.raises(ValueError, match="unknown attack"):
        attacks.apply("R9", raw_rows(), [True] * 4)


def test_non_targets_are_byte_identical():
    raw, targets = raw_rows(), np.array([True, False, True, False])
    for a in attacks.ATTACKS:
        out = attacks.apply(a, raw, targets, low_risk=["home", "kids_pets", "misc_pos"])
        kept = out[out["trans_num"].isin(["t2", "t4"])][attacks.RAW_FIELDS].reset_index(drop=True)
        pd.testing.assert_frame_equal(kept, raw[~targets].reset_index(drop=True), check_exact=True)


def test_daytime_keeps_date_minutes_and_seconds():
    out = attacks.daytime(raw_rows())
    ts, orig = pd.to_datetime(out["trans_ts"]), raw_rows().set_index("trans_num").loc[out["trans_num"], "trans_ts"]
    assert ts.dt.hour.between(10, 17).all()
    assert (ts.dt.date.to_numpy() == orig.dt.date.to_numpy()).all()
    assert (ts.dt.minute.to_numpy() == orig.dt.minute.to_numpy()).all()
    assert (ts.dt.second.to_numpy() == orig.dt.second.to_numpy()).all()
    pd.testing.assert_frame_equal(out, attacks.daytime(raw_rows()))   # seeded


@pytest.mark.parametrize("amount, cut, n", [(300.0, 136.33, 3), (136.33, 136.33, 2), (136.32, 136.33, 1),
                                            (272.66, 136.33, 3), (1000.01, 50.0, 21), (49.99, 50.0, 1)])
def test_pieces_are_minimal_exact_and_strictly_below_the_cut(amount, cut, n):
    ps = attacks.pieces(amount, cut)
    assert len(ps) == n
    assert round(sum(ps) * 100) == round(amount * 100)
    assert n == 1 or max(ps) < cut


def test_split_rows_are_120_seconds_apart_with_new_ids():
    out = attacks.split(raw_rows().iloc[[0]], 136.33)
    assert out["trans_num"].tolist() == ["t1-p0", "t1-p1", "t1-p2"]
    assert pd.to_datetime(out["trans_ts"]).diff().dropna().eq(pd.Timedelta(seconds=120)).all()
    assert (out["category"] == "shopping_net").all() and (out["merch_lat"] == 1.0).all()


def test_low_risk_categories_by_training_rate_then_name():
    train = pd.DataFrame({"category": ["a", "a", "b", "b", "c", "c", "d"], "is_fraud": [0, 0, 0, 0, 1, 0, 1]})
    assert attacks.low_risk_categories(train) == ["a", "b", "c"]
    out = attacks.recategorise(raw_rows(), ["home", "kids_pets", "misc_pos"])
    assert set(out["category"]) <= {"home", "kids_pets", "misc_pos"}


def test_combined_attack_is_r1_then_r2a_then_r3():
    raw, t = raw_rows(), np.array([True, False, False, False])
    out = attacks.apply("R4", raw, t, low_risk=["home"])
    hit = out[out["origin"] == "t1"]
    assert len(hit) == 3 and (hit["category"] == "home").all()
    assert pd.to_datetime(hit["trans_ts"]).dt.hour.between(10, 17).all()


def synthetic_raw(frame):
    return frame[attacks.RAW_FIELDS]


def test_identity_copy_equals_snapshot_and_scores_equal_batch(tmp_path, frame, replay_synthetic):
    bundle = load_bundle(BUNDLE_DIR)
    targets = np.ones(len(frame), dtype=bool)
    s = score_attacked(None, synthetic_raw(frame), targets, replay_synthetic[0], tmp_path, bundle)
    assert history_difference(replay_synthetic[0], tmp_path / "identity" / "serving.duckdb") == 0
    hist = frame.drop(columns=["merch_lat", "merch_long", "is_fraud", "gender"])
    b = score_batch(bundle, hist, targets)
    b["trans_num"] = frame["trans_num"].to_numpy()
    got = s.set_index("trans_num").loc[b["trans_num"]]
    for k in ("raw_score", "probability_raw", "probability_calibrated", "alert", "reasons"):
        assert (got[k].to_numpy() == b[k].to_numpy()).all(), k


def test_attacked_copy_replaces_only_the_targets(tmp_path, frame, replay_synthetic):
    bundle = load_bundle(BUNDLE_DIR)
    targets = (frame["amt"] > 136.33).to_numpy()
    assert 0 < targets.sum() < len(frame)
    base = score_attacked(None, synthetic_raw(frame), targets, replay_synthetic[0], tmp_path, bundle)
    att = score_attacked("R2a", synthetic_raw(frame), targets, replay_synthetic[0], tmp_path, bundle)
    assert set(att["origin"]) == set(frame.loc[targets, "trans_num"])
    assert (att["amt"] < 136.33).all()
    assert history_difference(replay_synthetic[0], tmp_path / "R2a" / "serving.duckdb") == (
        targets.sum() + len(att))           # originals removed, pieces added
    m = attack_metrics(base, att, n_boot=50)
    assert m["targets"] == int(targets.sum()) and m["attacked_rows"] == len(att)
    assert set(m) >= {"recall_drop", "dollar_recall_drop", "material"}


def test_the_serving_snapshot_itself_is_never_modified(tmp_path, replay_synthetic):
    with pytest.raises(RedTeamError, match="never modified"):
        build_attacked_snapshot(replay_synthetic[0], replay_synthetic[0], pd.DataFrame(), pd.DataFrame())


def test_unknown_original_rows_are_refused(tmp_path, frame, replay_synthetic):
    raw = synthetic_raw(frame).iloc[:1].assign(amt=12345.67)
    with pytest.raises(RedTeamError, match="match"):
        build_attacked_snapshot(replay_synthetic[0], tmp_path / "x.duckdb", raw, raw)
