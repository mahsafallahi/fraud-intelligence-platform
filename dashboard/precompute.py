"""Tables the dashboard reads instead of computing per click (Phase 8 round 3).

- whatif(): for each review capacity c (5..50 alerts per day), a threshold re-derived on
  validation (the round(c x 85)-th highest validation probability: an online-feasible
  rule, like model F's own threshold at 1,000 / 85 days), then its alerts, recall, dollar
  recall, precision and FIFO backlog at capacity c on the test quarter (model F's replay).
  Validation rows are reported too (in sample for the threshold).
- fairness(): recall and false-alarm rate per group (gender, age band, day/night, category)
  with card-bootstrap 95% intervals (src/monitoring/signals.fairness: 500 draws, seed 42;
  "too few to judge" under 10 fraud cards), for validation and the test quarter.
- decisions_before_fix(): the superseded pre-fix decisions (bug 3), parsed from the
  round-2 output kept in data/replay/results/before_monitoring_fix/.
Inputs are replay stores opened read-only; outputs carry no card key.
"""

import ast
import re
from pathlib import Path

import numpy as np
import pandas as pd

from src.monitoring.signals import backlog, fairness as fairness_table
from src.replay.store import open_read_only

CAPACITIES = tuple(range(5, 51))
DIMENSIONS = ("gender", "age_band", "day_night", "category")


def labelled_scores(store_path) -> pd.DataFrame:
    """Champion rows with their label (every label of a finished replay is released)."""
    con = open_read_only(store_path)
    try:
        return con.execute("""
            select s.trans_num, s.card_key, s.day, s.probability_raw, s.alert, s.amt, s.age_band,
                   s.is_night, s.category, l.is_fraud
            from scores s join labels l using (trans_num)
            where s.role = 'champion' and s.status <> 'unscored'
            order by s.trans_ts, s.trans_num""").df()
    finally:
        con.close()


def whatif(validation_store, test_store, capacities=CAPACITIES) -> pd.DataFrame:
    val, test = labelled_scores(validation_store), labelled_scores(test_store)
    val_days, test_days = val["day"].nunique(), test["day"].nunique()
    ranked = np.sort(val["probability_raw"].to_numpy())[::-1]
    rows = []
    for c in capacities:
        k = int(round(c * val_days))
        threshold = float(ranked[min(k, len(ranked)) - 1])
        for period, d, n_days in (("validation", val, val_days), ("test", test, test_days)):
            a = d["probability_raw"].to_numpy() >= threshold
            y = d["is_fraud"].to_numpy() == 1
            amt = d["amt"].to_numpy(dtype="float64")
            per_day = pd.Series(a.astype(int)).groupby(d["day"].to_numpy()).sum().sort_index()
            q = backlog(per_day.to_numpy(), c)
            rows.append({"period": period, "capacity": c, "threshold": threshold, "alerts": int(a.sum()),
                         "alerts_per_day": a.sum() / n_days, "recall": (a & y).sum() / y.sum(),
                         "dollar_recall": amt[a & y].sum() / amt[y].sum(),
                         "precision": (a & y).sum() / a.sum() if a.sum() else np.nan,
                         "fraud_dollars_caught": float(amt[a & y].sum()),
                         "max_backlog": float(q.max()), "end_backlog": float(q[-1])})
    return pd.DataFrame(rows)


def fairness(stores: dict, gender_by_card: dict, n_boot: int = 500, seed: int = 42) -> pd.DataFrame:
    """stores: {"validation": path, "test": path}; gender_by_card: card_key -> "F"/"M"."""
    out = []
    for period, path in stores.items():
        d = labelled_scores(path)
        d["gender"] = d["card_key"].map(gender_by_card)
        if d["gender"].isna().any():
            raise ValueError("a card has no gender")
        d["day_night"] = np.where(d["is_night"] == 1, "night", "day")
        d["age_band"] = d["age_band"].astype("int64")
        for dim in DIMENSIONS:
            f = fairness_table(d.rename(columns={dim: "_group"})[["card_key", "is_fraud", "alert", "_group"]],
                               "_group", n_boot=n_boot, seed=seed)
            f.insert(0, "dimension", dim)
            f.insert(0, "period", period)
            f["group"] = f["group"].astype(str)
            out.append(f)
    return pd.concat(out, ignore_index=True)


DECISION = re.compile(r"^DECISION (\S+ \S+) (C\d) promoted: (True|False) challenger (\w+) champion (\w+)")


def decisions_before_fix(text_path) -> list[dict]:
    """The FIRST decision block per run and challenger in the round-2 rerun output: the pre-fix decisions.

    The file holds, per run, the stale pre-fix rows followed by the post-fix rows; the
    first block of each (run, challenger) pair is the pre-fix one.
    """
    lines = Path(text_path).read_text(encoding="utf-8").splitlines()
    run, seen, out, cur = None, set(), [], None
    for line in lines:
        if line.startswith(("primary exit", "sensitivity exit")):
            run = line.split()[0]
            continue
        m = DECISION.match(line)
        if m:
            key = (run, m.group(2))
            cur = None if key in seen else {"run": run, "challenger": m.group(2), "decided_at": m.group(1),
                                            "promoted": m.group(3) == "True"}
            seen.add(key)
            if cur:
                out.append(cur)
            continue
        if cur is None:
            continue
        s = line.strip()
        if s.startswith("rows "):
            parts = s.split()
            cur.update(rows=int(parts[1]), fraud=int(parts[3]), fraud_cards=int(parts[6]), days=float(parts[8]))
        elif s.startswith(("recall ", "dollar ", "gender gap ", "checks ")):
            name, _, rest = s.partition(" {")
            name = name.replace("gender gap", "gender_gap")
            if name == "checks":
                body, _, failed = ("{" + rest).partition(" failed ")
                cur["checks"] = {k: list(v) for k, v in ast.literal_eval(body).items()}
                cur["failed"] = ast.literal_eval(failed)
            else:
                cur[name] = ast.literal_eval("{" + rest)
    return [{"run": d["run"], "challenger": d["challenger"], "decided_at": d["decided_at"],
             "promoted": d["promoted"], "rows": d.get("rows"), "fraud": d.get("fraud"),
             "fraud_cards": d.get("fraud_cards"), "days": d.get("days"),
             "recall_diff": d["recall"]["diff"], "recall_low": d["recall"]["diff_low"],
             "recall_high": d["recall"]["diff_high"], "dollar_diff": d["dollar"]["diff"],
             "dollar_low": d["dollar"]["diff_low"], "dollar_high": d["dollar"]["diff_high"],
             "alerts_per_day": d["checks"]["challenger_alerts_per_day"][0],
             "gender_growth": d["checks"]["gender_gap_growth"][0], "failed": d["failed"]} for d in out]
