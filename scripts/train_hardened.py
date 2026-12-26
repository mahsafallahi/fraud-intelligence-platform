"""Hardened model H: train the versions, compare them on validation, export the chosen one.

    python scripts/train_hardened.py select     # trains and compares; data/hardening/selection.json
    python scripts/train_hardened.py export --version both --weight 1.0

Rules: docs/hardening_design.md. Only rows before 2020-10-01 are loaded, so no test-quarter
row is read. The fresh attacks are not used here. `export` retrains the chosen version (same
seeds, same result) and writes it to models/H in the Phase 6 bundle format.
"""

import argparse
import json
import shutil
import sys
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import lightgbm as lgb  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.api.bundle import load_bundle  # noqa: E402
from src.models.calibration import fit_platt  # noqa: E402
from src.models.features import FINAL_COLUMNS, HARDENED_COLUMNS, build_features  # noqa: E402
from src.models.hardening import attacked_features, augmentation  # noqa: E402
from src.models.split import TRAIN, VALIDATION, assign_split  # noqa: E402
from src.models.train import EARLY_STOPPING_ROUNDS, inner_split, make_lgbm  # noqa: E402
from src.redteam import attacks  # noqa: E402
from src.replay.data import SERVING_DB, model_frame  # noqa: E402
from src.replay.retrain import Trained, export_bundle, f_parameters  # noqa: E402

OUT = PROJECT_ROOT / "data" / "hardening"
COPIES = (101, 102, 103, 104, 105)
K = 1000  # F's rule: the 1,000th highest raw probability on normal validation
VERSIONS = {"velocity": (HARDENED_COLUMNS, False), "adversarial": (FINAL_COLUMNS, True), "both": (HARDENED_COLUMNS, True)}
WEIGHTS = (0.2, 1.0)


class Data:
    def __init__(self):
        frame = model_frame()
        split = assign_split(frame["trans_ts"])
        fraud = (frame["is_fraud"] == 1).to_numpy()
        self.low_risk = attacks.low_risk_categories(frame[split == TRAIN])
        feats = build_features(frame)
        for c in ("trans_num", "card_key", "trans_ts", "is_fraud", "gender"):
            feats[c] = frame[c]
        self.train, self.valid = feats[split == TRAIN], feats[split == VALIDATION]
        self.copies = augmentation(frame, (split == TRAIN).to_numpy() & fraud, self.low_risk, SERVING_DB, OUT / "train", COPIES)
        # genuine payments up to 72 hours after the last fraud can fall in the gap: not training data
        self.copies = self.copies[assign_split(self.copies["trans_ts"]) == TRAIN].reset_index(drop=True)
        targets = (split == VALIDATION).to_numpy() & fraud
        raw = frame.loc[targets, attacks.RAW_FIELDS]
        self.attacked = {}
        for a in attacks.ATTACKS:
            rows = attacks.apply(a, raw, np.ones(len(raw), bool), self.low_risk)
            f = attacked_features(frame, targets, rows, SERVING_DB, OUT / "valid")
            self.attacked[a] = f[f["attacked"] | f["aftermath"]].reset_index(drop=True)


def fit(d: Data, columns, adversarial: bool, weight: float):
    """Number of trees from early stopping on the inner split, then a refit on the whole training period."""
    rows = [d.train, d.copies] if adversarial else [d.train]
    X = pd.concat([r[columns] for r in rows], ignore_index=True)
    y = np.concatenate([r["is_fraud"].to_numpy() for r in rows])
    ts = pd.concat([r["trans_ts"] for r in rows], ignore_index=True)
    w = np.concatenate([np.full(len(r), 1.0 if i == 0 else weight / len(COPIES)) for i, r in enumerate(rows)])
    p = f_parameters()
    params = dict(num_leaves=int(p["num_leaves"]), min_child_samples=int(p["min_data_in_leaf"]))
    tr, va = inner_split(ts)
    probe = make_lgbm(False, **params).fit(
        X[tr], y[tr], sample_weight=w[tr], eval_X=(X[va],), eval_y=(y[va],), eval_sample_weight=[w[va]],
        callbacks=[lgb.early_stopping(EARLY_STOPPING_ROUNDS, verbose=False)])
    trees = int(probe.best_iteration_)
    model = make_lgbm(False, n_estimators=trees, **params).fit(X, y, sample_weight=w)
    return model.booster_, trees


