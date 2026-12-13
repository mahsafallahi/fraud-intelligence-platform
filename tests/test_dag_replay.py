"""Phase 9 B2: the `replay_daily` DAG (read with ast: Airflow is not in .venv), its task helper,
and the three existing DAG files, which Phase 9 must not edit."""

import ast
import hashlib
import subprocess
import sys

import pytest

from src.pipeline import replay_task
from tests.conftest import PROJECT_ROOT

DAGS = PROJECT_ROOT / "src" / "airflow" / "dags"
# SHA-256 (LF line endings) of the existing DAG files at f453152, the start of Phase 9
EXISTING = {
    "bronze_transactions_daily.py": "64733bf1a9edc28301c3ad5cf49c83d5f2ea6c8283d0d57236c4ddc9e7290175",
    "bronze_reference_data.py": "8eb3671115438ff6895f00f3fb37b4afb04c988f845c8d9a5cb3f53df8d8641b",
    "gold_dbt.py": "e7bc7c85cec2d336c26f808f49bb381ac790b5ff0e96dc8bcd662264a65db79d",
}


def tree():
    return ast.parse((DAGS / "replay_daily.py").read_text(encoding="utf-8"))


def dag_kwargs() -> dict:
    for node in ast.walk(tree()):
        if isinstance(node, ast.FunctionDef) and node.name == "replay_daily":
            deco = node.decorator_list[0]
            assert isinstance(deco, ast.Call) and deco.func.id == "dag"
            return {k.arg: k.value for k in deco.keywords}
    raise AssertionError("no @dag function replay_daily")


def literal_strings(node) -> list[str]:
    return [n.value for n in ast.walk(node) if isinstance(n, ast.Constant) and isinstance(n.value, str)]


def test_dag_schedule_dates_and_concurrency():
    kw = dag_kwargs()
    assert ast.literal_eval(kw["dag_id"]) == "replay_daily"
    sched = kw["schedule"]
    assert sched.func.id == "CronDataIntervalTimetable" and ast.literal_eval(sched.args[0]) == "@daily"
    assert ast.literal_eval(sched.keywords[0].value) == "UTC"
    for key, expected in (("start_date", (2020, 10, 1)), ("end_date", (2020, 12, 31))):
        call = kw[key]
        assert tuple(ast.literal_eval(a) for a in call.args) == expected
    assert ast.literal_eval(kw["catchup"]) is True
    assert ast.literal_eval(kw["max_active_runs"]) == 1 and ast.literal_eval(kw["max_active_tasks"]) == 1
    defaults = {ast.literal_eval(k): v for k, v in zip(kw["default_args"].keys, kw["default_args"].values)}
    assert ast.literal_eval(defaults["retries"]) == 1


def test_tasks_commands_and_order():
    t = tree()
    tasks = {n.name: n for n in ast.walk(t) if isinstance(n, ast.FunctionDef)
             and any((d.func if isinstance(d, ast.Call) else d).id == "task" for d in n.decorator_list)}
    assert set(tasks) == {"check_prereg", "run_day", "run_day_champion", "check_day"}
    consts = {ast.literal_eval(n.value) for n in ast.walk(t) if isinstance(n, ast.Assign)
              and isinstance(n.value, ast.Constant)}
    assert {"primary", "airflow-primary", "airflow-primary-champion"} <= consts
    assert "--champion-only" in literal_strings(tasks["run_day_champion"])
    assert "--champion-only" not in literal_strings(tasks["run_day"])
    for name in ("check_prereg", "check_day"):    # checks never retry
        deco = tasks[name].decorator_list[0]
        assert {k.arg: ast.literal_eval(k.value) for k in deco.keywords} == {"retries": 0}
    for name in tasks:                             # every task goes through the allow-listed helper
        src = ast.unparse(tasks[name])
        assert "run_cli" in src and "AirflowFailException" in src
    chain = [n for n in ast.walk(t) if isinstance(n, ast.Expr) and isinstance(n.value, ast.BinOp)][0]
    assert ast.unparse(chain) == "check_prereg() >> run_day() >> run_day_champion() >> check_day()"


def test_dag_file_imports_nothing_heavy_at_parse_time():
    top = [n for n in tree().body if isinstance(n, (ast.Import, ast.ImportFrom))]
    mods = {(n.module if isinstance(n, ast.ImportFrom) else n.names[0].name) for n in top}
    assert mods == {"datetime", "pendulum", "airflow.sdk", "airflow.timetables.interval"}


@pytest.mark.parametrize("name", sorted(EXISTING))
def test_existing_dags_parse_and_are_unchanged(name):
    data = (DAGS / name).read_bytes()
    ast.parse(data.decode("utf-8"))
    assert hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest() == EXISTING[name]


def test_exactly_four_dag_files():
    assert sorted(p.name for p in DAGS.glob("*.py")) == sorted([*EXISTING, "replay_daily.py"])


def test_environment_allow_list_drops_airflow_secrets():
    env = {"PATH": "/usr/bin", "HOME": "/home/airflow", "LANG": "C.UTF-8",
           "AIRFLOW__CORE__FERNET_KEY": "x", "AIRFLOW__API_AUTH__JWT_SECRET": "x",
           "AIRFLOW_VAR_PII_HASH_SECRET": "x", "AIRFLOW_VAR_CENSUS_API_KEY": "x",
           "AIRFLOW__DATABASE__SQL_ALCHEMY_CONN": "x", "PYTHONPATH": "/opt/airflow/project", "DATA_DIR": "x"}
    out = replay_task.replay_env(env)
    assert out == {"PATH": "/usr/bin", "HOME": "/home/airflow", "LANG": "C.UTF-8"}   # positive control: kept
    assert replay_task.build_command(["check-prereg"]) == [
        "/opt/replay-venv/bin/python", "-m", "src.replay.cli", "check-prereg"]


