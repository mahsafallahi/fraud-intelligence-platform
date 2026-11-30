"""Replay engine on the synthetic snapshot: batch = serving path, resume, labels, fail-open."""

import json

import duckdb
import numpy as np
import pandas as pd
import pytest

from src.api.bundle import load_bundle
from src.api.history import SnapshotStore
from src.monitoring.psi import build_reference
from src.models.features import FINAL_COLUMNS, build_features
from src.replay.clock import SimClock
from src.replay.config import Config
from src.replay.engine import Replay, ScorerUnavailable, StopCondition
from src.replay.events import day_events
from src.replay.scoring import score_one
from src.replay.store import LabelLeak, Store, open_read_only
from tests.conftest import BUNDLE_DIR

COMPARE = ["trans_num", "role", "bundle_id", "status", "raw_score", "probability_raw",
           "probability_calibrated", "alert", "reasons", *FINAL_COLUMNS]


@pytest.fixture(scope="module")
def bundle():
    return load_bundle(BUNDLE_DIR)


@pytest.fixture(scope="module")
def frame(replay_synthetic):
    """The synthetic snapshot (own copy) as a model frame + merchant coordinates + made-up labels."""
    path, txns = replay_synthetic
    with duckdb.connect(str(path), read_only=True) as con:
        hist = con.execute("""select h.card_key, h.trans_ts, h.amt, h.category, h.channel, c.birth_year,
                                     c.city_pop, c.median_household_income, c.has_income, h.distance_km,
                                     h.is_public_holiday_in_state, h.is_nationwide_public_holiday,
                                     h.is_bank_holiday
                              from card_history h join cards c using (card_key)""").df()
    t = txns.copy()
    f = hist.merge(t[["card_key", "trans_ts", "amt", "merch_lat", "merch_long"]],
                   on=["card_key", "trans_ts", "amt"], how="inner", validate="1:1")
    f = f.sort_values(["trans_ts", "card_key", "amt"], ignore_index=True)
    f["trans_num"] = [f"s{i:04d}" for i in range(len(f))]
    f["is_fraud"] = (np.arange(len(f)) % 7 == 3).astype("int64")
    f["gender"] = "F"
    return f


@pytest.fixture(scope="module")
def reference(frame, bundle):
    feats = build_features(frame.drop(columns=["merch_lat", "merch_long", "is_fraud", "gender"]))
    return build_reference(bundle.booster.predict(feats[bundle.columns]), feats, {"bundle_id": bundle.bundle_id})


def cfg_for(frame, **kw):
    start = frame["trans_ts"].min().normalize()
    end = frame["trans_ts"].max().normalize() + pd.Timedelta(days=1, seconds=-1)
    return Config().with_window(start, end, label_delay_days=kw.pop("delay", 2), **kw)


def run(tmp_path, name, frame, bundle, reference, replay_synthetic, speed="batch", **kw):
    store = Store(tmp_path / name / "replay.duckdb")
    snap = SnapshotStore(replay_synthetic[0]) if speed != "batch" or kw.get("api") else None
    r = Replay(cfg=kw.pop("cfg", cfg_for(frame)), frame=frame, champion=bundle, store=store,
               references={bundle.bundle_id: reference}, speed=speed, snapshot=snap,
               sleep=lambda s: None, **kw)
    r.run()
    return r, store, snap


def test_batch_equals_serving_path_exactly(tmp_path, frame, bundle, reference, replay_synthetic):
    _, a, _ = run(tmp_path, "batch", frame, bundle, reference, replay_synthetic, "batch")
    _, b, snap = run(tmp_path, "demo", frame, bundle, reference, replay_synthetic, "demo")
    sa, sb = a.scores()[COMPARE], b.scores()[COMPARE]
    assert len(sa) == len(frame)
    pd.testing.assert_frame_equal(sa, sb, check_exact=True)
    snap.close()


def test_alert_is_the_frozen_threshold_rule(tmp_path, frame, bundle, reference, replay_synthetic):
    _, s, _ = run(tmp_path, "rule", frame, bundle, reference, replay_synthetic)
    sc = s.scores()
    assert (sc["alert"] == (sc["probability_raw"] >= 0.2940968658100669)).all()


def test_expected_alert_count_is_enforced(tmp_path, frame, bundle, reference, replay_synthetic):
    with pytest.raises(StopCondition, match="S4"):
        run(tmp_path, "s4", frame, bundle, reference, replay_synthetic,
            cfg=cfg_for(frame, expected_champion_alerts=10_000))


