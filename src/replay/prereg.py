"""The Phase 8 pre-registration file and the guard that enforces it (rule G3, stop S2).

src/replay/preregistration.json holds every threshold, rule, date and seed of
docs/phase8_design.md §14. Anything that touches the test quarter
(2020-10-01..2020-12-31): the replay, the test time-to-detection, the red-team runs,
calls require_pushed() first. It refuses unless
- the file exists and is committed (no local change against HEAD), and
- its SHA-256 (LF line endings) equals the SHA-256 of the same file on origin/main,
  i.e. the rules were public before the run.
Pre-test work (validation dry checks, tests) does not need the guard.
"""

import hashlib
import json
import subprocess
from pathlib import Path

import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PREREG_PATH = PROJECT_ROOT / "src" / "replay" / "preregistration.json"
PREREG_GIT_PATH = "src/replay/preregistration.json"
TEST_FIRST = pd.Timestamp("2020-10-01")
TEST_LAST = pd.Timestamp("2020-12-31 23:59:59")


class PreregError(RuntimeError):
    """The pre-registration is missing, changed or not pushed."""


def sha256_lf(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _git(*args, cwd=PROJECT_ROOT) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=cwd, capture_output=True, timeout=60)


def load(path: Path = PREREG_PATH) -> dict:
    if not Path(path).is_file():
        raise PreregError(f"pre-registration file not found: {path}")
    return json.loads(Path(path).read_text(encoding="utf-8"))


def require_pushed(path: Path = PREREG_PATH, git=_git, git_path: str = PREREG_GIT_PATH) -> str:
    """Return the file's SHA-256 if it is committed and equal to origin/main; else raise."""
    path = Path(path)
    if not path.is_file():
        raise PreregError(f"pre-registration file not found: {path}")
    local = sha256_lf(path.read_bytes())
    if git("diff", "--quiet", "HEAD", "--", git_path).returncode != 0:
        raise PreregError("pre-registration file has uncommitted changes")
    pushed = git("show", f"origin/main:{git_path}")
    if pushed.returncode != 0:
        raise PreregError("pre-registration file is not on origin/main (not pushed)")
    remote = sha256_lf(pushed.stdout)
    if remote != local:
        raise PreregError(f"pre-registration SHA-256 {local[:12]} differs from origin/main {remote[:12]}")
    return local


def touches_test_quarter(start, end) -> bool:
    return pd.Timestamp(start) <= TEST_LAST and pd.Timestamp(end) >= TEST_FIRST


def guard(start, end, **kwargs) -> str | None:
    """require_pushed() when [start, end] overlaps the test quarter; None otherwise."""
    return require_pushed(**kwargs) if touches_test_quarter(start, end) else None
