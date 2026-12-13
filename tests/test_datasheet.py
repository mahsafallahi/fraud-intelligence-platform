"""Phase 9 B5: the datasheet. Every number must appear verbatim in the source document cited on
the same line (stop condition S9)."""

import re

import pytest

from tests.conftest import PROJECT_ROOT
from tests.test_model_card import numbers, unsourced

SHEET = PROJECT_ROOT / "docs" / "datasheet.md"


def test_every_number_in_the_datasheet_is_in_its_source():
    text = SHEET.read_text(encoding="utf-8")
    assert "1,852,394" in numbers(text) and "9,651" in numbers(text)            # positive control
    assert unsourced(SHEET) == []


def test_datasheet_catches_a_changed_count(tmp_path):
    bad = tmp_path / "sheet.md"
    bad.write_text(SHEET.read_text(encoding="utf-8").replace("| 999 distinct cards |", "| 997 distinct cards |"),
                   encoding="utf-8")
    assert any("997" in p for p in unsourced(bad))


@pytest.mark.parametrize("section", ["Motivation", "Composition", "Collection process", "Preprocessing",
                                     "Quality findings", "Uses", "Distribution", "Maintenance"])
def test_datasheet_sections(section):
    assert re.search(rf"^## {re.escape(section)}", SHEET.read_text(encoding="utf-8"), re.M)
