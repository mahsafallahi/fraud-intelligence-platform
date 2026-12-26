"""Fresh attacks N1-N5: only raw fields change, money is conserved, settings differ from R1-R4."""

import numpy as np
import pandas as pd
import pytest

from src.redteam import attacks, fresh


def rows():
    return pd.DataFrame({
        "trans_num": ["a", "b", "c"], "card_key": ["k1", "k1", "k2"],
        "trans_ts": pd.to_datetime(["2020-03-01 23:10:05", "2020-03-02 01:00:00", "2020-12-31 23:30:00"]),
        "amt": [900.01, 15.50, 480.0], "category": ["shopping_net", "misc_pos", "grocery_pos"],
        "merch_lat": [1.0, 2.0, 3.0], "merch_long": [4.0, 5.0, 6.0]})


def test_edge_hours_never_overlap_the_training_attack():
    out = fresh.transform("N1", rows())
    ts = pd.to_datetime(out["trans_ts"])
    assert set(ts.dt.hour) <= set(fresh.EDGE_HOURS) and not set(fresh.EDGE_HOURS) & set(attacks.DAY_HOURS)
    assert (ts.dt.date.to_numpy() == rows()["trans_ts"].dt.date.to_numpy()).all()


def test_slow_split_conserves_money_and_stays_in_the_data():
    out = fresh.transform("N2", rows())
    assert (out.groupby("origin")["amt"].sum().round(2) == rows().set_index("trans_num")["amt"]).all()
    assert out["amt"].max() <= 121 and (out["origin"] == "b").sum() == 1
    a = out[out["origin"] == "a"]
    gaps = pd.to_datetime(a["trans_ts"]).diff().dropna().dt.total_seconds() / 60
    assert gaps.between(19.9, 90.1).all()
    assert pd.to_datetime(out["trans_ts"]).max() <= fresh.LAST_MOMENT
    assert out["trans_num"].is_unique


def test_next_categories_do_not_overlap_the_low_risk_ones():
    train = pd.DataFrame({"category": list("abcdefg") * 10, "is_fraud": 0})
    assert fresh.next_categories(train) == ["d", "e", "f"]
    assert not set(fresh.next_categories(train)) & set(attacks.low_risk_categories(train))


def test_half_amounts_and_combined():
    assert np.allclose(fresh.transform("N4", rows()).set_index("trans_num").loc[["a", "b", "c"], "amt"],
                       [450.0, 7.75, 240.0], atol=0.011)
    out = fresh.transform("N5", rows(), ["x"])
    assert (out["category"] == "x").all() and set(out["origin"]) == {"a", "b", "c"}
    pd.testing.assert_frame_equal(out, fresh.transform("N5", rows(), ["x"]))


def test_unknown_attack_and_extra_columns_are_refused():
    with pytest.raises(ValueError, match="unknown"):
        fresh.transform("R1", rows())
    with pytest.raises(ValueError, match="extra"):
        fresh.transform("N1", rows().assign(is_fraud=1))
