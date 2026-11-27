"""Time to detection on hand-made episodes (definitions of docs/phase8_design.md item 2)."""

import pandas as pd
import pytest

from src.monitoring.ttd import detection_table, episodes, summarise

T = pd.Timestamp


def txn(card, ts, amt, fraud, alert, n):
    return {"card_key": card, "trans_num": n, "trans_ts": T(ts), "amt": amt, "is_fraud": fraud, "alert": alert}


def scored():
    rows = [
        # A: caught on the first fraud transaction
        txn("A", "2020-07-02 01:00:00", 100.0, 1, True, "a1"),
        txn("A", "2020-07-02 01:10:00", 50.0, 1, False, "a2"),
        # B: two fraud transactions missed, caught on the third; an alert on a legit txn BEFORE the episode is ignored
        txn("B", "2020-07-01 09:00:00", 5.0, 0, True, "b0"),
        txn("B", "2020-07-03 02:00:00", 10.0, 1, False, "b1"),
        txn("B", "2020-07-03 02:30:00", 20.0, 1, False, "b2"),
        txn("B", "2020-07-03 04:00:00", 30.0, 1, True, "b3"),
        # C: never detected (alert only after the episode ended)
        txn("C", "2020-07-04 03:00:00", 7.0, 1, False, "c1"),
        txn("C", "2020-07-04 05:00:00", 8.0, 1, False, "c2"),
        txn("C", "2020-07-06 12:00:00", 9.0, 0, True, "c3"),
        # D: first alert on a LEGIT transaction inside the episode counts as detection
        txn("D", "2020-07-05 01:00:00", 40.0, 1, False, "d1"),
        txn("D", "2020-07-05 01:30:00", 3.0, 0, True, "d2"),
        txn("D", "2020-07-05 02:00:00", 60.0, 1, False, "d3"),
        # E: starts in the gap before the period (like the 2020-06-30 card) -> not in the period
        txn("E", "2020-06-30 23:00:00", 11.0, 1, False, "e1"),
        txn("E", "2020-07-01 01:00:00", 12.0, 1, True, "e2"),
        # F: same-second fraud pair, the second (by trans_num) alerted
        txn("F", "2020-07-07 00:00:00", 1.0, 1, False, "f1"),
        txn("F", "2020-07-07 00:00:00", 2.0, 1, True, "f2"),
    ]
    return pd.DataFrame(rows)


@pytest.fixture
def table():
    return detection_table(scored(), "2020-07-01", "2020-09-23").set_index("card_key")


def test_period_membership_by_first_fraud_transaction(table):
    assert sorted(table.index) == ["A", "B", "C", "D", "F"]  # E started in the gap


def test_detected_on_first_fraud_transaction(table):
    a = table.loc["A"]
    assert a.detected and a.n_before == 0 and a.usd_before == 0 and a.hours == 0
    assert a.n_incl_alerted == 1 and a.usd_incl_alerted == 100.0


def test_detected_late_and_earlier_legit_alert_ignored(table):
    b = table.loc["B"]
    assert b.detected and b.n_before == 2 and b.usd_before == 30.0 and b.hours == 2.0
    assert b.first_alert == T("2020-07-03 04:00:00")


def test_undetected_loses_the_whole_episode(table):
    c = table.loc["C"]
    assert not c.detected and c.n_before == 2 and c.usd_before == 15.0


def test_alert_on_legit_transaction_inside_episode(table):
    d = table.loc["D"]
    assert d.detected and d.first_alert_is_fraud is False and d.n_before == 1 and d.usd_before == 40.0
    assert d.usd_incl_alerted == 40.0  # the alerted transaction was legit: nothing added


def test_same_second_rows_before_the_alert_count_as_not_before(table):
    f = table.loc["F"]
    # f1 and f2 share a second; "strictly before the first alert" excludes f1 too
    assert f.detected and f.n_before == 0


def test_seven_day_gap_splits_episodes():
    s = pd.DataFrame([txn("X", "2020-07-01 00:00:00", 1.0, 1, False, "x1"),
                      txn("X", "2020-07-08 00:00:00", 1.0, 1, False, "x2"),      # exactly 7 days: same
                      txn("X", "2020-07-15 00:00:01", 1.0, 1, False, "x3")])     # > 7 days: new
    assert episodes(s)["n_fraud"].tolist() == [2, 1]


def test_summary_and_intervals(table):
    out = summarise(detection_table(scored(), "2020-07-01", "2020-09-23"), n_boot=200)
    assert out["episodes"] == 5 and out["detected"] == 4
    assert out["usd_undetected_total"] == 15.0
    assert out["usd_lost_total"] == 30.0 + 15.0 + 40.0
    low, high = out["share_detected_ci"]
    assert 0 <= low <= 0.8 <= high <= 1


def test_missing_column_rejected():
    with pytest.raises(ValueError, match="missing"):
        detection_table(scored().drop(columns=["alert"]), "2020-07-01", "2020-09-23")
