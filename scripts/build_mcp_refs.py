"""Build the MCP txn_ref map (Phase 9, docs/phase9_design.md §8, change H).

    python scripts/build_mcp_refs.py [--out data/mcp/txn_refs.json]

Rows: model F's alerts in the replay quarter (data/replay/primary-batch-champion/replay.duckdb,
F as the only champion: 969 alerts) and the 10 Phase 7 agent cases (data/agent/cases.json).
Merchant coordinates come from Gold dev (data/gold/fraud_dev.duckdb, fact_transactions), read
only. Every build draws fresh random refs, so old refs stop working. Prints counts and the
map's SHA-256 only, never a row.
"""

import argparse
import hashlib
import json
import sys
from pathlib import Path

import duckdb

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.mcp_server.refs import build_map, write_map  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPLAY = PROJECT_ROOT / "data" / "replay" / "primary-batch-champion" / "replay.duckdb"
GOLD_DEV = PROJECT_ROOT / "data" / "gold" / "fraud_dev.duckdb"
CASES = PROJECT_ROOT / "data" / "agent" / "cases.json"
OUT = PROJECT_ROOT / "data" / "mcp" / "txn_refs.json"


def alert_rows(replay: Path = REPLAY, gold: Path = GOLD_DEV) -> list[dict]:
    with duckdb.connect(str(replay), read_only=True) as con:
        alerts = con.execute("""select trans_num, card_key, trans_ts, amt, category, day
                                from scores where role = 'champion' and alert order by trans_ts, trans_num""").df()
    with duckdb.connect(str(gold), read_only=True) as con:
        con.register("alerts", alerts)
        rows = con.execute("""select a.card_key, a.trans_ts, a.amt, a.category, a.day,
                                     f.merch_lat, f.merch_long
                              from alerts a join fact_transactions f using (trans_num)""").df()
    if len(rows) != len(alerts):
        raise SystemExit(f"coordinates missing for {len(alerts) - len(rows)} alert(s)")
    return [{"card_key": r.card_key, "trans_ts": r.trans_ts.isoformat(), "amt": float(r.amt),
             "category": r.category, "merch_lat": float(r.merch_lat), "merch_long": float(r.merch_long),
             "day": str(r.day)[:10]} for r in rows.itertuples()]


def case_rows(path: Path = CASES) -> list[dict]:
    cases = json.loads(path.read_text(encoding="utf-8"))["cases"]
    return [{**{k: c["request"][k] for k in ("card_key", "trans_ts", "amt", "category", "merch_lat", "merch_long")},
             "day": str(c["request"]["trans_ts"])[:10]} for c in cases.values()]


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)
    alerts, cases = alert_rows(), case_rows()
    data = build_map(alerts + cases)
    write_map(args.out, data)
    sha = hashlib.sha256(args.out.read_bytes()).hexdigest()
    print(f"{len(alerts)} alert refs + {len(cases)} agent-case refs = {len(data['refs'])}; sha256 {sha[:12]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