def test_expected_count_applies_to_the_preregistered_champion_only(tmp_path, frame, bundle, reference,
                                                                   replay_synthetic):
    """After a promotion the champion rows mix two bundles; S4 counts F's quarter only."""
    r, s, _ = run(tmp_path, "s4b", frame, bundle, reference, replay_synthetic)
    n = int(s.scores()["alert"].sum())
    r.cfg = r.cfg.__class__(**{**r.cfg.__dict__, "expected_champion_alerts": n + 1})
    with pytest.raises(StopCondition, match="S4"):
        r.check_champion_alerts()                     # F only: the count is checked
    s.con.execute("update scores set bundle_id = 'other' where trans_num = (select min(trans_num) from scores)")
    r.bundles["other"] = bundle
    r.check_champion_alerts()                         # after a promotion: not checked, rows still are


def test_drift_after_a_promotion_uses_the_rows_and_reference_of_the_model_that_scored_them(
        tmp_path, frame, bundle, reference, replay_synthetic):
    """Round-2 bug: after a promotion at 00:00 the monitoring of the previous day compared the
    old champion's scores with the new champion's reference."""
    from src.monitoring.daily import monitor_day
    _, s, _ = run(tmp_path, "promo", frame, bundle, reference, replay_synthetic)
    days = sorted(pd.to_datetime(frame["trans_ts"]).dt.normalize().unique())
    switch = pd.Timestamp(days[-2])
    s.con.execute("update scores set bundle_id = 'new' where day >= ?", [switch.date()])
    shifted = json.loads(json.dumps(reference))
    shifted["variables"]["score"]["shares"] = list(reversed(shifted["variables"]["score"]["shares"]))
    refs = {bundle.bundle_id: reference, "new": shifted}
    cfg = cfg_for(frame)
    before, _ = monitor_day(s, switch - pd.Timedelta(days=1), refs, cfg, days[0])
    plain, _ = monitor_day(s, switch - pd.Timedelta(days=1), {bundle.bundle_id: reference}, cfg, days[0])
    assert before["psi_bundle"] == bundle.bundle_id and before["score_psi_daily"] == plain["score_psi_daily"]
    after, _ = monitor_day(s, switch, refs, cfg, days[0])
    assert after["psi_bundle"] == "new" and after["score_psi_7d"] is None   # restarts after the switch
    with pytest.raises(KeyError, match="no PSI reference"):
        monitor_day(s, switch, {bundle.bundle_id: reference}, cfg, days[0])


