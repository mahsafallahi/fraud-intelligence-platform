"""Scheduled retraining of a challenger (Phase 8, item 7). Nothing is tuned.

Recipe (pre-registered):
- Labels known at retraining time R: transactions with trans_ts + label delay <= R, i.e.
  L = trans_ts < R - delay. known_labels() applies this one rule to every row.
- W = the last 28 days of L (threshold and calibration window); a 7-day gap before W;
  training = everything before the gap.
- The 16 FINAL_COLUMNS from the unchanged build_features; LightGBM with model F's
  parameters as stored in models/F/model.txt (number of trees, leaves, minimum leaf size,
  learning rate, bagging, feature fraction, seed), via src/models/train.make_lgbm.
- Platt calibrator fitted on W (F's method); threshold = the k-th highest raw
  probability on W, k = 329 = round(1000 / 85 x 28), i.e. F's alerts per day.
- Exported as a bundle in the Phase 6 format (manifest with SHA-256 per file,
  bundle_id); src/api/bundle.load_bundle must accept it.
- Worse-model drill (pre-registered): the same, but trained only on the last 30 days of
  the training part (the 30 days before the gap), so W stays out of sample.
"""

import json
import platform
import re
import subprocess
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import lightgbm as lgb
import numpy as np
import pandas as pd

from src.api.bundle import BUNDLE_FORMAT, MANIFEST, bundle_id, load_bundle, sha256_file
from src.models.calibration import fit_platt
from src.models.features import CATEGORIES, CHANNELS, FINAL_COLUMNS, build_features
from src.models.train import make_lgbm

PROJECT_ROOT = Path(__file__).resolve().parents[2]
F_MODEL = PROJECT_ROOT / "models" / "F" / "model.txt"
PARAM_KEYS = ("num_iterations", "learning_rate", "num_leaves", "min_data_in_leaf", "bagging_fraction",
              "bagging_freq", "feature_fraction", "seed")
LABEL_COLUMNS = ["is_fraud", "gender"]


class GateError(RuntimeError):
    """A challenger failed a promotion gate (stop condition S6)."""


@dataclass(frozen=True)
class Windows:
    retrain_at: pd.Timestamp
    labels_before: pd.Timestamp      # L = trans_ts < labels_before
    w_start: pd.Timestamp            # W = [w_start, labels_before)
    gap_start: pd.Timestamp          # gap = [gap_start, w_start)
    train_start: pd.Timestamp | None  # None = from the first transaction

    def as_dict(self) -> dict:
        return {k: (None if v is None else str(v)) for k, v in self.__dict__.items()}


def windows(retrain_at, delay_days: int, window_days: int = 28, gap_days: int = 7,
            weak_drill_days: int | None = None) -> Windows:
    r = pd.Timestamp(retrain_at)
    lb = r - pd.Timedelta(days=delay_days)
    ws = lb - pd.Timedelta(days=window_days)
    gs = ws - pd.Timedelta(days=gap_days)
    ts = None if weak_drill_days is None else gs - pd.Timedelta(days=weak_drill_days)
    return Windows(r, lb, ws, gs, ts)


def known_labels(frame: pd.DataFrame, now, delay_days: int) -> pd.DataFrame:
    """Rows whose label is released at `now` (trans_ts + delay <= now); the only label source."""
    ts = pd.to_datetime(frame["trans_ts"])
    out = frame[ts + pd.Timedelta(days=delay_days) <= pd.Timestamp(now)]
    assert (pd.to_datetime(out["trans_ts"]) + pd.Timedelta(days=delay_days) <= pd.Timestamp(now)).all()
    return out


def f_parameters(model_file=F_MODEL) -> dict:
    """F's training parameters as written in its LightGBM model text."""
    text = Path(model_file).read_text(encoding="utf-8")
    out = {}
    for key in PARAM_KEYS:
        m = re.search(rf"^\[{key}: ([^\]]+)\]$", text, flags=re.M)
        if m is None:
            raise ValueError(f"{key} not found in {model_file}")
        out[key] = m.group(1)
    return out


def make_model(params: dict) -> lgb.LGBMClassifier:
    """make_lgbm (Phase 4) with F's stored values; nothing else changes."""
    return make_lgbm(False, n_estimators=int(params["num_iterations"]), num_leaves=int(params["num_leaves"]),
                     min_child_samples=int(params["min_data_in_leaf"]), learning_rate=float(params["learning_rate"]),
                     subsample=float(params["bagging_fraction"]), subsample_freq=int(params["bagging_freq"]),
                     colsample_bytree=float(params["feature_fraction"]), random_state=int(params["seed"]))


@dataclass
class Trained:
    booster: lgb.Booster
    calibrator: object
    threshold: float
    k: int
    w_alerts: int
    w_scores: np.ndarray
    w_features: pd.DataFrame
    info: dict


