"""Phase 9 D7: the A5 pre-registration is pinned and the run script refuses without it; the attacked
frame keeps card columns from the original rows and takes derived columns from the snapshot copy.
No test-quarter row is read here."""

import importlib.util
import json
import subprocess

import duckdb
import pandas as pd
import pytest

from src.replay import prereg
from tests.conftest import PROJECT_ROOT

SPEC = importlib.util.spec_from_file_location("a5_attack_replay", PROJECT_ROOT / "scripts" / "a5_attack_replay.py")
A5 = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(A5)


def test_pinned_hash_matches_the_file_and_the_document():
    assert prereg.sha256_lf(A5.A5_PREREG.read_bytes()) == A5.A5_PREREG_SHA256
    doc = (PROJECT_ROOT / "docs" / "phase9_a5_preregistration.md").read_text(encoding="utf-8")
    assert A5.A5_PREREG_SHA256 in doc and A5.PHASE8_PREREG_SHA256 in doc
    assert "exploratory and post hoc" in doc.lower()
    data = json.loads(A5.A5_PREREG.read_text(encoding="utf-8"))
    assert data["inherits"]["sha256_lf"] == A5.PHASE8_PREREG_SHA256
    assert data["setup"]["label_delays_days"] == {"primary": 14, "sensitivity": 30}
    assert data["scenarios"] == ["control", "R1", "R2a", "R2b", "R3", "R4"]
    assert data["alarms"]["reported"] == ["A1", "A3", "A4", "A5"]


def test_phase8_prereg_hash_is_the_recorded_one():
    assert prereg.sha256_lf(prereg.PREREG_PATH.read_bytes()) == A5.PHASE8_PREREG_SHA256


def fake_git(ok_paths):
    def git(*args, cwd=None):
        if args[0] == "diff":
            return subprocess.CompletedProcess(args, 0, b"", b"")
        path = args[1].split(":", 1)[1]
        if path in ok_paths:
            return subprocess.CompletedProcess(args, 0, (PROJECT_ROOT / path).read_bytes(), b"")
        return subprocess.CompletedProcess(args, 128, b"", b"not on origin")
    return git


def test_refuses_when_the_a5_prereg_is_not_pushed():
    with pytest.raises(prereg.PreregError):
        A5.check_prereg(git=fake_git({prereg.PREREG_GIT_PATH}))
    a5 = A5.check_prereg(git=fake_git({prereg.PREREG_GIT_PATH, A5.A5_PREREG_GIT}))
    assert a5["status"].startswith("exploratory and post hoc")


def test_refuses_when_the_hash_changes(monkeypatch, tmp_path):
    changed = tmp_path / "a5.json"
    changed.write_text(A5.A5_PREREG.read_text(encoding="utf-8").replace("R4 0.012", "R4 0.013"), encoding="utf-8")
    monkeypatch.setattr(A5, "A5_PREREG", changed)
    with pytest.raises(A5.A5PreregError):
        A5.check_prereg(git=fake_git({prereg.PREREG_GIT_PATH, A5.A5_PREREG_GIT}))


def test_attacked_frame_uses_card_columns_and_snapshot_derived_columns(tmp_path):
    ts = pd.to_datetime(["2020-09-30 23:00", "2020-10-02 01:00", "2020-10-03 02:00"])
    frame = pd.DataFrame({"trans_num": ["a", "b", "c"], "card_key": ["k1", "k1", "k2"], "trans_ts": ts,
                          "amt": [10.0, 300.0, 5.0], "is_fraud": [0, 1, 0], "distance_km": [1.0, 2.0, 3.0],
                          "is_public_holiday_in_state": [False] * 3, "category": ["home", "shopping_net", "home"],
                          "channel": ["pos", "net", "pos"], "gender": ["F", "F", "M"], "birth_year": [1980, 1980, 1990],
                          "city_pop": [100, 100, 200], "median_household_income": [5, 5, 6], "has_income": [True] * 3,
                          "is_nationwide_public_holiday": [False] * 3, "is_bank_holiday": [False] * 3,
                          "merch_lat": [1.0, 1.0, 2.0], "merch_long": [1.0, 1.0, 2.0]})
    targets = (frame["is_fraud"] == 1).to_numpy()
    attacked = pd.DataFrame({"trans_num": ["b-p0", "b-p1"], "origin": ["b", "b"], "card_key": ["k1", "k1"],
                             "trans_ts": pd.to_datetime(["2020-10-02 11:00", "2020-10-02 11:02"]), "amt": [150.0, 150.0],
                             "category": ["home", "home"], "merch_lat": [1.0, 1.0], "merch_long": [1.0, 1.0]})
    snap = tmp_path / "s.duckdb"
    with duckdb.connect(str(snap)) as con:
        hist = attacked[["card_key", "trans_ts", "amt"]].assign(category="home", channel="pos", distance_km=7.5,
                                                                is_public_holiday_in_state=False,
                                                                is_nationwide_public_holiday=False, is_bank_holiday=True)
        con.register("h", hist)
        con.execute("create table card_history as select * from h")
    out = A5.attacked_frame(frame, targets, attacked, snap)
    assert list(out.columns) == list(frame.columns) and len(out) == 4
    new = out[out["trans_num"].str.startswith("b-")]
    assert (new["is_fraud"] == 1).all() and (new["gender"] == "F").all() and (new["birth_year"] == 1980).all()
    assert (new["channel"] == "pos").all() and (new["distance_km"] == 7.5).all() and new["is_bank_holiday"].all()
    assert "b" not in set(out["trans_num"])


@pytest.mark.gold
def test_results_document_equals_the_run_file():
    """Compares the document with the run's saved summary; no replay and no test-quarter row is read."""
    path = PROJECT_ROOT / "data" / "replay" / "a5_results.json"
    if not path.is_file():
        pytest.skip("gold: run scripts/a5_attack_replay.py")
    d = json.loads(path.read_text(encoding="utf-8"))
    assert d["prereg_sha256"] == A5.A5_PREREG_SHA256 and d["identity"]["pass"]
    doc = (PROJECT_ROOT / "docs" / "phase9_a5_results.md").read_text(encoding="utf-8")
    primary, sensitivity = doc.split("## Labels after 30 days")
    for delay, text in (("14d", primary), ("30d", sensitivity.split("## Expectations")[0])):
        for scenario in A5.SCENARIOS:
            assert scenario == "control" or d["scenarios"][scenario]["speed_proof"]["pass"]
            r = d["scenarios"][scenario][delay]
            rows = [x for x in text.splitlines() if x.lower().startswith(f"| {scenario.lower()} ")]
            assert len(rows) == 1, (scenario, delay)
            cells = [c.strip() for c in rows[0].strip("|").split("|")]
            assert cells[1:3] == [f"{r['fraud_rows']:,}", f"{r['champion_alerts']:,}"]
            assert cells[3:7] == [r["first_day"][a] or "no" for a in A5.ALARMS], (scenario, delay)
            if r["first_day"]["A5"]:
                m = r["at_first_A5"]
                assert cells[7:] == [str(r["days_to_first_A5"]), f"${r['dollars_lost_before_A5']:,.2f}",
                                     f"{m['recall']:.3f} ({m['recall_low']:.3f} to {m['recall_high']:.3f})"]
            else:
                assert f"${r['dollars_lost_whole_quarter_no_A5']:,.2f}" in cells[8]
                assert f"{r['min_recall_upper_bound']:.3f}" in cells[9]
