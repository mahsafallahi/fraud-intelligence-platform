"""Stop condition S1: re-measure the design's pre-test numbers with committed code.

    .venv/Scripts/python.exe scripts/phase8_premeasure.py

docs/phase8_design.md was written from throwaway read-only scripts (2026-11-27). This
script recomputes every number it quotes from pre-test rows (trans_ts < 2020-10-01)
with the Phase 8 modules (src/monitoring, src/replay, src/analyst) and compares each
with the design's value at the design's printed precision. Exit code 1 on any
difference. No test-quarter row is loaded.
"""

import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

from src.analyst.powerbi import state_risk  # noqa: E402
from src.analyst.sqlcheck import scoped_connection  # noqa: E402
from src.api.bundle import load_bundle  # noqa: E402
from src.models.features import build_features  # noqa: E402
from src.models.split import assign_split  # noqa: E402
from src.monitoring import psi as P  # noqa: E402
from src.monitoring.signals import backlog  # noqa: E402
from src.monitoring.ttd import detection_table, episodes, summarise  # noqa: E402
from src.replay.data import GOLD_DEV_DB, model_frame  # noqa: E402

# The design's numbers (docs/phase8_design.md), at its printed precision
EXPECTED = {
    "val_rows": 228187, "val_alerts": 1000, "val_fraud": 979, "val_fraud_cards_F": 55, "val_fraud_cards_M": 47,
    "alerts_day_median": 11.0, "alerts_day_p10": 3.4, "alerts_day_p90": 21.2, "alerts_day_max": 31,
    "days_gt12": 35, "days_gt20": 9, "days_0": 2,
    "rolling7_min": 7.1, "rolling7_median": 11.4, "rolling7_max": 18.9,
    "backlog_5": 579, "backlog_10": 169, "backlog_12": 69, "backlog_15": 31, "backlog_20": 15, "backlog_30": 1,
    "backlog_50": 0, "backlog_12_end": 28,
    "txn_day_min": 1465, "txn_day_median": 2330, "txn_day_max": 4144,
    "episodes_7d": 883, "episodes_3d": 883, "episodes_30d": 883, "islands_24h": 910, "fraud_cards_pretest": 883,
    "episode_max_hours": 69.32, "episode_n_min": 2, "episode_n_median": 10, "episode_n_max": 19,
    "ttd_episodes": 101, "ttd_detected": 98, "ttd_first_txn_share": 0.847, "ttd_before_median": 0.0,
    "ttd_before_p90": 1.0, "ttd_before_max": 3, "ttd_usd_before": 4069.90, "ttd_usd_undetected": 3076.96,
    "ttd_usd_episodes": 527034.25, "ttd_hours_median": 0.0, "ttd_hours_p90": 1.27, "ttd_first_alert_fraud": 1.0,
    "psi_day_median": 0.0081, "psi_day_p95": 0.0277, "psi_day_max": 0.0371,
    "psi_sep_day_median": 0.0066, "psi_sep_day_p95": 0.0325, "psi_sep_day_max": 0.0363, "psi_sep_whole": 0.0003,
    "psi_week_n": 12, "psi_week_median": 0.0004, "psi_week_max": 0.0012, "psi_gap_max": 0.0388,
    "psi_train_month_max": 0.0114, "psi_train_month_argmax": "2019-12", "psi_train_month_second": 0.0086,
    "calib_2020-07": [0.394, 0.374], "calib_2020-08": [0.454, 0.468], "calib_2020-09": [0.467, 0.454],
    "val_fraud_night": 830, "val_fraud_amt_gt_500": 474, "val_fraud_amt_q": [15.53, 379.30, 1025.02],
    "states": 51, "states_lt10_fraud_cards": 16, "states_lt5_cards": 6, "state_cards": [1, 17.0, 73],
    "ctrl_amt_x1.2": [0.016, 0.072, 0.0079, 15.3], "ctrl_amt_x1.5": [0.068, 0.175, 0.0559, 47.5],
    "ctrl_hour_plus3": [0.034, 0.129, 0.0277, 14.5],
    # feature table: 7-day blocks max, Sep vs Jul-Aug, largest train month, largest day
    "feat_amt": [0.0008, 0.0002, 0.0008, 0.0090], "feat_hour": [0.0022, 0.0007, 0.0007, 0.0254],
    "feat_is_night": [0.0001, 0.0000, 0.0001, 0.0032], "feat_category": [0.0009, 0.0005, 0.0005, 0.0133],
    "feat_channel": [0.0005, 0.0001, 0.0001, 0.0056], "feat_distance_km": [0.0009, 0.0002, 0.0005, 0.0105],
    "feat_age_band": [0.0006, 0.0001, 0.0058, 0.0146], "feat_urban": [0.0002, 0.0000, 0.0001, 0.0040],
    # 0.0209: the design first said 0.0206, measured with validation-wide bins instead of
    # July-August bins for this column; corrected in the design (round-1 notes, 2026-11-28)
    "feat_secs_since_prev": [0.0200, 0.0209, 0.1990, 0.1855],
    "feat_amt_vs_card_median": [0.0018, 0.0006, 0.5703, 0.0226],
    "feat_card_txn_1h": [0.0075, 0.0066, 0.0536, 0.0742], "feat_card_txn_24h": [0.0629, 0.0513, 0.5135, 0.8404],
}
DECIMALS = {"alerts_day_p10": 1, "alerts_day_p90": 1, "rolling7_min": 1, "rolling7_median": 1, "rolling7_max": 1,
            "episode_max_hours": 2, "ttd_first_txn_share": 3, "ttd_usd_before": 2, "ttd_usd_undetected": 2,
            "ttd_usd_episodes": 2, "ttd_hours_p90": 2, "ttd_first_alert_fraud": 3}