class Fail(Exception):
    pass


@pytest.mark.parametrize("code, lines, outcome", [
    (0, ["noise", '{"ok": true}'], {"ok": True}),
    (0, ["no json"], replay_task.ReplayRuntimeError),
    (2, ['{"error": "OrderError"}'], Fail),
    (3, ['{"ok": false}'], Fail),
    (1, ["Traceback ..."], replay_task.ReplayRuntimeError),
    (-9, [], replay_task.ReplayRuntimeError),          # killed (e.g. the memory limit): retried
])
def test_exit_codes(code, lines, outcome):
    seen = {}

    def runner(cmd, cwd, env):
        seen.update(cmd=cmd, env=env)
        return code, lines
    if isinstance(outcome, dict):
        assert replay_task.run_cli(["run-day"], Fail, runner=runner) == outcome
    else:
        with pytest.raises(outcome):
            replay_task.run_cli(["run-day"], Fail, runner=runner)
    assert seen["cmd"][:3] == [replay_task.REPLAY_PYTHON, "-m", "src.replay.cli"]


def test_real_subprocess_with_the_allow_listed_environment():
    """The CLI runs as a subprocess with nothing but the allow-listed variables."""
    from src.replay import cli
    if cli.git_available() and subprocess.run(["git", "rev-parse", "--verify", "--quiet", "origin/main"],
                                              cwd=PROJECT_ROOT, capture_output=True).returncode != 0:
        pytest.skip("origin/main is not fetched here")
    out = replay_task.run_cli(["check-prereg"], Fail, python=sys.executable)
    assert out["prereg_sha256"] == cli.PREREG_SHA256[:12]
    with pytest.raises(Fail):
        replay_task.run_cli(["check-day", "--out", "does-not-exist-xyz", "--date", "2020-10-01"], Fail,
                            python=sys.executable)


# --- Phase 9 B3: the Airflow image ---------------------------------------------------------
def test_airflow_layer_keeps_the_requirements_it_was_built_with():
    """Airflow's own packages must not change (S13): its layer installs the frozen copy of
    requirements.txt as of the image build (29578ba), which has no duckdb or lightgbm."""
    req = PROJECT_ROOT / "docker" / "airflow" / "requirements-airflow.txt"
    # = SHA-256 of `git show 29578ba:requirements.txt`
    assert hashlib.sha256(req.read_bytes()).hexdigest() == \
        "f5571625c970faf65c6a818d80ae71217ce2742dcbd3ae025cf94ba30c24253f"
    assert req.read_text(encoding="utf-8").splitlines() == [
        "pandas==3.0.5", "pyarrow==25.0.1", "requests==2.34.2", "python-dotenv==1.2.3"]
    df = (PROJECT_ROOT / "docker" / "airflow" / "Dockerfile").read_text(encoding="utf-8")
    assert "COPY docker/airflow/requirements-airflow.txt /tmp/requirements.txt" in df
    assert "COPY requirements.txt" not in df
    ignore = (PROJECT_ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
    assert "!docker/airflow/requirements-airflow.txt" in ignore and "!requirements-replay.lock" in ignore


def test_replay_venv_is_separate_and_hash_pinned():
    df = (PROJECT_ROOT / "docker" / "airflow" / "Dockerfile").read_text(encoding="utf-8")
    block = df[df.index("COPY requirements-replay.lock"):]
    code = "\n".join(line for line in df.splitlines() if not line.lstrip().startswith("#"))
    assert "python -m venv /opt/replay-venv" in block and "--system-site-packages" not in code
    assert "/opt/replay-venv/bin/pip install --no-cache-dir --only-binary=:all: --no-deps --require-hashes" in block
    assert block.rstrip().endswith("USER airflow")
    assert replay_task.REPLAY_PYTHON == "/opt/replay-venv/bin/python"
    # Airflow's pip is called once, for Airflow itself, before the replay block
    assert df.count("RUN pip install") == 1 and df.index("RUN pip install") < df.index("/opt/replay-venv")


def test_compose_mounts_the_bundle_read_only():
    compose = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "- ./models:/opt/airflow/project/models:ro" in compose


def test_b4_override_raises_only_the_scheduler_limit():
    """Owner's decision 2026-12-13: 4096 MiB for the scheduler, for the B4 run only; the base file
    keeps 2560m, and the stack's limits stay below 8 GB."""
    import re
    over = (PROJECT_ROOT / "docker-compose.replay.yml").read_text(encoding="utf-8")
    code = [line for line in over.splitlines() if line.strip() and not line.lstrip().startswith("#")]
    assert code == ["services:", "  airflow-scheduler:", "    mem_limit: 4096m"]
    base = (PROJECT_ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    assert "mem_limit: 2560m" in base
    limits = {"postgres": 512, "airflow-apiserver": 1536, "airflow-scheduler": 4096, "airflow-dag-processor": 1024}
    assert sorted(re.findall(r"mem_limit: (\d+)([mg])", base)) == sorted(
        [("512", "m"), ("1", "g"), ("1536", "m"), ("2560", "m"), ("1", "g"), ("1", "g"), ("1", "g")])
    assert sum(limits.values()) < 8 * 1024
