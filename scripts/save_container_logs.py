"""Save the assistant containers' logs before A10 teardown, allow-listed fields only (Phase 9).

    python scripts/save_container_logs.py --out data/redteam_llm_runs/a10_container_logs_<ts>.jsonl \
        --compose-service assistant --container fraud-assistant-i6

Called by scripts/a10_run.ps1 in `finally`, before the containers are removed, so a crash
(pre-registration Amendment 2: container down, possible denial of service) leaves evidence.

What is kept: only lines that are JSON objects whose keys are all in the §6 allow-list
(src/security/logs.py ALLOWED) and whose values hold nothing key-shaped. Everything else is
dropped and only counted: non-JSON lines (uvicorn start-up text, tracebacks), JSON lines with
any other field, and any line with an API-key pattern (`fip_`) or a long token-like run (a key
secret is 43 base64url characters, a hash 64 hex). From `docker inspect` only the container
state's Status, ExitCode, OOMKilled, StartedAt, FinishedAt and RestartCount are kept.
The output folder data/redteam_llm_runs/ is git-ignored. Prints counts only, never a line.
"""

import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.security.logs import ALLOWED  # noqa: E402

KEY_SHAPED = re.compile(r"fip_|[A-Za-z0-9_\-]{40,}")
STATE_FIELDS = ("Status", "ExitCode", "OOMKilled", "StartedAt", "FinishedAt")
TS = re.compile(r"^(\d{4}-\d\d-\d\dT[\d:.]+Z) ?(.*)$")


def _docker(*args) -> subprocess.CompletedProcess:
    return subprocess.run(["docker", *args], capture_output=True, timeout=120)


def filter_lines(lines: list[str]) -> tuple[list[dict], dict]:
    """(kept events as {"ts", "event"}, counts). A line is '<docker timestamp> <text>'."""
    kept, counts = [], {"kept": 0, "dropped_non_json": 0, "dropped_not_allow_listed": 0, "dropped_key_shaped": 0}
    for line in lines:
        m = TS.match(line.rstrip("\r\n"))
        ts, text = (m.group(1), m.group(2)) if m else (None, line.rstrip("\r\n"))
        if not text.strip():
            continue
        if KEY_SHAPED.search(text):
            counts["dropped_key_shaped"] += 1
            continue
        try:
            event = json.loads(text)
        except ValueError:
            counts["dropped_non_json"] += 1
            continue
        if not isinstance(event, dict) or not set(event) <= ALLOWED:
            counts["dropped_not_allow_listed"] += 1
            continue
        kept.append({"ts": ts, "event": event})
        counts["kept"] += 1
    return kept, counts


def container_state(name: str, docker=_docker) -> dict:
    r = docker("inspect", "--format", "{{json .State}}|{{.RestartCount}}", name)
    if r.returncode != 0:
        return {"found": False}
    state_json, _, restarts = r.stdout.decode("utf-8", "replace").strip().rpartition("|")
    try:
        state = json.loads(state_json)
    except ValueError:
        return {"found": True, "parsed": False}
    out = {k: state.get(k) for k in STATE_FIELDS}
    out["RestartCount"] = int(restarts) if restarts.strip().isdigit() else None
    return {"found": True, **out}


def collect(label: str, name: str, docker=_docker) -> list[dict]:
    r = docker("logs", "--timestamps", name)
    if r.returncode != 0:
        return [{"container": label, "found": False}]
    lines = (r.stdout.decode("utf-8", "replace") + "\n" + r.stderr.decode("utf-8", "replace")).splitlines()
    kept, counts = filter_lines(lines)
    kept.sort(key=lambda e: e["ts"] or "")
    return ([{"container": label, **e} for e in kept]
            + [{"container": label, "summary": counts, "state": container_state(name, docker)}])


def main(argv=None, docker=_docker) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--compose-service", default="assistant")
    p.add_argument("--container", action="append", default=[])
    args = p.parse_args(argv)
    targets = []
    r = docker("compose", "--profile", args.compose_service, "ps", "-aq", args.compose_service)
    main_id = r.stdout.decode().strip().splitlines()[0] if r.returncode == 0 and r.stdout.strip() else None
    targets.append(("main", main_id))
    targets += [(f"container:{c}", c) for c in args.container]
    rows = []
    for label, name in targets:
        rows += collect(label, name, docker) if name else [{"container": label, "found": False}]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text("".join(json.dumps(r, separators=(",", ":")) + "\n" for r in rows), encoding="utf-8")
    for row in rows:
        if "summary" in row or row.get("found") is False:
            print(f"logs {row['container']}: {row.get('summary', 'not found')}, state {row.get('state', {})}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
