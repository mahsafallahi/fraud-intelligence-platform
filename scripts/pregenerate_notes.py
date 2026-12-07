"""Pre-generate the Phase 7 analyst notes shown by the dashboard when Ollama is not running.

    .venv/Scripts/python.exe scripts/pregenerate_notes.py            # Ollama running

Selection rule (pre-registered in docs/phase8_design.md, item 11; label-free): the first
champion fraud alert (earliest trans_ts, then trans_num) of each replay week of the
PRIMARY run, weeks counted from 2020-10-01 (week 14 is the single day 2020-12-31).

Each note is written by the deterministic baseline of Phase 7 (src/agent/workflow.run_baseline,
not the tool-calling agent): the alert is scored in process by the model that raised it,
the frozen retrieval searches the pinned index, llama3.1 writes the two text sections,
the RAG citation validator checks them (one retry), and code renders the citations from
chunk metadata. The card token is never passed to the model: every message sent is checked
for the card token and the merchant coordinates (Phase 7 check "no_pii_to_llm"), and the
rendered note has no card token (render_markdown(card_key=None)).

Stops before generating when the live fingerprint (chat model digest and options, embedder
digest, index manifest hash, writer prompt hash) differs from the frozen Phase 7 record
(data/rag/eval/preregistration.json). Every Ollama call has a timeout (--chat-timeout,
--embed-timeout); a call that times out is recorded as a failed note, never retried
silently.

Output (committed): dashboard/notes/pregenerated.json: the fingerprint, the generation
date, and per note its replay week, alert id (first 8 characters of trans_num), day,
model bundle, status, validator outcome, checks and the rendered Markdown. No card key,
no coordinates.
"""

import argparse
import json
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pandas as pd
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from dashboard import note as dnote  # noqa: E402
from src.agent.checks import check_note  # noqa: E402
from src.agent.note import render_markdown  # noqa: E402
from src.agent.writer import prompt_hashes  # noqa: E402
from src.rag.config import RETRIEVAL  # noqa: E402
from src.rag.llm import OllamaChat  # noqa: E402
from src.rag.runmeta import fingerprint, ollama_version  # noqa: E402
from src.replay.store import open_read_only  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
STORE = PROJECT_ROOT / "data" / "replay" / "primary-batch" / "replay.duckdb"
REPLAY_START, REPLAY_END = date(2020, 10, 1), date(2020, 12, 31)
FROZEN_KEYS = ("llm_model", "llm_digest", "llm_options", "embed_model", "embed_digest", "index_manifest_sha256")


