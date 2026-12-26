"""Hardened model H: training copies, column order, bundle and serving parity (synthetic data only)."""

import numpy as np
import pandas as pd

from src.models import hardening
from src.redteam import attacks, fresh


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
