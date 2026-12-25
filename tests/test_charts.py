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
    for name in ("confusion_matrix.png", "threshold_curve.png", "shap_importance.png"):
        data = (PROJECT_ROOT / "docs" / "img" / name).read_bytes()
        assert data[:8] == b"\x89PNG\r\n\x1a\n", name
        assert b"Software" not in data[:4096], name             # no library/version stamp


def test_readme_script_uses_only_the_chart_module_and_bundled_lato():
    src = doc("scripts/build_readme_charts.py")
    assert "from src.showcase import charts as CH" in src and "dashboard/static/fonts" in src.replace("\\", "/") \
        or '"dashboard" / "static" / "fonts" / "lato"' in src
    assert not re.search(r"\b(800|169|136|280,?416)\b", src), "numbers must come from src/showcase/charts.py"


# ---------------------------------------------------------------- b) threshold curve, validation only
def test_frozen_point_reconciles_with_the_published_validation_figures():
    c = CH.threshold_curve()
    f = c["frozen"]
    for key, (path, literal) in CH.CURVE_SOURCES.items():
        assert literal in doc(path), key
    assert c["period"] == "2020-07-01 .. 2020-09-23" and c["days"] == 85
    assert (c["rows"], c["fraud"]) == (228_187, 979)
    assert (f["alerts"], f["fraud_caught"], f["recall"], f["dollar_recall"], f["precision"]) == (1000, 830, 0.8478, 0.9382, 0.83)
    assert round(f["dollars_caught"]) == 484_351
    import json
    assert f["threshold"] == json.loads(doc("models/F/threshold.json"))["value"]


def test_curve_points_are_monotone_and_inside_the_validation_capacity_range():
    pts = CH.threshold_curve()["points"]
    assert len(pts) == 20
    for a, b in zip(pts, pts[1:]):
        assert a["alerts"] < b["alerts"] and a["recall"] <= b["recall"] and a["dollar_recall"] <= b["dollar_recall"]
    assert all(0 < p["recall"] <= 1 and 0 < p["dollar_recall"] <= 1 for p in pts)


def synthetic_export(root):
    import pandas as pd
    root.mkdir(parents=True)
    ts = pd.to_datetime(["2020-06-30 23:59:59", "2020-07-01 00:00:00", "2020-08-15 12:00:00", "2020-09-23 23:59:59",
                         "2020-09-24 00:00:01", "2020-10-01 00:00:00", "2020-12-31 23:00:00"])
    tx = pd.DataFrame({"trans_num": [f"t{i}" for i in range(7)], "trans_ts": ts, "amt": [10.0] * 7,
                       "is_fraud": [1, 1, 0, 1, 1, 1, 1]})
    tx.to_parquet(root / "fact_transactions.parquet", index=False)
    pd.DataFrame({"trans_num": tx["trans_num"], "probability_raw": [0.9, 0.8, 0.1, 0.5, 0.9, 0.9, 0.9]}).to_parquet(
        root / "fact_scores.parquet", index=False)
    return root


def test_loader_reads_validation_rows_only(tmp_path):
    from src.showcase.threshold_curve import TEST_START, load_validation
    df = load_validation(synthetic_export(tmp_path / "export"))
    assert sorted(df["trans_num"]) == ["t1", "t2", "t3"]                     # 06-30, 09-24 and the test rows excluded
    assert df["trans_ts"].max() < TEST_START


@pytest.mark.gold
def test_committed_curve_equals_a_recomputation_from_the_export():
    from src.showcase import threshold_curve as TC
    if not (TC.EXPORT / "fact_scores.parquet").is_file():
        pytest.skip("gold: data/powerbi/all/ export missing")
    df = TC.load_validation()
    assert df["trans_ts"].max() < TC.TEST_START and len(df) == 228_187
    assert TC.curve(df) == CH.threshold_curve()


def test_site_shows_the_curve_with_the_frozen_threshold():
    for lang in ("fa", "en", "ar"):
        html = doc(f"site/{lang}/results.html")
        assert html.count('class="c-line-model"') >= 2 and 'class="c-limit"' in html, lang
        assert "1,000" in html and "84.8%" in html, lang


