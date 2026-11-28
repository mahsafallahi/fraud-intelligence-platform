"""PSI, signals and alarm rules (docs/phase8_design.md item 6)."""

import json
import math

import numpy as np
import pandas as pd
import pytest

from src.monitoring import alarms, psi
from src.monitoring.signals import backlog, calibration_oe, delayed_recall, fairness, poisson_interval, workload
from src.replay.config import Alarms
from tests.conftest import PROJECT_ROOT


def test_psi_hand_computed():
    r, c = [0.5, 0.5], [0.25, 0.75]
    expected = (0.25 - 0.5) * math.log(0.25 / 0.5) + (0.75 - 0.5) * math.log(0.75 / 0.5)
    assert psi.psi_from_shares(r, c) == pytest.approx(expected, rel=1e-12)


def test_identical_distribution_gives_zero_and_floor_applies():
    x = np.arange(1000.0)
    ref = psi.numeric_reference(x)
    assert psi.psi(ref, x) == pytest.approx(0, abs=1e-15)
    # an empty bin on one side only: floored at 1e-4, so the PSI is finite
    assert math.isfinite(psi.psi_from_shares([0.0, 1.0], [0.5, 0.5]))
    assert psi.psi_from_shares([0.0, 1.0], [0.5, 0.5]) == pytest.approx(
        (0.5 - 1e-4) * math.log(0.5 / 1e-4) + (0.5 - 1.0) * math.log(0.5), rel=1e-12)


def test_missing_values_have_their_own_bin_and_unseen_categories_an_other_bin():
    ref = psi.numeric_reference([1.0, 2.0, np.nan, 4.0])
    assert len(ref["shares"]) == len(ref["inner_edges"]) + 2 and ref["shares"][-1] == 0.25
    cat = psi.categorical_reference(["a", "b", "b"])
    assert psi.shares(cat, ["a", "c"]).tolist() == [0.5, 0.0, 0.5]
    hour = psi.categorical_reference([0, 23], list(range(24)))
    assert psi.shares(hour, [23, 23]).tolist()[23] == 1.0


def test_histogram_bins_are_left_closed():
    ref = psi.numeric_reference(np.arange(100.0))
    edge = ref["inner_edges"][0]
    s = psi.shares(ref, [edge])
    assert s[1] == 1.0 and s[0] == 0.0  # a value on an inner edge falls in the bin to its right


def test_committed_reference_is_for_bundle_F_and_has_the_13_variables():
    ref = json.loads((PROJECT_ROOT / "src/monitoring/reference/F_validation_psi.json").read_text(encoding="utf-8"))
    assert ref["meta"]["bundle_id"].startswith("be26ca8810f6")
    assert ref["meta"]["rows"] == 228187
    assert set(ref["variables"]) == {"score", *psi.F1, *psi.F2}
    assert ref["not_monitored"] == psi.NOT_MONITORED
    for v in ref["variables"].values():
        assert sum(v["shares"]) == pytest.approx(1.0, abs=1e-12)


RULES = Alarms()


@pytest.mark.parametrize("key, above, below, code", [
    ("score_psi_7d", 0.02, 0.019999, "A1"),
    ("score_psi_daily", 0.10, 0.0999, "A2"),
    ("alerts_7d_mean", 21.0001, 21.0, "A3"),
    ("backlog", 101, 100, "A3"),
    ("recall_high", 0.6999, 0.70, "A5"),
])
def test_each_alarm_fires_at_its_threshold_and_not_below(key, above, below, code):
    fired = [a["alarm"] for a in alarms.evaluate("2020-10-20", {key: above}, RULES)]
    silent = [a["alarm"] for a in alarms.evaluate("2020-10-20", {key: below}, RULES)]
    assert code in fired and code not in silent


def test_score_warning_band_and_feature_groups():
    assert [a["alarm"] for a in alarms.evaluate("d", {"score_psi_7d": 0.015}, RULES)] == ["A1w"]
    rows = alarms.evaluate("d", {"feature_psi_7d": {"amt": 0.02, "card_txn_24h": 0.0999,
                                                     "secs_since_prev": 0.10, "hour": 0.0199}}, RULES)
    assert sorted((a["alarm"], a["variable"]) for a in rows) == [("F1", "amt"), ("F2", "secs_since_prev")]
    assert all(a["level"] == "warning" for a in rows)


def test_calibration_alarm_only_when_interval_entirely_outside():
    assert alarms.evaluate("d", {"oe_low": 0.5, "oe_high": 0.66}, RULES)[0]["alarm"] == "A4"
    assert alarms.evaluate("d", {"oe_low": 1.51, "oe_high": 2.0}, RULES)[0]["alarm"] == "A4"
    assert alarms.evaluate("d", {"oe_low": 0.6, "oe_high": 0.7}, RULES) == []


def test_missing_signals_fire_nothing():
    assert alarms.evaluate("d", {"score_psi_7d": None, "recall_high": float("nan")}, RULES) == []


def test_alarm_rows_point_to_the_runbook():
    rows = alarms.evaluate("d", {"score_psi_7d": 1.0, "backlog": 500, "recall_high": 0.1}, RULES)
    assert {a["runbook"] for a in rows} == {"drift-alarm", "workload", "worse-model"}


def test_backlog_fifo():
    assert backlog([15, 10, 20, 0, 0], 12).tolist() == [3, 1, 9, 0, 0]
    w = workload(pd.Series([12] * 6 + [19], index=pd.date_range("2020-10-01", periods=7)), 12)
    assert np.isnan(w["alerts_7d_mean"].iloc[5]) and w["alerts_7d_mean"].iloc[6] == 13.0


def test_poisson_interval_known_values():
    assert poisson_interval(0) == (0.0, pytest.approx(3.6889, abs=1e-4))
    lo, hi = poisson_interval(10)
    assert lo == pytest.approx(4.7954, abs=1e-4) and hi == pytest.approx(18.3904, abs=1e-4)
    c = calibration_oe([1] * 10 + [0] * 90, [0.1] * 100)
    assert c["oe"] == pytest.approx(1.0) and c["oe_low"] == pytest.approx(0.47954, abs=1e-5)


def test_delayed_recall_and_fairness():
    cards = np.repeat([f"c{i}" for i in range(20)], 5)
    y = np.tile([1, 1, 0, 0, 0], 20)
    a = np.tile([1, 0, 0, 0, 0], 20)
    r = delayed_recall(cards, y, a, n_boot=100)
    assert r["recall"] == 0.5 and r["low"] == r["high"] == 0.5  # identical cards
    rows = pd.DataFrame({"card_key": cards, "is_fraud": y, "alert": a,
                         "g": np.where(np.arange(100) < 50, "x", "y")})
    f = fairness(rows, "g", n_boot=50).set_index("group")
    assert f.loc["x", "fraud_cards"] == 10 and not f.loc["x", "too_few"]
    assert f.loc["x", "recall"] == 0.5 and f.loc["x", "false_alarm_rate"] == 0.0
    small = fairness(rows.iloc[:20], "g", n_boot=50)
    assert small["too_few"].all() and "recall_low" not in small.columns
