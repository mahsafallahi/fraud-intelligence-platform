"""Pre-registered alarm rules (Phase 8, item 6; thresholds from the Config / pre-registration).

Pages (level "alarm"): A1 score drift, A3 workload, A4 calibration, A5 delayed recall.
No page: A1w (warning), A2 (info), F1 and F2 feature-drift warnings, which are shown
next to A1 to localise a score shift. Each alarm row carries its measured value, the
threshold and the runbook section (docs/runbook.md).
"""

import math

from src.monitoring.psi import F1, F2
from src.replay.config import Alarms

RUNBOOK = {"A1": "drift-alarm", "A1w": "drift-alarm", "A2": "drift-alarm", "F1": "drift-alarm",
           "F2": "drift-alarm", "A3": "workload", "A4": "drift-alarm", "A5": "worse-model"}


def _row(day, code, level, variable, value, threshold, rule):
    return {"day": str(day), "alarm": code, "level": level, "variable": variable,
            "value": float(value), "threshold": float(threshold), "rule": rule,
            "runbook": RUNBOOK[code]}


def _ok(x) -> bool:
    return x is not None and not (isinstance(x, float) and math.isnan(x))


def evaluate(day, m: dict, rules: Alarms) -> list[dict]:
    """Alarm rows for one monitored day. Missing signals (e.g. no released labels yet) fire nothing."""
    out = []
    s7 = m.get("score_psi_7d")
    if _ok(s7):
        if s7 >= rules.score_psi_7d_alarm:
            out.append(_row(day, "A1", "alarm", "score", s7, rules.score_psi_7d_alarm, "7-day PSI >="))
        elif s7 >= rules.score_psi_7d_warning:
            out.append(_row(day, "A1w", "warning", "score", s7, rules.score_psi_7d_warning, "7-day PSI >="))
    sd = m.get("score_psi_daily")
    if _ok(sd) and sd >= rules.score_psi_daily_info:
        out.append(_row(day, "A2", "info", "score", sd, rules.score_psi_daily_info, "daily PSI >="))
    for var, v in (m.get("feature_psi_7d") or {}).items():
        if var in F1 and _ok(v) and v >= rules.f1_psi_7d_warning:
            out.append(_row(day, "F1", "warning", var, v, rules.f1_psi_7d_warning, "7-day PSI >="))
        if var in F2 and _ok(v) and v >= rules.f2_psi_7d_warning:
            out.append(_row(day, "F2", "warning", var, v, rules.f2_psi_7d_warning, "7-day PSI >="))
    w = m.get("alerts_7d_mean")
    if _ok(w) and w > rules.workload_7d_mean_max:
        out.append(_row(day, "A3", "alarm", "alerts_7d_mean", w, rules.workload_7d_mean_max, "7-day mean >"))
    b = m.get("backlog")
    if _ok(b) and b > rules.backlog_max:
        out.append(_row(day, "A3", "alarm", "backlog", b, rules.backlog_max, "backlog >"))
    lo, hi = m.get("oe_low"), m.get("oe_high")
    if _ok(lo) and _ok(hi) and (hi < rules.calibration_oe_low or lo > rules.calibration_oe_high):
        value = hi if hi < rules.calibration_oe_low else lo
        bound = rules.calibration_oe_low if hi < rules.calibration_oe_low else rules.calibration_oe_high
        out.append(_row(day, "A4", "alarm", "oe", value, bound, "O/E 95% interval outside [low, high]"))
    rh = m.get("recall_high")
    if _ok(rh) and rh < rules.recall_upper_min:
        out.append(_row(day, "A5", "alarm", "recall", rh, rules.recall_upper_min, "recall upper bound <"))
    return out
