"""The assistant image's pins and hashed lock (Phase 9, docs/phase9_design.md §16). Runs in CI."""

import re

from tests.conftest import PROJECT_ROOT

PIN = re.compile(r"^([A-Za-z0-9_.-]+)==(\S+)", re.M)


def norm(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def pins(name: str) -> dict[str, str]:
    return {norm(k): v for k, v in PIN.findall((PROJECT_ROOT / name).read_text(encoding="utf-8"))}


def hashes(name: str) -> dict[str, str]:
    text = (PROJECT_ROOT / name).read_text(encoding="utf-8")
    return {norm(n): h for n, h in re.findall(r"^([A-Za-z0-9_.-]+)==\S+ \\\n    --hash=sha256:([0-9a-f]{64})$", text, re.M)}


def test_assistant_pins_equal_the_tested_versions():
    assistant, ci = pins("requirements-assistant.txt"), pins("constraints-ci.txt")
    assert assistant and all(ci.get(k) == v for k, v in assistant.items())


def test_lock_holds_every_pin_and_only_tested_versions():
    lock, ci = pins("requirements-assistant.lock"), pins("constraints-ci.txt")
    assert pins("requirements-assistant.txt").items() <= lock.items()
    assert all(ci.get(k) == v for k, v in lock.items())
    assert not {"lightgbm", "scipy", "duckdb"} & set(lock)          # not needed by /ask


def test_every_lock_entry_has_one_hash_and_shared_wheels_match_the_api_lock():
    lock = hashes("requirements-assistant.lock")
    assert set(lock) == set(pins("requirements-assistant.lock"))
    api = hashes("requirements-api.lock")
    assert all(api[k] == h for k, h in lock.items() if k in api)
