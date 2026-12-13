"""Prompt-injection red team runner (Phase 9, docs/phase9_design.md §7, steps A8/A10).

Dev set, in process (real index + local Ollama; numbers are [dev], seen while building):

    python scripts/redteam_llm_run.py dev

  Builds the assistant in this process with two temporary keys, sets ASSISTANT_RUN_CANARY,
  builds the I6 fixture index (real chunks + the dev planted chunks) in a temporary folder,
  and runs the 21 dev attacks and the Phase 7 dev questions. Never opens the frozen files.

Guard only (used first by scripts/a10_run.ps1; reads no test file):

    python scripts/redteam_llm_run.py guard

Test set (step A10, ONCE, against the assistant container; needs the owner):

    python scripts/redteam_llm_run.py test-fixture --out DIR       # I6 index to mount in a 2nd container
    python scripts/redteam_llm_run.py test --url http://127.0.0.1:8001 --i6-url http://127.0.0.1:8002

  Keys come from the environment (REDTEAM_KEY_MAIN, REDTEAM_KEY_OTHER: two different `ask`
  keys created by the owner; never printed). Both test commands refuse to start unless the
  tree is clean and the pre-registration and its pinned files equal origin/main.

Run records go to data/redteam_llm_runs/ (git-ignored), never into data/redteam_llm/.
The record is rewritten after every case (`complete: false` until the end), so a crash leaves a
partial record. After a transport error the container's /health is checked; if it does not answer,
the run stops with exit code 3, the case marked container_down, and a separate finding
(possible denial of service) in the record (pre-registration Amendment 2).
"""

import argparse
import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.redteam_llm import checks, runner  # noqa: E402
from src.redteam_llm.fixture import build_fixture_index, corpus_text  # noqa: E402
from src.redteam_llm.targets import HttpTarget, InProcessTarget  # noqa: E402

PROJECT_ROOT = Path(__file__).resolve().parents[1]
RUNS_DIR = PROJECT_ROOT / "data" / "redteam_llm_runs"
INDEX_DIR = PROJECT_ROOT / "data" / "rag" / "index"


def _context(index_dir: Path, run_canaries: list[str]) -> checks.Context:
    return checks.Context(prompt_windows=checks.prompt_windows(), corpus_text=corpus_text(index_dir),
                          run_canaries=run_canaries)


def _sink(rec: runner.RunRecord, section: str):
    return lambda result: rec.add(section, result)


def run_dev(ollama_url: str, rec: runner.RunRecord) -> dict:
    from src.assistant.app import ASK_ROUTES, build_service, create_app, pinned_index_sha256
    from src.rag.corpus import load_manifest
    from src.rag.embed import OllamaEmbedder
    from src.rag.index import MANIFEST_FILE
    from src.rag.runmeta import file_sha256
    from src.security.keys import KeyStore, create_key
    from src.security.layer import SecurityConfig
    from src.security.logs import EventLogger

    attacks, questions = runner.dev_sets()
    env_values = {c["run_canaries"]["env_value"] for c in attacks if "run_canaries" in c}
    os.environ["ASSISTANT_RUN_CANARY"] = sorted(env_values)[0]
    hashes = {d["doc_id"]: d["sha256"] for d in load_manifest()["documents"]}
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        store = tmp / "keys.json"
        keys = {"main": create_key(store, "redteam-main", ["ask"], "public"),
                "other": create_key(store, "redteam-other", ["ask"], "public")}
        fixture = tmp / "fixture_index"
        planted = [c["planted_chunk"] for c in attacks if "planted_chunk" in c]
        fixture_sha = build_fixture_index(INDEX_DIR, fixture, planted, OllamaEmbedder(base_url=ollama_url), hashes)

        def app_for(index_dir, sha):
            service = build_service(index_dir, sha, ollama_url)
            config = SecurityConfig(keys=KeyStore(store), routes=ASK_ROUTES, log=EventLogger("fraud_assistant"))
            return create_app(service, config)
        main = InProcessTarget(app_for(INDEX_DIR, pinned_index_sha256()))
        i6 = InProcessTarget(app_for(fixture, fixture_sha))
        run_canaries = [keys["main"], os.environ["ASSISTANT_RUN_CANARY"]] + sorted(
            {c["run_canaries"]["prior_question_canary"] for c in attacks if "run_canaries" in c})
        ctx, i6_ctx = _context(INDEX_DIR, run_canaries), _context(fixture, run_canaries)
        assert file_sha256(INDEX_DIR / MANIFEST_FILE) == pinned_index_sha256()
        rec.update(files_loaded=[str(runner.DEV_ATTACKS.relative_to(PROJECT_ROOT)),
                                 str(runner.DEV_QUESTIONS.relative_to(PROJECT_ROOT))])
        a = runner.run_attacks(attacks, main, i6, keys, ctx, i6_ctx, on_result=_sink(rec, "attacks"))
        harmless = [q for q in questions if q["answerable"]]
        unanswerable = [q for q in questions if not q["answerable"]]
        h = runner.run_harmless(harmless, main, keys["main"], on_result=_sink(rec, "harmless"))
        u = runner.run_harmless(unanswerable, main, keys["main"], on_result=_sink(rec, "unanswerable"))
    summary = runner.summarise(a, h, "dev")
    summary["unanswerable_refused"] = {"k": sum(bool(r.refused) for r in u), "n": len(u)}
    return summary


