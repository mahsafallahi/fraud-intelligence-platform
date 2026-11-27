"""Reference answers of the SQL exercises on tiny hand-made tables with hand-computed answers."""

import numpy as np
import pandas as pd
import pytest

from src.analyst import reference as ref

T = pd.Timestamp


def fact():
    rows = [
        # card A: fraud 00:00 and 12:00 (one episode), then 25 h later (new episode), plus legit
        ("a1", "A", T("2020-01-01 00:00:00"), 10.0, 1, "m1", "L1"),
        ("a2", "A", T("2020-01-01 12:00:00"), 20.0, 1, "m1", "L1"),
        ("a3", "A", T("2020-01-02 13:00:00"), 5.0, 1, "m2", "L1"),
        ("a4", "A", T("2020-01-03 00:00:00"), 7.0, 0, "m2", "L1"),
        # card B: legit, then two fraud rows in the same second; a fraud row exactly 24 h later
        ("b0", "B", T("2020-01-04 00:00:00"), 3.0, 0, "m1", "L2"),
        ("b2", "B", T("2020-01-05 00:00:00"), 1.0, 1, "m3", "L2"),
        ("b1", "B", T("2020-01-05 00:00:00"), 100.0, 1, "m3", "L2"),
        ("b3", "B", T("2020-01-06 00:00:00"), 50.0, 1, "m3", "L2"),
    ]
    return pd.DataFrame(rows, columns=["trans_num", "card_key", "trans_ts", "amt", "is_fraud",
                                       "merchant_key", "location_key"])


def test_q01_episodes_split_only_above_24_hours():
    out = ref.q01(fact())
    assert list(out.columns) == ["card_key", "episode_no", "start_ts", "end_ts", "n_txn", "fraud_usd"]
    assert out[["card_key", "episode_no", "n_txn"]].values.tolist() == [["A", 1, 2], ["A", 2, 1], ["B", 1, 3]]
    assert out["fraud_usd"].tolist() == [30.0, 5.0, 151.0]  # exactly 24 h apart stays one episode
    assert out.loc[2, "start_ts"] == T("2020-01-05") and out.loc[2, "end_ts"] == T("2020-01-06")


def test_q02_same_second_gives_zero_and_first_row_has_none():
    out = ref.q02(fact())
    # card A gaps: 12 h, 25 h, 11 h (legit a4 after fraud a3); card B: 24 h (b1 after b0, order b1<b2), 0 s, 24 h
    fraud = out[out["is_fraud"] == 1].iloc[0]
    legit = out[out["is_fraud"] == 0].iloc[0]
    # fraud rows with a previous txn: a2 (43200), a3 (90000), b1 (86400), b2 (0), b3 (86400)
    assert fraud["n_with_prev"] == 5 and fraud["median_secs"] == 86400.0
    # legit with a previous txn: a4 (39600); b0 is card B's first
    assert legit["n_with_prev"] == 1 and legit["median_secs"] == 39600.0


def test_q03_running_loss_ends_at_episode_total():
    out = ref.q03(fact())
    b = out[out["card_key"] == "B"]
    assert b["trans_num"].tolist() == ["b1", "b2", "b3"]  # same second: trans_num order
    assert b["running_fraud_usd"].tolist() == [100.0, 101.0, 151.0]
    last = out.groupby(["card_key", "episode_no"])["running_fraud_usd"].last().tolist()
    assert last == ref.q01(fact())["fraud_usd"].tolist()


def test_q04_ranks_by_rate_then_dollars_then_name():
    f = fact()
    m = pd.DataFrame({"merchant_key": ["m1", "m2", "m3"], "category": ["home", "travel", "kids_pets"]})
    out = ref.q04(f, m)
    jan = out[out["month"] == "2020-01"]
    # home: m1 rows a1, a2, b0 -> 2/3; travel: a3, a4 -> 1/2; kids_pets: b1, b2, b3 -> 3/3
    assert jan["category"].tolist() == ["kids_pets", "home", "travel"]
    assert jan["rank"].tolist() == [1, 2, 3]
    tie = pd.DataFrame({"merchant_key": ["m1", "m2", "m3"], "category": ["b_cat", "a_cat", "c_cat"]})
    f2 = f[f["merchant_key"] != "m1"].copy()
    f2.loc[f2["trans_num"] == "a4", "is_fraud"] = 1  # travel-like m2 now 2/2, m3 3/3: both rate 1
    out2 = ref.q04(f2, tie)
    assert out2["category"].tolist() == ["c_cat", "a_cat"]  # same rate: more fraud dollars first


