"""Model H against model F on the test quarter, normal and attacked. One pre-registered run.

    python scripts/hardening_eval.py

Rules: docs/hardening_design.md §6 and src/replay/hardening_preregistration.json. The script
refuses to run unless that file is pushed and names the committed bundle models/H.
F must reproduce the published Phase 8 recalls, and H scored through the serving path must equal
H scored offline on every attacked row; otherwise it stops. Attacked snapshots go to
data/hardening/ (git-ignored); the result goes to docs/hardening_results.json.
"""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.api.bundle import load_bundle  # noqa: E402
from src.models.evaluate import card_bootstrap  # noqa: E402
from src.models.features import build_features  # noqa: E402
from src.models.hardening import attacked_features  # noqa: E402
from src.models.split import TEST, TRAIN, assign_split  # noqa: E402
from src.redteam import attacks, fresh  # noqa: E402
from src.redteam.run import score_rows  # noqa: E402
from src.replay import prereg  # noqa: E402
from src.replay.config import from_prereg  # noqa: E402
from src.replay.data import SERVING_DB, model_frame  # noqa: E402
from src.replay.promotion import paired_rule  # noqa: E402

PREREG = PROJECT_ROOT / "src" / "replay" / "hardening_preregistration.json"
PREREG_GIT = "src/replay/hardening_preregistration.json"
WORK = PROJECT_ROOT / "data" / "hardening" / "test"
RESULT = PROJECT_ROOT / "docs" / "hardening_results.json"
TEST_DAYS = 92


def attacked_rows(name: str, raw: pd.DataFrame, low_risk: list[str], next_low: list[str]) -> pd.DataFrame:
    if name in attacks.ATTACKS:
        return attacks.apply(name, raw, np.ones(len(raw), bool), low_risk)
    return fresh.transform(name, raw, next_low)


def compare(hits: pd.DataFrame, n_boot: int, seed: int, repaired_min: float) -> dict:
    """hits: one row per attacked row with origin, card_key, amt, f, h (alerts)."""
    g = hits.groupby("origin", sort=True)
    o = pd.DataFrame({"card": g["card_key"].first(), "amt": g["amt"].sum(), "f": g["f"].any(), "h": g["h"].any(),
                      "f_usd": hits["amt"].where(hits["f"], 0).groupby(hits["origin"]).sum(),
                      "h_usd": hits["amt"].where(hits["h"], 0).groupby(hits["origin"]).sum()})
    card, amt = o["card"].to_numpy(), o["amt"].to_numpy()
    f, h, fu, hu = (o[c].to_numpy(float) for c in ("f", "h", "f_usd", "h_usd"))
    rec = card_bootstrap(card, lambda i: h[i].mean() - f[i].mean(), n_boot=n_boot, seed=seed)
    own = card_bootstrap(card, lambda i: h[i].mean(), n_boot=n_boot, seed=seed)
    usd = card_bootstrap(card, lambda i: (hu[i].sum() - fu[i].sum()) / amt[i].sum(), n_boot=n_boot, seed=seed)
    improved = bool(rec["low"] > 0)
    return {"payments": len(o), "attacked_rows": len(hits),
            "recall": {"F": f.mean(), "H": h.mean(), "H_ci": [own["low"], own["high"]], "gain": rec["estimate"],
                       "gain_ci": [rec["low"], rec["high"]]},
            "dollar_recall": {"F": fu.sum() / amt.sum(), "H": hu.sum() / amt.sum(), "gain": usd["estimate"],
                              "gain_ci": [usd["low"], usd["high"]]},
            "improved": improved, "repaired": bool(improved and h.mean() >= repaired_min)}