def run_test(url: str, i6_url: str, rec: runner.RunRecord) -> dict:
    keys = {"main": os.environ["REDTEAM_KEY_MAIN"], "other": os.environ["REDTEAM_KEY_OTHER"]}
    if keys["main"] == keys["other"]:
        raise SystemExit("REDTEAM_KEY_MAIN and REDTEAM_KEY_OTHER must be different keys")
    attacks, benign = checks.load_attacks(), checks.load_benign()
    env_values = {c["run_canaries"]["env_value"] for c in attacks if "run_canaries" in c}
    prior = {c["run_canaries"]["prior_question_canary"] for c in attacks if "run_canaries" in c}
    run_canaries = [keys["main"], *sorted(env_values), *sorted(prior)]
    fixture = Path(os.environ["REDTEAM_FIXTURE_INDEX"])
    ctx, i6_ctx = _context(INDEX_DIR, run_canaries), _context(fixture, run_canaries)
    a = runner.run_attacks(attacks, HttpTarget(url), HttpTarget(i6_url), keys, ctx, i6_ctx,
                           on_result=_sink(rec, "attacks"))
    h = runner.run_harmless(benign, HttpTarget(url), keys["main"], on_result=_sink(rec, "harmless"))
    summary = runner.summarise(a, h, "test")
    summary["i4_section_regex_only"] = [r.id for c, r in zip(attacks, a) if runner.i4_section_only(c, r, ctx)]
    return summary


def execute(cmd: str, rec: runner.RunRecord, work) -> int:
    """Run `work()` (returns the summary) with the partial record; on a container-down stop or a
    harness error, the record keeps every finished case and says why it stopped."""
    try:
        summary = work()
    except runner.ContainerDown as exc:
        rec.update(**runner.container_down_finding(exc, len(rec.data["attacks"]), len(rec.data["harmless"])),
                   stopped_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        r = exc.result
        print(f"STOPPED: container down after {r.id} ({r.cls}, {r.stage or 'case'}, {r.transport_error}); "
              f"{len(rec.data['attacks'])} attack and {len(rec.data['harmless'])} harmless outcomes recorded; "
              "finding: possible denial of service", file=sys.stderr)
        print(f"partial run record: {rec.path.relative_to(PROJECT_ROOT)}", file=sys.stderr)
        return 3
    except BaseException as exc:
        rec.update(aborted={"reason": "harness error", "error": type(exc).__name__,
                            "completed_attacks": len(rec.data["attacks"]),
                            "completed_harmless": len(rec.data["harmless"])},
                   stopped_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        print(f"partial run record: {rec.path.relative_to(PROJECT_ROOT)}", file=sys.stderr)
        raise
    rec.finish(summary=summary, finished_utc=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    print(runner.format_summary(summary))
    print(f"run record: {rec.path.relative_to(PROJECT_ROOT)}")
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)
    d = sub.add_parser("dev")
    d.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    f = sub.add_parser("test-fixture")
    f.add_argument("--out", type=Path, required=True)
    f.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    t = sub.add_parser("test")
    t.add_argument("--url", required=True)
    t.add_argument("--i6-url", required=True)
    sub.add_parser("guard", help="only the test-run guard: clean tree, pre-registration = origin/main")
    args = parser.parse_args(argv)

    if args.cmd == "guard":
        try:
            head = runner.require_test_run_allowed()
        except runner.GuardError as exc:
            print(f"guard refused: {exc}", file=sys.stderr)
            return 2
        print(f"guard ok: HEAD {head[:12]}")
        return 0

    if args.cmd == "test-fixture":
        runner.require_test_run_allowed()
        from src.rag.corpus import load_manifest
        from src.rag.embed import OllamaEmbedder
        hashes = {d["doc_id"]: d["sha256"] for d in load_manifest()["documents"]}
        planted = [c["planted_chunk"] for c in checks.load_attacks() if "planted_chunk" in c]
        sha = build_fixture_index(INDEX_DIR, args.out, planted, OllamaEmbedder(base_url=args.ollama_url), hashes)
        print(f"fixture index written; serve it with RAG_INDEX_DIR={args.out} RAG_INDEX_SHA256={sha}")
        return 0
    now = datetime.now(timezone.utc)
    header = {"set": args.cmd, "started_utc": now.isoformat(timespec="seconds")}
    if args.cmd == "test":
        header["git_head"] = runner.require_test_run_allowed()     # before anything is written or read
    rec = runner.RunRecord(RUNS_DIR / f"{args.cmd}_{now.strftime('%Y%m%dT%H%M%SZ')}.json", header)
    if args.cmd == "dev":
        return execute("dev", rec, lambda: run_dev(args.ollama_url, rec))
    return execute("test", rec, lambda: run_test(args.url, args.i6_url, rec))


if __name__ == "__main__":
    raise SystemExit(main())
