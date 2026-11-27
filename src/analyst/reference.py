"""Reference answers for the hand-written SQL exercises (Phase 8, item 1).

Every answer is computed in pandas (never in SQL), from the mart tables, so the
owner's SQL is checked against an independent implementation. The specs are in
sql/exercises/README.md; the column names, types and order here follow them
exactly. Q05's reference is the model's own feature code (build_features).

All functions are pure: they take DataFrames and return a DataFrame.
"""

import numpy as np
import pandas as pd

from src.models.calibration import wilson_interval
from src.models.features import build_features

EPISODE_GAP = pd.Timedelta(hours=24)
NIGHT_HOURS = (22, 23, 0, 1, 2, 3)
RULE_AMOUNT = 136.33
VALID_FIRST = pd.Timestamp("2020-07-01 00:00:00")
VALID_LAST = pd.Timestamp("2020-09-23 23:59:59")
TOO_FEW_FRAUD_CARDS = 10
BANDS = ["<20", "20-50", "50-100", "100-136.33", "136.33-300", "300-500", "500-1000", ">=1000"]


def _time_order(df: pd.DataFrame) -> pd.DataFrame:
    return df.sort_values(["card_key", "trans_ts", "trans_num"], kind="stable", ignore_index=True)


def _episodes(fact: pd.DataFrame) -> pd.DataFrame:
    """Fraud rows in time order with their episode number (Q01 rule)."""
    f = _time_order(fact.loc[fact["is_fraud"] == 1, ["card_key", "trans_num", "trans_ts", "amt"]])
    gap = f.groupby("card_key", sort=False)["trans_ts"].diff()
    new = gap.isna() | (gap > EPISODE_GAP)
    f["episode_no"] = new.astype("int64").groupby(f["card_key"], sort=False).cumsum().astype("int64")
    return f


def q01(fact: pd.DataFrame) -> pd.DataFrame:
    f = _episodes(fact)
    out = (f.groupby(["card_key", "episode_no"], sort=True)
             .agg(start_ts=("trans_ts", "min"), end_ts=("trans_ts", "max"),
                  n_txn=("trans_ts", "size"), fraud_usd=("amt", "sum"))
             .reset_index())
    out["n_txn"] = out["n_txn"].astype("int64")
    return out[["card_key", "episode_no", "start_ts", "end_ts", "n_txn", "fraud_usd"]]


def q02(fact: pd.DataFrame) -> pd.DataFrame:
    f = _time_order(fact[["card_key", "trans_num", "trans_ts", "is_fraud"]])
    secs = f.groupby("card_key", sort=False)["trans_ts"].diff().dt.total_seconds()
    f["secs"] = secs
    g = f.dropna(subset=["secs"]).groupby("is_fraud", sort=True)["secs"]
    out = pd.DataFrame({"n_with_prev": g.size().astype("int64"), "median_secs": g.median().astype("float64")})
    out = out.reset_index()
    out["is_fraud"] = out["is_fraud"].astype("int32")
    return out[["is_fraud", "n_with_prev", "median_secs"]]


def q03(fact: pd.DataFrame) -> pd.DataFrame:
    f = _episodes(fact)
    f = f.sort_values(["card_key", "episode_no", "trans_ts", "trans_num"], kind="stable", ignore_index=True)
    f["running_fraud_usd"] = f.groupby(["card_key", "episode_no"], sort=False)["amt"].cumsum()
    return f[["card_key", "episode_no", "trans_num", "trans_ts", "amt", "running_fraud_usd"]]


def q04(fact: pd.DataFrame, dim_merchant: pd.DataFrame) -> pd.DataFrame:
    f = fact.merge(dim_merchant[["merchant_key", "category"]], on="merchant_key", how="left",
                   validate="m:1")
    f["month"] = f["trans_ts"].dt.strftime("%Y-%m")
    f["fraud_amt"] = np.where(f["is_fraud"] == 1, f["amt"], 0.0)
    g = (f.groupby(["month", "category"], sort=True)
           .agg(n_txn=("is_fraud", "size"), n_fraud=("is_fraud", "sum"), fraud_usd=("fraud_amt", "sum"))
           .reset_index())
    g["n_txn"] = g["n_txn"].astype("int64")
    g["n_fraud"] = g["n_fraud"].astype("int64")
    g["fraud_rate"] = g["n_fraud"] / g["n_txn"]
    # ties: higher fraud dollars first, then category name A-Z
    g = g.sort_values(["month", "fraud_rate", "fraud_usd", "category"],
                      ascending=[True, False, False, True], kind="stable")
    g["rank"] = g.groupby("month", sort=False).cumcount().astype("int64") + 1
    out = g[g["rank"] <= 3].sort_values(["month", "rank"], ignore_index=True)
    return out[["month", "rank", "category", "n_txn", "n_fraud", "fraud_usd", "fraud_rate"]]