def train_challenger(frame: pd.DataFrame, now, delay_days: int, k: int, window_days: int = 28,
                     gap_days: int = 7, weak_drill_days: int | None = None, params: dict | None = None) -> Trained:
    """frame: the model frame with is_fraud; only rows with released labels are used."""
    w = windows(now, delay_days, window_days, gap_days, weak_drill_days)
    known = known_labels(frame, now, delay_days)
    known = known[pd.to_datetime(known["trans_ts"]) < w.labels_before]
    feats = build_features(known.drop(columns=[c for c in LABEL_COLUMNS + ["merch_lat", "merch_long"]
                                               if c in known.columns]))
    ts = pd.to_datetime(known["trans_ts"])
    train = (ts < w.gap_start) & (ts >= w.train_start if w.train_start is not None else True)
    in_w = ts >= w.w_start
    y = known["is_fraud"].to_numpy()
    params = params or f_parameters()
    model = make_model(params).fit(feats.loc[train.to_numpy(), FINAL_COLUMNS], y[train.to_numpy()])
    booster = model.booster_
    stored = f_parameters_from_text(booster.model_to_string())
    if stored != params:
        raise GateError(f"challenger parameters {stored} differ from F's {params}")
    Xw = feats.loc[in_w.to_numpy(), FINAL_COLUMNS]
    pw = booster.predict(Xw)
    if len(pw) < k:
        raise GateError(f"window has {len(pw)} rows, fewer than k = {k}")
    threshold = float(np.sort(pw)[::-1][k - 1])
    calibrator = fit_platt(y[in_w.to_numpy()], pw)
    info = {"windows": w.as_dict(), "train_rows": int(train.sum()), "train_fraud": int(y[train.to_numpy()].sum()),
            "window_rows": int(in_w.sum()), "weak_drill": weak_drill_days is not None, "parameters": params}
    return Trained(booster, calibrator, threshold, k, int((pw >= threshold).sum()), pw, Xw, info)


def f_parameters_from_text(text: str) -> dict:
    out = {}
    for key in PARAM_KEYS:
        m = re.search(rf"^\[{key}: ([^\]]+)\]$", text, flags=re.M)
        out[key] = None if m is None else m.group(1)
    return out


def _write_json(path: Path, obj) -> None:
    path.write_bytes((json.dumps(obj, indent=2) + "\n").encode("utf-8"))


def _git(*args) -> str:
    r = subprocess.run(["git", *args], cwd=PROJECT_ROOT, capture_output=True, text=True, timeout=60)
    return r.stdout.strip()


def export_bundle(t: Trained, out_root: Path, model_name: str, window: str = "the challenger's window W",
                  trained_by: str = "the Phase 8 replay") -> Path:
    """Write the challenger bundle in the Phase 6 format; load_bundle must accept it."""
    tmp = Path(out_root) / "_incoming"
    tmp.mkdir(parents=True, exist_ok=True)
    (tmp / "model.txt").write_bytes(t.booster.model_to_string().encode("utf-8"))
    _write_json(tmp / "calibrator.json", t.calibrator.to_dict())
    _write_json(tmp / "features.json", {"columns": t.booster.feature_name(),
                                         "categories": {"category": CATEGORIES, "channel": CHANNELS}})
    _write_json(tmp / "threshold.json", {"applies_to": "raw_probability", "rule": ">=", "value": t.threshold,
                                         "source": f"the {t.k}th highest raw probability on {window}",
                                         "window_alerts": t.w_alerts})
    files = {n: sha256_file(tmp / n) for n in ("model.txt", "calibrator.json", "features.json", "threshold.json")}
    bid = bundle_id(files)
    _write_json(tmp / MANIFEST, {
        "bundle_format": BUNDLE_FORMAT, "model_name": model_name, "bundle_id": bid, "files": files,
        "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "export": {"git_commit": _git("rev-parse", "--short", "HEAD"), "git_dirty": bool(_git("status", "--porcelain"))},
        "training": t.info,
        # the API's /model-info returns manifest["mlflow"]; a replay challenger is not logged
        "mlflow": {"note": f"not logged to MLflow; trained by {trained_by} (see training)"},
        "versions": {"lightgbm": lgb.__version__, "python": platform.python_version()},
    })
    final = Path(out_root) / bid
    if final.exists():
        for p in tmp.iterdir():
            p.unlink()
        tmp.rmdir()
    else:
        tmp.rename(final)
    load_bundle(final)  # gate 1: the API's own checks
    return final


def threshold_gate(bundle, w_scores: np.ndarray, k: int) -> None:
    """Gate 3: the bundle's threshold gives exactly k alerts on W."""
    n = int((np.asarray(w_scores) >= bundle.threshold).sum())
    if n != k:
        raise GateError(f"threshold gives {n} alerts on W, expected {k}")
