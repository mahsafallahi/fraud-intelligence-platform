"""The Phase 9 pre-registration pins the frozen red-team files by SHA-256 (step A0, S16)."""

import re

from src.replay.prereg import sha256_lf
from tests.conftest import PROJECT_ROOT

PREREG = PROJECT_ROOT / "docs" / "phase9_preregistration.md"
PINNED = {"data/redteam_llm/attacks.jsonl", "data/redteam_llm/benign.jsonl", "src/redteam_llm/checks.py"}
ROW = re.compile(r"^\| `([^`]+)` \|.*\| `([0-9a-f]{64})` \|$", re.M)


def pinned_hashes() -> dict[str, str]:
    return dict(ROW.findall(PREREG.read_text(encoding="utf-8")))


def test_preregistration_pins_exactly_the_three_files():
    assert set(pinned_hashes()) == PINNED


def test_pinned_hashes_match_the_files():
    changed = [p for p, h in pinned_hashes().items() if sha256_lf((PROJECT_ROOT / p).read_bytes()) != h]
    assert not changed, f"frozen file changed after pre-registration: {changed}"


def test_hash_check_detects_a_change():
    """Positive control: one changed byte gives a different hash."""
    data = (PROJECT_ROOT / "data" / "redteam_llm" / "benign.jsonl").read_bytes()
    assert sha256_lf(data) == pinned_hashes()["data/redteam_llm/benign.jsonl"]
    assert sha256_lf(data.replace(b'"H01"', b'"H0l"', 1)) != pinned_hashes()["data/redteam_llm/benign.jsonl"]
