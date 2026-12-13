"""Phase 9 B1: `src/replay/cli.py run-day` (one simulated day per process) on made-up data.

A sequence of run-day calls must give exactly the rows of one Replay over the same window,
also across a retraining and a promotion (state carried in cli_state.json); a day out of
order is refused; a finished day is a no-op. No Docker, no real data.
"""

import json

import pandas as pd
import pytest

from src.api.bundle import load_bundle
from src.models.features import build_features
from src.monitoring.psi import build_reference
from src.replay import cli
from src.replay import shadow as sh
from src.replay.config import Config, Retraining
from src.replay.engine import Replay
from src.replay.store import Store
from tests.conftest import BUNDLE_DIR
from tests.test_replay_engine import COMPARE, cfg_for
from tests.test_replay_engine import frame as _frame  # noqa: F401  (fixture reuse)
from tests.test_replay_retrain import SMALL, big_frame

frame = _frame
TABLES = {"scores": "trans_num, role", "monitoring_daily": "day", "alarms": "day, alarm, variable",
          "models": "since, role, bundle_id", "promotions": "decided_at", "labels": "trans_num"}


@pytest.fixture(scope="module")
def bundle():
    return load_bundle(BUNDLE_DIR)


@pytest.fixture(scope="module")
def reference(frame, bundle):
    feats = build_features(frame.drop(columns=["merch_lat", "merch_long", "is_fraud", "gender"]))
    return build_reference(bundle.booster.predict(feats[bundle.columns]), feats, {"bundle_id": bundle.bundle_id})


def days_of(cfg):
    return pd.date_range(pd.Timestamp(cfg.start).normalize(), pd.Timestamp(cfg.end).normalize(), freq="D")


def per_day(out, cfg, frame, bundle, ref, jobs_for=lambda out: [], days=None):
    """What the DAG does: one run_day per day, each with only the frame up to the end of D."""
    results = []
    for d in days if days is not None else days_of(cfg):
        f = frame[pd.to_datetime(frame["trans_ts"]) < d + pd.Timedelta(days=1)]
        results.append(cli.run_day(cfg=cfg, frame=f, champion=bundle, f_reference=ref, out=out, day=d,
                                   jobs=jobs_for(out)))
    return results


def one_run(path, cfg, frame, bundle, ref, jobs=()):
    store = Store(path)
    Replay(cfg=cfg, frame=frame, champion=bundle, store=store, references={bundle.bundle_id: ref},
           jobs=list(jobs)).run()
    return store


def table(con, name):
    cols = COMPARE if name == "scores" else "*"
    sel = ", ".join(cols) if name == "scores" else cols
    return con.execute(f"select {sel} from {name} order by {TABLES[name]}").df()


def assert_same_store(a: Store, b_path):
    b = Store(b_path)
    try:
        for name in TABLES:
            pd.testing.assert_frame_equal(table(a.con, name), table(b.con, name), check_exact=True, obj=name)
    finally:
        b.close()


def test_days_in_sequence_equal_one_replay(tmp_path, frame, bundle, reference):
    cfg = cfg_for(frame)
    one = one_run(tmp_path / "one.duckdb", cfg, frame, bundle, reference)
    res = per_day(tmp_path / "cli", cfg, frame, bundle, reference)
    assert [r["status"] for r in res] == ["done"] * len(res) and len(res) >= 3
    assert sum(r["rows_day"] for r in res) == len(one.scores())
    assert_same_store(one, tmp_path / "cli" / "replay.duckdb")
    one.close()


@pytest.mark.parametrize("control", [False, True], ids=["restored", "control-no-challengers"])
def test_state_carries_a_retraining_and_a_promotion(tmp_path, bundle, monkeypatch, control):
    """The hard case: a challenger trained on day 10 shadows, is promoted on day 25 and is
    champion afterwards; one process per day must give the same rows as one run.
    Negative control: if the challengers were not restored, the stores must differ."""
    f = big_frame()
    feats = build_features(f.drop(columns=["is_fraud", "gender"]))
    ref = build_reference(bundle.booster.predict(feats[bundle.columns]), feats, {"bundle_id": bundle.bundle_id})
    cfg = Config().with_window("2020-10-01", "2020-10-28 23:59:59", label_delay_days=3,
                               decision_dates=("2020-10-25",), retraining=Retraining(dates=("2020-10-10",), k=20))
    monkeypatch.setattr(sh, "parity_gate", lambda *a, **k: {"rows": 0, "mismatches": 0, "note": "faked in test"})
    real_rule = sh.paired_rule

    def promote(*a, **k):                  # force the promotion, keep the computed values
        out = real_rule(*a, **k)
        return {**out, "promote": True}
    monkeypatch.setattr(sh, "paired_rule", promote)

    def jobs_for(out):                     # a new process builds its jobs anew, as make_jobs does
        return [(pd.Timestamp("2020-10-10"), "2-retrain-C1", sh.retrain_job(out / "bundles", 20, "C1", params=SMALL)),
                (pd.Timestamp("2020-10-25"), "1-decision-C1", sh.decision_job(None, "C1"))]

    one = one_run(tmp_path / "one" / "replay.duckdb", cfg, f, bundle, ref, jobs_for(tmp_path / "one"))
    if control:
        real_restore = cli.restore

        def forgetful(replay, *a, **k):
            paths = real_restore(replay, *a, **k)
            replay.challengers = {}
            return paths
        monkeypatch.setattr(cli, "restore", forgetful)
        per_day(tmp_path / "cli", cfg, f, bundle, ref, jobs_for)
        with pytest.raises(AssertionError):
            assert_same_store(one, tmp_path / "cli" / "replay.duckdb")
        one.close()
        return
    per_day(tmp_path / "cli", cfg, f, bundle, ref, jobs_for)
    assert_same_store(one, tmp_path / "cli" / "replay.duckdb")
    champ = one.scores("champion")
    promoted = champ[pd.to_datetime(champ["day"]) >= pd.Timestamp("2020-10-25")]["bundle_id"].unique()
    assert len(promoted) == 1 and promoted[0] != bundle.bundle_id          # the promotion really happened
    assert len(one.scores("challenger-C1")) > 0
    state = json.loads((tmp_path / "cli" / cli.STATE_FILE).read_text())
    assert state["day"] == "2020-10-28" and state["champion"] == promoted[0] and state["challengers"] == {}
    assert (tmp_path / "cli" / "references" / f"{promoted[0]}.json").exists()
    one.close()


