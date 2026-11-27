"""The pre-registration guard (rule G3, stop condition S2) and the Gold access guard."""

import subprocess

import pytest

from src.replay import prereg
from src.replay.data import FORBIDDEN_DB, model_frame


def fake_git(pushed: bytes | None, dirty: bool = False):
    def git(*args, **kwargs):
        if args[0] == "diff":
            return subprocess.CompletedProcess(args, 1 if dirty else 0, b"", b"")
        if args[0] == "show":
            if pushed is None:
                return subprocess.CompletedProcess(args, 128, b"", b"fatal: not found")
            return subprocess.CompletedProcess(args, 0, pushed, b"")
        raise AssertionError(args)
    return git


@pytest.fixture
def file(tmp_path):
    p = tmp_path / "preregistration.json"
    p.write_bytes(b'{"a": 1}\r\n')
    return p


def test_pushed_and_equal_passes_with_lf_normalisation(file):
    h = prereg.require_pushed(file, git=fake_git(b'{"a": 1}\n'))
    assert h == prereg.sha256_lf(b'{"a": 1}\n')


@pytest.mark.parametrize("git, message", [
    (fake_git(None), "not on origin/main"),
    (fake_git(b'{"a": 2}\n'), "differs"),
    (fake_git(b'{"a": 1}\n', dirty=True), "uncommitted"),
])
def test_refuses_when_not_pushed_changed_or_dirty(file, git, message):
    with pytest.raises(prereg.PreregError, match=message):
        prereg.require_pushed(file, git=git)


def test_missing_file_refused(tmp_path):
    with pytest.raises(prereg.PreregError, match="not found"):
        prereg.require_pushed(tmp_path / "nope.json", git=fake_git(b""))


def test_guard_only_for_windows_touching_the_test_quarter(file):
    never = fake_git(None)  # would refuse if called
    assert prereg.guard("2020-07-01", "2020-09-30 23:59:59", path=file, git=never) is None
    with pytest.raises(prereg.PreregError):
        prereg.guard("2020-09-30", "2020-10-01", path=file, git=never)
    with pytest.raises(prereg.PreregError):
        prereg.guard("2020-12-31 12:00", "2021-01-05", path=file, git=never)


def test_model_frame_after_pretest_calls_the_guard(tmp_path):
    calls = []

    def refusing(start, end):
        calls.append((start, end))
        raise prereg.PreregError("refused")

    with pytest.raises(prereg.PreregError):
        model_frame(until="2020-10-02", gold=tmp_path / "x.duckdb", guard=refusing)
    assert calls  # refused before any file is opened


def test_airflow_gold_file_is_never_opened():
    with pytest.raises(ValueError, match="Airflow"):
        model_frame(gold=FORBIDDEN_DB)
