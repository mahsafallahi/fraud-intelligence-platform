"""Run one command of `python -m src.replay.cli` for the Airflow DAG `replay_daily` (Phase 9, B2).

The replay needs LightGBM, which Airflow's environment does not have, so it runs with the
interpreter of its own virtualenv in the image (/opt/replay-venv, Python 3.12) as a
subprocess, the same pattern as dbt (src/pipeline/gold_dbt.py). Only an allow-list of
environment variables reaches it, so Airflow's secrets (Fernet key, JWT secret, PII key,
Census key) never do. Its output (one JSON line of counts) is streamed to the task log.

Outcome by exit code of the CLI:
- 0: success; the JSON result is returned.
- 2: order, state or pre-registration error, or a replay stop condition; 3: a failed
  check-day. Raised as `fail_with` (in Airflow: AirflowFailException), so the task fails
  at once: a retry cannot fix them.
- anything else (a crash, or a kill by the memory limit): ReplayRuntimeError, a normal
  failure, so the task's one retry applies.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
from collections.abc import Callable, Mapping
from pathlib import Path

from src.utils.paths import PROJECT_ROOT

log = logging.getLogger(__name__)

REPLAY_PYTHON = "/opt/replay-venv/bin/python"
FAIL_FAST_CODES = frozenset({2, 3})
# SYSTEMROOT/TEMP/TMP only matter on Windows (local tests); the image has none of them
ENV_ALLOWLIST = frozenset({"PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "TZ", "SYSTEMROOT", "TEMP", "TMP"})

Runner = Callable[[list[str], Path, dict[str, str]], tuple[int, list[str]]]


class ReplayRuntimeError(RuntimeError):
    """The replay process crashed (not an order or data problem); the task may retry."""


def replay_env(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    source = os.environ if environ is None else environ
    return {k: v for k, v in source.items() if k in ENV_ALLOWLIST}


def build_command(args: list[str], python: str = REPLAY_PYTHON) -> list[str]:
    return [python, "-m", "src.replay.cli", *args]


def stream_command(cmd: list[str], cwd: Path, env: dict[str, str]) -> tuple[int, list[str]]:
    lines = []
    with subprocess.Popen(cmd, cwd=cwd, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          text=True, encoding="utf-8", errors="replace") as process:
        for line in process.stdout:
            line = line.rstrip()
            lines.append(line)
            log.info("replay | %s", line)
        return process.wait(), lines


def run_cli(args: list[str], fail_with: type[Exception], runner: Runner = stream_command,
            cwd: Path = PROJECT_ROOT, python: str = REPLAY_PYTHON) -> dict:
    code, lines = runner(build_command(args, python), cwd, replay_env())
    result = None
    for line in reversed(lines):
        if line.startswith("{"):
            try:
                result = json.loads(line)
                break
            except json.JSONDecodeError:
                continue
    if code == 0:
        if result is None:
            raise ReplayRuntimeError("the replay exited 0 but printed no result")
        return result
    if code in FAIL_FAST_CODES:
        raise fail_with(f"replay {args[0]} refused or failed a check (exit {code}): {result}")
    raise ReplayRuntimeError(f"replay {args[0]} exited with code {code}")
