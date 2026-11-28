"""Retraining and promotion jobs for the replay (Phase 8, item 7), plus the worse-model drill.

make_jobs() returns the scheduled jobs of one pre-registered run: at each decision date
the current challenger is judged first ("1-decision"), then at each retraining date a new
challenger is trained ("2-retrain") on the labels released by then and starts scoring in
shadow. A challenger's alerts never reach the queue. If it is promoted, the replay's
registry switches the champion (models/F is never touched).
"""

from pathlib import Path

import pandas as pd

from src.api.bundle import load_bundle
from src.monitoring.psi import build_reference
from src.replay.promotion import paired_rule, parity_gate
from src.replay.retrain import GateError, export_bundle, threshold_gate, train_challenger
from src.replay.scoring import score_batch


def shadow_rows(replay, since, now) -> pd.DataFrame:
    """Both roles on the same transactions with released labels: [since, now - delay)."""
    cut = pd.Timestamp(now) - replay.cfg.label_delay
    s = replay.store
    champ = s.scores("champion")
    chall = s.scores("challenger")
    champ = champ[champ["status"] != "unscored"]
    both = champ[["trans_num", "card_key", "trans_ts", "alert"]].merge(
        chall[["trans_num", "alert"]], on="trans_num", suffixes=("_champion", "_challenger"), validate="1:1")
    ts = pd.to_datetime(both["trans_ts"])
    both = both[(ts >= pd.Timestamp(since)) & (ts < cut)]
    labels = s.labels_as_of(now)
    both = both.merge(labels[["trans_num", "is_fraud"]], on="trans_num", how="inner", validate="1:1")
    extra = replay.frame[["trans_num", "amt", "gender"]]
    return both.merge(extra, on="trans_num", how="left", validate="1:1")


def retrain_job(out_root: Path, k: int, weak_drill_days=None, params=None):
    """params=None: F's stored parameters (the pre-registered recipe); tests may pass small ones."""
    def job(replay, now):
        cfg = replay.cfg
        try:
            t = train_challenger(replay.frame, now, cfg.label_delay_days, k, cfg.retraining.window_days,
                                 cfg.retraining.gap_days, weak_drill_days, params)
            path = export_bundle(t, out_root, "F_challenger" + ("_weak" if weak_drill_days else ""))
            bundle = load_bundle(path)
            threshold_gate(bundle, t.w_scores, k)
        except GateError as exc:   # S6 for this challenger: recorded, never shadowed or promoted
            replay.store.write_promotion(now, None, replay.champion.bundle_id, False,
                                         {"retrain_gate_failed": str(exc)})
            return
        replay.challenger, replay.challenger_since = bundle, pd.Timestamp(now)
        replay.bundles[bundle.bundle_id] = bundle
        replay.references[bundle.bundle_id] = build_reference(
            t.w_scores, t.w_features, {"bundle_id": bundle.bundle_id, "period": "W", **t.info["windows"]})
        replay.store.register_model(bundle.bundle_id, "challenger", now, "scheduled retraining")
    return job


def decision_job(snapshot):
    def job(replay, now):
        cfg, store = replay.cfg, replay.store
        ch = replay.challenger
        if ch is None:
            store.write_promotion(now, None, replay.champion.bundle_id, False, {"reason": "no challenger"})
            return
        details = {"since": str(replay.challenger_since)}
        try:
            shadow = shadow_rows(replay, replay.challenger_since, now)
            days = (pd.Timestamp(now) - cfg.label_delay - replay.challenger_since).total_seconds() / 86400
            ts = pd.to_datetime(replay.frame["trans_ts"])
            mask = ((ts >= replay.challenger_since) & (ts < pd.Timestamp(now) - cfg.label_delay)).to_numpy()
            details["parity"] = parity_gate(ch, replay.frame, mask, snapshot, cfg.promotion.parity_rows,
                                            cfg.promotion.seed)
            details["rule"] = paired_rule(shadow, days, cfg.promotion, cfg.capacity_per_day)
            promote = details["rule"]["promote"]
        except GateError as exc:
            details["gate_failed"] = str(exc)
            promote = False
        store.write_promotion(now, ch.bundle_id, replay.champion.bundle_id, promote, details)
        if promote:
            store.register_model(replay.champion.bundle_id, "previous", now, "kept for rollback")
            replay.champion = ch
            store.register_model(ch.bundle_id, "champion", now, "promoted by the pre-registered rule")
        replay.challenger, replay.challenger_since = None, None
    return job


def make_jobs(cfg, out_root: Path, snapshot) -> list[tuple]:
    jobs = [(pd.Timestamp(d), "1-decision", decision_job(snapshot)) for d in cfg.decision_dates]
    jobs += [(pd.Timestamp(d), "2-retrain", retrain_job(out_root, cfg.retraining.k)) for d in cfg.retraining.dates]
    return jobs


def worse_model_drill(frame: pd.DataFrame, retrain_at, decide_at, cfg, out_root: Path, champion_alerts: pd.Series):
    """Train the weakened challenger and apply the promotion rule offline on the same shadow rows.

    champion_alerts: the champion's alerts indexed like `frame`, for the shadow window.
    Returns the rule's decision; it must be "not promoted" (stop condition S8).
    """
    t = train_challenger(frame, retrain_at, cfg.label_delay_days, cfg.retraining.k, cfg.retraining.window_days,
                         cfg.retraining.gap_days, weak_drill_days=cfg.retraining.weak_drill_days)
    bundle = load_bundle(export_bundle(t, out_root, "F_challenger_weak"))
    threshold_gate(bundle, t.w_scores, cfg.retraining.k)
    ts = pd.to_datetime(frame["trans_ts"])
    cut = pd.Timestamp(decide_at) - cfg.label_delay
    mask = ((ts >= pd.Timestamp(retrain_at)) & (ts < cut)).to_numpy()
    hist = frame[ts < cut].drop(columns=["is_fraud", "gender", "merch_lat", "merch_long"], errors="ignore")
    sub = mask[(ts < cut).to_numpy()]
    s = score_batch(bundle, hist, sub)
    rows = frame.loc[s.index, ["card_key", "amt", "gender", "is_fraud"]].copy()
    rows["alert_challenger"] = s["alert"].to_numpy()
    rows["alert_champion"] = champion_alerts.loc[s.index].to_numpy()
    days = (cut - pd.Timestamp(retrain_at)).total_seconds() / 86400
    decision = paired_rule(rows, days, cfg.promotion, cfg.capacity_per_day)
    decision["bundle_id"] = bundle.bundle_id
    return decision
