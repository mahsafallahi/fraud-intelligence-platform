"""Monitoring signals (Phase 8, item 6). Pure functions on scored rows.

- workload(): alerts per day, 7-day rolling mean and the FIFO backlog at capacity.
  Capacity is the analysts' review rate; it never decides which rows alert.
- calibration_oe(): observed / expected fraud count over released labels, with an
  exact Poisson 95% interval for the observed count. Expected = the sum of the raw
  probability (the measure behind the pre-registered [0.67, 1.5] band).
- delayed_recall(): recall over released labels with a card-bootstrap interval.
- fairness(): recall and false-alarm rate by group, card-bootstrap intervals,
  "too few to judge" under 10 fraud cards.
"""

import numpy as np
import pandas as pd
from scipy.stats import chi2

from src.models.evaluate import card_bootstrap

TOO_FEW_FRAUD_CARDS = 10


def backlog(daily_alerts, capacity: float) -> np.ndarray:
    """FIFO backlog at the end of each day: max(0, previous + alerts - capacity)."""
    q, out = 0.0, []
    for a in np.asarray(daily_alerts, dtype="float64"):
        q = max(0.0, q + a - capacity)
        out.append(q)
    return np.array(out)


def workload(alerts_by_day: pd.Series, capacity: float) -> pd.DataFrame:
    """alerts_by_day: alert counts indexed by consecutive days (missing days must be 0)."""
    s = alerts_by_day.astype("int64")
    return pd.DataFrame({"alerts": s, "alerts_7d_mean": s.rolling(7).mean(),
                         "backlog": backlog(s.to_numpy(), capacity)}, index=s.index)


def poisson_interval(k: int, level: float = 0.95) -> tuple:
    """Exact (Garwood) interval for a Poisson count k."""
    a = (1 - level) / 2
    low = 0.0 if k == 0 else chi2.ppf(a, 2 * k) / 2
    high = chi2.ppf(1 - a, 2 * (k + 1)) / 2
    return float(low), float(high)


def calibration_oe(is_fraud, probability_raw) -> dict:
    observed = int(np.sum(is_fraud))
    expected = float(np.sum(probability_raw))
    low, high = poisson_interval(observed)
    return {"observed": observed, "expected": expected, "oe": observed / expected,
            "oe_low": low / expected, "oe_high": high / expected}


def delayed_recall(cards, is_fraud, alert, n_boot: int = 500, seed: int = 42) -> dict:
    y = np.asarray(is_fraud).astype(bool)
    a = np.asarray(alert).astype(bool)
    if y.sum() == 0:
        return {"fraud": 0, "recall": np.nan, "low": np.nan, "high": np.nan}

    def stat(i):
        fy = y[i]
        return (a[i] & fy).sum() / fy.sum() if fy.sum() else np.nan

    b = card_bootstrap(cards, stat, n_boot=n_boot, seed=seed)
    return {"fraud": int(y.sum()), "recall": b["estimate"], "low": b["low"], "high": b["high"]}


def fairness(rows: pd.DataFrame, group_col: str, n_boot: int = 500, seed: int = 42) -> pd.DataFrame:
    """Recall and false-alarm rate per group; rows need card_key, is_fraud, alert, group_col."""
    out = []
    for g, d in rows.groupby(group_col, sort=True):
        y = d["is_fraud"].to_numpy().astype(bool)
        a = d["alert"].to_numpy().astype(bool)
        fraud_cards = int(d.loc[y, "card_key"].nunique())
        rec = {"group": g, "fraud": int(y.sum()), "fraud_cards": fraud_cards,
               "too_few": fraud_cards < TOO_FEW_FRAUD_CARDS,
               "recall": (a & y).sum() / y.sum() if y.sum() else np.nan,
               "false_alarm_rate": (a & ~y).sum() / (~y).sum() if (~y).sum() else np.nan}
        if not rec["too_few"]:
            r = card_bootstrap(d["card_key"], lambda i: (a[i] & y[i]).sum() / y[i].sum()
                               if y[i].sum() else np.nan, n_boot=n_boot, seed=seed)
            f = card_bootstrap(d["card_key"], lambda i: (a[i] & ~y[i]).sum() / (~y[i]).sum(),
                               n_boot=n_boot, seed=seed)
            rec.update(recall_low=r["low"], recall_high=r["high"], far_low=f["low"], far_high=f["high"])
        out.append(rec)
    return pd.DataFrame(out)
