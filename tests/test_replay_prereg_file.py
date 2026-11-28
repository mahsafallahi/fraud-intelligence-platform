"""The pre-registration file says what the code and the design use (§14)."""

import json

import pandas as pd

from src.replay import prereg
from src.replay.config import Config, from_prereg
from tests.conftest import BUNDLE_DIR, PROJECT_ROOT


def test_primary_run_equals_the_code_defaults():
    p = prereg.load()
    assert p["primary_run"] == "primary"
    assert from_prereg(p, "primary") == Config()


def test_sensitivity_run_differs_only_in_delay_and_decision_dates():
    p = prereg.load()
    s = from_prereg(p, "sensitivity")
    assert s.label_delay_days == 30 and s.decision_dates == ("2020-12-01", "2020-12-31 23:59:59")
    assert s.retraining == Config().retraining and s.promotion == Config().promotion and s.alarms == Config().alarms
    for run in (s, from_prereg(p, "primary")):   # decision k judges retraining k on >= 16 labelled days
        for r, d in zip(run.retraining.dates, run.decision_dates):
            assert (pd.Timestamp(d) - run.label_delay - pd.Timestamp(r)).days >= 16


def test_champion_matches_the_committed_bundle():
    p = prereg.load()
    manifest = json.loads((BUNDLE_DIR / "manifest.json").read_text(encoding="utf-8"))
    threshold = json.loads((BUNDLE_DIR / "threshold.json").read_text(encoding="utf-8"))
    assert p["champion"]["bundle_id"] == manifest["bundle_id"]
    assert p["champion"]["threshold"] == threshold["value"]


def test_psi_reference_hash_is_pinned():
    p = prereg.load()
    ref = PROJECT_ROOT / p["psi"]["reference_file"]
    assert prereg.sha256_lf(ref.read_bytes()) == p["psi"]["reference_sha256_lf"]


def test_promotion_rules_as_fixed_before_build():
    p = prereg.load()
    assert p["promotion"]["recall_diff_lower_min"] == -0.03
    assert p["promotion"]["dollar_recall_diff_lower_min"] == -0.03
    assert p["promotion"]["gender_gap_growth_max"] == 0.05
    assert p["promotion"]["alerts_per_day_max"] == p["capacity_per_day"] == 12
    assert p["retraining"]["k"] == round(1000 / 85 * 28)


def test_red_team_rules_and_expected_directions_are_written():
    rt = prereg.load()["red_team"]
    assert set(rt["attacks"]) == {"R1", "R2a", "R2b", "R3", "R4"} == set(rt["expected_direction"]) - {"drift"}
