"""Public replay extract (Phase 8, item 11): the published/withheld lists, identifier checks,
random card ids that cannot be mapped back, and reconciliation. Synthetic frames here;
the real extract (local, git-ignored) is checked by the `gold`-marked test at the end."""

import hashlib
import json
import subprocess

import pandas as pd
import pytest

from src.replay import public_extract as px
from tests.conftest import PROJECT_ROOT

KEYS = [hashlib.md5(f"card{i}".encode()).hexdigest() for i in range(4)]     # like card_key = md5(card_hash)
HASHES = [f"hash{i}" for i in range(4)]


def synthetic():
    n = 12
    scores = pd.DataFrame({
        "trans_num": [f"t{i:03d}" for i in range(n)], "card_key": [KEYS[i % 4] for i in range(n)],
        "trans_ts": pd.date_range("2020-10-01", periods=n, freq="7h"), "amt": [10.0 + i for i in range(n)],
        "category": ["home"] * n, "channel": ["online"] * n, "age_band": [30] * n, "distance_km": [5.5] * n,
        "raw_score": [-1.0] * n, "probability_raw": [0.1] * n, "probability_calibrated": [0.1] * n,
        "alert": [i % 5 == 0 for i in range(n)], "urban": [1] * n, "merch_lat": [40.0] * n,
        "reasons": [json.dumps([{"feature": "amt", "value": 10.0, "contribution": 1.0},
                                {"feature": "urban", "value": 1, "contribution": 0.5}])] * n})
    labels = pd.DataFrame({"trans_num": scores["trans_num"], "is_fraud": [int(i % 4 == 0) for i in range(n)],
                           "release_ts": scores["trans_ts"] + pd.Timedelta(days=14)})
    states = pd.DataFrame({"trans_num": scores["trans_num"], "state": ["SC"] * n})
    return scores, labels, states


def tables(t=None):
    m = pd.DataFrame({"day": [pd.Timestamp("2020-10-01")], "metrics": [json.dumps({"alerts": 3, "feature_psi_7d": {"amt": 0.001}})]})
    a = pd.DataFrame({"day": [pd.Timestamp("2020-12-01")], "alarm": ["F2"], "level": ["warning"], "variable": ["card_txn_24h"],
                      "value": [0.2], "threshold": [0.1], "rule": ["7-day PSI >= 0.10"], "runbook": ["drift-alarm"]})
    p = pd.DataFrame({"decided_at": [pd.Timestamp("2020-11-15")], "challenger": ["b" * 64], "champion": ["a" * 64],
                      "promoted": [True], "details": [json.dumps({"challenger": "C1", "parity": {"rows": 3000, "mismatches": 0},
                                                                   "rule": {"rows": 10, "failed": []}})]})
    return {"transactions": t if t is not None else px.transactions(*synthetic()),
            "monitoring_daily": px.monitoring("primary", m), "alarms": px.alarms("primary", a),
            "promotions": px.promotions("primary", p)}


# ---------------------------------------------------------------- columns
def test_published_columns_only():
    tb = tables()
    px.check_columns(tb)
    assert list(tb["transactions"].columns) == list(px.TRANSACTION_COLUMNS)
    assert not set(tb["transactions"].columns) & {"card_key", "trans_num", "merch_lat", "urban"}


@pytest.mark.parametrize("col", ["card_key", "card_hash", "merch_lat", "home_long", "zip", "city", "job", "birth_year",
                                 "trans_num"])
def test_withheld_column_is_refused(col):            # positive control
    t = tables()["transactions"].assign(**{col: "x"})
    with pytest.raises(px.ExtractError, match="withheld"):
        px.check_columns({**tables(), "transactions": t})


def test_column_outside_the_published_list_is_refused():
    t = tables()["transactions"].assign(note="x")
    with pytest.raises(px.ExtractError, match="published list"):
        px.check_columns({**tables(), "transactions": t})


# ---------------------------------------------------------------- identifiers
def test_no_identifier_passes_and_planted_ones_are_found():
    tb = tables()
    px.check_no_identifiers(tb, KEYS + HASHES)
    planted = tb["transactions"].copy()
    planted.loc[0, "state"] = HASHES[1]                 # a card_hash value
    with pytest.raises(px.ExtractError, match="card_key or card_hash"):
        px.check_no_identifiers({**tb, "transactions": planted}, KEYS + HASHES)
    planted.loc[0, "state"] = KEYS[2]                   # a card_key (also 32 hex)
    with pytest.raises(px.ExtractError):
        px.check_no_identifiers({**tb, "transactions": planted}, KEYS + HASHES)


def test_urban_reason_values_hidden():
    t = tables()["transactions"]
    px.check_reasons(t)
    values = {r["feature"]: r["value"] for r in json.loads(t["reasons"].iloc[0])}
    assert values == {"amt": 10.0, "urban": "hidden"}
    bad = t.assign(reasons=json.dumps([{"feature": "urban", "value": 1, "contribution": 0.5}]))
    with pytest.raises(px.ExtractError, match="hidden"):
        px.check_reasons(bad)