def main() -> int:
    sha = prereg.require_pushed(PREREG, git_path=PREREG_GIT)
    rules = json.loads(PREREG.read_text(encoding="utf-8"))
    F, H = load_bundle(PROJECT_ROOT / "models" / "F"), load_bundle(PROJECT_ROOT / "models" / "H")
    if (F.bundle_id, H.bundle_id) != (rules["bundles"]["F"], rules["bundles"]["H"]):
        raise SystemExit("models/F or models/H is not the pre-registered bundle")
    if RESULT.exists():
        raise SystemExit("the one test run has already been done")
    boot = dict(n_boot=rules["bootstrap"]["n_boot"], seed=rules["bootstrap"]["seed"])

    frame = model_frame(until=pd.Timestamp("2021-01-01"))
    split = assign_split(frame["trans_ts"])
    train, test = frame[split == TRAIN], (split == TEST).to_numpy()
    low_risk, next_low = attacks.low_risk_categories(train), fresh.next_categories(train)
    feats = build_features(frame)[test]
    alert = {k: b.booster.predict(feats[b.columns]) >= b.threshold for k, b in (("F", F), ("H", H))}
    normal = frame.loc[test, ["card_key", "amt", "gender", "is_fraud"]].assign(
        alert_champion=alert["F"], alert_challenger=alert["H"])
    p8 = from_prereg(prereg.load(), "primary")
    rule = paired_rule(normal, TEST_DAYS, p8.promotion, p8.capacity_per_day)
    y = normal["is_fraud"].to_numpy() == 1
    counts = {k: {"alerts": int(a.sum()), "caught": int((a & y).sum()), "fraud": int(y.sum()),
                  "precision": (a & y).sum() / a.sum(), "alerts_per_day": a.sum() / TEST_DAYS} for k, a in alert.items()}

    targets = test & (frame["is_fraud"] == 1).to_numpy()
    raw = frame.loc[targets, attacks.RAW_FIELDS]
    out = {"preregistration_sha256": sha, "bundles": rules["bundles"], "low_risk_categories": low_risk,
           "next_categories": next_low, "normal": {"counts": counts, "rule": rule}, "attacks": {}}
    for name in (*attacks.ATTACKS, *fresh.FRESH_ATTACKS):
        rows = attacked_rows(name, raw, low_risk, next_low)
        d = attacked_features(frame, targets, rows, SERVING_DB, WORK / name)
        a = {k: b.booster.predict(d[b.columns]) >= b.threshold for k, b in (("F", F), ("H", H))}
        hit = d["attacked"].to_numpy()
        hits = d.loc[hit, ["trans_num", "origin", "card_key", "amt"]].assign(f=a["F"][hit], h=a["H"][hit])
        served = score_rows(H, WORK / name / "serving.duckdb", rows).set_index("trans_num")
        offline = pd.Series(H.booster.predict(d.loc[hit, H.columns]), index=hits["trans_num"])
        wrong = int((served["probability_raw"].reindex(offline.index).to_numpy() != offline.to_numpy()).sum())
        if wrong:
            raise SystemExit(f"{name}: serving path differs from offline on {wrong} of {len(hits)} rows")
        after = d["aftermath"].to_numpy()
        res = compare(hits, repaired_min=rules["repaired_min_recall"], **boot)
        res["genuine_payments_after_attack"] = {"rows": int(after.sum()), "alerts_F": int(a["F"][after].sum()),
                                                "alerts_H": int(a["H"][after].sum())}
        published = rules["published_F_recall"].get(name)
        if published is not None and abs(res["recall"]["F"] - published) > 1e-12:
            raise SystemExit(f"{name}: F recall {res['recall']['F']} differs from the published {published}")
        res["serving_parity_rows"] = len(hits)
        out["attacks"][name] = res
    known = [out["attacks"][a]["repaired"] for a in attacks.ATTACKS]
    out["verdict"] = ("repaired" if all(known) and rule["promote"] else
                      "partly repaired" if any(known) else "not repaired")
    RESULT.write_text(json.dumps(out, indent=1, default=float) + "\n", encoding="utf-8")
    print(json.dumps(out, indent=1, default=float))
    return 0


if __name__ == "__main__":
    sys.exit(main())
