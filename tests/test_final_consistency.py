"""What a reviewer would catch: the published numbers agree wherever they are shown, every source the
site cites exists, no card reads as a ratio over zero, one frozen threshold, and the fraud colour only
on fraud. Reads committed files only; computes nothing. (The licensed font: tests/test_fonts.py.)"""

import html
import json
import re
import subprocess
from functools import cache

import pytest

from tests.conftest import PROJECT_ROOT

LANGS = ("fa", "en", "ar")
SITE = PROJECT_ROOT / "site"
DOCS = ("README.md", "docs/PROJECT_STATUS.md", "docs/model_card.md", "docs/api_design.md")
DIGITS = {ord(c): str(i % 10) for i, c in enumerate("".join(map(chr, [*range(0x06F0, 0x06FA), *range(0x0660, 0x066A)])))}
DIGITS |= {0x066A: "%", 0x066B: ".", 0x066C: ",", 0x2066: None, 0x2069: None}     # separators and isolates
RED = ("#B21E35", "#FF6E80")
THRESHOLD = "0.2940968658100669"


@cache
def read(path: str) -> str:
    """A committed text file with Persian and Arabic digits and separators as Latin ones."""
    return (PROJECT_ROOT / path).read_text(encoding="utf-8").translate(DIGITS)


@cache
def tracked() -> tuple[str, ...]:
    out = subprocess.run(["git", "ls-files", "-z"], cwd=PROJECT_ROOT, capture_output=True, check=True).stdout
    return tuple(x for x in out.decode("utf-8").split("\0") if x)


# ---------------------------------------------------------------- a. published numbers
# pattern -> the values its groups may take; the second pair is the offline budget, labelled as such
DOC_NUMBERS = {
    r"\bTP (\d[\d,]*)\b": {("800",)}, r"\bFP (\d[\d,]*)\b": {("169",)},
    r"\bFN (\d[\d,]*)\b": {("136",)}, r"\bTN (\d[\d,]*)\b": {("280,416",)},
    r"\bF1 (0\.\d+)": {("0.840",)},
    r"\b(\d[\d,]*) alerts(?: in 92 days)? \(([\d.]+) per day\)": {("969", "10.5"), ("1,082", "11.8"), ("1,000", "11.8")},
    r"\btest PR-AUC (0\.\d+)": {("0.918",)},
    r"[Ff]raud rate (0\.33\d*%)": {("0.332%",), ("0.33%",)},
}


@pytest.mark.parametrize("doc", DOCS)
def test_published_numbers_agree_in_the_documents(doc):
    for pattern, allowed in DOC_NUMBERS.items():
        for m in re.finditer(pattern, read(doc)):
            assert m.groups() in allowed, f"{doc}: {m.group(0)!r}, published: {sorted(allowed)}"


def test_the_document_patterns_find_something():
    """Positive control: a pattern that matches nowhere would check nothing."""
    text = "\n".join(read(d) for d in DOCS)
    assert not [p for p in DOC_NUMBERS if not re.search(p, text)]


def cards(lang: str) -> dict[str, str]:
    """Shown value by technical line (English in every language) of the index page's published numbers.
    A number and its line share a key; a line that is not on the page leaves its number out."""
    page, tech = read(f"site/{lang}/index.html"), json.loads(read("src/showcase/i18n/tech.json"))
    shown = re.findall(r'data-card="(\w+)">([^<]*)<', page)
    lines = set(re.findall(r'<p class="tech"[^>]*>([^<]*)</p>', page))
    return {tech[f"card.{k}"]: v for k, v in shown if html.escape(tech[f"card.{k}"]) in lines}


CARD_VALUES = {"alerts/day at the frozen threshold": "10.5", "recall at the frozen threshold": "85.5%",
               "dollar recall at the frozen threshold": "93.6%", "precision vs the night-and-amount rule": "82.6%"}


