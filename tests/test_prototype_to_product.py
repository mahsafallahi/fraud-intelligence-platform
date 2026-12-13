"""Phase 9 C1: 'From prototype to product'. Every measured number appears verbatim in the source
the item cites (S9); judgements are marked '(estimate)' and only in the effort section."""

import re

from tests.conftest import PROJECT_ROOT
from tests.test_model_card import items, numbers, unsourced

DOC = PROJECT_ROOT / "docs" / "prototype_to_product.md"
SECTIONS = ["1. What this is and what it is not", "2. What carries over unchanged", "3. What must be rebuilt with real data",
            "4. What is new in a product", "5. Effort and team", "6. Risks, and what I would do first"]


def test_every_measured_number_is_in_its_source(tmp_path):
    text = DOC.read_text(encoding="utf-8")
    measured = tmp_path / "measured.md"           # estimates are judgements, not checked against a source
    measured.write_text("\n".join(line for line in text.splitlines() if "*(estimate)*" not in line), encoding="utf-8")
    assert unsourced(measured) == []
    assert "1,852,394" in numbers(text) and "175.1" in numbers(text)     # positive control


def test_estimates_only_in_the_effort_section_and_sections_present():
    text = DOC.read_text(encoding="utf-8")
    for s in SECTIONS:
        assert re.search(rf"^## {re.escape(s)}", text, re.M), s
    effort = text[text.index("## 5. Effort"):text.index("## 6. Risks")]
    outside = text.replace(effort, "")
    assert "*(estimate)*" in effort and "*(estimate)*" not in outside.split("\n", 6)[-1]
    assert all("(estimate)" in t for _, t in items(effort) if t.startswith("| ") and numbers(t)
               and not t.startswith("| Role"))