def first_per_week(alerts: pd.DataFrame, start: date = REPLAY_START, end: date = REPLAY_END) -> pd.DataFrame:
    """The first alert (earliest trans_ts, then trans_num) of each 7-day week counted from `start`."""
    a = alerts.sort_values(["trans_ts", "trans_num"]).copy()
    a["day"] = pd.to_datetime(a["day"]).dt.date
    a = a[(a["day"] >= start) & (a["day"] <= end)]
    a["week"] = [(d - start).days // 7 + 1 for d in a["day"]]
    first = a.groupby("week", sort=True).head(1).reset_index(drop=True)
    first["week_start"] = [start + timedelta(days=7 * (w - 1)) for w in first["week"]]
    first["week_end"] = [min(s + timedelta(days=6), end) for s in first["week_start"]]
    return first


def first_alert_per_week(store_path: Path = STORE) -> pd.DataFrame:
    """The first champion fraud alert of each replay week of a replay store (label-free selection)."""
    con = open_read_only(store_path)
    try:
        a = con.execute("""select trans_num, trans_ts, day, bundle_id from scores
                           where role = 'champion' and alert order by trans_ts, trans_num""").df()
    finally:
        con.close()
    return first_per_week(a)


def frozen_fingerprint() -> dict:
    d = json.loads(dnote.RAG_PREREG.read_text(encoding="utf-8"))
    return {**d["fingerprint"], "writer_prompt": d["agent_prompts"]["writer_system.txt"]}


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chat-timeout", type=float, default=300, help="seconds per chat call")
    parser.add_argument("--embed-timeout", type=float, default=120, help="seconds per embedding call")
    parser.add_argument("--out", type=Path, default=dnote.PREGENERATED)
    args = parser.parse_args(argv)

    retriever, records, embedder = dnote.rag_parts(embed_timeout=args.embed_timeout)
    llm = OllamaChat(model=dnote.chat_model(), timeout=args.chat_timeout)
    session = requests.Session()
    fp = {**fingerprint(llm.describe(), embedder.describe(), ollama_version(session), RETRIEVAL),
          "writer_prompt": prompt_hashes()["writer_system.txt"]}
    frozen = frozen_fingerprint()
    diff = {k: (frozen.get(k), fp.get(k)) for k in FROZEN_KEYS + ("writer_prompt",) if frozen.get(k) != fp.get(k)}
    if diff:
        print("STOP: the live fingerprint differs from the frozen Phase 7 record:")
        for k, (a, b) in diff.items():
            print(f"  {k}: frozen {a!r} live {b!r}")
        return 2

    alerts = first_alert_per_week()
    print(f"{len(alerts)} weeks, model {fp['llm_model']} ({fp['llm_digest'][:12]}), "
          f"index {fp['index_manifest_sha256'][:12]}")
    notes = []
    for a in alerts.itertuples():
        start = time.perf_counter()
        row = {"week": int(a.week), "week_start": a.week_start.isoformat(), "week_end": a.week_end.isoformat(),
               "alert_id": a.trans_num[:8], "day": a.day.isoformat(), "bundle": a.bundle_id[:12]}
        try:
            result, request, score = dnote.run_note(a.trans_num, a.bundle_id, retriever, records, llm)
        except requests.exceptions.Timeout as exc:          # a hung Ollama call: stopped by its timeout
            row.update(status="FAILED", error=f"timeout: {type(exc).__name__}",
                       seconds=round(time.perf_counter() - start, 1))
            notes.append(row)
            print(f"week {a.week:2d} {row['alert_id']} FAILED (timeout)")
            continue
        checks = check_note(result, {"kind": "alert", "request": request}, score.last_response)
        if not checks["no_pii_to_llm"]:
            raise SystemExit(f"STOP: a message to the LLM contained the card token or coordinates (week {a.week})")
        w = result.written
        row.update(
            status=result.note.status, turns=result.turns, tool_calls=result.tool_calls,
            seconds=round(result.seconds, 1), validator_ok=bool(w and w.ok),
            validator_errors=list(w.errors) if w else [],
            mechanical_claims=f"{sum(c['ok'] for c in w.claim_checks)}/{len(w.claim_checks)}" if w else "0/0",
            checks=checks, cited_chunks=list(result.note.cited_chunks),
            markdown=render_markdown(result.note, records, card_key=None))
        notes.append(row)
        print(f"week {a.week:2d} {row['alert_id']} {row['status']:12s} turns={row['turns']} "
              f"validator={'ok' if row['validator_ok'] else 'rejected'} checks={all(checks.values())} "
              f"mech={row['mechanical_claims']} {row['seconds']}s")

    out = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "selection_rule": "first champion fraud alert (earliest trans_ts, then trans_num) of each replay week "
                             "of the primary run, weeks counted from 2020-10-01",
           "workflow": "Phase 7 deterministic baseline (src/agent/workflow.run_baseline), not the tool-calling agent",
           "fingerprint": {k: fp[k] for k in ("ollama_version", "llm_model", "llm_digest", "llm_options",
                                              "embed_model", "embed_digest", "index_manifest_sha256",
                                              "writer_prompt", "retrieval")},
           "notes": notes}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(notes)} notes: {sum(n['status'] == 'ALERT' for n in notes)} complete, "
          f"{sum(n['status'] == 'INCOMPLETE' for n in notes)} incomplete, "
          f"{sum(n['status'] == 'FAILED' for n in notes)} failed -> {args.out.relative_to(PROJECT_ROOT)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
