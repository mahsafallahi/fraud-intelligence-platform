"""Phase 9 C3: the final README (design §12). No stale text, every linked file exists, every
number in a claim appears verbatim in a document that claim links to (S9). Fenced code and the
"How to run" instructions are not claims and are not checked for sources."""

import re

from tests.conftest import PROJECT_ROOT
from tests.test_model_card import items, numbers

README = PROJECT_ROOT / "README.md"
LINK = re.compile(r"\]\(([^)#\s]+)(?:#[^)]*)?\)")
CODE_PATH = re.compile(r"`((?:docs|models)/[\w./-]+\.(?:md|json))`")


def claims_text() -> str:
    text = README.read_text(encoding="utf-8")
    text = re.sub(r"```.*?```", "", text, flags=re.S)                  # fenced code
    start, end = text.index("## How to run"), text.index("## What I did in each role")
    return text[:start] + text[end:]


def unsourced_claims(text: str) -> list[str]:
    problems = []
    for i, item in items(text):
        nums = numbers(LINK.sub(lambda m: "](" + "x" * len(m.group(1)) + ")", item))
        if not nums:
            continue
        cited = [c for c in LINK.findall(item) + CODE_PATH.findall(item) if not c.startswith("http")]
        if not cited:
            problems.append(f"{i}: {nums} without a source link: {item[:80]}")
            continue
        src = "\n".join((PROJECT_ROOT / c).read_text(encoding="utf-8") for c in cited if (PROJECT_ROOT / c).is_file())
        absent = [n for n in nums if n not in src]
        if absent:
            problems.append(f"{i}: {absent} not in {cited}")
    return problems


def test_no_stale_text():
    text = README.read_text(encoding="utf-8").lower()
    for stale in ("in progress", "coming soon", "under active development", "architecture-diagram.png", "chroma"):
        assert stale not in text, stale


def test_every_linked_file_exists():
    text = README.read_text(encoding="utf-8")
    links = [link for link in LINK.findall(text) if not link.startswith("http")]
    assert len(links) > 20
    missing = [link for link in links if not (PROJECT_ROOT / link).exists()]
    assert missing == []


def test_every_number_is_in_its_linked_source():
    text = claims_text()
    assert "0.918" in numbers(text) and "9,141.73" in numbers(text)        # positive control
    assert unsourced_claims(text) == []
    assert unsourced_claims("- PR-AUC 0.9187. Source: [m](docs/model_results.md)\n")      # negative control
    assert unsourced_claims("- Recall 0.855 with no link.\n")


def test_required_sections_links_and_owner_sections():
    text = README.read_text(encoding="utf-8")
    for heading in ("## Decision intelligence", "## Architecture", "## Tech stack", "## What is in the repository, by phase",
                    "## Results at a glance", "## Security", "## How to run", "## What I did in each role",
                    "## How I worked with AI", "## Limitations", "## Licence and data terms"):
        assert heading in text, heading
    ai = text[text.index("## How I worked with AI"):text.index("## Limitations")]
    assert "owner writes this section" not in text and "written by the project owner" not in text
    for h in ("### What I decided", "### What Claude Code built", "### How I checked it"):
        assert h in ai
    roles = text[text.index("## What I did in each role"):text.index("## How I worked with AI")]
    assert "| Role | What I built and decided | Where to check |" in roles and "What I never delegate" in ai
    for link in ("docs/phase9_results.md", "docs/model_card.md", "docs/datasheet.md", "docs/prototype_to_product.md"):
        assert f"]({link})" in text, link
    for dag in ("bronze_transactions_daily", "bronze_reference_data", "gold_dbt", "replay_daily"):
        assert f"`{dag}`" in text
    assert "```mermaid" in text
    for phase in range(1, 10):
        assert re.search(rf"^\| {phase}\. ", text, re.M), phase


def test_limitations_name_the_misses_honestly():
    lim = README.read_text(encoding="utf-8").split("## Limitations")[1].split("## Licence")[0]
    assert "missed" in lim and "3 of 8" in lim                              # A10 I6
    assert "220.8" in lim and "175.1" in lim                                # both B6 runs
