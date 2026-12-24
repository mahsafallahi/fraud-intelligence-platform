"""Phase 9 D3: the numbers behind the round-D charts, checked against their source documents, and
the surfaces (site, README images, dashboard Overview, Power BI) checked against those numbers."""

import re

import pytest

from src.showcase import charts as CH
from tests.conftest import PROJECT_ROOT


def doc(path: str) -> str:
    return (PROJECT_ROOT / path).read_text(encoding="utf-8")


# ---------------------------------------------------------------- a) confusion matrix
def test_published_counts_are_in_their_sources():
    for key, (value, path, literal) in CH.PUBLISHED.items():
        assert literal in doc(path), key
        assert f"{value:,}" in literal or str(value) in literal, key


def test_confusion_matrix_recomputed_from_the_published_counts():
    n, alerts, fraud, tp = 281_521, 969, 936, 800
    c = CH.confusion()
    assert (c["tp"], c["fp"], c["fn"], c["tn"]) == (tp, alerts - tp, fraud - tp, n - alerts - (fraud - tp))
    assert (c["tp"], c["fp"], c["fn"], c["tn"]) == (800, 169, 136, 280_416)
    assert c["tp"] + c["fp"] + c["fn"] + c["tn"] == n
    assert (c["precision"], c["recall"], c["f1"]) == (0.826, 0.855, 0.840)
    # the derived rates equal the published ones in the same row of model_results §12a
    assert (c["precision"], c["recall"]) == (CH.PUBLISHED_RATES["precision"], CH.PUBLISHED_RATES["recall"])


def test_model_card_carries_the_derived_matrix_with_both_sources():
    card = doc("docs/model_card.md")
    i = card.index("*derived from published counts*")
    item = card[i - 200:i + 700]
    for s in ("TP 800, FP 169, FN 136, TN 280,416", "precision 0.826, recall 0.855, F1 0.840",
              "`docs/api_design.md`", "`docs/model_results.md` §12a", "`docs/model_results.md` §12"):
        assert s in item, s


def test_model_card_checker_rejects_a_wrong_derived_number(tmp_path):
    from tests.test_model_card import unsourced
    bad = tmp_path / "card.md"
    bad.write_text("- Matrix, *derived from published counts* (`docs/model_results.md` §12): FN 136,999.\n", encoding="utf-8")
    assert unsourced(bad) and "136,999" in unsourced(bad)[0]


def test_site_results_page_shows_the_matrix_in_every_language():
    c = CH.confusion()
    for lang in ("fa", "en", "ar"):
        html = doc(f"site/{lang}/results.html")
        for v in (f"{c['tp']:,}", f"{c['fn']:,}", f"{c['fp']:,}", f"{c['tn']:,}", "0.826", "0.855", "0.840"):
            assert f">{v}<" in html or f" {v}<" in html, (lang, v)
        assert 'class="c-cell c-cell-fraud"' in html and 'class="c-num-fraud"' in html


def test_readme_images_exist_and_are_png():
    for name in ("confusion_matrix.png",):
        data = (PROJECT_ROOT / "docs" / "img" / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", name
        assert b"Software" not in data[:4096], name             # no library/version stamp


def test_readme_script_uses_only_the_chart_module_and_bundled_lato():
    src = doc("scripts/build_readme_charts.py")
    assert "from src.showcase import charts as CH" in src and "dashboard/static/fonts" in src.replace("\\", "/") \
        or '"dashboard" / "static" / "fonts" / "lato"' in src
    assert not re.search(r"\b(800|169|136|280,?416)\b", src), "numbers must come from src/showcase/charts.py"
