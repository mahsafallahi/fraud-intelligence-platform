"""Power BI export: personal columns removed, periods marked, state card-cluster bootstrap."""

import numpy as np
import pandas as pd
import pytest

from src.analyst import powerbi as pb


def tables(fraud_cards_in_pa=10):
    rows = []
    # PA: 12 cards, the first `fraud_cards_in_pa` with one fraud row each; NY: one card
    for i in range(12):
        for j in range(5):
            rows.append({"trans_num": f"p{i}_{j}", "card_key": f"PA{i}", "location_key": "L1",
                         "trans_ts": pd.Timestamp("2020-07-02") + pd.Timedelta(hours=j),
                         "amt": 10.0, "is_fraud": int(j == 0 and i < fraud_cards_in_pa),
                         "merch_lat": 1.0, "merch_long": 2.0})
    rows.append({"trans_num": "n1", "card_key": "NY0", "location_key": "L2",
                 "trans_ts": pd.Timestamp("2020-10-05"), "amt": 5.0, "is_fraud": 1,
                 "merch_lat": 1.0, "merch_long": 2.0})
    fact = pd.DataFrame(rows)
    return {
        "fact_transactions": fact,
        "dim_card": pd.DataFrame({"card_key": ["PA0"], "card_hash": ["h"], "gender": ["F"],
                                  "birth_year": [1975], "job": ["x"]}),
        "dim_merchant": pd.DataFrame({"merchant_key": ["m"]}),
        "dim_date": pd.DataFrame({"date_key": [1]}),
        "dim_location": pd.DataFrame({"location_key": ["L1", "L2"], "state": ["PA", "NY"],
                                      "centroid_lat": [40.0, 42.0], "centroid_long": [-76.0, -74.0]}),
    }


def test_forbidden_columns_removed_and_check_has_a_positive_control():
    out = pb.export_tables(tables())
    for df in out.values():
        assert not pb.FORBIDDEN_COLUMNS & set(df.columns)
    assert out["dim_card"]["age_band_2020"].tolist() == [40]
    with pytest.raises(ValueError, match="forbidden"):
        pb.assert_no_forbidden("fact", tables()["fact_transactions"])  # still has merch_lat


def test_row_counts_and_period_labels():
    t = tables()
    out = pb.export_tables(t)
    f = out["fact_transactions"]
    assert len(f) == len(t["fact_transactions"])
    assert set(f["period"]) == {"validation", "test"}
    assert f.loc[f["trans_num"] == "n1", "is_test_quarter"].item()
    assert f["period"].notna().all()


def test_too_few_boundary_and_no_interval_when_flagged():
    s9 = pb.state_risk(tables(9)["fact_transactions"], tables()["dim_location"]).set_index("state")
    s10 = pb.state_risk(tables(10)["fact_transactions"], tables()["dim_location"]).set_index("state")
    assert s9.loc["PA", "too_few"] and np.isnan(s9.loc["PA", "boot_low"])
    assert not s10.loc["PA", "too_few"] and s10.loc["PA", "boot_low"] <= s10.loc["PA", "fraud_rate"] <= s10.loc["PA", "boot_high"]
    assert s10.loc["NY", "too_few"] and s10.loc["NY", "n_cards"] == 1  # one card: flagged, no interval


def test_identical_cards_give_a_zero_width_interval():
    fact = tables(12)["fact_transactions"]  # all 12 PA cards: 1 fraud in 5
    s = pb.state_risk(fact, tables()["dim_location"]).set_index("state")
    assert s.loc["PA", "boot_low"] == s.loc["PA", "boot_high"] == pytest.approx(0.2)


def test_bootstrap_is_seeded():
    fact = tables(10)["fact_transactions"]
    a = pb.state_risk(fact, tables()["dim_location"])
    b = pb.state_risk(fact, tables()["dim_location"])
    pd.testing.assert_frame_equal(a, b)


def test_wilson_comparison_known_values():
    lo, hi = pb.wilson_interval(np.array([0, 5, 1]), np.array([10, 10, 1000]))
    assert lo[0] == 0 and hi[0] == pytest.approx(0.2775, abs=1e-4)
    assert (lo[1], hi[1]) == (pytest.approx(0.2366, abs=1e-4), pytest.approx(0.7634, abs=1e-4))
    assert (lo[2], hi[2]) == (pytest.approx(0.000177, abs=1e-6), pytest.approx(0.005643, abs=1e-6))


def test_card_in_two_states_rejected():
    t = tables()
    t["fact_transactions"].loc[0, "location_key"] = "L2"
    with pytest.raises(ValueError, match="more than one state"):
        pb.state_risk(t["fact_transactions"], t["dim_location"])


def test_reference_numbers_mark_the_test_quarter():
    out = pb.export_tables(tables())
    refs = pb.reference_numbers(out["fact_transactions"], out["state_risk"])
    assert refs["page1_by_period"]["test"]["transactions"] == 1
    assert "opened once" in refs["test_quarter_note"]
