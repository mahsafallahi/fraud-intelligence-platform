"""Phase 9 B5: the model card. Every number must appear verbatim in the source document cited
on the same line (stop condition S9); the card's model facts must equal the bundle files."""

import json
import re
from pathlib import Path

import pytest

from tests.conftest import PROJECT_ROOT

CITATION = re.compile(r"`((?:docs|models)/[\w./-]+\.(?:md|json))`")
CODE = re.compile(r"`[^`]*`")
SECTION = re.compile(r"§\s?\d+(?:\s?[–-]\s?\d+)?")
NUMBER = re.compile(r"(?<![\w.,§])\d[\d,]*(?:\.\d+)?(?!\w)")


def numbers(text: str) -> list[str]:
    return [n.rstrip(",") for n in NUMBER.findall(SECTION.sub("", CODE.sub("", text)))]


def items(text: str) -> list[tuple[int, str]]:
    """(first line number, text) per table row, bullet or paragraph; a wrapped bullet is one item."""
    out, cur = [], None
    for i, line in enumerate(text.splitlines(), 1):
        if not line.strip() or line.startswith("#"):
            cur = None
            if line.startswith("#"):
                out.append((i, ""))      # headings carry no claim
            continue
        if line.startswith("|") or line.startswith("- ") or cur is None:
            cur = [i, line]
            out.append(cur)
        else:
            cur[1] += " " + line.strip()
    return [(i, t) for i, t in out if t]


DERIVED_MARK = "derived from published counts"


def derived_numbers() -> set[str]:
    """Numbers an item marked 'derived from published counts' may add: the confusion matrix
    recomputed from the published counts (src/showcase/charts.py, checked in tests/test_charts.py)."""
    from src.showcase.charts import confusion
    c = confusion()
    return {f"{c[k]:,}" for k in ("tp", "fp", "fn", "tn")} | {f"{c[k]:.3f}" for k in ("precision", "recall", "f1")}


def unsourced(doc: Path) -> list[str]:
    """Items whose numbers are not all found verbatim in the documents the item cites (an item
    marked 'derived from published counts' may also hold the recomputed confusion-matrix numbers)."""
    problems = []
    for i, item in items(doc.read_text(encoding="utf-8")):
        nums = numbers(item)
        if not nums:
            continue
        cited = CITATION.findall(item)
        if not cited:
            problems.append(f"{doc.name}:{i}: numbers {nums} but no source")
            continue
        missing = [c for c in cited if not (PROJECT_ROOT / c).is_file()]
        if missing:
            problems.append(f"{doc.name}:{i}: cited file missing {missing}")
            continue
        text = "\n".join((PROJECT_ROOT / c).read_text(encoding="utf-8") for c in cited)
        absent = [n for n in nums if n not in text]
        if DERIVED_MARK in item:
            absent = [n for n in absent if n not in derived_numbers()]
        if absent:
            problems.append(f"{doc.name}:{i}: {absent} not in {cited}")
    return problems


CARD = PROJECT_ROOT / "docs" / "model_card.md"


def test_every_number_in_the_model_card_is_in_its_source():
    assert unsourced(CARD) == []


def test_the_checker_catches_a_changed_number_and_a_missing_source(tmp_path):
    good = CARD.read_text(encoding="utf-8")
    assert "| PR-AUC | 0.9200 |" in good and len(numbers(good)) > 100          # positive control
    bad = tmp_path / "card.md"
    bad.write_text(good.replace("| PR-AUC | 0.9200 |", "| PR-AUC | 0.9201 |"), encoding="utf-8")
    assert any("0.9201" in p for p in unsourced(bad))
    bad.write_text("Recall 0.8478 on validation.\n", encoding="utf-8")
    assert unsourced(bad) == ["card.md:1: numbers ['0.8478'] but no source"]
    assert numbers("bundle `be26ca88…` §12, §3–4, 1,082 alerts, −0.086.") == ["1,082", "0.086"]


def test_model_facts_equal_the_bundle():
    text = CARD.read_text(encoding="utf-8")
    bundle = PROJECT_ROOT / "models" / "F"
    manifest = json.loads((bundle / "manifest.json").read_text(encoding="utf-8"))
    threshold = json.loads((bundle / "threshold.json").read_text(encoding="utf-8"))
    cal = json.loads((bundle / "calibrator.json").read_text(encoding="utf-8"))
    assert repr(threshold["value"]) in text and threshold["rule"] == ">=" and "≥ " + repr(threshold["value"]) in text
    assert f"`{manifest['bundle_id'][:8]}…`" in text and f"`{manifest['model_name']}`" in text
    assert f"a = {cal['params']['a']:.3f}, b = −{-cal['params']['b']:.3f}" in text
    assert f"LightGBM {manifest['versions']['lightgbm']}, Python {manifest['versions']['python']}" in text
    assert manifest["export"]["git_dirty"] is False and "`git_dirty` false" in text


@pytest.mark.parametrize("section", ["Model details", "Intended use", "Out of scope", "Training data",
                                     "Metrics on validation", "Metrics on the test period", "Fairness",
                                     "Known weaknesses", "Operations", "Explanations", "Provenance",
                                     "Ethical considerations"])
def test_model_card_sections(section):
    assert re.search(rf"^## {re.escape(section)}", CARD.read_text(encoding="utf-8"), re.M)
