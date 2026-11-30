"""Retraining recipe, challenger bundle gates and the promotion rule (item 7)."""

import numpy as np
import pandas as pd
import pytest

from src.api.bundle import BundleError, load_bundle
from src.api.history import SnapshotStore
from src.models.features import CATEGORIES
from src.replay import promotion
from src.replay.config import Config, Promotion
from src.replay.retrain import (GateError, export_bundle, f_parameters, known_labels, make_model,
                                threshold_gate, train_challenger, windows)
from src.replay.shadow import make_jobs
from tests.conftest import BUNDLE_DIR
from tests.test_replay_engine import frame as _frame  # noqa: F401  (fixture reuse)

frame = _frame
SMALL = {"num_iterations": "40", "learning_rate": "0.05", "num_leaves": "7", "min_data_in_leaf": "20",
         "bagging_fraction": "0.8", "bagging_freq": "1", "feature_fraction": "0.8", "seed": "42"}


def test_windows_primary_and_sensitivity():
    w = windows("2020-10-15", 14)
    assert (w.labels_before, w.w_start, w.gap_start) == (pd.Timestamp("2020-10-01"), pd.Timestamp("2020-09-03"),
                                                         pd.Timestamp("2020-08-27"))
    w2 = windows("2020-11-15", 14)
    assert w2.labels_before == pd.Timestamp("2020-11-01") and w2.w_start == pd.Timestamp("2020-10-04")
    s1, s2 = windows("2020-10-15", 30), windows("2020-11-15", 30)
    assert s1.labels_before == pd.Timestamp("2020-09-15") and s2.labels_before == pd.Timestamp("2020-10-16")
    weak = windows("2020-10-15", 14, weak_drill_days=30)
    assert weak.train_start == pd.Timestamp("2020-07-28")


def test_known_labels_rule():
    f = pd.DataFrame({"trans_ts": pd.to_datetime(["2020-10-01 00:00:00", "2020-10-01 00:00:01"])})
    assert len(known_labels(f, "2020-10-15 00:00:00", 14)) == 1


def test_recipe_uses_F_parameters():
    p = f_parameters()
    assert p == {"num_iterations": "1012", "learning_rate": "0.05", "num_leaves": "15", "min_data_in_leaf": "500",
                 "bagging_fraction": "0.8", "bagging_freq": "1", "feature_fraction": "0.8", "seed": "42"}
    m = make_model(p).get_params()
    assert (m["n_estimators"], m["num_leaves"], m["min_child_samples"], m["subsample"], m["subsample_freq"],
            m["colsample_bytree"], m["random_state"], m["class_weight"]) == (1012, 15, 500, 0.8, 1, 0.8, 42, None)


def big_frame(n_cards=40, days=120, seed=1):
    """Made-up model frame large enough to train on (no real person)."""
    rng = np.random.default_rng(seed)
    rows = []
    start = pd.Timestamp("2020-07-01")
    for c in range(n_cards):
        n = rng.integers(60, 120)
        ts = (start + pd.to_timedelta(np.sort(rng.integers(0, days * 86400, n)), unit="s")).tolist()
        for t in ts:
            night = t.hour in (22, 23, 0, 1, 2, 3)
            amt = float(round(rng.lognormal(3.5 + 1.5 * night, 1.0), 2))
            rows.append({"card_key": f"k{c:03d}", "trans_ts": t, "amt": amt,
                         "category": CATEGORIES[int(rng.integers(len(CATEGORIES)))], "channel": "in_person",
                         "birth_year": 1950 + c, "city_pop": 1000 * (c + 1), "median_household_income": 50000.0,
                         "has_income": True, "distance_km": float(rng.uniform(0, 100)),
                         "is_public_holiday_in_state": False, "is_nationwide_public_holiday": False,
                         "is_bank_holiday": False, "is_fraud": int(night and amt > 100 and rng.random() < 0.7),
                         "gender": "F" if c % 2 else "M"})
    f = pd.DataFrame(rows).sort_values(["trans_ts", "card_key"], ignore_index=True)
    f["trans_num"] = [f"b{i:05d}" for i in range(len(f))]
    return f