@pytest.mark.parametrize("lang", LANGS)
def test_published_numbers_agree_on_the_site(lang):
    shown = cards(lang)
    assert len(shown) == 13
    for start, value in CARD_VALUES.items():
        assert [v for t, v in shown.items() if t.startswith(start)] == [value], (lang, start)
    numbers = set(re.findall(r">(\d[\d,.]*)<", read(f"site/{lang}/results.html")))
    assert {"800", "169", "136", "280,416"} <= numbers, (lang, "confusion matrix")
    assert "0.840" in read(f"site/{lang}/results.html"), (lang, "F1")


# ---------------------------------------------------------------- b. sources cited on the site
def has_section(doc: str, section: str) -> bool:
    """§12 is the heading "## 12."; §12a is the part "**a. ..." under that heading."""
    number, part = re.fullmatch(r"(\d+)([a-z]?)", section).groups()
    m = re.search(rf"^## {number}\. .*?(?=^## |\Z)", read(doc), re.M | re.S)
    return bool(m) and (not part or re.search(rf"^(?:\*\*|### ){part}\. ", m.group(0), re.M) is not None)


def test_every_source_cited_on_the_site_exists():
    lines = {t for p in SITE.rglob("*.html") for t in re.findall(r'<p class="tech"[^>]*>([^<]*)</p>', p.read_text(encoding="utf-8"))}
    cited = {(doc, s) for t in lines for doc, s in re.findall(r"(docs/\w+\.md)(?: §(\d+[a-z]?))?", t)}
    assert len(cited) >= 8
    assert not [doc for doc, _ in cited if not (PROJECT_ROOT / doc).is_file()]
    assert not [(doc, s) for doc, s in cited if s and not has_section(doc, s)]


def test_section_check_positive_control():
    assert has_section("docs/model_results.md", "12a")
    assert not has_section("docs/model_results.md", "12z") and not has_section("docs/model_results.md", "99")


# ---------------------------------------------------------------- c. no ratio over zero
OVER_ZERO = re.compile(r"\d\s*(?:/|of|از|من)\s*0(?![\d.])")


@pytest.mark.parametrize("lang", LANGS)
def test_no_card_reads_as_a_ratio_over_zero(lang):
    assert not [v for v in cards(lang).values() if OVER_ZERO.search(v)]


def test_ratio_check_positive_control():
    assert OVER_ZERO.search("2 / 0") and OVER_ZERO.search("2 of 0") and not OVER_ZERO.search("2 of 2 vs 0 of 2")


# ---------------------------------------------------------------- d. one frozen threshold
def test_the_frozen_threshold_is_the_same_everywhere():
    """Shortened quotes must be a prefix. The tests and the runbook drills are left out: they use a
    neighbouring value on purpose."""
    found = {}
    for f in tracked():
        if f.endswith((".py", ".md", ".json", ".yml")) and not f.startswith(("tests/", "scripts/runbook_drills")):
            for v in re.findall(r"0\.29409\d+", read(f)):
                found.setdefault(v, []).append(f)
    assert {"models/F/threshold.json", "docs/api_design.md"} <= set(found[THRESHOLD])
    assert not {v: fs for v, fs in found.items() if not THRESHOLD.startswith(v)}


# ---------------------------------------------------------------- e. red only for fraud
def test_fraud_red_only_under_fraud_names():
    theme = json.loads(read("src/showcase/theme.json"))
    for mode in ("light", "dark"):
        assert {k for k, v in theme[mode].items() if v in RED} == {"fraud"}, mode
        # decoration behind the page: one faint red glow in light mode; dark mode uses darker burgundies
        assert sum(b["colour"] in RED for b in theme[mode]["blobs"]) == (mode == "light"), mode
    names = re.findall(r"([\w-]+): (?:#B21E35|#FF6E80)\b", read("site/style.css"))
    assert names and set(names) == {"--fraud"}
    config = re.findall(r'^(\w+) = "(?:#B21E35|#FF6E80)"', read(".streamlit/config.toml"), re.M)
    assert set(config) == {"redColor"}                                    # Streamlit's name for its red