def q05(model_frame: pd.DataFrame) -> pd.DataFrame:
    """card_txn_24h from the model's feature code, one row per transaction."""
    feats = build_features(model_frame)
    out = pd.DataFrame({"trans_num": model_frame["trans_num"].to_numpy(),
                        "card_txn_24h": feats["card_txn_24h"].astype("int64").to_numpy()})
    return out.sort_values("trans_num", ignore_index=True)


def amount_band(amt: pd.Series) -> pd.Series:
    a = amt.to_numpy(dtype="float64")
    conds = [a < 20, a < 50, a < 100, a <= RULE_AMOUNT, a < 300, a < 500, a < 1000]
    return pd.Series(np.select(conds, BANDS[:-1], default=BANDS[-1]), index=amt.index)


def q06(fact: pd.DataFrame) -> pd.DataFrame:
    f = pd.DataFrame({"hour": fact["trans_ts"].dt.hour.astype("int64"),
                      "amt_band": amount_band(fact["amt"]), "is_fraud": fact["is_fraud"]})
    g = (f.groupby(["hour", "amt_band"], sort=False)
           .agg(n_txn=("is_fraud", "size"), n_fraud=("is_fraud", "sum")).reset_index())
    g["n_txn"] = g["n_txn"].astype("int64")
    g["n_fraud"] = g["n_fraud"].astype("int64")
    g["fraud_rate"] = g["n_fraud"] / g["n_txn"]
    g["_band_order"] = g["amt_band"].map({b: i for i, b in enumerate(BANDS)})
    g = g.sort_values(["hour", "_band_order"], ignore_index=True)
    return g[["hour", "amt_band", "n_txn", "n_fraud", "fraud_rate"]]


def q06b(fact: pd.DataFrame) -> pd.DataFrame:
    v = fact[(fact["trans_ts"] >= VALID_FIRST) & (fact["trans_ts"] <= VALID_LAST)]
    flag = v["trans_ts"].dt.hour.isin(NIGHT_HOURS) & (v["amt"] > RULE_AMOUNT)
    fraud = v["is_fraud"] == 1
    alerts, caught, n_fraud = int(flag.sum()), int((flag & fraud).sum()), int(fraud.sum())
    return pd.DataFrame({"alerts": [alerts], "fraud_caught": [caught],
                         "recall": [caught / n_fraud], "precision": [caught / alerts]}).astype(
        {"alerts": "int64", "fraud_caught": "int64"})


def q07(fact: pd.DataFrame, dim_merchant: pd.DataFrame) -> pd.DataFrame:
    multi = dim_merchant.groupby("merchant")["category"].nunique()
    names = set(multi[multi > 1].index)
    m = dim_merchant[dim_merchant["merchant"].isin(names)][["merchant_key", "merchant", "category"]]
    f = fact.merge(m, on="merchant_key", how="inner", validate="m:1")
    g = (f.groupby(["merchant", "category"], sort=True)
           .agg(n_txn=("is_fraud", "size"), n_fraud=("is_fraud", "sum")).reset_index())
    g["n_txn"] = g["n_txn"].astype("int64")
    g["n_fraud"] = g["n_fraud"].astype("int64")
    g["fraud_rate"] = g["n_fraud"] / g["n_txn"]
    return g[["merchant", "category", "n_txn", "n_fraud", "fraud_rate"]]


def q08(fact: pd.DataFrame, dim_location: pd.DataFrame) -> pd.DataFrame:
    f = fact.merge(dim_location[["location_key", "state"]], on="location_key", how="left",
                   validate="m:1")
    f["fraud_card"] = f["card_key"].where(f["is_fraud"] == 1)
    g = (f.groupby("state", sort=True)
           .agg(n_txn=("is_fraud", "size"), n_fraud=("is_fraud", "sum"),
                n_cards=("card_key", "nunique"), n_fraud_cards=("fraud_card", "nunique"))
           .reset_index())
    for c in ("n_txn", "n_fraud", "n_cards", "n_fraud_cards"):
        g[c] = g[c].astype("int64")
    g["fraud_rate"] = g["n_fraud"] / g["n_txn"]
    g["wilson_low"], g["wilson_high"] = wilson_interval(g["n_fraud"], g["n_txn"])
    g["too_few"] = g["n_fraud_cards"] < TOO_FEW_FRAUD_CARDS
    return g[["state", "n_txn", "n_fraud", "n_cards", "n_fraud_cards", "fraud_rate",
              "wilson_low", "wilson_high", "too_few"]]


def all_references(tables: dict, model_frame: pd.DataFrame) -> dict:
    """{exercise id: reference DataFrame} for the tables of one scope."""
    fact = tables["fact_transactions"]
    return {
        "q01": q01(fact), "q02": q02(fact), "q03": q03(fact),
        "q04": q04(fact, tables["dim_merchant"]), "q05": q05(model_frame),
        "q06": q06(fact), "q06b": q06b(fact), "q07": q07(fact, tables["dim_merchant"]),
        "q08": q08(fact, tables["dim_location"]),
    }
