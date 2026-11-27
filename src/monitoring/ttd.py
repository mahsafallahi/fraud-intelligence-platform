"""Time to detection (Phase 8, item 2; definitions pre-registered in docs/phase8_design.md §14).

- Episode: a card's fraud transactions in time order; a new episode starts when the
  gap to the previous fraud transaction is more than 7 days.
- An episode belongs to the period in which its FIRST fraud transaction falls.
- First alert: the card's first alerted transaction (any label) at or after the
  episode's first fraud transaction.
- Detected: the first alert is no later than the episode's last fraud transaction.
- Lost before detection: the episode's fraud transactions and dollars strictly before
  the first alert; for an undetected episode, all of them. The alerted transaction
  itself is reported separately ("including the alerted transaction").
- Hours to detection: first alert time minus first fraud time.
Detection means "alert raised", not "card blocked".

Input: one row per transaction with card_key, trans_num, trans_ts, amt, is_fraud,
alert. The frame must hold every transaction from the period start until the last
episode ends (episodes can run into the following gap).
"""

import numpy as np
import pandas as pd

from src.models.evaluate import card_bootstrap

EPISODE_GAP = pd.Timedelta(days=7)
REQUIRED = ["card_key", "trans_num", "trans_ts", "amt", "is_fraud", "alert"]


def episodes(scored: pd.DataFrame, gap: pd.Timedelta = EPISODE_GAP) -> pd.DataFrame:
    """One row per episode: card_key, episode_no, start, end, n_fraud, fraud_usd."""
    f = scored.loc[scored["is_fraud"] == 1, ["card_key", "trans_num", "trans_ts", "amt"]]
    f = f.sort_values(["card_key", "trans_ts", "trans_num"], kind="stable", ignore_index=True)
    new = f.groupby("card_key", sort=False)["trans_ts"].diff().isna() | (
        f.groupby("card_key", sort=False)["trans_ts"].diff() > gap)
    f["episode_no"] = new.astype("int64").groupby(f["card_key"], sort=False).cumsum()
    return (f.groupby(["card_key", "episode_no"], sort=True)
              .agg(start=("trans_ts", "min"), end=("trans_ts", "max"),
                   n_fraud=("trans_ts", "size"), fraud_usd=("amt", "sum"))
              .reset_index())


def detection_table(scored: pd.DataFrame, period_start, period_end) -> pd.DataFrame:
    """Per episode starting in [period_start, period_end] (dates, inclusive)."""
    missing = [c for c in REQUIRED if c not in scored.columns]
    if missing:
        raise ValueError(f"missing columns: {missing}")
    s = scored.assign(trans_ts=pd.to_datetime(scored["trans_ts"]))
    first_day, last_day = pd.Timestamp(period_start), pd.Timestamp(period_end)
    ep = episodes(s)
    day = ep["start"].dt.normalize()
    ep = ep[(day >= first_day) & (day <= last_day)].reset_index(drop=True)

    alerts = s.loc[s["alert"].astype(bool), ["card_key", "trans_ts", "trans_num", "is_fraud", "amt"]]
    alerts = alerts.sort_values(["trans_ts", "trans_num"], kind="stable")
    fraud = s.loc[s["is_fraud"] == 1, ["card_key", "trans_ts", "amt"]]

    rows = []
    for e in ep.itertuples(index=False):
        a = alerts[(alerts["card_key"] == e.card_key) & (alerts["trans_ts"] >= e.start)]
        fr = fraud[(fraud["card_key"] == e.card_key) & (fraud["trans_ts"] >= e.start)
                   & (fraud["trans_ts"] <= e.end)]
        detected = len(a) > 0 and a["trans_ts"].iloc[0] <= e.end
        if detected:
            t1 = a["trans_ts"].iloc[0]
            before = fr[fr["trans_ts"] < t1]
            alerted_is_fraud = bool(a["is_fraud"].iloc[0] == 1)
            alerted_usd = float(a["amt"].iloc[0]) if alerted_is_fraud else 0.0
            rows.append(dict(card_key=e.card_key, start=e.start, end=e.end, n_fraud=e.n_fraud,
                             fraud_usd=e.fraud_usd, detected=True, first_alert=t1,
                             first_alert_is_fraud=alerted_is_fraud,
                             n_before=len(before), usd_before=float(before["amt"].sum()),
                             n_incl_alerted=len(before) + int(alerted_is_fraud),
                             usd_incl_alerted=float(before["amt"].sum()) + alerted_usd,
                             hours=(t1 - e.start) / pd.Timedelta(hours=1)))
        else:
            rows.append(dict(card_key=e.card_key, start=e.start, end=e.end, n_fraud=e.n_fraud,
                             fraud_usd=e.fraud_usd, detected=False, first_alert=pd.NaT,
                             first_alert_is_fraud=np.nan, n_before=len(fr),
                             usd_before=float(fr["amt"].sum()), n_incl_alerted=len(fr),
                             usd_incl_alerted=float(fr["amt"].sum()), hours=np.nan))
    return pd.DataFrame(rows)


def summarise(table: pd.DataFrame, n_boot: int = 500, seed: int = 42) -> dict:
    """Headline numbers with card-bootstrap 95% intervals (episodes resampled by card)."""
    d = table[table["detected"]]
    out = {
        "episodes": int(len(table)),
        "detected": int(table["detected"].sum()),
        "share_detected_on_first_fraud_txn": round(float((d["n_before"] == 0).mean()), 3),
        "fraud_txn_before_alert_median": float(d["n_before"].median()),
        "fraud_txn_before_alert_p90": float(d["n_before"].quantile(0.9)),
        "fraud_txn_before_alert_max": int(d["n_before"].max()),
        "usd_before_alert_total": round(float(d["usd_before"].sum()), 2),
        "usd_before_alert_median": round(float(d["usd_before"].median()), 2),
        "usd_incl_alerted_total": round(float(d["usd_incl_alerted"].sum()), 2),
        "hours_to_alert_median": round(float(d["hours"].median()), 2),
        "hours_to_alert_p90": round(float(d["hours"].quantile(0.9)), 2),
        "usd_undetected_total": round(float(table.loc[~table["detected"], "fraud_usd"].sum()), 2),
        "usd_fraud_total_in_episodes": round(float(table["fraud_usd"].sum()), 2),
        "first_alert_is_fraud_share": round(float(d["first_alert_is_fraud"].astype(float).mean()), 3),
    }
    det = table["detected"].to_numpy(dtype=float)
    lost = np.where(table["detected"], table["usd_before"], table["fraud_usd"]).astype(float)
    b = card_bootstrap(table["card_key"], lambda i: det[i].mean(), n_boot=n_boot, seed=seed)
    out["share_detected_ci"] = [round(b["low"], 3), round(b["high"], 3)]
    b = card_bootstrap(table["card_key"], lambda i: lost[i].sum(), n_boot=n_boot, seed=seed)
    out["usd_lost_total"] = round(float(lost.sum()), 2)
    out["usd_lost_total_ci"] = [round(b["low"], 2), round(b["high"], 2)]
    return out
