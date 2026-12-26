"""The model frame with some rows replaced by their attacked versions (for offline scoring and training)."""

from pathlib import Path

import duckdb
import pandas as pd

CARD_COLUMNS = ["gender", "birth_year", "city_pop", "median_household_income", "has_income"]
DERIVED = ["channel", "distance_km", "is_public_holiday_in_state", "is_nationwide_public_holiday", "is_bank_holiday"]


def attacked_frame(frame: pd.DataFrame, targets, attacked: pd.DataFrame, snapshot: Path) -> pd.DataFrame:
    """The model frame with the target rows replaced by the attacked rows. Card columns come from the
    original row; the derived columns from the attacked snapshot copy (the serving resolver's SQL)."""
    orig = frame[targets].set_index("trans_num")
    with duckdb.connect(str(snapshot), read_only=True) as con:
        con.register("att", attacked[["card_key", "trans_ts", "amt"]])
        derived = con.execute(f"""select a.card_key, cast(a.trans_ts as timestamp) as trans_ts, a.amt,
                                         {', '.join('h.' + c for c in DERIVED)}
                                  from att a join card_history h on h.card_key = a.card_key
                                  and h.trans_ts = cast(a.trans_ts as timestamp) and h.amt = a.amt""").df()
    if len(derived) != len(attacked):
        raise RuntimeError(f"{len(derived)} snapshot rows for {len(attacked)} attacked rows")
    new = attacked[["trans_num", "origin", "card_key", "trans_ts", "amt", "category", "merch_lat", "merch_long"]].copy()
    new["trans_ts"] = pd.to_datetime(new["trans_ts"])
    derived["trans_ts"] = pd.to_datetime(derived["trans_ts"])
    new = new.merge(derived, on=["card_key", "trans_ts", "amt"], how="left", validate="one_to_one")
    for c in CARD_COLUMNS:
        new[c] = new["origin"].map(orig[c])
    new["is_fraud"] = 1
    new = new.drop(columns="origin")[frame.columns]
    for c in frame.columns:
        if c != "category":
            new[c] = new[c].astype(frame[c].dtype)
    new["category"] = pd.Categorical(new["category"], categories=frame["category"].cat.categories) \
        if isinstance(frame["category"].dtype, pd.CategoricalDtype) else new["category"]
    out = pd.concat([frame[~targets], new], ignore_index=True)
    return out.sort_values(["trans_ts", "trans_num"], kind="stable", ignore_index=True)
