"""Phase 9 D7: does the delayed-recall alarm A5 catch the red-team attacks? (exploratory, post hoc)

    .venv/Scripts/python.exe scripts/a5_attack_replay.py                  # all scenarios, 14 and 30 days

Pre-registered in docs/phase9_a5_preregistration.md / src/replay/a5_preregistration.json. The
script refuses to run unless that JSON has the pinned SHA-256 below, is committed and equals
origin/main, and the Phase 8 pre-registration it inherits is pushed and has the recorded hash.

Per scenario (control, R1, R2a, R2b, R3, R4) and label delay (14 primary, 30 sensitivity): the
replay engine with champion F only (no retraining, no promotion), frozen threshold, original
timestamps, the Phase 8 alarms unchanged. Attacks: the Phase 8 transforms on all 936 test
fraud transactions, derived columns rebuilt by the serving resolver in a snapshot copy
(src/redteam/snapshot.py), features rebuilt by the replay's batch path. Identity test first.
Speed proof per attack: every row of the 94 target cards is also scored through the serving path
(score_one on the attacked copy) and must equal the batch replay exactly; every other row must
equal the Phase 8 champion replay store. Run files: data/replay/a5-<scenario>-<delay>d/ and
data/replay/a5_results.json (git-ignored). Prints only after every run has finished.
"""

import argparse
import importlib.util
import json
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import duckdb  # noqa: E402
import pandas as pd  # noqa: E402

from src.api.bundle import load_bundle  # noqa: E402
from src.api.history import SnapshotStore  # noqa: E402
from src.models.split import TEST, TRAIN, assign_split  # noqa: E402
from src.redteam import attacks  # noqa: E402
from src.redteam.run import score_attacked  # noqa: E402
from src.replay import prereg  # noqa: E402
from src.replay.config import from_prereg  # noqa: E402
from src.replay.data import SERVING_DB, model_frame  # noqa: E402
from src.replay.engine import Replay  # noqa: E402
from src.replay.scoring import score_one  # noqa: E402
from src.replay.store import Store  # noqa: E402

A5_PREREG = PROJECT_ROOT / "src" / "replay" / "a5_preregistration.json"
A5_PREREG_GIT = "src/replay/a5_preregistration.json"
A5_PREREG_SHA256 = "37ce5aea560e69647c4a64cd6d214f01fe76adc2030f41cb7c1e94ac99bb6088"
PHASE8_PREREG_SHA256 = "906c53b75765111ff80dd2f13cf71c88f4e7d82ec76a69411d2a5177960f40ca"
BUNDLE_DIR = PROJECT_ROOT / "models" / "F"
REFERENCE = PROJECT_ROOT / "src" / "monitoring" / "reference" / "F_validation_psi.json"
CHAMPION_STORE = PROJECT_ROOT / "data" / "replay" / "primary-batch-champion" / "replay.duckdb"
OUT = PROJECT_ROOT / "data" / "replay"
WORK = OUT / "a5-snapshots"
DELAY_RUN = {14: "primary", 30: "sensitivity"}
SCENARIOS = ("control", *attacks.ATTACKS)
ALARMS = ("A1", "A3", "A4", "A5")
CARD_COLUMNS = ["gender", "birth_year", "city_pop", "median_household_income", "has_income"]
DERIVED = ["channel", "distance_km", "is_public_holiday_in_state", "is_nationwide_public_holiday", "is_bank_holiday"]
SCORE_COLUMNS = ["raw_score", "probability_raw", "probability_calibrated", "alert"]


class A5PreregError(RuntimeError):
    pass