def test_train_export_and_gates(tmp_path):
    f = big_frame()
    t = train_challenger(f, "2020-10-15", 14, k=20, params=SMALL)
    assert t.w_alerts == 20 and t.info["parameters"] == SMALL
    path = export_bundle(t, tmp_path, "F_challenger")
    b = load_bundle(path)                                  # gate 1
    threshold_gate(b, t.w_scores, 20)                      # gate 3
    with pytest.raises(GateError):
        threshold_gate(b, t.w_scores, 21)
    raw = (path / "model.txt").read_bytes()
    (path / "model.txt").write_bytes(raw[:-2] + bytes([raw[-2] ^ 1]) + raw[-1:])
    with pytest.raises(BundleError, match="hash mismatch"):
        load_bundle(path)                                  # one altered byte is refused


def test_labels_after_the_cut_are_never_used(tmp_path):
    f = big_frame()
    t1 = train_challenger(f, "2020-10-15", 14, k=20, params=SMALL)
    g = f.copy()
    late = pd.to_datetime(g["trans_ts"]) >= pd.Timestamp("2020-10-01")
    g.loc[late, "is_fraud"] = 1 - g.loc[late, "is_fraud"]   # flip every label not yet released
    t2 = train_challenger(g, "2020-10-15", 14, k=20, params=SMALL)
    assert t1.booster.model_to_string() == t2.booster.model_to_string()
    assert t1.calibrator == t2.calibrator and t1.threshold == t2.threshold


def test_f_parameters_requires_every_key():
    with pytest.raises(ValueError):
        f_parameters(BUNDLE_DIR / "features.json")


def test_parity_gate_passes_and_catches_one_ulp(monkeypatch, frame, replay_synthetic):
    bundle = load_bundle(BUNDLE_DIR)
    snap = SnapshotStore(replay_synthetic[0])
    try:
        mask = np.ones(len(frame), dtype=bool)
        assert promotion.parity_gate(bundle, frame, mask, snap, n=60)["mismatches"] == 0
        real = promotion.score_one

        def off_by_one_ulp(*a, **k):
            res, X = real(*a, **k)
            res["raw_score"] = np.nextafter(res["raw_score"], np.inf)
            return res, X

        monkeypatch.setattr(promotion, "score_one", off_by_one_ulp)
        with pytest.raises(GateError, match="parity"):
            promotion.parity_gate(bundle, frame, mask, snap, n=60)
    finally:
        snap.close()


def shadow(n_cards=40, champion_hits=4, challenger_hits=4, extra_alerts=0, women_miss=0):
    rows = []
    for c in range(n_cards):
        g = "F" if c % 2 else "M"
        for j in range(5):
            fraud = j == 0
            a0 = fraud and c % 5 < champion_hits
            a1 = fraud and c % 5 < challenger_hits and not (g == "F" and c < women_miss)
            rows.append({"card_key": f"c{c}", "amt": 100.0, "gender": g, "is_fraud": int(fraud),
                         "alert_champion": a0, "alert_challenger": a1 or (j == 1 and c < extra_alerts)})
    return pd.DataFrame(rows)


RULES = Promotion(n_boot=200)


def test_rule_promotes_an_equal_model_and_reports_values():
    d = promotion.paired_rule(shadow(), 16, RULES, 12)
    assert d["promote"] and d["failed"] == []
    assert d["recall"]["diff"] == 0 and d["checks"]["recall_diff_lower"]["value"] == 0


def test_rule_rejects_lower_recall():
    d = promotion.paired_rule(shadow(challenger_hits=2), 16, RULES, 12)
    assert not d["promote"] and "recall_diff_lower" in d["failed"] and "dollar_recall_diff_lower" in d["failed"]


def test_rule_rejects_workload_above_capacity():
    d = promotion.paired_rule(shadow(extra_alerts=40), 2, RULES, 12)   # (32 + 40) / 2 days = 36 per day
    assert d["failed"] == ["challenger_alerts_per_day"]


def test_rule_rejects_a_wider_gender_gap_on_point_estimates():
    d = promotion.paired_rule(shadow(women_miss=40), 16, RULES, 12)
    assert "gender_gap_growth" in d["failed"]
    assert d["checks"]["gender_gap_growth"]["value"] == pytest.approx(
        d["gender_gap"]["challenger"] - d["gender_gap"]["champion"])


def test_parity_sample_is_label_free_and_bounded():
    rows = pd.DataFrame({"x": range(100)})
    prob = pd.Series(np.linspace(0, 1, 100))
    s = promotion.parity_sample(rows, prob, 0.5, n=30)
    assert len(s) == 30 and (49 in s or 50 in s)


