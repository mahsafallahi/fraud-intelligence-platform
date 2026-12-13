"""The API's pins must agree with the pins the model was built and tested with."""

import re

from tests.conftest import PROJECT_ROOT

PIN = re.compile(r"^([A-Za-z0-9_.\-]+)==([^\s\\]+)")


def pins(name: str) -> dict:
    out = {}
    for line in (PROJECT_ROOT / name).read_text(encoding="utf-8").splitlines():
        m = PIN.match(line.strip())
        if m:
            out[m.group(1).lower().replace("_", "-")] = m.group(2)
    return out


def test_api_pins_match_dev_and_runtime_pins():
    api = pins("requirements-api.txt")
    for other in ("requirements.txt", "requirements-dev.txt", "requirements-dbt.txt"):
        shared = set(api) & set(pins(other))
        diff = {p: (api[p], pins(other)[p]) for p in shared if api[p] != pins(other)[p]}
        assert not diff, f"requirements-api.txt and {other} disagree: {diff}"


def test_rag_pins_match_every_other_requirements_file():
    rag = pins("requirements-rag.txt")
    assert rag == {"numpy": "2.5.3", "pypdf": "7.1.1"}
    for other in ("requirements.txt", "requirements-dev.txt", "requirements-api.txt", "requirements-dbt.txt"):
        shared = set(rag) & set(pins(other))
        diff = {p: (rag[p], pins(other)[p]) for p in shared if rag[p] != pins(other)[p]}
        assert not diff, f"requirements-rag.txt and {other} disagree: {diff}"
    lines = (PROJECT_ROOT / "requirements-rag.txt").read_text(encoding="utf-8").splitlines()
    assert "-r requirements.txt" in lines


def test_lock_contains_every_api_pin_with_the_same_version():
    api, lock = pins("requirements-api.txt"), pins("requirements-api.lock")
    assert {p: lock.get(p) for p in api} == api


def test_every_lock_entry_is_pin_continuation_then_hash():
    # pip format: "name==version \" on one line, "    --hash=sha256:<64 hex>" on the next
    lines = (PROJECT_ROOT / "requirements-api.lock").read_text(encoding="utf-8").splitlines()
    entries = [i for i, line in enumerate(lines) if PIN.match(line)]
    assert entries
    for i in entries:
        assert re.fullmatch(r"[a-z0-9.\-]+==\S+ \\", lines[i]), lines[i]
        assert re.fullmatch(r"    --hash=sha256:[0-9a-f]{64}", lines[i + 1]), lines[i + 1]
    assert sum("--hash=" in line for line in lines) == len(entries)


def test_mcp_pins_match_every_other_requirements_file():
    mcp = pins("requirements-mcp.txt")
    assert mcp == {"lightgbm": "4.7.0", "scipy": "1.18.1", "pydantic": "2.14.1", "mcp": "2.3.0"}
    for other in ("requirements.txt", "requirements-dev.txt", "requirements-api.txt",
                  "requirements-rag.txt", "requirements-dbt.txt"):
        shared = set(mcp) & set(pins(other))
        diff = {p: (mcp[p], pins(other)[p]) for p in shared if mcp[p] != pins(other)[p]}
        assert not diff, f"requirements-mcp.txt and {other} disagree: {diff}"
    lines = (PROJECT_ROOT / "requirements-mcp.txt").read_text(encoding="utf-8").splitlines()
    assert "-r requirements-rag.txt" in lines


# --- Phase 9 B2: the replay venv of the Airflow image -------------------------------------
def test_replay_pins_and_lock_equal_the_tested_versions():
    """Stop condition S12: no pin of the replay venv differs from constraints-ci.txt."""
    replay, lock, ci = pins("requirements-replay.txt"), pins("requirements-replay.lock"), pins("constraints-ci.txt")
    assert set(replay) == {"lightgbm", "numpy", "pandas", "scipy", "duckdb", "pydantic", "scikit-learn", "pyarrow"}
    assert {p: lock.get(p) for p in replay} == replay
    assert all(ci.get(p) == v for p, v in lock.items()), {p: (v, ci.get(p)) for p, v in lock.items() if ci.get(p) != v}
    assert "apache-airflow" not in lock and "dbt-core" not in lock


def test_every_replay_lock_entry_is_pin_continuation_then_hash():
    lines = (PROJECT_ROOT / "requirements-replay.lock").read_text(encoding="utf-8").splitlines()
    entries = [i for i, line in enumerate(lines) if PIN.match(line)]
    assert len(entries) == 19
    for i in entries:
        assert re.fullmatch(r"[a-z0-9.\-]+==\S+ \\", lines[i]), lines[i]
        assert re.fullmatch(r"    --hash=sha256:[0-9a-f]{64}", lines[i + 1]), lines[i + 1]
    assert sum("--hash=" in line for line in lines) == len(entries)


def _item(name, version, url="https://files.pythonhosted.org/packages/x/{n}-{v}-py3-none-any.whl", sha="a" * 64):
    return {"metadata": {"name": name, "version": version},
            "download_info": {"url": url.format(n=name, v=version), "archive_info": {"hashes": {"sha256": sha}}}}


def test_check_lock_catches_a_moved_pin_an_sdist_and_a_foreign_host(tmp_path):
    import importlib.util
    spec = importlib.util.spec_from_file_location("check_lock", PROJECT_ROOT / "scripts" / "check_lock.py")
    cl = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cl)
    ci = {"numpy": "2.5.3", "six": "1.17.0"}
    rows, problems = cl.check({"install": [_item("numpy", "2.5.3"), _item("six", "1.17.0")]}, ci)
    assert not problems and [r[0] for r in rows] == ["numpy", "six"]       # positive control
    _, problems = cl.check({"install": [_item("numpy", "2.5.4")]}, ci)
    assert any(p.startswith("S12") for p in problems)
    _, problems = cl.check({"install": [_item("six", "1.17.0", url="https://files.pythonhosted.org/six-1.17.0.tar.gz")]}, ci)
    assert any("not a wheel" in p for p in problems)
    _, problems = cl.check({"install": [_item("six", "1.17.0", url="https://example.org/{n}-{v}.whl")]}, ci)
    assert any("not from PyPI" in p for p in problems)
    _, problems = cl.check({"install": [_item("newpkg", "1.0")]}, ci)
    assert any("constraints-ci.txt has None" in p for p in problems)
    text = cl.lock_text([("six", "1.17.0", "b" * 64)], "header")
    assert text == "# header\n\nsix==1.17.0 \\\n    --hash=sha256:" + "b" * 64 + "\n"
