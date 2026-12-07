"""Public replay extract (Phase 8, item 11): what may leave the machine, and the checks.

Built locally into a git-ignored folder by scripts/build_public_extract.py; never
published or uploaded by this project's code. The published / withheld lists are those of
docs/phase8_design.md, item 11:

- Published: the test-quarter rows (281,521) with a NEW RANDOM card id (not card_key, which
  is md5(card_hash)), trans_ts, amount, category, channel, age_band, state, distance_km,
  model F's scores, alert and reasons, the label and its release time; plus the
  monitoring, alarm and promotion tables of the replay runs.
- Withheld: serving.duckdb, card_hash, card_key, home and merchant coordinates, ZIP, city,
  job, birth_year. The transaction id (trans_num) is not on the published list either and
  is dropped. In the reasons, the value of `urban` (not published) is replaced by "hidden".

Random card ids: one per card from the operating system's random source (secrets), in a
shuffled order; the card_key -> id mapping exists only in memory during the build and is
never written. A second build gives different ids.
"""

import json
import re
import secrets

import pandas as pd

TRANSACTION_COLUMNS = (
    "card_id", "trans_ts", "amt", "category", "channel", "age_band", "state", "distance_km",
    "raw_score", "probability_raw", "probability_calibrated", "alert", "reasons",
    "is_fraud", "label_release_ts",
)
MONITORING_COLUMNS = (
    "run", "day", "rows_day", "alerts", "alerts_7d_mean", "backlog", "score_psi_daily", "score_psi_7d",
    "feature_psi_7d", "psi_bundle", "label_days_in_window", "labelled_fraud", "observed", "expected",
    "oe", "oe_low", "oe_high", "recall", "recall_low", "recall_high",
)
ALARM_COLUMNS = ("run", "day", "alarm", "level", "variable", "value", "threshold", "rule", "runbook")
PROMOTION_COLUMNS = (
    "run", "decided_at", "challenger", "challenger_bundle", "champion_bundle", "promoted", "failed",
    "parity_rows", "parity_mismatches", "rows", "fraud", "fraud_cards", "days",
    "recall_challenger", "recall_champion", "recall_diff", "recall_diff_low", "recall_diff_high",
    "dollar_recall_challenger", "dollar_recall_champion", "dollar_recall_diff", "dollar_recall_diff_low",
    "dollar_recall_diff_high", "challenger_alerts_per_day", "gender_gap_challenger", "gender_gap_champion",
    "gender_gap_growth",
)
TABLES = {"transactions": TRANSACTION_COLUMNS, "monitoring_daily": MONITORING_COLUMNS,
          "alarms": ALARM_COLUMNS, "promotions": PROMOTION_COLUMNS}

# withheld (item 11) plus everything personal in the raw Sparkov data
FORBIDDEN_COLUMNS = {
    "card_key", "card_hash", "cc_num", "trans_num", "home_lat", "home_long", "lat", "long", "merch_lat",
    "merch_long", "centroid_lat", "centroid_long", "zip", "city", "job", "birth_year", "dob", "first", "last",
    "street", "gender", "urban", "unix_time", "merchant", "merchant_key", "location_key",
}
HIDDEN_REASON_FEATURES = {"urban"}        # values not published
MD5_LIKE = re.compile(r"\b[0-9a-f]{32}\b")
CARD_ID = re.compile(r"\Ac_[0-9a-f]{12}\Z")


class ExtractError(AssertionError):
    pass


def random_card_ids(card_keys) -> dict:
    """card_key -> fresh random id 'c_' + 12 hex characters (unique; never derived from the key)."""
    keys = sorted(set(card_keys))
    secrets.SystemRandom().shuffle(keys)
    ids = {}
    used = set()
    for k in keys:
        while True:
            new = "c_" + secrets.token_hex(6)
            if new not in used:
                break
        used.add(new)
        ids[k] = new
    return ids


def mask_reasons(reasons_json: str) -> str:
    out = []
    for r in json.loads(reasons_json):
        r = dict(r)
        if r.get("feature") in HIDDEN_REASON_FEATURES:
            r["value"] = "hidden"
        out.append(r)
    return json.dumps(out, separators=(",", ":"))


def transactions(scores: pd.DataFrame, labels: pd.DataFrame, states: pd.DataFrame) -> pd.DataFrame:
    """scores: F's replay rows (with card_key, trans_num); labels: trans_num, is_fraud, release_ts;
    states: trans_num, state. Returns the published table; the id mapping is not returned."""
    d = scores.merge(labels[["trans_num", "is_fraud", "release_ts"]], on="trans_num", how="left", validate="1:1")
    d = d.merge(states[["trans_num", "state"]], on="trans_num", how="left", validate="1:1")
    ids = random_card_ids(d["card_key"])
    d["card_id"] = d["card_key"].map(ids)
    del ids
    d["reasons"] = [mask_reasons(r) for r in d["reasons"]]
    d = d.rename(columns={"release_ts": "label_release_ts"})
    d = d.sort_values(["trans_ts", "trans_num"]).reset_index(drop=True)   # source order; trans_num then dropped
    return d[list(TRANSACTION_COLUMNS)]


