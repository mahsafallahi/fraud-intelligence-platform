"""Training data for the hardened model H (docs/hardening_design.md).

Model F learned what the simulator's fraudster does (large amounts, at night, in a few
categories), so a fraudster who changes one of these is missed (docs/phase8_results.md §5).
H sees the same training period, plus copies of the TRAINING-period fraud in which the
fraudster has changed behaviour. In each copy every card draws its own mix, each part with
probability 1/2:
- day hours: the hour of each payment is drawn from 10..17;
- splitting: every payment is cut into equal pieces below a limit drawn from $40..$200, one
  piece every 1 to 5 minutes;
- low-risk categories: one of the three categories with the lowest training fraud rate.
These are the families of R1-R4 with random settings, not the exact attacks. The fresh
attacks of src/redteam/fresh.py are never used here.

Each copy replaces the originals in the card's history before the past-only features are
rebuilt, so the attacked rows see only the attacker's own earlier rows. The copy keeps the
attacked rows (label 1) and the owner's genuine payments in the 72 hours after one of them
(label 0): these see the attacker's spending in their velocity features, and without them the
model would learn to block the victim.
"""

from pathlib import Path

import numpy as np
import pandas as pd

from src.models.features import build_features
from src.redteam.attacks import DAY_HOURS, RAW_FIELDS, _order, check_raw, pieces
from src.redteam.frames import attacked_frame
from src.redteam.snapshot import build_attacked_snapshot

LIMIT_USD = (40.0, 200.0)
SPACING_S = (60, 300)
AFTERMATH = pd.Timedelta(hours=72)
P_EACH = 0.5


def randomised_attack(rows: pd.DataFrame, low_risk: list[str], seed: int) -> pd.DataFrame:
    """Attacked raw rows with `origin`; the mix and the piece limit are drawn once per card."""
    rng = np.random.default_rng(seed)
    out = []
    for _, card in _order(check_raw(rows)).groupby("card_key", sort=True):
        day, cut, category = rng.random(3) < P_EACH
        limit = float(rng.uniform(*LIMIT_USD))
        for r in card.itertuples(index=False):
            ts = pd.Timestamp(r.trans_ts)
            if day:
                ts = ts.replace(hour=int(rng.choice(DAY_HOURS)))
            cat = str(rng.choice(low_risk)) if category else r.category
            parts = pieces(r.amt, limit) if cut else [r.amt]
            step = int(rng.integers(SPACING_S[0], SPACING_S[1] + 1))
            for i, a in enumerate(parts):
                name = r.trans_num if len(parts) == 1 else f"{r.trans_num}-p{i}"
                out.append(r._asdict() | {"trans_num": name, "amt": a, "category": cat, "origin": r.trans_num,
                                          "trans_ts": ts + pd.Timedelta(seconds=i * step)})
    return pd.DataFrame(out, columns=[*RAW_FIELDS, "origin"])


def aftermath(frame: pd.DataFrame) -> np.ndarray:
    """Genuine rows of a card in the 72 hours after one of its fraud rows."""
    ts = pd.to_datetime(frame["trans_ts"])
    s = pd.DataFrame({"card": frame["card_key"].to_numpy(), "ts": ts.to_numpy(),
                      "fraud_ts": ts.where(frame["is_fraud"] == 1).to_numpy()})
    order = s.sort_values(["card", "ts"], kind="stable").index
    last = s.loc[order].groupby("card", sort=False)["fraud_ts"].ffill().reindex(s.index)
    return ((s["ts"] - last <= AFTERMATH) & (frame["is_fraud"].to_numpy() == 0)).to_numpy()


def attacked_features(frame: pd.DataFrame, targets, attacked: pd.DataFrame, serving_db, workdir) -> pd.DataFrame:
    """Features, label and metadata of the target cards' rows after the attack.

    frame: the model frame with merchant coordinates; targets: boolean mask of the rows that
    `attacked` replaces. Added columns: attacked (bool), aftermath (bool), origin.
    """
    targets = np.asarray(targets, dtype=bool)
    snapshot = build_attacked_snapshot(serving_db, Path(workdir) / "serving.duckdb", frame.loc[targets, RAW_FIELDS], attacked)
    on_cards = frame["card_key"].isin(set(frame.loc[targets, "card_key"])).to_numpy()
    part = attacked_frame(frame[on_cards].reset_index(drop=True), targets[on_cards], attacked, snapshot)
    out = build_features(part)
    for c in ("trans_num", "card_key", "trans_ts", "is_fraud", "gender"):
        out[c] = part[c].to_numpy()
    origin = attacked.set_index("trans_num")["origin"]
    out["origin"] = out["trans_num"].map(origin)
    out["attacked"] = out["origin"].notna()
    out["aftermath"] = aftermath(part)
    return out


def augmentation(frame: pd.DataFrame, targets, low_risk: list[str], serving_db, workdir, seeds) -> pd.DataFrame:
    """One randomised copy per seed: the attacked rows and the owner's genuine rows after them."""
    raw = frame.loc[np.asarray(targets, dtype=bool), RAW_FIELDS]
    copies = []
    for seed in seeds:
        f = attacked_features(frame, targets, randomised_attack(raw, low_risk, seed), serving_db, workdir)
        copies.append(f[f["attacked"] | f["aftermath"]].assign(copy=seed))
    return pd.concat(copies, ignore_index=True)
