"""Population stability index (Phase 8, item 6; variables and rules in docs/phase8_design.md).

A reference is built once from the validation period and stored as JSON
(src/monitoring/reference/F_validation_psi.json, hashed in the pre-registration):
- numeric variables: 10 quantile bins of the reference (duplicate edges merged, the
  outer edges open), plus one bin for missing values;
- categorical / small-integer variables: one bin per reference value, plus one
  "other" bin for a value never seen in the reference;
- shares are floored at 1e-4 on both sides before the PSI sum.
np.histogram semantics: bins are [a, b), the last open bin includes its upper edge.
"""

import json

import numpy as np
import pandas as pd

FLOOR = 1e-4
N_BINS = 10

SCORE = "score"
F1 = ["amt", "hour", "is_night", "category", "channel", "distance_km", "age_band", "urban"]
F2 = ["secs_since_prev", "amt_vs_card_median", "card_txn_1h", "card_txn_24h"]
NOT_MONITORED = ["day_of_week", "is_public_holiday_in_state", "is_nationwide_public_holiday", "is_bank_holiday"]
NUMERIC = ["amt", "distance_km", "secs_since_prev", "amt_vs_card_median", "card_txn_1h", "card_txn_24h"]
CATEGORIES_FIXED = {"hour": list(range(24)), "is_night": [0, 1], "urban": [0, 1]}
CATEGORICAL_FROM_REFERENCE = ["category", "channel", "age_band"]


def _as_float(x) -> np.ndarray:
    return np.asarray(pd.Series(x).astype("float64"), dtype="float64")


def numeric_reference(x, n_bins: int = N_BINS) -> dict:
    v = _as_float(x)
    q = np.unique(np.nanquantile(v, np.linspace(0, 1, n_bins + 1)))
    inner = [float(e) for e in q[1:-1]]
    ref = {"kind": "numeric", "inner_edges": inner}
    ref["shares"] = shares(ref, v).tolist()
    return ref


def categorical_reference(x, categories=None) -> dict:
    s = pd.Series(x)
    if categories is None:
        categories = sorted(s.astype(str).unique())
        ref = {"kind": "categorical", "as_text": True, "categories": categories}
    else:
        ref = {"kind": "categorical", "as_text": False, "categories": list(categories)}
    ref["shares"] = shares(ref, x).tolist()
    return ref


def _edges(ref: dict) -> np.ndarray:
    return np.array([-np.inf, *ref["inner_edges"], np.inf])


def shares(ref: dict, x) -> np.ndarray:
    """Bin shares of x under the reference's bins (missing / other bin last)."""
    n = len(x)
    if n == 0:
        raise ValueError("no values")
    if ref["kind"] == "numeric":
        v = _as_float(x)
        nan = np.isnan(v)
        counts = np.histogram(v[~nan], _edges(ref))[0]
        return np.append(counts, nan.sum()) / n
    s = pd.Series(x)
    s = s.astype(str) if ref["as_text"] else s.astype("int64")
    counts = s.value_counts()
    known = np.array([counts.get(c, 0) for c in ref["categories"]], dtype="float64")
    other = n - known.sum()
    return np.append(known, other) / n


def psi_from_shares(ref_shares, cur_shares, floor: float = FLOOR) -> float:
    r = np.clip(np.asarray(ref_shares, dtype="float64"), floor, None)
    c = np.clip(np.asarray(cur_shares, dtype="float64"), floor, None)
    return float(np.sum((c - r) * np.log(c / r)))


def psi(ref: dict, x) -> float:
    return psi_from_shares(ref["shares"], shares(ref, x))


def build_reference(score, features: pd.DataFrame, meta: dict) -> dict:
    """The full reference: the model score and the 12 monitored features."""
    variables = {SCORE: numeric_reference(score)}
    for col in F1 + F2:
        if col in NUMERIC:
            variables[col] = numeric_reference(features[col])
        elif col in CATEGORIES_FIXED:
            variables[col] = categorical_reference(features[col], CATEGORIES_FIXED[col])
        else:
            variables[col] = categorical_reference(features[col])
        variables[col]["group"] = "F1" if col in F1 else "F2"
    variables[SCORE]["group"] = "score"
    return {"meta": meta, "floor": FLOOR, "n_bins": N_BINS, "not_monitored": NOT_MONITORED,
            "variables": variables}


def dumps(reference: dict) -> str:
    """Stable JSON text; floats round-trip exactly; NaN or infinity is an error."""
    return json.dumps(reference, indent=1, sort_keys=True, allow_nan=False) + "\n"


def psi_all(reference: dict, score, features: pd.DataFrame) -> dict:
    """PSI of every reference variable for one window of rows."""
    out = {}
    for name, ref in reference["variables"].items():
        x = score if name == SCORE else features[name]
        out[name] = psi(ref, x)
    return out