def monitoring(run: str, m: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for day, js in zip(m["day"], m["metrics"]):
        x = json.loads(js)
        row = {"run": run, "day": pd.Timestamp(day)}
        for c in MONITORING_COLUMNS[2:]:
            v = x.get(c)
            row[c] = json.dumps(v, sort_keys=True) if isinstance(v, dict) else v
        rows.append(row)
    return pd.DataFrame(rows, columns=list(MONITORING_COLUMNS))


def alarms(run: str, a: pd.DataFrame) -> pd.DataFrame:
    return a.assign(run=run)[list(ALARM_COLUMNS)]


def promotions(run: str, p: pd.DataFrame) -> pd.DataFrame:
    rows = []
    for r in p.itertuples():
        d = json.loads(r.details)
        rule, parity = d.get("rule", {}), d.get("parity", {})
        checks = rule.get("checks", {})
        get = lambda *path: _dig(rule, path)  # noqa: E731
        rows.append({
            "run": run, "decided_at": pd.Timestamp(r.decided_at), "challenger": d.get("challenger"),
            "challenger_bundle": r.challenger, "champion_bundle": r.champion, "promoted": bool(r.promoted),
            "failed": ",".join(rule.get("failed", [])), "parity_rows": parity.get("rows"),
            "parity_mismatches": parity.get("mismatches"), "rows": rule.get("rows"), "fraud": rule.get("fraud"),
            "fraud_cards": rule.get("fraud_cards"), "days": rule.get("days"),
            "recall_challenger": get("recall", "challenger"), "recall_champion": get("recall", "champion"),
            "recall_diff": get("recall", "diff"), "recall_diff_low": get("recall", "diff_low"),
            "recall_diff_high": get("recall", "diff_high"),
            "dollar_recall_challenger": get("dollar_recall", "challenger"),
            "dollar_recall_champion": get("dollar_recall", "champion"),
            "dollar_recall_diff": get("dollar_recall", "diff"),
            "dollar_recall_diff_low": get("dollar_recall", "diff_low"),
            "dollar_recall_diff_high": get("dollar_recall", "diff_high"),
            "challenger_alerts_per_day": checks.get("challenger_alerts_per_day", {}).get("value"),
            "gender_gap_challenger": get("gender_gap", "challenger"),
            "gender_gap_champion": get("gender_gap", "champion"),
            "gender_gap_growth": checks.get("gender_gap_growth", {}).get("value"),
        })
    return pd.DataFrame(rows, columns=list(PROMOTION_COLUMNS))


def _dig(d, path):
    for k in path:
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


# ---------------------------------------------------------------- checks
def check_columns(tables: dict) -> None:
    """Exactly the published columns, and none of the withheld ones (positive control in the tests)."""
    if set(tables) != set(TABLES):
        raise ExtractError(f"unexpected tables {sorted(set(tables) ^ set(TABLES))}")
    for name, frame in tables.items():
        cols = set(frame.columns)
        bad = cols & FORBIDDEN_COLUMNS
        if bad:
            raise ExtractError(f"{name}: withheld columns present {sorted(bad)}")
        if list(frame.columns) != list(TABLES[name]):
            raise ExtractError(f"{name}: columns differ from the published list: {sorted(cols ^ set(TABLES[name]))}")


def check_no_identifiers(tables: dict, secrets_to_find) -> None:
    """No card_key / card_hash value and no 32-hex (md5-like) string anywhere, in any text cell."""
    needles = {str(s) for s in secrets_to_find if s}
    for name, frame in tables.items():
        for col in frame.columns:
            s = frame[col]
            if not (s.dtype == object or pd.api.types.is_string_dtype(s)):   # pandas 3: text is "str", not object
                continue
            text = "\n".join(str(v) for v in frame[col].dropna().unique())
            if MD5_LIKE.search(text):
                raise ExtractError(f"{name}.{col}: a 32-hex (md5-like) string is present")
            if any(n in text for n in needles):
                raise ExtractError(f"{name}.{col}: a card_key or card_hash value is present")


def check_reasons(t: pd.DataFrame) -> None:
    for js in t["reasons"].unique():
        for r in json.loads(js):
            if r["feature"] in HIDDEN_REASON_FEATURES and r["value"] != "hidden":
                raise ExtractError(f"reason value of {r['feature']} is not hidden")


def check_card_ids(t: pd.DataFrame, source_card_keys, source_card_hashes) -> None:
    """Ids look random (c_ + 12 hex), one per source card, and none is a prefix of a hash of a key."""
    import hashlib
    ids = t["card_id"].unique()
    if not all(CARD_ID.match(i) for i in ids):
        raise ExtractError("card ids not of the form c_ + 12 hex")
    if len(ids) != len(set(source_card_keys)):
        raise ExtractError(f"{len(ids)} card ids for {len(set(source_card_keys))} cards")
    derived = set()
    for s in list(source_card_keys) + list(source_card_hashes):
        for algo in ("md5", "sha1", "sha256"):
            h = hashlib.new(algo, str(s).encode()).hexdigest()
            derived |= {h[:12], h[-12:]}
        derived |= {str(s)[:12], str(s)[-12:]}
    hit = {i[2:] for i in ids} & derived
    if hit:
        raise ExtractError(f"{len(hit)} card ids equal a prefix/suffix of a key or of a hash of a key")


def check_reconciles(t: pd.DataFrame, expected: dict) -> dict:
    got = {"rows": len(t), "fraud": int(t["is_fraud"].sum()), "alerts": int(t["alert"].sum()),
           "cards": int(t["card_id"].nunique()), "fraud_cards": int(t.loc[t["is_fraud"] == 1, "card_id"].nunique()),
           "days": int(pd.to_datetime(t["trans_ts"]).dt.normalize().nunique())}
    diff = {k: (expected[k], got[k]) for k in expected if expected[k] != got[k]}
    if diff:
        raise ExtractError(f"does not reconcile with the test quarter: {diff}")
    return got