# ---------------------------------------------------------------- random card ids
def test_card_ids_random_one_per_card_and_not_derived():
    t = px.transactions(*synthetic())
    px.check_card_ids(t, KEYS, HASHES)
    assert t["card_id"].nunique() == 4
    assert t["card_id"].str.fullmatch(r"c_[0-9a-f]{12}").all()
    scores = synthetic()[0].sort_values(["trans_ts", "trans_num"])
    # one id per card: rows of the same card share an id, different cards never do
    assert (t.groupby("card_id").size().sort_values().to_list()
            == scores.groupby("card_key").size().sort_values().to_list())


def test_two_builds_give_different_ids_and_no_mapping_is_returned():
    a, b = px.transactions(*synthetic()), px.transactions(*synthetic())
    assert not set(a["card_id"]) & set(b["card_id"])            # not a function of card_key
    assert "card_key" not in a.columns and not any(k in a.to_csv() for k in KEYS)


def test_derived_card_id_is_refused():                          # positive control
    t = px.transactions(*synthetic())
    t.loc[t["card_id"] == t["card_id"].iloc[0], "card_id"] = "c_" + hashlib.md5(KEYS[0].encode()).hexdigest()[:12]
    with pytest.raises(px.ExtractError, match="hash of a key"):
        px.check_card_ids(t, KEYS, HASHES)
    t2 = px.transactions(*synthetic())
    t2.loc[t2["card_id"] == t2["card_id"].iloc[0], "card_id"] = "c_" + KEYS[0][:12]
    with pytest.raises(px.ExtractError):
        px.check_card_ids(t2, KEYS, HASHES)


# ---------------------------------------------------------------- reconciliation
def test_reconciliation():
    t = px.transactions(*synthetic())
    exp = {"rows": 12, "fraud": 3, "alerts": 3, "cards": 4, "fraud_cards": 1, "days": 4}
    assert px.check_reconciles(t, exp) == exp
    with pytest.raises(px.ExtractError, match="reconcile"):
        px.check_reconciles(t, {**exp, "fraud": 4})


def test_output_folder_is_git_ignored():
    r = subprocess.run(["git", "check-ignore", "-q", "data/replay/public_extract/transactions.parquet"],
                       cwd=PROJECT_ROOT, check=False)
    assert r.returncode == 0
    tracked = subprocess.run(["git", "ls-files", "data/replay"], cwd=PROJECT_ROOT, capture_output=True, text=True,
                             check=True).stdout
    assert "public_extract" not in tracked


# ---------------------------------------------------------------- the real extract (local only)
@pytest.mark.gold
def test_real_extract(tmp_path):
    out = PROJECT_ROOT / "data" / "replay" / "public_extract"
    if not (out / "manifest.json").is_file():
        pytest.skip("gold: run scripts/build_public_extract.py first")
    import duckdb
    from src.replay.data import GOLD_DEV_DB
    assert sorted(p.name for p in out.iterdir()) == sorted([f"{n}.parquet" for n in px.TABLES] + ["manifest.json"])
    tb = {n: pd.read_parquet(out / f"{n}.parquet") for n in px.TABLES}
    with duckdb.connect(str(GOLD_DEV_DB), read_only=True) as con:
        cards = con.execute("select card_key, card_hash from dim_card").df()
        test_keys = {k for (k,) in con.execute("select distinct card_key from fact_transactions "
                                                "where trans_ts >= '2020-10-01' and trans_ts < '2021-01-01'").fetchall()}
    n_cards = len(test_keys)
    px.check_columns(tb)
    px.check_no_identifiers(tb, list(cards["card_key"]) + list(cards["card_hash"]))
    px.check_reasons(tb["transactions"])
    px.check_card_ids(tb["transactions"], test_keys, cards.loc[cards["card_key"].isin(test_keys), "card_hash"])
    assert tb["transactions"]["card_id"].nunique() == n_cards
    got = px.check_reconciles(tb["transactions"], {"rows": 281_521, "fraud": 936, "alerts": 969, "fraud_cards": 94,
                                                   "days": 92, "cards": n_cards})
    assert got["rows"] == 281_521
    raw = b"".join(p.read_bytes() for p in out.iterdir())
    assert not any(k.encode() in raw for k in list(cards["card_key"]) + list(cards["card_hash"]))


def test_identifier_scan_covers_every_text_column():
    """Every text column is scanned, whatever pandas calls its dtype (object or str)."""
    t = tables()["transactions"]
    text_cols = [c for c in t.columns if t[c].dtype == object or pd.api.types.is_string_dtype(t[c])]
    assert {"card_id", "category", "channel", "state", "reasons"} <= set(text_cols)
    for col in ("card_id", "category", "channel", "state", "reasons"):
        planted = t.copy()
        planted[col] = planted[col].astype(str)
        planted.loc[0, col] = HASHES[0]
        with pytest.raises(px.ExtractError):
            px.check_no_identifiers({**tables(), "transactions": planted}, KEYS + HASHES)