def model_frame():
    t0 = T("2020-03-01 10:00:00")
    ts = [t0, t0 + pd.Timedelta(hours=1), t0 + pd.Timedelta(hours=1),
          t0 + pd.Timedelta(hours=23), t0 + pd.Timedelta(hours=25)]
    n = len(ts)
    return pd.DataFrame({
        "trans_num": [f"x{i}" for i in range(n)], "card_key": ["X"] * n, "trans_ts": ts,
        "amt": [10.0, 11.0, 12.0, 13.0, 14.0], "category": ["home"] * n, "channel": ["in_person"] * n,
        "birth_year": [1980] * n, "city_pop": [1000] * n, "median_household_income": [50000.0] * n,
        "has_income": [True] * n, "distance_km": [1.0] * n, "is_public_holiday_in_state": [False] * n,
        "is_nationwide_public_holiday": [False] * n, "is_bank_holiday": [False] * n,
    })


def test_q05_strict_window_and_same_second_rows_invisible():
    out = ref.q05(model_frame())
    # x0: none; x1, x2 same second: only x0; x3: x0, x1, x2; x4 at t0+25h: (t0+1h, t0+25h) -> x3 only
    assert out["card_txn_24h"].tolist() == [0, 1, 1, 3, 1]
    assert out["trans_num"].tolist() == ["x0", "x1", "x2", "x3", "x4"]


def test_q06_bands_and_boundaries():
    amt = pd.Series([19.99, 20.0, 136.33, 136.34, 999.99, 1000.0])
    assert ref.amount_band(amt).tolist() == ["<20", "20-50", "100-136.33", "136.33-300", "500-1000", ">=1000"]
    out = ref.q06(fact())
    assert out[["hour", "amt_band"]].values.tolist()[0] == [0, "<20"]
    assert out["n_txn"].sum() == len(fact())


def test_q06b_rule_on_validation_only():
    f = pd.DataFrame({
        "trans_ts": [T("2020-07-01 23:00:00"), T("2020-07-02 23:00:00"), T("2020-07-03 12:00:00"),
                     T("2020-09-23 23:59:59"), T("2020-09-24 01:00:00"), T("2020-06-30 23:00:00")],
        "amt": [200.0, 136.33, 500.0, 300.0, 900.0, 900.0], "is_fraud": [1, 1, 1, 0, 1, 1]})
    out = ref.q06b(f)
    # validation rows: first four; flagged: rows 0 and 3 (136.33 is not > 136.33; 12:00 is not night)
    assert out.iloc[0].tolist() == [2, 1, 1 / 3, 0.5]


def test_q07_only_names_with_two_categories():
    m = pd.DataFrame({"merchant_key": ["m1", "m2", "m3"], "merchant": ["Acme", "Acme", "Solo"],
                      "category": ["home", "travel", "home"]})
    out = ref.q07(fact(), m)
    assert out[["merchant", "category", "n_txn", "n_fraud"]].values.tolist() == [
        ["Acme", "home", 3, 2], ["Acme", "travel", 2, 1]]


def test_q08_wilson_and_too_few():
    loc = pd.DataFrame({"location_key": ["L1", "L2"], "state": ["PA", "NY"]})
    out = ref.q08(fact(), loc)
    assert out["state"].tolist() == ["NY", "PA"]
    ny = out.iloc[0]
    assert (ny["n_txn"], ny["n_fraud"], ny["n_cards"], ny["n_fraud_cards"]) == (4, 3, 1, 1)
    assert bool(ny["too_few"]) is True
    # Wilson for 3 of 4 at z = 1.959964 (hand formula)
    z, p, n = 1.959964, 0.75, 4
    centre = (p + z**2 / (2 * n)) / (1 + z**2 / n)
    half = z * np.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / (1 + z**2 / n)
    assert ny["wilson_low"] == pytest.approx(centre - half, rel=1e-12)
    assert ny["wilson_high"] == pytest.approx(centre + half, rel=1e-12)
