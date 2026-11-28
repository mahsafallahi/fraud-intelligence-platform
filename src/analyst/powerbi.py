"""Tables for the Power BI report (Phase 8, item 3). Pure functions; scripts/export_powerbi.py writes them.

- Personal data: merchant coordinates, card_hash, job and the exact birth year never
  leave this module (assert_no_forbidden). The ZIP centroid in dim_location is public
  Census Gazetteer data, not a customer coordinate.
- Every fact row carries its period (train / gap / validation / test), so the report can
  mark the test quarter (user decision 2026-11-27: test labels included, clearly marked).
- State risk: fraud transactions / transactions per state, with a CARD-CLUSTER bootstrap
  interval (review fix b): whole cards are resampled within their state (a card's address
  never changes, so it lives in one state), 500 draws, seed 42, percentile 95%. States with
  fewer than 10 fraud cards are flagged too_few and get no interval. The Wilson interval is
  exported next to it as a labelled comparison only (it treats a card's transactions as
  independent, so it is too narrow).
"""

import numpy as np
import pandas as pd

from src.models.calibration import wilson_interval
from src.models.split import assign_split

FORBIDDEN_COLUMNS = {"merch_lat", "merch_long", "card_hash", "job", "birth_year", "home_lat", "home_long"}
TOO_FEW_FRAUD_CARDS = 10
N_BOOT = 500
SEED = 42
AGE_BAND_YEAR = 2020
TEST_NOTE = "test quarter: opened once in Phase 4; shown here retrospectively, not a new evaluation"


def assert_no_forbidden(name: str, df: pd.DataFrame) -> None:
    bad = sorted(FORBIDDEN_COLUMNS & set(df.columns))
    if bad:
        raise ValueError(f"{name} contains forbidden columns: {bad}")


def fact_table(fact: pd.DataFrame) -> pd.DataFrame:
    out = fact.drop(columns=[c for c in ("merch_lat", "merch_long") if c in fact.columns])
    out = out.assign(period=assign_split(out["trans_ts"]).to_numpy())
    out["is_test_quarter"] = out["period"] == "test"
    return out


def card_table(dim_card: pd.DataFrame) -> pd.DataFrame:
    out = dim_card.drop(columns=[c for c in ("card_hash", "job", "birth_year") if c in dim_card.columns])
    out["age_band_2020"] = ((AGE_BAND_YEAR - dim_card["birth_year"].astype("int64")) // 10) * 10
    return out


def state_of_card(fact: pd.DataFrame, dim_location: pd.DataFrame) -> pd.Series:
    """The one state of each card; raises if a card appears in two states."""
    f = fact[["card_key", "location_key"]].drop_duplicates().merge(
        dim_location[["location_key", "state"]], on="location_key", how="left", validate="m:1")
    n = f.groupby("card_key")["state"].nunique()
    if (n != 1).any():
        raise ValueError(f"{int((n != 1).sum())} cards are in more than one state")
    return f.drop_duplicates("card_key").set_index("card_key")["state"]


def state_risk(fact: pd.DataFrame, dim_location: pd.DataFrame, n_boot: int = N_BOOT,
               seed: int = SEED) -> pd.DataFrame:
    state = state_of_card(fact, dim_location)
    per_card = (fact.groupby("card_key")["is_fraud"].agg(n_txn="size", n_fraud="sum")
                    .join(state).reset_index())
    rng = np.random.default_rng(seed)
    rows = []
    for st, g in per_card.groupby("state", sort=True):
        n_txn, n_fraud = g["n_txn"].to_numpy("float64"), g["n_fraud"].to_numpy("float64")
        n_cards, n_fraud_cards = len(g), int((n_fraud > 0).sum())
        rate = n_fraud.sum() / n_txn.sum()
        too_few = n_fraud_cards < TOO_FEW_FRAUD_CARDS
        draws = rng.integers(0, n_cards, size=(n_boot, n_cards))  # drawn for every state: stable seeds
        if too_few:
            low = high = np.nan
        else:
            boot = n_fraud[draws].sum(axis=1) / n_txn[draws].sum(axis=1)
            low, high = np.percentile(boot, [2.5, 97.5])
        w_low, w_high = wilson_interval(n_fraud.sum(), n_txn.sum())
        rows.append({"state": st, "n_txn": int(n_txn.sum()), "n_fraud": int(n_fraud.sum()),
                     "n_cards": n_cards, "n_fraud_cards": n_fraud_cards, "fraud_rate": rate,
                     "boot_low": float(low), "boot_high": float(high), "too_few": too_few,
                     "wilson_low_comparison": float(w_low), "wilson_high_comparison": float(w_high)})
    return pd.DataFrame(rows)


def reference_numbers(fact_out: pd.DataFrame, states: pd.DataFrame) -> dict:
    """Numbers the finished report must show, for the owner to reconcile visuals."""
    f = fact_out.assign(fraud_amt=np.where(fact_out["is_fraud"] == 1, fact_out["amt"], 0.0))
    by_period = f.groupby("period").agg(transactions=("is_fraud", "size"), fraud=("is_fraud", "sum"),
                                        fraud_usd=("fraud_amt", "sum"))
    by_period["fraud_rate"] = by_period["fraud"] / by_period["transactions"]
    month = f["trans_ts"].dt.strftime("%Y-%m")
    monthly = f.groupby(month).agg(transactions=("is_fraud", "size"), fraud=("is_fraud", "sum"))
    return {
        "page1_by_period": {k: {c: (round(float(v), 6) if c in ("fraud_rate", "fraud_usd") else int(v))
                                for c, v in r.items()} for k, r in by_period.iterrows()},
        "page1_monthly": {k: {c: int(v) for c, v in r.items()} for k, r in monthly.iterrows()},
        "page5_states": int(len(states)),
        "page5_states_too_few": int(states["too_few"].sum()),
        "test_quarter_note": TEST_NOTE,
    }


def export_tables(tables: dict) -> dict:
    """{file stem: DataFrame} for the report; every table checked for forbidden columns."""
    fact = tables["fact_transactions"]
    out = {
        "fact_transactions": fact_table(fact),
        "dim_card": card_table(tables["dim_card"]),
        "dim_merchant": tables["dim_merchant"],
        "dim_date": tables["dim_date"],
        "dim_location": tables["dim_location"],
        "state_risk": state_risk(fact, tables["dim_location"]),
    }
    for name, df in out.items():
        assert_no_forbidden(name, df)
    return out
