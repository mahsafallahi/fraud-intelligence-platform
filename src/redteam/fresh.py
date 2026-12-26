"""Fresh attacks: written before model H was trained and never used in its training or tuning.

They keep the ideas of R1-R4 (time, splitting, category) but change every setting, and add
one new idea (smaller amounts), so they test whether H learned the weakness or only the exact
attacks it was shown (docs/hardening_design.md). As in attacks.py, only the raw fields a
fraudster controls change; features are rebuilt afterwards.

- N1 edge hours: same date, hour drawn uniformly from 6..9 and 18..21 (R1 uses 10..17).
- N2 slow, uneven split: pieces drawn uniformly from $40..$120 until the amount is used, the
  gap between pieces drawn uniformly from 20..90 minutes (R2 uses equal pieces 120 s apart).
  Payments of $120 or less are unchanged. A chain that would run past the end of the data
  is moved earlier as a whole.
- N3 next categories: drawn uniformly from the 4th to 6th lowest training fraud rates (R3
  uses the 1st to 3rd).
- N4 half amounts: every payment is halved (the fraudster settles for half the money).
- N5 combined: N1, then N2, then N3 (per resulting row).
"""

import numpy as np
import pandas as pd

from src.redteam.attacks import RAW_FIELDS, SEED, _order, check_raw, low_risk_categories, recategorise

FRESH_ATTACKS = ("N1", "N2", "N3", "N4", "N5")
EDGE_HOURS = np.array([6, 7, 8, 9, 18, 19, 20, 21])
PIECE_USD = (40.0, 120.0)
GAP_MINUTES = (20.0, 90.0)
LAST_MOMENT = pd.Timestamp("2020-12-31 23:59:00")


def edge_hours(rows: pd.DataFrame, seed: int = SEED) -> pd.DataFrame:
    out = _order(rows).copy()
    hours = np.random.default_rng(seed).choice(EDGE_HOURS, size=len(out))
    ts = pd.to_datetime(out["trans_ts"])
    out["trans_ts"] = ts.dt.normalize() + pd.to_timedelta(hours, unit="h") + (ts - ts.dt.floor("h"))
    return out


def uneven_pieces(cents: int, rng) -> list[int]:
    """Random pieces (cents) that add up to `cents`; a last piece under $1 joins the one before."""
    low, high = (int(round(x * 100)) for x in PIECE_USD)
    if cents <= high:
        return [cents]
    parts = []
    while cents > 0:
        p = min(cents, int(rng.integers(low, high + 1)))
        parts.append(p)
        cents -= p
    if parts[-1] < 100:
        parts[-2:] = [parts[-2] + parts[-1]]
    return parts


def slow_split(rows: pd.DataFrame, seed: int = SEED, last_moment: pd.Timestamp = LAST_MOMENT) -> pd.DataFrame:
    rng = np.random.default_rng(seed)
    out = []
    for r in _order(rows).itertuples(index=False):
        parts = uneven_pieces(int(round(r.amt * 100)), rng)
        if len(parts) == 1:
            out.append(r._asdict())
            continue
        gaps = np.concatenate([[0], rng.uniform(*GAP_MINUTES, size=len(parts) - 1) * 60]).cumsum().round()
        start = min(pd.Timestamp(r.trans_ts), last_moment - pd.Timedelta(seconds=float(gaps[-1])))
        for i, (p, g) in enumerate(zip(parts, gaps)):
            d = r._asdict()
            d.update(trans_num=f"{r.trans_num}-p{i}", amt=p / 100, trans_ts=start + pd.Timedelta(seconds=float(g)))
            out.append(d)
    return pd.DataFrame(out, columns=RAW_FIELDS)


def next_categories(train: pd.DataFrame) -> list[str]:
    """The 4th to 6th lowest fraud rates in training (R3 uses the first three)."""
    return low_risk_categories(train, n=6)[3:]


def half_amounts(rows: pd.DataFrame) -> pd.DataFrame:
    out = _order(rows).copy()
    out["amt"] = np.maximum(np.rint(out["amt"].to_numpy(dtype="float64") * 50), 1) / 100
    return out


def transform(attack: str, rows: pd.DataFrame, categories: list[str] | None = None, seed: int = SEED) -> pd.DataFrame:
    """The attacked version of the target rows, with `origin` = the original trans_num."""
    rows = check_raw(rows)
    if attack == "N1":
        new = edge_hours(rows, seed)
    elif attack == "N2":
        new = slow_split(rows, seed)
    elif attack == "N3":
        new = recategorise(rows, categories, seed)
    elif attack == "N4":
        new = half_amounts(rows)
    elif attack == "N5":
        new = recategorise(slow_split(edge_hours(rows, seed), seed), categories, seed)
    else:
        raise ValueError(f"unknown attack {attack!r}")
    return new.assign(origin=new["trans_num"].str.split("-p").str[0]).reset_index(drop=True)