# ---------------------------------------------------------------- c) global SHAP importance
def test_shap_shares_are_the_published_top_eight():
    text = doc(CH.MODEL_RESULTS)
    assert CH.SHAP_LITERAL in text and CH.SHAP_ROWS[1] in text
    for _, share in CH.SHAP:
        assert f"({share}%)" in CH.SHAP_LITERAL
    assert [v for _, v in CH.SHAP] == sorted((v for _, v in CH.SHAP), reverse=True)
    from src.models.features import FINAL_COLUMNS
    assert all(f in FINAL_COLUMNS for f, _ in CH.SHAP)


def test_site_shows_the_shap_shares_in_every_language():
    for lang in ("fa", "en", "ar"):
        html = doc(f"site/{lang}/results.html")
        for _, share in CH.SHAP:
            assert f">{share:.1f}%<" in html, (lang, share)


# ---------------------------------------------------------------- dashboard Overview page
@pytest.fixture(scope="module")
def overview_text():
    from streamlit.testing.v1 import AppTest
    from streamlit.testing.v1 import app_test as st_app_test
    out = {}
    for lang in ("fa", "en", "ar"):
        at = AppTest.from_file(str(PROJECT_ROOT / "dashboard" / "app.py"), default_timeout=120)
        at.query_params["lang"], at.query_params["page"] = lang, "overview"
        at.run()
        assert not at.exception, [e.value for e in at.exception]
        out[lang] = "".join(str(m.value) for m in at.markdown)
    yield out
    st_app_test.TMP_DIR.cleanup()


def test_overview_shows_every_number_from_its_source(overview_text):
    c = CH.confusion()
    numbers = [v[0] for v in CH.KPIS.values()]
    numbers += [f"{c[k]:,}" for k in ("tp", "fn", "fp", "tn", "alerts")] + [f"{c['f1']:.3f}"]
    numbers += [f"{100 * v:.1f}%" for v in CH.F_VS_RULE["f"] + CH.F_VS_RULE["rule"]]
    numbers += [f"{v:.1f}%" for _, v in CH.SHAP] + [f"\u2212{d:.3f}" for _, d, _ in CH.REDTEAM_DROPS]
    numbers += [x for case in CH.CASES for x in case[1:4]] + [CH.CASE_A_RATIO[0], CH.RULE_AMOUNT_TEXT[0], CH.CASE_RANK_OF[0]]
    for lang, text in overview_text.items():
        missing = [n for n in numbers if n not in text]
        assert not missing, (lang, missing)


def test_overview_sources_and_red_only_for_fraud(overview_text):
    for t in (CH.RULE_AMOUNT_TEXT, CH.SMALL_SPLIT_TEXT, CH.CASE_A_RATIO, CH.CASE_RANK_OF, CH.TEST_DAYS, CH.REDTEAM_BASE[1:]):
        assert t[-1] in doc(t[-2]), t
    for key, (_, path, literal) in CH.KPIS.items():
        assert literal in doc(path), key
    for key, (path, literal) in CH.F_VS_RULE_SOURCES.items():
        assert literal in doc(path) and all(f"{v:.3f}" in literal for v in CH.F_VS_RULE[key]), key
    for lang, text in overview_text.items():
        assert text.count('class="c-fraud"') == len(CH.REDTEAM_DROPS), lang      # the attacks
        assert text.count('class="c-num-fraud"') == 1 and "fi-chip-fraud" in text, lang     # missed fraud


def test_fraud_rate_equals_its_counts_and_the_old_rounding_is_gone():
    """Erratum 2026-12-25: 936 / 281,521 is 0.332%; the old figure stays only in the erratum note."""
    rate = 100 * CH.PUBLISHED["fraud"][0] / CH.PUBLISHED["transactions"][0]
    assert CH.KPIS["fraud_rate"][0] == f"{rate:.3f}%" == "0.332%"
    old = "0.33" + "3%"
    assert doc(CH.MODEL_RESULTS).count(old) == 1 and f"corrected from {old}, a rounding error" in doc(CH.MODEL_RESULTS)
    for path in ("README.md", "docs/model_card.md", "docs/phase8_design.md", "docs/powerbi_report.md",
                 "src/analyst/pbip.py", "src/showcase/charts.py"):
        assert old not in doc(path), path