def test_jobs_take_effect_at_their_time_in_batch_as_in_the_serving_path(tmp_path, frame, bundle, reference,
                                                                         replay_synthetic):
    """Round-2 bug: in batch speed a job at 00:00 took effect only the next day."""
    days = sorted(pd.to_datetime(frame["trans_ts"]).dt.normalize().unique())
    at_midnight = pd.Timestamp(days[2])
    day3 = frame[pd.to_datetime(frame["trans_ts"]).dt.normalize() == pd.Timestamp(days[3])]
    mid_day = pd.Timestamp(day3["trans_ts"].sort_values().iloc[len(day3) // 2])

    def add_shadow(replay, now):            # the same model in shadow, from midnight
        replay.challengers["C1"] = (bundle, now)

    def drop_shadow(replay, now):           # removed in the middle of a day
        del replay.challengers["C1"]

    jobs = [(at_midnight, "2-retrain-C1", add_shadow), (mid_day, "1-decision-C1", drop_shadow)]
    stores = {}
    for speed in ("batch", "demo"):
        _, s, snap = run(tmp_path, f"jobs-{speed}", frame, bundle, reference, replay_synthetic, speed,
                         jobs=list(jobs))
        stores[speed] = s.scores("challenger-C1")[COMPARE]
        if snap is not None:
            snap.close()
    ch = stores["batch"]
    t = pd.to_datetime(s.scores("challenger-C1")["trans_ts"])
    assert t.min() >= at_midnight and (t.dt.normalize() == at_midnight).any()   # same day as the job
    assert (t < mid_day).all()                                                  # stopped mid-day
    pd.testing.assert_frame_equal(ch, stores["demo"], check_exact=True)


def test_wrong_champion_is_refused(tmp_path, frame, bundle, reference):
    with pytest.raises(StopCondition, match="pre-registration"):
        Replay(cfg=Config(champion_threshold=0.5), frame=frame, champion=bundle,
               store=Store(tmp_path / "x.duckdb"), references={})


def test_resume_after_a_stop_gives_the_same_rows(tmp_path, frame, bundle, reference, replay_synthetic):
    _, full, _ = run(tmp_path, "full", frame, bundle, reference, replay_synthetic)
    days = sorted(pd.to_datetime(frame["trans_ts"]).dt.normalize().unique())
    stop_at = pd.Timestamp(days[len(days) // 2]) + pd.Timedelta(hours=12)

    def crash(replay, now):
        raise KeyboardInterrupt("stopped")

    store = Store(tmp_path / "resumed" / "replay.duckdb")
    r = Replay(cfg=cfg_for(frame), frame=frame, champion=bundle, store=store,
               references={bundle.bundle_id: reference}, jobs=[(stop_at, "crash", crash)])
    with pytest.raises(KeyboardInterrupt):
        r.run()
    finished = store.get_state("last_finished_day")
    assert pd.Timestamp(finished) < stop_at
    Replay(cfg=cfg_for(frame), frame=frame, champion=bundle, store=store,
           references={bundle.bundle_id: reference}).run()
    pd.testing.assert_frame_equal(full.scores()[COMPARE], store.scores()[COMPARE], check_exact=True)
    assert len(full.monitoring()) == len(store.monitoring())


def test_labels_are_never_visible_before_release(tmp_path, frame, bundle, reference, replay_synthetic):
    _, s, _ = run(tmp_path, "labels", frame, bundle, reference, replay_synthetic)
    t0 = frame["trans_ts"].min()
    assert len(s.labels_as_of(t0 + pd.Timedelta(days=2) - pd.Timedelta(seconds=1))) == 0
    got = s.labels_as_of(t0 + pd.Timedelta(days=2))
    assert len(got) >= 1 and (pd.to_datetime(got["release_ts"]) <= t0 + pd.Timedelta(days=2)).all()
    later = s.labels_as_of(frame["trans_ts"].max() + pd.Timedelta(days=30))
    assert len(later) == len(frame)


def test_label_leak_is_detected(tmp_path):
    s = Store(tmp_path / "leak.duckdb")
    s.write_labels(pd.DataFrame({"trans_num": ["a"], "trans_ts": [pd.Timestamp("2020-10-01")],
                                 "is_fraud": [1]}), pd.Timedelta(days=14))
    original = s.con.execute

    def tampered(q, *args):
        if q.startswith("select * from labels where release_ts"):
            q = "select * from labels where ? is not null"  # a query that forgets the release filter
        return original(q, *args)

    s.con = type("C", (), {"execute": staticmethod(tampered)})()
    with pytest.raises(LabelLeak):
        s.labels_as_of(pd.Timestamp("2020-10-02"))


def test_monitoring_uses_only_released_labels(tmp_path, frame, bundle, reference, replay_synthetic):
    _, s, _ = run(tmp_path, "mon", frame, bundle, reference, replay_synthetic)
    for row in s.monitoring().itertuples():
        m = json.loads(row.metrics)
        as_of = pd.Timestamp(m["as_of"])
        if "observed" in m:
            released = s.labels_as_of(as_of)
            assert m["observed"] <= int(released["is_fraud"].sum())


class FlakyApi:
    """Answers like the serving path, except while `down` is true."""

    def __init__(self, bundle, snap):
        self.bundle, self.snap, self.down = bundle, snap, False
        self.calls = 0

    def __call__(self, req):
        self.calls += 1
        if self.down:
            raise ScorerUnavailable("ConnectionError")
        res, _ = score_one(self.bundle, self.snap, **req)
        return res


def test_outage_inside_one_day_is_scored_late_not_left_unscored(tmp_path, frame, bundle, reference,
                                                                 replay_synthetic):
    """Round-2 bug: when the outage started and ended on the same day, the late score and the
    `unscored` row were in one write and the `unscored` row was kept."""
    snap = SnapshotStore(replay_synthetic[0])
    api = FlakyApi(bundle, snap)
    day = frame.groupby(pd.to_datetime(frame["trans_ts"]).dt.normalize()).size().idxmax()
    rows = frame[pd.to_datetime(frame["trans_ts"]).dt.normalize() == day].sort_values("trans_ts")
    down_at, up_at = pd.Timestamp(rows["trans_ts"].iloc[1]), pd.Timestamp(rows["trans_ts"].iloc[-1])

    def go_down(replay, now):
        api.down = True

    def come_back(replay, now):
        api.down = False

    store = Store(tmp_path / "intraday" / "replay.duckdb")
    Replay(cfg=cfg_for(frame), frame=frame, champion=bundle, store=store, references={bundle.bundle_id: reference},
           speed="demo", snapshot=snap, api=api, sleep=lambda s: None,
           jobs=[(down_at, "down", go_down), (up_at, "up", come_back)]).run()
    sc = store.scores()
    snap.close()
    late = sc[sc["status"] == "scored_late"]
    assert len(sc) == len(frame) and (sc["status"] == "unscored").sum() == 0
    assert len(late) == ((frame["trans_ts"] >= down_at) & (frame["trans_ts"] < up_at)).sum() > 0


def test_fail_open_and_backlog_scored_after_recovery(tmp_path, frame, bundle, reference, replay_synthetic):
    snap = SnapshotStore(replay_synthetic[0])
    api = FlakyApi(bundle, snap)
    days = sorted(pd.to_datetime(frame["trans_ts"]).dt.normalize().unique())
    down_at, up_at = pd.Timestamp(days[2]), pd.Timestamp(days[4])

    def go_down(replay, now):
        api.down = True

    def come_back(replay, now):
        api.down = False

    store = Store(tmp_path / "http" / "replay.duckdb")
    r = Replay(cfg=cfg_for(frame), frame=frame, champion=bundle, store=store,
               references={bundle.bundle_id: reference}, speed="demo", snapshot=snap, api=api,
               sleep=lambda s: None, jobs=[(down_at, "down", go_down), (up_at, "up", come_back)])
    r.run()
    sc = store.scores()
    assert len(sc) == len(frame)                                   # nothing lost
    assert (sc["status"] == "unscored").sum() == 0                 # backlog drained
    late = sc[sc["status"] == "scored_late"]
    expected_late = ((frame["trans_ts"] >= down_at) & (frame["trans_ts"] < up_at)).sum()
    assert len(late) == expected_late > 0
    assert (pd.to_datetime(late["scored_at"]) >= up_at).all()
    _, ref_store, s2 = run(tmp_path, "ref", frame, bundle, reference, replay_synthetic, "demo")
    a = sc.set_index("trans_num")[["raw_score", "alert", "reasons"]].sort_index()
    b = ref_store.scores().set_index("trans_num")[["raw_score", "alert", "reasons"]].sort_index()
    pd.testing.assert_frame_equal(a, b)                            # late scores = normal scores
    snap.close()
    s2.close()


def test_dashboard_connection_cannot_write(tmp_path, frame, bundle, reference, replay_synthetic):
    _, s, _ = run(tmp_path, "ro", frame, bundle, reference, replay_synthetic)
    s.close()
    con = open_read_only(tmp_path / "ro" / "replay.duckdb")
    with pytest.raises(duckdb.Error):
        con.execute("delete from scores")
    con.close()


def test_day_events_order():
    day = pd.Timestamp("2020-10-15")
    tx = pd.DataFrame({"trans_num": ["b", "a"], "trans_ts": [day, day + pd.Timedelta(minutes=1)]})
    ev = day_events(day, tx, [(day, "retrain", None)], monitor_previous=True)
    assert [e.kind for e in ev] == ["job", "transaction", "transaction", "monitoring"]
    assert [e.key for e in ev if e.kind == "transaction"] == ["b", "a"]
    with pytest.raises(ValueError, match="not on"):
        day_events(day, tx.assign(trans_ts=day - pd.Timedelta(seconds=1)), [], False)


def test_clock_speeds():
    waits = []
    c = SimClock("2020-10-01", "live", sleep=waits.append)
    c.advance_to("2020-10-01 00:00:10")
    d = SimClock("2020-10-01", "demo", seconds_per_day=86.4, sleep=waits.append)
    d.advance_to("2020-10-01 01:00:00")
    b = SimClock("2020-10-01", "batch", sleep=waits.append)
    b.advance_to("2020-10-05")
    assert waits == [10.0, pytest.approx(3.6)]
    with pytest.raises(ValueError):
        b.advance_to("2020-10-01")


def test_resume_is_refused_after_a_scheduled_job(tmp_path, frame, bundle, reference):
    days = sorted(pd.to_datetime(frame["trans_ts"]).dt.normalize().unique())
    job_at = pd.Timestamp(days[1])
    store = Store(tmp_path / "jobs" / "replay.duckdb")
    store.set_state("last_finished_day", str(pd.Timestamp(days[2]).date()))
    r = Replay(cfg=cfg_for(frame), frame=frame, champion=bundle, store=store,
               references={bundle.bundle_id: reference}, jobs=[(job_at, "2-retrain-C1", lambda rp, now: None)])
    with pytest.raises(StopCondition, match="cannot resume"):
        r.run()


def test_reset_empties_every_table_including_the_registry(tmp_path, frame, bundle, reference, replay_synthetic):
    _, s, _ = run(tmp_path, "reset", frame, bundle, reference, replay_synthetic)
    s.write_promotion("2020-10-02", "x", bundle.bundle_id, False, {"note": "earlier run"})
    s.reset()
    for table in ("scores", "labels", "monitoring_daily", "alarms", "models", "promotions", "replay_state"):
        assert s.con.execute(f"select count(*) from {table}").fetchone()[0] == 0, table