def measure(d: Data, booster, columns) -> dict:
    v = d.valid
    p = booster.predict(v[columns])
    t = float(np.sort(p)[::-1][K - 1])
    y, a, amt = v["is_fraud"].to_numpy() == 1, p >= t, v["amt"].to_numpy()
    out = {"threshold": t, "normal": {"recall": (y & a).sum() / y.sum(), "dollar_recall": amt[y & a].sum() / amt[y].sum(),
                                      "precision": (y & a).sum() / a.sum()}}
    for name, f in d.attacked.items():
        alert = booster.predict(f[columns]) >= t
        hit = f[f["attacked"]].assign(alert=alert[f["attacked"].to_numpy()])
        out[name] = {"recall": float(hit.groupby("origin")["alert"].any().mean()),
                     "dollar_recall": float(hit.loc[hit["alert"], "amt"].sum() / hit["amt"].sum()),
                     "alerts_on_genuine_after_attack": int(alert[f["aftermath"].to_numpy()].sum()),
                     "genuine_after_attack": int(f["aftermath"].sum())}
    return out


def select() -> dict:
    d = Data()
    f = load_bundle(PROJECT_ROOT / "models" / "F")
    res = {"low_risk_categories": d.low_risk, "copy_rows": len(d.copies), "copy_fraud_rows": int(d.copies["is_fraud"].sum()),
           "validation_fraud": int(d.valid["is_fraud"].sum()), "versions": {"F": measure(d, f.booster, FINAL_COLUMNS)}}
    for name, (columns, adv) in VERSIONS.items():
        for w in (WEIGHTS if adv else (0.0,)):
            t0 = time.time()
            booster, trees = fit(d, columns, adv, w)
            key = f"{name}, weight {w}" if adv else name
            res["versions"][key] = {"trees": trees, **measure(d, booster, columns)}
            m = res["versions"][key]
            print(key, trees, {k: round(v["recall"], 3) for k, v in m.items() if isinstance(v, dict)}, round(time.time() - t0), "s", flush=True)
            OUT.mkdir(parents=True, exist_ok=True)
            (OUT / "selection.json").write_text(json.dumps(res, indent=1, default=float) + "\n", encoding="utf-8")
    return res


def export(version: str, weight: float) -> Path:
    d = Data()
    columns, adv = VERSIONS[version]
    booster, trees = fit(d, columns, adv, weight)
    p = booster.predict(d.valid[columns])
    t = float(np.sort(p)[::-1][K - 1])
    info = {"design": "docs/hardening_design.md", "version": version, "copy_weight": weight, "copy_seeds": list(COPIES),
            "trees": trees, "train_rows": len(d.train), "copy_rows": len(d.copies) if adv else 0,
            "low_risk_categories": d.low_risk}
    trained = Trained(booster, fit_platt(d.valid["is_fraud"].to_numpy(), p), t, K, int((p >= t).sum()), p, d.valid[columns], info)
    made = export_bundle(trained, OUT / "bundles", "H_hardened", window="normal validation",
                         trained_by="scripts/train_hardened.py")
    dest = PROJECT_ROOT / "models" / "H"
    if dest.exists():
        shutil.rmtree(dest)
    shutil.copytree(made, dest)
    print("models/H", load_bundle(dest).bundle_id, "threshold", t)
    return dest


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("select")
    e = sub.add_parser("export")
    e.add_argument("--version", choices=VERSIONS, required=True)
    e.add_argument("--weight", type=float, required=True)
    args = ap.parse_args()
    select() if args.cmd == "select" else export(args.version, args.weight)
