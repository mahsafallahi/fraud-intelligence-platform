"""Two ways to score transactions with a bundle, which must agree exactly (Phase 8).

- score_batch(): offline. The model frame (a card's history + the rows to score, in
  features.MODEL_FRAME_SQL columns) goes through build_features once; the bundle's
  booster scores the selected rows in one call; reasons are the top-3 positive SHAP
  contributions, with the same rule and value formatting as src/api/scoring.py.
- score_one(): the serving path. The Phase 6 scorer in process (SnapshotStore +
  new_row_features + score_features, the two steps of score_transaction), one
  transaction at a time, exactly as the API and the MCP server score.

The replay uses score_one in `live` and `demo` speed and score_batch in `batch`
speed; stop condition S3 requires identical results. Alerts are always
probability_raw >= the bundle's frozen threshold (no top-N budget).
"""

import json

import numpy as np
import pandas as pd

from src.api.bundle import Bundle
from src.api.scoring import N_REASONS, _plain, new_row_features, score_features
from src.models.features import build_features

RESULT_COLUMNS = ["raw_score", "probability_raw", "probability_calibrated", "alert", "reasons"]


def reasons_from_contrib(columns: list, x_row: pd.Series, contrib_row: np.ndarray) -> list:
    """Top-3 positive contributions, the same rule as src/api/scoring.score_features."""
    order = np.argsort(-contrib_row, kind="stable")
    out = []
    for i in order[:N_REASONS]:
        if contrib_row[i] <= 0:
            break
        col = columns[i]
        out.append({"feature": col, "value": _plain(x_row[col]), "contribution": float(contrib_row[i])})
    return out


def score_matrix(bundle: Bundle, X: pd.DataFrame) -> pd.DataFrame:
    """Score a feature matrix in bundle column order; one result row per input row."""
    X = X[bundle.columns]
    raw = bundle.booster.predict(X, raw_score=True)
    prob = bundle.booster.predict(X)
    cal = bundle.calibrator.predict(prob)
    contrib = bundle.booster.predict(X, pred_contrib=True)[:, :-1]
    reasons = [json.dumps(reasons_from_contrib(bundle.columns, X.iloc[i], contrib[i]))
               for i in range(len(X))]
    return pd.DataFrame({"raw_score": raw, "probability_raw": prob, "probability_calibrated": cal,
                         "alert": prob >= bundle.threshold, "reasons": reasons}, index=X.index)


def score_batch(bundle: Bundle, frame: pd.DataFrame, rows: np.ndarray) -> pd.DataFrame:
    """Score the rows of `frame` selected by the boolean mask `rows`.

    `frame` must contain every earlier transaction of the selected rows' cards
    (features are past-only, so later rows do not matter).
    """
    feats = build_features(frame)
    return score_matrix(bundle, feats.loc[frame.index[rows]])


def score_one(bundle: Bundle, store, *, card_key, trans_ts, amt, category, merch_lat, merch_long):
    """The Phase 6 serving path for one transaction (score_transaction, split in its two steps).

    Returns (result dict with reasons as JSON text, the one-row feature frame).
    """
    X = new_row_features(store, bundle.columns, card_key=card_key, trans_ts=trans_ts, amt=amt,
                         category=category, merch_lat=merch_lat, merch_long=merch_long)
    s = score_features(bundle, X)
    return ({"raw_score": s.raw_score, "probability_raw": s.probability_raw,
             "probability_calibrated": s.probability_calibrated, "alert": s.alert,
             "reasons": json.dumps(s.reasons)}, X)
