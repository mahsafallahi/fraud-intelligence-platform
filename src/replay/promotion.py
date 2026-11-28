"""Promotion of a challenger (Phase 8, item 7): gates, then the pre-registered rule.

Gates (any failure = not promoted, stop condition S6):
1. load_bundle accepts the bundle (src/replay/retrain.export_bundle)
2. exact parity: on up to 3,000 label-free rows of the shadow window, the serving path
   (score_one) equals offline batch scoring of the same bundle: features exactly equal,
   raw log-odds difference 0, probabilities, flags and reasons identical
3. the threshold gives exactly k alerts on W (src/replay/retrain.threshold_gate)

Rule, on the labelled shadow window (both models scored the same transactions on the
same days, each at the threshold frozen in its own bundle), card bootstrap with the same
resample for both models:
- recall difference (challenger - champion): 95% lower bound >= -0.03
- dollar-recall difference (challenger - champion): 95% lower bound >= -0.03
- challenger mean alerts per day over the window <= capacity (12)
- gender recall gap (men - women), point estimates: challenger gap <= champion gap + 0.05
"Not promoted" is a normal outcome and is reported in the same format.
"""

import json

import numpy as np
import pandas as pd

from src.models.evaluate import card_bootstrap
from src.models.features import FINAL_COLUMNS, build_features
from src.replay.retrain import GateError
from src.replay.scoring import score_batch, score_one

REQUEST_FIELDS = ["card_key", "trans_ts", "amt", "category", "merch_lat", "merch_long"]


def parity_sample(rows: pd.DataFrame, offline_prob: pd.Series, threshold: float, n: int = 3000,
                  seed: int = 42) -> pd.Index:
    """Label-free sample: the rows nearest the threshold (up to n/6), then random rows."""
    near = (offline_prob - threshold).abs().sort_values(kind="stable").index[: n // 6]
    rest = rows.index.difference(near)
    rng = np.random.default_rng(seed)
    pick = rng.choice(rest, size=min(n - len(near), len(rest)), replace=False)
    return pd.Index(sorted(set(near) | set(pick)))


def parity_gate(bundle, frame: pd.DataFrame, rows_mask: np.ndarray, snapshot, n: int = 3000,
                seed: int = 42) -> dict:
    """Gate 2. frame: model frame + coordinates (no labels needed); rows_mask: the shadow rows."""
    hist = frame.drop(columns=[c for c in ("is_fraud", "gender", "merch_lat", "merch_long") if c in frame.columns])
    feats = build_features(hist)
    offline = score_batch(bundle, hist, rows_mask)
    sample = parity_sample(frame.loc[rows_mask], offline["probability_raw"], bundle.threshold, n, seed)
    bad = []
    for i in sample:
        txn = frame.loc[i]
        req = {k: txn[k] for k in REQUEST_FIELDS}
        req["trans_ts"] = pd.Timestamp(req["trans_ts"]).to_pydatetime()
        res, X = score_one(bundle, snapshot, **req)
        x_off = feats.loc[[i], FINAL_COLUMNS]
        try:
            pd.testing.assert_frame_equal(X.reset_index(drop=True), x_off.reset_index(drop=True), check_exact=True)
        except AssertionError:
            bad.append((txn["trans_num"], "features"))
            continue
        for k in ("raw_score", "probability_raw", "probability_calibrated", "alert", "reasons"):
            if res[k] != offline.loc[i, k]:
                bad.append((txn["trans_num"], k))
    result = {"rows": int(len(sample)), "mismatches": len(bad), "first": bad[:3]}
    if bad:
        raise GateError(f"parity failed on {len(bad)} of {len(sample)} rows: {bad[:3]}")
    return result


def _recall(y, a):
    return (a & y).sum() / y.sum() if y.sum() else np.nan


def _dollar_recall(y, a, amt):
    d = amt[y].sum()
    return amt[a & y].sum() / d if d > 0 else np.nan


def paired_rule(shadow: pd.DataFrame, n_days: float, rules, capacity: float) -> dict:
    """shadow: one row per transaction with card_key, amt, gender, is_fraud,
    alert_champion, alert_challenger (same transactions, same days)."""
    y = shadow["is_fraud"].to_numpy().astype(bool)
    a0 = shadow["alert_champion"].to_numpy().astype(bool)
    a1 = shadow["alert_challenger"].to_numpy().astype(bool)
    amt = shadow["amt"].to_numpy(dtype="float64")
    cards = shadow["card_key"].to_numpy()
    rec = card_bootstrap(cards, lambda i: _recall(y[i], a1[i]) - _recall(y[i], a0[i]),
                         n_boot=rules.n_boot, seed=rules.seed)
    dol = card_bootstrap(cards, lambda i: _dollar_recall(y[i], a1[i], amt[i]) - _dollar_recall(y[i], a0[i], amt[i]),
                         n_boot=rules.n_boot, seed=rules.seed)
    men, women = (shadow["gender"] == "M").to_numpy(), (shadow["gender"] == "F").to_numpy()
    gap0 = _recall(y[men], a0[men]) - _recall(y[women], a0[women])
    gap1 = _recall(y[men], a1[men]) - _recall(y[women], a1[women])
    per_day = a1.sum() / n_days
    checks = {
        "recall_diff_lower": (rec["low"], rec["low"] >= rules.recall_diff_lower_min),
        "dollar_recall_diff_lower": (dol["low"], dol["low"] >= rules.dollar_recall_diff_lower_min),
        "challenger_alerts_per_day": (per_day, per_day <= capacity),
        "gender_gap_growth": (gap1 - gap0, (gap1 - gap0) <= rules.gender_gap_growth_max),
    }
    return {
        "rows": int(len(shadow)), "fraud": int(y.sum()), "fraud_cards": int(pd.Series(cards[y]).nunique()),
        "days": n_days,
        "recall": {"champion": _recall(y, a0), "challenger": _recall(y, a1), "diff": rec["estimate"],
                   "diff_low": rec["low"], "diff_high": rec["high"]},
        "dollar_recall": {"champion": _dollar_recall(y, a0, amt), "challenger": _dollar_recall(y, a1, amt),
                          "diff": dol["estimate"], "diff_low": dol["low"], "diff_high": dol["high"]},
        "gender_gap": {"champion": gap0, "challenger": gap1},
        "checks": {k: {"value": float(v), "pass": bool(p)} for k, (v, p) in checks.items()},
        "promote": bool(all(p for _, p in checks.values())),
        "failed": [k for k, (_, p) in checks.items() if not p],
    }


def to_json(decision: dict) -> str:
    return json.dumps(decision, sort_keys=True, default=float)
