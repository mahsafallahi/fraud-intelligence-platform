"""Build the public replay extract locally (Phase 8, item 11). Never publishes or uploads it.

    .venv/Scripts/python.exe scripts/build_public_extract.py

Writes to data/replay/public_extract/ (git-ignored, like all of data/replay/):
transactions.parquet (the 281,521 test-quarter rows with new random card ids and model
F's scores from the F-only champion replay), monitoring_daily.parquet, alarms.parquet and
promotions.parquet (primary and sensitivity runs, column `run`), and manifest.json
(columns, counts, check results, file hashes). The card_key -> card id mapping is never
written. Every check of src/replay/public_extract.py must pass, else nothing is written.
Reads test-quarter labels, so it refuses to run unless the pre-registration is pushed.
"""

import argparse
import hashlib
import json
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.replay import prereg  # noqa: E402
from src.replay import public_extract as px  # noqa: E402
from src.replay.data import GOLD_DEV_DB  # noqa: E402
from src.replay.store import open_read_only  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPLAY = PROJECT_ROOT / "data" / "replay"
OUT = REPLAY / "public_extract"
CHAMPION_ONLY = REPLAY / "primary-batch-champion" / "replay.duckdb"
RUNS = {"primary": REPLAY / "primary-batch" / "replay.duckdb",
        "sensitivity": REPLAY / "sensitivity-batch" / "replay.duckdb"}
# test quarter, published numbers (docs/model_results.md §12, docs/phase8_results.md §1-2)
EXPECTED = {"rows": 281_521, "fraud": 936, "alerts": 969, "fraud_cards": 94, "days": 92}


def query(path, sql):
    con = open_read_only(path)
    try:
        return con.execute(sql).df()
    finally:
        con.close()


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    prereg.require_pushed()

    scores = query(CHAMPION_ONLY, "select * from scores where role = 'champion'")
    labels = query(CHAMPION_ONLY, "select trans_num, is_fraud, release_ts from labels")
    with duckdb.connect(str(GOLD_DEV_DB), read_only=True) as con:
        states = con.execute("""select f.trans_num, l.state from fact_transactions f
                                join dim_location l using (location_key)
                                where f.trans_ts >= '2020-10-01' and f.trans_ts < '2021-01-01'""").df()
        cards = con.execute("select card_key, card_hash from dim_card").df()
        source = con.execute("""select count(*) n, sum(is_fraud) fraud, count(distinct card_key) cards
                                from fact_transactions where trans_ts >= '2020-10-01' and trans_ts < '2021-01-01'"""
                             ).fetchone()
    expected = {**EXPECTED, "cards": int(source[2])}
    if (int(source[0]), int(source[1])) != (EXPECTED["rows"], EXPECTED["fraud"]):
        raise SystemExit(f"STOP: Gold test quarter has {source[0]} rows / {source[1]} fraud")

    tables = {"transactions": px.transactions(scores, labels, states)}
    tables["monitoring_daily"] = px.pd.concat(
        [px.monitoring(r, query(p, "select day, metrics from monitoring_daily order by day")) for r, p in RUNS.items()],
        ignore_index=True)
    tables["alarms"] = px.pd.concat(
        [px.alarms(r, query(p, "select * from alarms order by day, alarm, variable")) for r, p in RUNS.items()],
        ignore_index=True)
    tables["promotions"] = px.pd.concat(
        [px.promotions(r, query(p, "select * from promotions order by decided_at")) for r, p in RUNS.items()],
        ignore_index=True)
    source_keys = set(scores["card_key"])
    del scores                                    # the only frame holding card_key next to the new ids' source

    t = tables["transactions"]
    px.check_columns(tables)
    px.check_no_identifiers(tables, list(cards["card_key"]) + list(cards["card_hash"]))
    px.check_reasons(t)
    px.check_card_ids(t, source_keys, cards.loc[cards["card_key"].isin(source_keys), "card_hash"])
    counts = px.check_reconciles(t, expected)

    if args.out.exists():
        shutil.rmtree(args.out)
    args.out.mkdir(parents=True)
    files = {}
    for name, frame in tables.items():
        path = args.out / f"{name}.parquet"
        frame.to_parquet(path, index=False)
        files[path.name] = {"rows": len(frame), "sha256": sha256(path), "columns": list(frame.columns)}
    manifest = {
        "built_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": "local only: not published, not uploaded",
        "source": "model F's champion-only replay of the test quarter (2020-10-01..2020-12-31); "
                  "monitoring, alarms and promotions of the primary (14-day) and sensitivity (30-day) runs",
        "card_ids": "random (secrets.token_hex), one per card, shuffled; the mapping to card_key was never written",
        "withheld": sorted(px.FORBIDDEN_COLUMNS) + ["serving.duckdb"],
        "reason_values_hidden": sorted(px.HIDDEN_REASON_FEATURES),
        "reconciliation": counts,
        "checks": ["columns: exactly the published list, no withheld column",
                   "no card_key or card_hash value, no 32-hex string in any text cell",
                   "card ids random, one per card, not a prefix or suffix of a key or of a hash of one",
                   "urban reason values hidden",
                   "rows, fraud, alerts, cards, fraud cards and days reconcile with the test quarter"],
        "files": files,
    }
    (args.out / "manifest.json").write_text(json.dumps(manifest, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({"out": str(args.out.relative_to(PROJECT_ROOT)), **counts,
                      "files": {k: v["rows"] for k, v in files.items()}}, indent=1))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
