"""The daily monitoring job of the replay (Phase 8, item 6).

At 00:05 of day D+1 (simulated) it monitors day D for the current champion:
- score PSI of day D (A2) and of the 7-day window D-6..D (A1, A1w), feature PSI of the
  7-day window (F1, F2). Drift is measured for the model that scored day D, on ITS rows
  only and against ITS reference (fixed in round 2: after a promotion the job used to
  compare the previous champion's scores with the new champion's reference). 7-day values
  need 7 days scored by that model, so they restart 7 days after a promotion;
- workload: alerts per day since the replay start, 7-day mean, FIFO backlog (A3);
- labels released by the as-of time only (Store.labels_as_of): over the trailing
  window of released labels [as_of - delay - 28 d, as_of - delay), O/E calibration (A4)
  and recall with a card-bootstrap interval (A5), once at least `min_label_days` of the
  window lie inside the replay.
"""

import numpy as np
import pandas as pd

from src.monitoring import alarms as alarm_rules
from src.monitoring.psi import F1, F2, SCORE, psi
from src.monitoring.signals import calibration_oe, delayed_recall, workload
from src.replay.events import MONITORING_TIME

MIN_LABEL_DAYS = 7


def monitor_day(store, day, references: dict, cfg, replay_start) -> tuple[dict, list]:
    """references: bundle_id -> PSI reference of every model that may have scored a day."""
    day = pd.Timestamp(day).normalize()
    as_of = day + pd.Timedelta(days=1) + MONITORING_TIME
    start = pd.Timestamp(replay_start).normalize()
    rows = store.scores("champion", first_day=start, last_day=day)
    rows = rows[rows["status"] != "unscored"]
    rows_day = pd.to_datetime(rows["day"])
    m = {"day": str(day.date()), "as_of": str(as_of), "rows_day": int((rows_day == day).sum())}

    today = rows[rows_day == day]
    scored_by = today["bundle_id"].iloc[-1] if len(today) else (rows["bundle_id"].iloc[-1] if len(rows) else None)
    m["psi_bundle"] = scored_by
    own = rows[rows["bundle_id"] == scored_by]
    own_day = pd.to_datetime(own["day"])
    if scored_by is not None and scored_by not in references:
        raise KeyError(f"no PSI reference for bundle {scored_by[:12]}")
    v = references[scored_by]["variables"] if scored_by is not None else None
    today = own[own_day == day]
    m["score_psi_daily"] = psi(v[SCORE], today["probability_raw"]) if len(today) else None
    week = own[own_day >= day - pd.Timedelta(days=6)]
    first_own = own_day.min() if len(own) else day
    have_week = (day - max(start, first_own)).days >= 6
    m["score_psi_7d"] = psi(v[SCORE], week["probability_raw"]) if have_week and len(week) else None
    feats = {}
    if have_week and len(week):
        for col in F1 + F2:
            x = week[col]
            feats[col] = psi(v[col], x) if x.notna().all() else None
    m["feature_psi_7d"] = feats

    days = pd.date_range(start, day, freq="D")
    per_day = rows.groupby(rows_day)["alert"].sum().reindex(days, fill_value=0)
    w = workload(per_day, cfg.capacity_per_day)
    m["alerts"] = int(w["alerts"].iloc[-1])
    m["alerts_7d_mean"] = None if np.isnan(w["alerts_7d_mean"].iloc[-1]) else float(w["alerts_7d_mean"].iloc[-1])
    m["backlog"] = float(w["backlog"].iloc[-1])

    cut = as_of - cfg.label_delay
    lo = cut - pd.Timedelta(days=cfg.alarms.calibration_window_days)
    labels = store.labels_as_of(as_of)
    labelled = rows.merge(labels[["trans_num", "is_fraud"]], on="trans_num", how="inner")
    ts = pd.to_datetime(labelled["trans_ts"])
    labelled = labelled[(ts >= lo) & (ts < cut)]
    m["label_days_in_window"] = max(0.0, (cut - max(lo, start)).total_seconds() / 86400)
    if m["label_days_in_window"] >= MIN_LABEL_DAYS and len(labelled):
        c = calibration_oe(labelled["is_fraud"], labelled["probability_raw"])
        r = delayed_recall(labelled["card_key"], labelled["is_fraud"], labelled["alert"],
                           n_boot=cfg.promotion.n_boot, seed=cfg.promotion.seed)
        m.update({"observed": c["observed"], "expected": c["expected"], "oe": c["oe"],
                  "oe_low": c["oe_low"], "oe_high": c["oe_high"], "labelled_fraud": r["fraud"],
                  "recall": r["recall"], "recall_low": r["low"], "recall_high": r["high"]})
    return m, alarm_rules.evaluate(day.date(), m, cfg.alarms)