def test_decision_runs_before_retraining_on_the_same_date(tmp_path):
    jobs = make_jobs(Config(), tmp_path, None)
    names = [(str(ts.date()), name) for ts, name, _ in sorted(jobs, key=lambda j: (j[0], j[1]))]
    assert names == [("2020-10-15", "2-retrain-C1"), ("2020-11-15", "1-decision-C1"),
                     ("2020-11-15", "2-retrain-C2"), ("2020-12-15", "1-decision-C2")]


def test_sensitivity_run_keeps_two_challengers_apart(tmp_path):
    """30-day run: C2 starts (2020-11-15) before C1 is decided (2020-12-01); both must survive."""
    cfg = Config(label_delay_days=30, decision_dates=("2020-12-01", "2020-12-31 23:59:59"))
    jobs = sorted(make_jobs(cfg, tmp_path, None), key=lambda j: (j[0], j[1]))
    assert [n for _, n, _ in jobs] == ["2-retrain-C1", "2-retrain-C2", "1-decision-C1", "1-decision-C2"]
    with pytest.raises(ValueError, match="not after"):
        make_jobs(Config(decision_dates=("2020-10-01", "2020-12-15")), tmp_path, None)


def test_retrain_shadow_and_decision_end_to_end(tmp_path, monkeypatch):
    """Batch replay on made-up data: retrain -> challenger in shadow -> decision recorded."""
    import json

    from src.models.features import build_features
    from src.monitoring.psi import build_reference
    from src.replay import shadow as sh
    from src.replay.config import Retraining
    from src.replay.engine import Replay
    from src.replay.store import Store

    f = big_frame()
    bundle = load_bundle(BUNDLE_DIR)
    feats = build_features(f.drop(columns=["is_fraud", "gender"]))
    ref = build_reference(bundle.booster.predict(feats[bundle.columns]), feats, {"bundle_id": bundle.bundle_id})
    cfg = Config().with_window("2020-10-01", "2020-10-28 23:59:59", label_delay_days=3,
                               decision_dates=("2020-10-25",),
                               retraining=Retraining(dates=("2020-10-10",), k=20))
    monkeypatch.setattr(sh, "parity_gate", lambda *a, **k: {"rows": 0, "mismatches": 0, "note": "faked in test"})
    jobs = [(pd.Timestamp("2020-10-10"), "2-retrain-C1", sh.retrain_job(tmp_path / "bundles", 20, "C1",
                                                                         params=SMALL)),
            (pd.Timestamp("2020-10-25"), "1-decision-C1", sh.decision_job(None, "C1"))]
    store = Store(tmp_path / "r.duckdb")
    r = Replay(cfg=cfg, frame=f, champion=bundle, store=store, references={bundle.bundle_id: ref}, jobs=jobs)
    r.run()
    sc = store.scores("challenger-C1")
    assert len(sc) and pd.to_datetime(sc["trans_ts"]).min() >= pd.Timestamp("2020-10-10")
    champ = store.scores("champion")
    assert set(champ["bundle_id"]) >= {bundle.bundle_id}
    p = store.con.execute("select * from promotions").df()
    assert len(p) == 1
    details = json.loads(p.loc[0, "details"])
    assert "rule" in details and set(details["rule"]["checks"]) == {
        "recall_diff_lower", "dollar_recall_diff_lower", "challenger_alerts_per_day", "gender_gap_growth"}
    # every alert is its own bundle's frozen threshold rule
    thr = {b: load_bundle(tmp_path / "bundles" / b).threshold for b in set(sc["bundle_id"])}
    assert (sc["alert"] == (sc["probability_raw"] >= sc["bundle_id"].map(thr))).all()
    store.close()


def test_challenger_bundle_serves_model_info_through_the_api(tmp_path, replay_synthetic):
    """A promoted challenger must work in the real API, /model-info included (it reads manifest['mlflow'])."""
    from fastapi.testclient import TestClient

    from src.api.main import create_app

    t = train_challenger(big_frame(), "2020-10-15", 14, k=20, params=SMALL)
    path = export_bundle(t, tmp_path, "F_challenger")
    app = create_app(path, replay_synthetic[0])
    try:
        r = TestClient(app).get("/model-info")
        assert r.status_code == 200 and r.json()["bundle_id"] == path.name
    finally:
        app.state.store.close()