def check_prereg(git=prereg._git) -> dict:
    """Refuse unless both pre-registrations are pinned, committed and pushed (stop before any test row)."""
    local = prereg.sha256_lf(A5_PREREG.read_bytes()) if A5_PREREG.is_file() else None
    if local != A5_PREREG_SHA256:
        raise A5PreregError(f"a5 pre-registration hash {str(local)[:12]} differs from the pinned {A5_PREREG_SHA256[:12]}")
    prereg.require_pushed(A5_PREREG, git=git, git_path=A5_PREREG_GIT)
    p8 = prereg.require_pushed(git=git)
    if p8 != PHASE8_PREREG_SHA256:
        raise A5PreregError("the Phase 8 pre-registration changed since D7 was pre-registered")
    a5 = json.loads(A5_PREREG.read_text(encoding="utf-8"))
    if a5["inherits"]["sha256_lf"] != p8:
        raise A5PreregError("a5 pre-registration does not name the pushed Phase 8 file")
    return a5


def load_redteam_runner():
    """identity_check / champion_scores from scripts/redteam_run.py (Phase 8), reused unchanged."""
    spec = importlib.util.spec_from_file_location("redteam_run", PROJECT_ROOT / "scripts" / "redteam_run.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def identity(base: pd.DataFrame, champ: pd.DataFrame, columns) -> dict:
    """Phase 8 identity test on this run's copy: unchanged rows re-inserted -> copy equals the snapshot,
    scores equal the champion replay (the logic of scripts/redteam_run.identity_check, on WORK)."""
    from src.redteam.snapshot import history_difference
    diff = history_difference(SERVING_DB, WORK / "identity" / "serving.duckdb")
    b = base.set_index("trans_num")
    c = champ.loc[b.index]
    mism = {k: int((b[k].astype(str) != c[k].astype(str)).sum()) for k in columns}
    return {"rows": len(b), "copy_rows_differing_from_snapshot": diff, "score_mismatches": mism,
            "pass": bool(diff == 0 and not any(mism.values()))}


def attacked_frame(frame: pd.DataFrame, targets, attacked: pd.DataFrame, snapshot: Path) -> pd.DataFrame:
    """The model frame with the target rows replaced by the attacked rows. Card columns come from the
    original row; the derived columns from the attacked snapshot copy (the serving resolver's SQL)."""
    orig = frame[targets].set_index("trans_num")
    with duckdb.connect(str(snapshot), read_only=True) as con:
        con.register("att", attacked[["card_key", "trans_ts", "amt"]])
        derived = con.execute(f"""select a.card_key, cast(a.trans_ts as timestamp) as trans_ts, a.amt,
                                         {', '.join('h.' + c for c in DERIVED)}
                                  from att a join card_history h on h.card_key = a.card_key
                                  and h.trans_ts = cast(a.trans_ts as timestamp) and h.amt = a.amt""").df()
    if len(derived) != len(attacked):
        raise RuntimeError(f"{len(derived)} snapshot rows for {len(attacked)} attacked rows")
    new = attacked[["trans_num", "origin", "card_key", "trans_ts", "amt", "category", "merch_lat", "merch_long"]].copy()
    new["trans_ts"] = pd.to_datetime(new["trans_ts"])
    derived["trans_ts"] = pd.to_datetime(derived["trans_ts"])
    new = new.merge(derived, on=["card_key", "trans_ts", "amt"], how="left", validate="one_to_one")
    for c in CARD_COLUMNS:
        new[c] = new["origin"].map(orig[c])
    new["is_fraud"] = 1
    new = new.drop(columns="origin")[frame.columns]
    for c in frame.columns:
        if c != "category":
            new[c] = new[c].astype(frame[c].dtype)
    new["category"] = pd.Categorical(new["category"], categories=frame["category"].cat.categories) \
        if isinstance(frame["category"].dtype, pd.CategoricalDtype) else new["category"]
    out = pd.concat([frame[~targets], new], ignore_index=True)
    return out.sort_values(["trans_ts", "trans_num"], kind="stable", ignore_index=True)


def replay(sframe, bundle, reference, p8, delay: int, scenario: str) -> Store:
    run = DELAY_RUN[delay]
    base = from_prereg(p8, run)
    cfg = base.with_window(base.start, base.end, expected_champion_alerts=base.expected_champion_alerts
                           if scenario == "control" else None, run=f"a5-{scenario}-{delay}d",
                           decision_dates=(), equality_days=())
    assert cfg.label_delay_days == delay and not cfg.decision_dates
    store = Store(OUT / f"a5-{scenario}-{delay}d" / "replay.duckdb")
    store.reset()
    Replay(cfg=cfg, frame=sframe, champion=bundle, store=store, references={bundle.bundle_id: reference},
           speed="batch", jobs=[]).run(resume=False)
    return store


def speed_proof(store: Store, sframe, target_cards, snapshot: Path, bundle, champ: pd.DataFrame) -> dict:
    """Batch replay vs the serving path on every row of the target cards; other rows vs the Phase 8 store."""
    s = store.scores("champion").set_index("trans_num")
    window = sframe[sframe["trans_ts"] >= pd.Timestamp("2020-10-01")]
    on_cards = window[window["card_key"].isin(target_cards)]
    snap = SnapshotStore(snapshot)
    rows = []
    try:
        for r in on_cards.itertuples(index=False):
            res, _ = score_one(bundle, snap, card_key=r.card_key, trans_ts=pd.Timestamp(r.trans_ts).to_pydatetime(),
                               amt=r.amt, category=r.category, merch_lat=r.merch_lat, merch_long=r.merch_long)
            rows.append({"trans_num": r.trans_num} | {k: res[k] for k in SCORE_COLUMNS})
    finally:
        snap.close()
    serving = pd.DataFrame(rows).set_index("trans_num")
    b = s.loc[serving.index]
    card_mism = {k: int((b[k].astype(str) != serving[k].astype(str)).sum()) for k in SCORE_COLUMNS}
    others = s.drop(index=serving.index)
    c = champ.loc[others.index]
    other_mism = {k: int((others[k].astype(str) != c[k].astype(str)).sum()) for k in SCORE_COLUMNS}
    return {"target_card_rows": int(len(serving)), "target_card_mismatches": card_mism,
            "other_rows": int(len(others)), "other_mismatches_vs_phase8_store": other_mism,
            "pass": not any(card_mism.values()) and not any(other_mism.values())}


def outcomes(store: Store, sframe: pd.DataFrame) -> dict:
    al = store.alarms()
    al = al[(al["level"] == "alarm") & al["alarm"].isin(ALARMS)]
    first = {a: (str(pd.Timestamp(al.loc[al["alarm"] == a, "day"].min()).date()) if (al["alarm"] == a).any() else None)
             for a in ALARMS}
    s = store.scores("champion")[["trans_num", "trans_ts", "alert"]]
    m = s.merge(sframe[["trans_num", "is_fraud", "amt"]], on="trans_num", how="left", validate="one_to_one")
    m["trans_ts"] = pd.to_datetime(m["trans_ts"])
    missed = m[(m["is_fraud"] == 1) & ~m["alert"].astype(bool)]
    start = pd.Timestamp("2020-10-01")
    out = {"fires": {a: first[a] is not None for a in ALARMS}, "first_day": first,
           "alarm_days": {a: int((al["alarm"] == a).sum()) for a in ALARMS},
           "champion_alerts": int(m["alert"].sum()), "fraud_rows": int((m["is_fraud"] == 1).sum())}
    if first["A5"]:
        raised = pd.Timestamp(first["A5"]) + pd.Timedelta(days=1, minutes=5)
        out["days_to_first_A5"] = int((raised.normalize() - start).days)
        out["dollars_lost_before_A5"] = round(float(missed.loc[missed["trans_ts"] < raised, "amt"].sum()), 2)
        mon = store.monitoring()
        row = mon[pd.to_datetime(mon["day"]) == pd.Timestamp(first["A5"])].iloc[0]
        met = json.loads(row["metrics"]) if isinstance(row["metrics"], str) else row["metrics"]
        out["at_first_A5"] = {k: met.get(k) for k in ("labelled_fraud", "recall", "recall_low", "recall_high")}
    else:
        out["days_to_first_A5"] = None
        out["dollars_lost_before_A5"] = None
        out["dollars_lost_whole_quarter_no_A5"] = round(float(missed["amt"].sum()), 2)
    mon = store.monitoring()
    highs = [json.loads(x).get("recall_high") if isinstance(x, str) else x.get("recall_high") for x in mon["metrics"]]
    highs = [h for h in highs if h is not None]
    out["min_recall_upper_bound"] = round(min(highs), 4) if highs else None
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--scenarios", nargs="*", default=list(SCENARIOS), choices=SCENARIOS)
    ap.add_argument("--delays", nargs="*", type=int, default=[14, 30], choices=[14, 30])
    args = ap.parse_args(argv)
    t0 = time.time()
    a5 = check_prereg()
    p8 = prereg.load()
    rt = load_redteam_runner()
    bundle = load_bundle(BUNDLE_DIR)
    reference = json.loads(REFERENCE.read_text(encoding="utf-8"))
    frame = model_frame(until=pd.Timestamp("2021-01-01"))
    frame["trans_ts"] = pd.to_datetime(frame["trans_ts"])
    split = assign_split(frame["trans_ts"])
    low_risk = attacks.low_risk_categories(frame[split == TRAIN])
    raw = frame[attacks.RAW_FIELDS]
    targets = ((split == TEST) & (frame["is_fraud"] == 1)).to_numpy()
    target_cards = set(frame.loc[targets, "card_key"])
    champ = rt.champion_scores()
    results = {"prereg_sha256": A5_PREREG_SHA256, "status": a5["status"], "low_risk_categories": low_risk,
               "targets": int(targets.sum()), "target_cards": len(target_cards), "scenarios": {}}
    base = score_attacked(None, raw, targets, SERVING_DB, WORK, bundle)
    results["identity"] = identity(base, champ, rt.SCORE_COLUMNS)
    if not results["identity"]["pass"]:
        results["stopped"] = "identity test failed: no attack was run"
        args.scenarios = [s for s in args.scenarios if s == "control"]
    for scenario in args.scenarios:
        ts = time.time()
        res = {}
        if scenario == "control":
            sframe, snapshot = frame, SERVING_DB
        else:
            scored = score_attacked(scenario, raw, targets, SERVING_DB, WORK, bundle, low_risk)
            snapshot = WORK / scenario / "serving.duckdb"
            att = attacks.apply(scenario, raw, targets, low_risk, attacks.SEED)
            att = att[att["origin"].isin(set(frame.loc[targets, "trans_num"]))]
            assert len(att) == len(scored)
            sframe = attacked_frame(frame, targets, att, snapshot)
        for delay in args.delays:
            store = replay(sframe, bundle, reference, p8, delay, scenario)
            try:
                if delay == args.delays[0]:
                    res["speed_proof"] = (speed_proof(store, sframe, target_cards, snapshot, bundle, champ)
                                          if scenario != "control" else
                                          {"control_equals_phase8_store": int(
                                              (store.scores("champion").set_index("trans_num")[SCORE_COLUMNS].astype(str)
                                               != champ.loc[store.scores("champion")["trans_num"], SCORE_COLUMNS]
                                               .astype(str).to_numpy()).to_numpy().sum()) == 0})
                res[f"{delay}d"] = outcomes(store, sframe)
            finally:
                store.close()
        res["wall_seconds"] = round(time.time() - ts, 1)
        results["scenarios"][scenario] = res
        (OUT / "a5_results.json").write_text(json.dumps(results, indent=1, default=float) + "\n", encoding="utf-8")
    results["wall_seconds"] = round(time.time() - t0, 1)
    (OUT / "a5_results.json").write_text(json.dumps(results, indent=1, default=float) + "\n", encoding="utf-8")
    print(json.dumps(results, indent=1, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