def test_day_out_of_order_is_refused(tmp_path, frame, bundle, reference):
    cfg = cfg_for(frame)
    d = days_of(cfg)
    with pytest.raises(cli.OrderError, match="first day"):
        per_day(tmp_path / "a", cfg, frame, bundle, reference, days=[d[1]])
    per_day(tmp_path / "b", cfg, frame, bundle, reference, days=[d[0]])
    with pytest.raises(cli.OrderError, match="not the next day"):
        per_day(tmp_path / "b", cfg, frame, bundle, reference, days=[d[2]])
    with pytest.raises(cli.OrderError, match="outside the run"):
        per_day(tmp_path / "b", cfg, frame, bundle, reference, days=[d[-1] + pd.Timedelta(days=1)])


def test_rerun_of_a_finished_day_is_a_noop(tmp_path, frame, bundle, reference):
    cfg = cfg_for(frame)
    d = days_of(cfg)
    per_day(tmp_path / "c", cfg, frame, bundle, reference, days=d[:2])
    s = Store(tmp_path / "c" / "replay.duckdb")
    before = s.scores()[COMPARE]
    s.close()
    state_before = (tmp_path / "c" / cli.STATE_FILE).read_bytes()
    res = per_day(tmp_path / "c", cfg, frame, bundle, reference, days=[d[0], d[1]])
    assert [r["status"] for r in res] == ["already_done", "already_done"]
    s = Store(tmp_path / "c" / "replay.duckdb")
    pd.testing.assert_frame_equal(before, s.scores()[COMPARE], check_exact=True)
    s.close()
    assert (tmp_path / "c" / cli.STATE_FILE).read_bytes() == state_before


def test_state_file_must_match_the_store(tmp_path, frame, bundle, reference):
    cfg = cfg_for(frame)
    d = days_of(cfg)
    per_day(tmp_path / "e", cfg, frame, bundle, reference, days=[d[0]])
    (tmp_path / "e" / cli.STATE_FILE).unlink()
    with pytest.raises(cli.StateError):
        per_day(tmp_path / "e", cfg, frame, bundle, reference, days=[d[1]])
    assert cli.check_day(tmp_path / "e", d[0])["ok"] is False


def test_check_day_and_day_config(tmp_path, frame, bundle, reference):
    cfg = cfg_for(frame, expected_champion_alerts=5)
    d = days_of(cfg)
    assert cli.day_config(cfg, d[0]).expected_champion_alerts is None
    assert cli.day_config(cfg, d[-1]).expected_champion_alerts == 5            # S4 on the last day only
    assert cli.day_config(cfg, d[0]).end == str(d[0] + pd.Timedelta(days=1, seconds=-1))
    per_day(tmp_path / "f", cfg_for(frame), frame, bundle, reference, days=[d[0]])
    assert cli.check_day(tmp_path / "f", d[0])["ok"] is True
    assert cli.check_day(tmp_path / "f", d[1])["ok"] is False
    assert cli.day_jobs([(d[0], "a", None), (d[1], "b", None)], d[1]) == [(d[1], "b", None)]


def test_prereg_pinned_hash(tmp_path):
    assert cli.check_prereg(use_git=False)["prereg_sha256"] == cli.PREREG_SHA256[:12]
    changed = tmp_path / "p.json"
    changed.write_bytes(cli.prereg.PREREG_PATH.read_bytes() + b" ")
    with pytest.raises(cli.prereg.PreregError, match="pinned"):
        cli.check_prereg(changed, use_git=False)
    assert cli.guard("2020-07-01", "2020-09-30 23:59:59") is None


def test_pinned_hash_equals_origin_main():
    if not cli.git_available():
        pytest.skip("no git repository")
    import subprocess
    if subprocess.run(["git", "rev-parse", "--verify", "--quiet", "origin/main"], cwd=cli.PROJECT_ROOT,
                      capture_output=True, timeout=60).returncode != 0:
        pytest.skip("origin/main is not fetched here")
    r = subprocess.run(["git", "show", f"origin/main:{cli.prereg.PREREG_GIT_PATH}"], cwd=cli.PROJECT_ROOT,
                       capture_output=True, timeout=60)
    assert r.returncode == 0 and cli.prereg.sha256_lf(r.stdout) == cli.PREREG_SHA256


def test_plain_run_folders_are_refused_and_peak_memory_is_measured():
    with pytest.raises(SystemExit, match="plain run"):
        cli.cmd_run_day(type("A", (), {"out": "primary-batch", "run": "primary", "date": "2020-10-01",
                                       "champion_only": False})())
    peak = cli.peak_rss_mib()
    assert peak is not None and peak > 10
