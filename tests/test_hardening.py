"""Hardened model H: training copies, column order, bundle and serving parity (synthetic data only)."""

import json
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from src.api.bundle import load_bundle
from src.models import hardening
from src.models.calibration import fit_platt
from src.models.features import HARDENED_COLUMNS, build_features
from src.models.train import make_lgbm
from src.redteam import attacks, fresh
from src.redteam.run import score_rows
from src.replay import prereg
from src.replay.retrain import Trained, export_bundle
from tests.conftest import load_script
from tests.test_replay_engine import frame as _frame  # noqa: F401  (fixture reuse)

frame = _frame


def raw(n=60):
    rng = np.random.default_rng(1)
    return pd.DataFrame({
        "trans_num": [f"t{i}" for i in range(n)], "card_key": [f"k{i % 12}" for i in range(n)],
        "trans_ts": pd.Timestamp("2020-02-01 23:15:07") + pd.to_timedelta(np.arange(n) * 97, unit="min"),
        "amt": np.round(rng.uniform(5, 1200, n), 2), "category": "shopping_net",
        "merch_lat": 40.0, "merch_long": -75.0})


def test_randomised_attack_conserves_money_and_is_reproducible():
    a = hardening.randomised_attack(raw(), ["home", "food_dining"], seed=5)
    pd.testing.assert_frame_equal(a, hardening.randomised_attack(raw(), ["home", "food_dining"], seed=5))
    assert (a.groupby("origin")["amt"].sum().round(2) == raw().set_index("trans_num")["amt"].sort_index()).all()
    assert a["trans_num"].is_unique and set(a["origin"]) == set(raw()["trans_num"])


def test_randomised_attack_stays_inside_the_documented_settings():
    a = pd.concat([hardening.randomised_attack(raw(), ["home"], seed=s) for s in range(8)])
    split = a[a["trans_num"] != a["origin"]]
    assert 0 < len(split) and split["amt"].max() < hardening.LIMIT_USD[1]
    changed = a[a["category"] != "shopping_net"]
    assert set(changed["category"]) == {"home"}
    assert not set(fresh.EDGE_HOURS) & set(attacks.DAY_HOURS)
    assert fresh.GAP_MINUTES[0] * 60 > hardening.SPACING_S[1]      # fresh splits are slower than any training copy


def test_aftermath_marks_only_genuine_rows_soon_after_fraud():
    f = pd.DataFrame({"card_key": ["a", "a", "a", "a", "b"],
                      "trans_ts": pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-04", "2020-01-09", "2020-01-02"]),
                      "is_fraud": [0, 1, 0, 0, 0]})
    assert hardening.aftermath(f).tolist() == [False, False, True, False, False]


def test_attacked_features_and_h_bundle_match_the_serving_path(tmp_path, frame, replay_synthetic):
    """Synthetic end to end: attack a card, rebuild features, export an H-shaped bundle, score both ways."""
    snapshot = replay_synthetic[0]
    targets = (frame["is_fraud"] == 1).to_numpy()
    raw_rows = frame.loc[targets, attacks.RAW_FIELDS]
    rows = fresh.transform("N2", raw_rows.assign(amt=raw_rows["amt"] + 300))
    # originals keep their amounts in the snapshot: only the new rows carry the higher amounts
    d = hardening.attacked_features(frame, targets, rows, snapshot, tmp_path / "w")
    assert d["attacked"].sum() == len(rows) and not (d["attacked"] & d["aftermath"]).any()
    feats = build_features(frame)
    model = make_lgbm(False, n_estimators=20, num_leaves=7, min_child_samples=5).fit(
        feats[HARDENED_COLUMNS], frame["is_fraud"])
    p = model.booster_.predict(feats[HARDENED_COLUMNS])
    y = frame["is_fraud"].to_numpy()
    trained = Trained(model.booster_, fit_platt(y, p), float(np.sort(p)[-10]), 10, 10, p, feats, {})
    bundle = load_bundle(export_bundle(trained, tmp_path / "b", "H_test"))
    assert bundle.columns == HARDENED_COLUMNS
    served = score_rows(bundle, tmp_path / "w" / "serving.duckdb", rows).set_index("trans_num")["probability_raw"]
    hit = d[d["attacked"]]
    offline = pd.Series(bundle.booster.predict(hit[HARDENED_COLUMNS]), index=hit["trans_num"])
    pd.testing.assert_series_equal(served.sort_index(), offline.sort_index(), check_exact=True, check_names=False)


def test_compare_counts_a_payment_once_and_needs_a_sure_gain():
    ev = load_script("hardening_eval")
    hits = pd.DataFrame({"origin": [o for i in range(40) for o in (f"p{i}", f"p{i}")], "amt": 10.0,
                         "card_key": [f"c{i}" for i in range(40) for _ in range(2)], "f": False,
                         "h": [b for i in range(40) for b in (False, i % 10 != 0)]})
    r = ev.compare(hits, n_boot=200, seed=42, repaired_min=0.70)
    assert r["payments"] == 40 and r["attacked_rows"] == 80
    assert r["recall"]["H"] == 0.9 and r["recall"]["F"] == 0 and r["repaired"]
    assert r["dollar_recall"]["H"] == 0.45                       # only the caught piece's dollars
    assert not ev.compare(hits.assign(f=hits["h"]), n_boot=200, seed=42, repaired_min=0.70)["improved"]
    assert not ev.compare(hits, n_boot=200, seed=42, repaired_min=0.95)["repaired"]


def test_the_test_run_refuses_without_a_pushed_preregistration(monkeypatch):
    ev = load_script("hardening_eval")

    def refuse(*a, **k):
        raise prereg.PreregError("not pushed")
    monkeypatch.setattr(ev.prereg, "require_pushed", refuse)
    monkeypatch.setattr(ev, "model_frame", lambda **k: (_ for _ in ()).throw(AssertionError("data was read")))
    with pytest.raises(prereg.PreregError):
        ev.main()


def test_the_results_page_matches_the_results_file():
    root = Path(__file__).resolve().parents[1]
    r = json.loads((root / "docs" / "hardening_results.json").read_text(encoding="utf-8"))
    page = (root / "docs" / "hardening_results.md").read_text(encoding="utf-8")
    rows = {line.split()[1]: line for line in page.splitlines() if line.startswith(("| R", "| N")) and "**" in line}
    for name, a in r["attacks"].items():
        assert f"| {a['recall']['F']:.3f} | **{a['recall']['H']:.3f}**" in rows[name], name
        assert ("**no**" in rows[name]) == (not a["repaired"]), name
    c = r["normal"]["counts"]
    assert f"| {c['F']['caught']} | **{c['H']['caught']}** |" in page and f"| {c['H']['alerts']:,} |" in page
    assert r["bundles"]["H"] == load_bundle(root / "models" / "H").bundle_id
    assert r["bundles"]["F"] == load_bundle(root / "models" / "F").bundle_id
    assert not r["normal"]["rule"]["promote"]                      # reported as it is, not promoted