def r(x, d=4):
    return round(float(x), d)


def ref_for(col, X):
    if col in P.NUMERIC:
        return P.numeric_reference(X[col])
    if col in P.CATEGORIES_FIXED:
        return P.categorical_reference(X[col], P.CATEGORIES_FIXED[col])
    return P.categorical_reference(X[col])


def measure() -> dict:
    m = {}
    bundle = load_bundle(PROJECT_ROOT / "models" / "F")
    frame = model_frame()
    hist = frame.drop(columns=["merch_lat", "merch_long", "is_fraud", "gender"])
    X = build_features(hist)
    prob = bundle.booster.predict(X[bundle.columns])
    split = assign_split(frame["trans_ts"])
    day = pd.to_datetime(frame["trans_ts"]).dt.normalize()
    df = frame[["trans_num", "card_key", "trans_ts", "amt", "is_fraud", "gender"]].assign(
        prob=prob, alert=prob >= bundle.threshold, day=day, split=split.to_numpy())
    v = df[df["split"] == "validation"]
    m["val_rows"], m["val_alerts"], m["val_fraud"] = len(v), int(v["alert"].sum()), int(v["is_fraud"].sum())
    fc = v[v["is_fraud"] == 1].groupby("gender")["card_key"].nunique()
    m["val_fraud_cards_F"], m["val_fraud_cards_M"] = int(fc["F"]), int(fc["M"])

    da = v.groupby("day")["alert"].sum()
    m |= {"alerts_day_median": float(da.median()), "alerts_day_p10": r(da.quantile(.1), 1),
          "alerts_day_p90": r(da.quantile(.9), 1), "alerts_day_max": int(da.max()), "days_gt12": int((da > 12).sum()),
          "days_gt20": int((da > 20).sum()), "days_0": int((da == 0).sum())}
    roll = da.rolling(7).mean().dropna()
    m |= {"rolling7_min": r(roll.min(), 1), "rolling7_median": r(roll.median(), 1), "rolling7_max": r(roll.max(), 1)}
    for c in (5, 10, 12, 15, 20, 30, 50):
        m[f"backlog_{c}"] = int(backlog(da.to_numpy(), c).max())
    m["backlog_12_end"] = int(backlog(da.to_numpy(), 12)[-1])
    dn = v.groupby("day").size()
    m |= {"txn_day_min": int(dn.min()), "txn_day_median": int(dn.median()), "txn_day_max": int(dn.max())}

    for name, gap in [("episodes_7d", 7), ("episodes_3d", 3), ("episodes_30d", 30)]:
        m[name] = len(episodes(df, pd.Timedelta(days=gap)))
    m["islands_24h"] = len(episodes(df, pd.Timedelta(hours=24)))
    m["fraud_cards_pretest"] = int(df.loc[df["is_fraud"] == 1, "card_key"].nunique())
    ep = episodes(df)
    m["episode_max_hours"] = r((ep["end"] - ep["start"]).max() / pd.Timedelta(hours=1), 2)
    m |= {"episode_n_min": int(ep["n_fraud"].min()), "episode_n_median": int(ep["n_fraud"].median()),
          "episode_n_max": int(ep["n_fraud"].max())}

    t = summarise(detection_table(df[df["day"] >= pd.Timestamp("2020-06-17")], "2020-07-01", "2020-09-23"))
    m |= {"ttd_episodes": t["episodes"], "ttd_detected": t["detected"],
          "ttd_first_txn_share": t["share_detected_on_first_fraud_txn"],
          "ttd_before_median": t["fraud_txn_before_alert_median"], "ttd_before_p90": t["fraud_txn_before_alert_p90"],
          "ttd_before_max": t["fraud_txn_before_alert_max"], "ttd_usd_before": t["usd_before_alert_total"],
          "ttd_usd_undetected": t["usd_undetected_total"], "ttd_usd_episodes": t["usd_fraud_total_in_episodes"],
          "ttd_hours_median": t["hours_to_alert_median"], "ttd_hours_p90": t["hours_to_alert_p90"],
          "ttd_first_alert_fraud": t["first_alert_is_fraud_share"]}

    vmask = (df["split"] == "validation").to_numpy()
    sref = P.numeric_reference(prob[vmask])
    daily = [P.psi(sref, g["prob"]) for _, g in v.groupby("day")]
    m |= {"psi_day_median": r(np.median(daily)), "psi_day_p95": r(np.quantile(daily, .95)), "psi_day_max": r(max(daily))}
    ja = v[v["day"] < "2020-09-01"]
    sep = v[v["day"] >= "2020-09-01"]
    jref = P.numeric_reference(ja["prob"])
    sd = [P.psi(jref, g["prob"]) for _, g in sep.groupby("day")]
    m |= {"psi_sep_day_median": r(np.median(sd)), "psi_sep_day_p95": r(np.quantile(sd, .95)),
          "psi_sep_day_max": r(max(sd)), "psi_sep_whole": r(P.psi(jref, sep["prob"]))}
    blocks = ((v["day"] - pd.Timestamp("2020-07-01")).dt.days // 7)
    wk = [P.psi(sref, g["prob"]) for k, g in v.groupby(blocks) if k < 12]
    m |= {"psi_week_n": len(wk), "psi_week_median": r(np.median(wk)), "psi_week_max": r(max(wk))}
    m["psi_gap_max"] = r(max(P.psi(sref, g["prob"]) for _, g in df[df["split"] == "gap"].groupby("day")))
    tm = df[df["split"] == "train"]
    months = {str(k): P.psi(sref, g["prob"]) for k, g in tm.groupby(tm["day"].dt.to_period("M"))}
    top = sorted(months.items(), key=lambda kv: -kv[1])
    m |= {"psi_train_month_max": r(top[0][1]), "psi_train_month_argmax": top[0][0],
          "psi_train_month_second": r(top[1][1])}

    for mo, g in v.groupby(v["day"].dt.to_period("M")):
        m[f"calib_{mo}"] = [r(g["prob"].mean() * 100, 3), r(g["is_fraud"].mean() * 100, 3)]
    vf = v[v["is_fraud"] == 1]
    m["val_fraud_night"] = int(X.loc[vf.index, "is_night"].sum())
    m["val_fraud_amt_gt_500"] = int((vf["amt"] > 500).sum())
    m["val_fraud_amt_q"] = [r(x, 2) for x in vf["amt"].quantile([.1, .5, .9])]

    con = scoped_connection(GOLD_DEV_DB, "pretest")
    try:
        fact = con.execute("select * from fact_transactions").df()
        loc = con.execute("select * from dim_location").df()
    finally:
        con.close()
    st = state_risk(fact, loc, n_boot=1)
    m |= {"states": len(st), "states_lt10_fraud_cards": int(st["too_few"].sum()),
          "states_lt5_cards": int((st["n_cards"] < 5).sum()),
          "state_cards": [int(st["n_cards"].min()), float(st["n_cards"].median()), int(st["n_cards"].max())]}

    def control(name, fn):
        shifted = fn(hist.copy(), vmask)
        s = bundle.booster.predict(build_features(shifted)[bundle.columns])[vmask]
        dd = [P.psi(sref, s[(v["day"] == d).to_numpy()]) for d in v["day"].unique()]
        m[name] = [r(np.median(dd), 3), r(max(dd), 3), r(P.psi(sref, s)), r((s >= bundle.threshold).sum() / 85, 1)]

    control("ctrl_amt_x1.2", lambda f, k: f.assign(amt=np.where(k, f["amt"] * 1.2, f["amt"])))
    control("ctrl_amt_x1.5", lambda f, k: f.assign(amt=np.where(k, f["amt"] * 1.5, f["amt"])))
    control("ctrl_hour_plus3", lambda f, k: f.assign(trans_ts=np.where(
        k, pd.to_datetime(f["trans_ts"]) + pd.Timedelta(hours=3), pd.to_datetime(f["trans_ts"]))))

    Xv, Xtr = X[vmask], X[(df["split"] == "train").to_numpy()]
    vday, tmon = v["day"].to_numpy(), tm["day"].dt.to_period("M").to_numpy()
    vblocks = blocks.to_numpy()
    ja_mask, sep_mask = (v["day"] < "2020-09-01").to_numpy(), (v["day"] >= "2020-09-01").to_numpy()
    for col in P.F1 + P.F2:
        ref = ref_for(col, Xv)
        b = max(P.psi(ref, Xv[col][vblocks == k]) for k in range(12))
        jr = ref_for(col, Xv[ja_mask])
        s = P.psi(jr, Xv[col][sep_mask])
        trm = max(P.psi(ref, Xtr[col][tmon == mm]) for mm in np.unique(tmon))
        dmax = max(P.psi(ref, Xv[col][vday == d]) for d in np.unique(vday))
        m[f"feat_{col}"] = [r(b), r(s), r(trm), r(dmax)]
    return m


def main() -> int:
    m = measure()
    diffs = {k: (m.get(k), v) for k, v in EXPECTED.items() if m.get(k) != v}
    print(json.dumps({"checked": len(EXPECTED), "differences": {k: {"measured": a, "design": b}
                                                                 for k, (a, b) in diffs.items()}}, indent=1,
                     default=str))
    return 1 if diffs else 0


if __name__ == "__main__":
    sys.exit(main())
