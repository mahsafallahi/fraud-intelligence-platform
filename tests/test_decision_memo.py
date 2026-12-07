"""The Phase 8 decision memo: one page, no jargon, and every number taken from docs/phase8_results.md."""

import re

from tests.conftest import PROJECT_ROOT

MEMO = (PROJECT_ROOT / "docs" / "decision_memo_phase8.md").read_text(encoding="utf-8")
RESULTS = (PROJECT_ROOT / "docs" / "phase8_results.md").read_text(encoding="utf-8")
NUMBER = re.compile(r"\$?\d+(?:,\d{3})*(?:\.\d+)?%?")
JARGON = ("recall", "precision", "PSI", "SHAP", "bootstrap", "log-odds", "threshold", "champion", "challenger",
          "calibration", "p90", "A1", "A3", "A4", "A5", "F1", "F2")


def body(text: str) -> str:
    """The memo without its source file name (a path, not a number)."""
    return text.replace("`docs/phase8_results.md`", "")


def in_results(token: str) -> bool:
    if token in RESULTS:
        return True
    if token.endswith("%"):                                   # 49.7% is written 0.497 in the results
        value = float(token[:-1].replace(",", "")) / 100
        return any(f"{value:.{d}f}" in RESULTS for d in (2, 3, 4))
    return False


def test_every_number_comes_from_the_results():
    missing = [n for n in NUMBER.findall(body(MEMO)) if not in_results(n)]
    assert not missing, missing


def test_number_check_positive_control():
    assert not in_results("$12,345.67") and not in_results("42.42%")


def test_one_page_without_jargon_and_with_the_limitations():
    words = len(body(MEMO).split())
    assert words <= 650, words
    found = [j for j in JARGON if re.search(rf"\b{re.escape(j)}\b", body(MEMO), re.I)]
    assert not found, found
    assert "simulated" in MEMO.split("\n\n")[2]                # the first paragraph after the header
    for limitation in ("9.84", "1.27", "All\n  five hurt badly", "30 days", "not read by a person"):
        assert limitation.replace("\n  ", " ") in " ".join(MEMO.split()), limitation
