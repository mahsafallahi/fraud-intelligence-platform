"""Score attacked transactions through the serving path and measure the drop (Phase 8, item 8).

score_attacked(): builds the red-team snapshot copy and scores every attacked row with
score_one (the Phase 6 serving path) at the bundle's frozen threshold. With attack=None
(the identity), the rows are removed and re-inserted unchanged: the copy must equal the
serving snapshot and the scores must equal the champion replay's (identity test).
attack_metrics(): recall per original transaction (caught if any piece alerts), per-piece
recall and dollar recall, each with the unmodified run as the paired baseline and a
card-bootstrap interval of the drop. Round 2 runs this on the test quarter, after the
pre-registration push (scripts/redteam_run.py).
"""

from pathlib import Path

import numpy as np
import pandas as pd

from src.api.history import SnapshotStore
from src.models.evaluate import card_bootstrap
from src.redteam import attacks
from src.redteam.snapshot import build_attacked_snapshot
from src.replay.scoring import score_one


def score_rows(bundle, snapshot, attacked: pd.DataFrame) -> pd.DataFrame:
    """Score every attacked row through the serving path against `snapshot`."""
    store = SnapshotStore(snapshot)
    rows = []
    try:
        for r in attacked.sort_values(["trans_ts", "trans_num"], kind="stable").itertuples(index=False):
            res, _ = score_one(bundle, store, card_key=r.card_key, trans_ts=pd.Timestamp(r.trans_ts).to_pydatetime(),
                               amt=r.amt, category=r.category, merch_lat=r.merch_lat, merch_long=r.merch_long)
            rows.append({"trans_num": r.trans_num, "origin": r.origin, "card_key": r.card_key,
                         "trans_ts": pd.Timestamp(r.trans_ts), "amt": r.amt, "category": r.category} | res)
    finally:
        store.close()
    return pd.DataFrame(rows)


def score_attacked(attack, raw: pd.DataFrame, targets, source_snapshot, workdir, bundle,
                   low_risk=None, seed: int = attacks.SEED) -> pd.DataFrame:
    raw = attacks.check_raw(raw)
    targets = np.asarray(targets, dtype=bool)
    original = raw[targets]
    if attack is None:
        attacked = original.assign(origin=original["trans_num"])
    else:
        allrows = attacks.apply(attack, raw, targets, low_risk, seed)
        attacked = allrows[allrows["origin"].isin(original["trans_num"])].copy()
    dest = Path(workdir) / (attack or "identity") / "serving.duckdb"
    build_attacked_snapshot(source_snapshot, dest, original, attacked)
    return score_rows(bundle, dest, attacked)


def per_origin(scored: pd.DataFrame) -> pd.DataFrame:
    g = scored.groupby("origin", sort=True)
    return pd.DataFrame({"card_key": g["card_key"].first(), "amt": g["amt"].sum(),
                         "caught": g["alert"].any(),
                         "usd_caught": g.apply(lambda d: d.loc[d["alert"], "amt"].sum(), include_groups=False)})


def attack_metrics(baseline: pd.DataFrame, attacked: pd.DataFrame, n_boot: int = 500, seed: int = 42) -> dict:
    """baseline / attacked: score_attacked outputs for the same targets (identity vs attack)."""
    b, a = per_origin(baseline), per_origin(attacked).reindex(per_origin(baseline).index)
    cards = b["card_key"].to_numpy()
    cb, ca = b["caught"].to_numpy(bool), a["caught"].to_numpy(bool)
    ub, ua, amt = b["usd_caught"].to_numpy(float), a["usd_caught"].to_numpy(float), b["amt"].to_numpy(float)
    rec = card_bootstrap(cards, lambda i: cb[i].mean() - ca[i].mean(), n_boot=n_boot, seed=seed)
    dol = card_bootstrap(cards, lambda i: ub[i].sum() / amt[i].sum() - ua[i].sum() / amt[i].sum(),
                         n_boot=n_boot, seed=seed)
    material = lambda r: bool(r["estimate"] >= 0.10 and r["low"] > 0)  # noqa: E731
    return {
        "targets": int(len(b)), "attacked_rows": int(len(attacked)),
        "recall_baseline": float(cb.mean()), "recall_attacked": float(ca.mean()),
        "piece_recall_attacked": float(attacked["alert"].mean()),
        "dollar_recall_baseline": float(ub.sum() / amt.sum()), "dollar_recall_attacked": float(ua.sum() / amt.sum()),
        "recall_drop": rec["estimate"], "recall_drop_ci": [rec["low"], rec["high"]],
        "dollar_recall_drop": dol["estimate"], "dollar_recall_drop_ci": [dol["low"], dol["high"]],
        "material": material(rec) or material(dol),
    }
