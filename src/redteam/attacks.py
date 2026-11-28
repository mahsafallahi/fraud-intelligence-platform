"""Red-team transforms (Phase 8, item 8; pre-registered in docs/phase8_design.md §14).

Every transform edits ONLY the raw request fields a fraudster controls (trans_ts, amt,
category; merch_lat / merch_long are kept; card_key is fixed) of the TARGET rows, and
returns new raw rows. Feature columns are never edited: features are rebuilt through the
serving path (src/redteam/snapshot.py + score_one). Rows that are not targets are
returned unchanged (stop condition S9 checks this byte for byte).

- R1 daytime: same date, hour drawn uniformly from 10..17, minutes and seconds kept.
- R2 split under a cut ($136.33 = R2a, $50 = R2b): the smallest number n of equal pieces
  (to the cent; the first pieces take the leftover cents) such that every piece is
  strictly below the cut; pieces 120 s apart, same merchant location and category;
  new trans_num "<original>-p<i>". A target already below the cut is unchanged.
- R3 low-risk categories: one of the 3 categories with the lowest training-period fraud
  rate (ties by name), drawn uniformly; the channel follows from the category.
- R4 combined: R1, then R2a, then R3 (per resulting row).
Random draws use numpy's default_rng(seed) over the target rows in (trans_ts, trans_num)
order, so a run is reproducible.
"""

import numpy as np
import pandas as pd

RAW_FIELDS = ["trans_num", "card_key", "trans_ts", "amt", "category", "merch_lat", "merch_long"]
EDITABLE = ("trans_ts", "amt", "category")
DAY_HOURS = np.arange(10, 18)
PIECE_SPACING = pd.Timedelta(seconds=120)
CUTS = {"R2a": 136.33, "R2b": 50.0}
SEED = 42
ATTACKS = ("R1", "R2a", "R2b", "R3", "R4")


def check_raw(raw: pd.DataFrame) -> pd.DataFrame:
    extra = sorted(set(raw.columns) - set(RAW_FIELDS))
    missing = sorted(set(RAW_FIELDS) - set(raw.columns))
    if extra or missing:
        raise ValueError(f"raw rows must have exactly {RAW_FIELDS}; extra {extra}, missing {missing}")
    return raw[RAW_FIELDS].copy()


def _order(rows: pd.DataFrame) -> pd.DataFrame:
    return rows.sort_values(["trans_ts", "trans_num"], kind="stable")


def daytime(rows: pd.DataFrame, seed: int = SEED) -> pd.DataFrame:
    out = _order(rows).copy()
    hours = np.random.default_rng(seed).choice(DAY_HOURS, size=len(out))
    ts = pd.to_datetime(out["trans_ts"])
    out["trans_ts"] = ts.dt.normalize() + pd.to_timedelta(hours, unit="h") + (ts - ts.dt.floor("h"))
    return out


def pieces(amount: float, cut: float) -> list[float]:
    """Smallest n of equal pieces (cents) with every piece strictly below the cut."""
    cents = int(round(amount * 100))
    if cents < round(cut * 100):
        return [cents / 100]
    n = max(2, -(-cents // int(round(cut * 100))))
    while True:
        base, extra = divmod(cents, n)
        parts = [base + 1] * extra + [base] * (n - extra)
        if max(parts) < round(cut * 100):
            return [p / 100 for p in parts]
        n += 1


def split(rows: pd.DataFrame, cut: float) -> pd.DataFrame:
    out = []
    for r in _order(rows).itertuples(index=False):
        ps = pieces(r.amt, cut)
        if len(ps) == 1:
            out.append(r._asdict())
            continue
        for i, a in enumerate(ps):
            d = r._asdict()
            d.update(trans_num=f"{r.trans_num}-p{i}", amt=a,
                     trans_ts=pd.Timestamp(r.trans_ts) + i * PIECE_SPACING)
            out.append(d)
    return pd.DataFrame(out, columns=RAW_FIELDS)


def low_risk_categories(train: pd.DataFrame, n: int = 3) -> list[str]:
    """The n categories with the lowest fraud rate in `train` (rows with category, is_fraud)."""
    rate = train.groupby("category", observed=True)["is_fraud"].mean().reset_index()
    rate["category"] = rate["category"].astype(str)
    return rate.sort_values(["is_fraud", "category"], kind="stable")["category"].head(n).tolist()


def recategorise(rows: pd.DataFrame, categories: list[str], seed: int = SEED) -> pd.DataFrame:
    out = _order(rows).copy()
    out["category"] = np.random.default_rng(seed).choice(np.array(categories, dtype=object), size=len(out))
    return out


def apply(attack: str, raw: pd.DataFrame, targets, low_risk: list[str] | None = None,
          seed: int = SEED) -> pd.DataFrame:
    """All raw rows after the attack: untouched non-targets + transformed targets, in time order."""
    if attack not in ATTACKS:
        raise ValueError(f"unknown attack {attack!r}")
    raw = check_raw(raw)
    targets = np.asarray(targets, dtype=bool)
    keep, hit = raw[~targets], raw[targets]
    if attack == "R1":
        new = daytime(hit, seed)
    elif attack in CUTS:
        new = split(hit, CUTS[attack])
    elif attack == "R3":
        new = recategorise(hit, low_risk, seed)
    else:
        new = recategorise(split(daytime(hit, seed), CUTS["R2a"]), low_risk, seed)
    new = new.assign(origin=new["trans_num"].str.split("-p").str[0])
    keep = keep.assign(origin=keep["trans_num"])
    out = pd.concat([keep, new], ignore_index=True)
    out["trans_ts"] = pd.to_datetime(out["trans_ts"])
    return out.sort_values(["trans_ts", "trans_num"], kind="stable", ignore_index=True)
