"""The Power BI Project (PBIP) as text: generated = committed, every field a visual uses exists in
the model, the model matches the export, the amount bands equal the Q06 reference, seven pages,
the built-in Shape Map only, the test quarter marked, no personal columns, no data committed;
Phase 9 D5: the grid, titles and subtitles, the glass theme from theme.json, the background
image, and every number a page must show equal to its source.
Power BI Desktop was not available, so the project itself was never opened (docs/powerbi_report.md)."""

import json
import re
import subprocess

import pandas as pd
import pytest

from src.analyst import pbip
from src.analyst.powerbi import TEST_NOTE
from src.analyst.reference import amount_band
from tests.conftest import PROJECT_ROOT

OUT = PROJECT_ROOT / "powerbi"
FILES = pbip.project_files()


def test_committed_project_equals_the_generator():
    binary = pbip.binary_files()
    committed = {p.relative_to(OUT).as_posix(): p.read_text(encoding="utf-8").replace("\r\n", "\n")
                 for p in OUT.rglob("*") if p.is_file() and ".pbi" not in p.parts
                 and p.relative_to(OUT).as_posix() not in binary}
    assert set(committed) == set(FILES), sorted(set(committed) ^ set(FILES))
    stale = [k for k in FILES if committed[k] != FILES[k]]
    assert not stale, f"run scripts/build_powerbi_project.py: {stale[:5]}"
    for rel, data in binary.items():
        assert same_image((OUT / rel).read_bytes(), data), f"run scripts/build_powerbi_project.py: {rel}"


def same_image(a: bytes, b: bytes, tolerance: int = 2) -> bool:
    """Equal decoded pixels (within a small tolerance): PNG bytes differ between zlib builds
    (Windows vs Linux wheels), so the committed file is compared by its pixels, not its bytes."""
    import io

    import numpy as np
    from PIL import Image
    x, y = (np.asarray(Image.open(io.BytesIO(d)).convert("RGB"), dtype=int) for d in (a, b))
    return x.shape == y.shape and int(np.abs(x - y).max()) <= tolerance


def test_json_files_parse():
    for name, text in FILES.items():
        if name.endswith((".json", ".pbir", ".pbism", ".pbip")):
            json.loads(text)


def model_fields() -> dict[str, set]:
    fields = {t: set(c) | set(pbip.DERIVED.get(t, {})) for t, c in pbip.EXPORT.items()}
    for t, ms in pbip.MEASURES.items():
        fields[t] |= {m for m, _, _ in ms}
    for t, (cols, _) in pbip.static_tables().items():
        fields[t] = set(cols)
    return fields


def visuals():
    return [json.loads(v) for k, v in FILES.items() if k.endswith("/visual.json")]


def test_every_field_used_by_a_visual_exists_in_the_model():
    fields = model_fields()
    used = []
    for v in visuals():
        for role in v["visual"].get("query", {}).get("queryState", {}).values():
            for proj in role["projections"]:
                field = proj["field"].get("Aggregation", {}).get("Expression") or proj["field"]
                ref = field.get("Column") or field.get("Measure")
                used.append((ref["Expression"]["SourceRef"]["Entity"], ref["Property"]))
    assert used
    missing = [u for u in used if u[1] not in fields.get(u[0], set())]
    assert not missing, missing


def test_model_columns_equal_the_export_and_no_personal_columns():
    for t, cols in pbip.EXPORT.items():
        tmdl = FILES[f"{pbip.NAME}.SemanticModel/definition/tables/{t}.tmdl"]
        declared = re.findall(r"^\tcolumn '?([^'\n]+?)'?$", tmdl, re.M)
        assert declared == list(cols) + list(pbip.DERIVED.get(t, {})), t
        assert not set(declared) & pbip.FORBIDDEN_COLUMNS, t


def test_measures_reference_existing_names():
    fields = model_fields()
    all_measures = {m for ms in pbip.MEASURES.values() for m, _, _ in ms}
    for _, dax, _ in pbip.MEASURES["fact_transactions"]:
        for table, column in re.findall(r"(\w+)\[(\w+)\]", dax):
            assert column in fields[table], (table, column)
        for ref in re.findall(r"(?<![\w\]])\[([^\]]+)\]", dax):
            assert ref in all_measures, ref


def test_amount_bands_equal_the_q06_reference():
    tmdl = FILES[f"{pbip.NAME}.SemanticModel/definition/tables/fact_transactions.tmdl"]
    chain = re.search(r'"amt_band", each (.*?), type text\)', tmdl).group(1)
    rules = [(op, float(v), label) for op, v, label in re.findall(r'if \[amt\] (<=|<) ([\d.]+) then "([^"]+)"', chain)]
    default = re.search(r'else "([^"]+)"$', chain).group(1)

    def m_band(a):
        return next((label for op, v, label in rules if (a <= v if op == "<=" else a < v)), default)
    amounts = pd.Series([0.01, 19.99, 20, 49.99, 50, 99.99, 100, 136.33, 136.34, 299.99, 300, 499.99, 500, 999.99, 1000, 5e4])
    assert [m_band(a) for a in amounts] == amount_band(amounts).tolist()


PAGES = ["p0_overview", "p1_monthly", "p2_categories", "p3_hour_amount", "p4_rule_vs_model", "p5_state_map",
         "p6_threshold"]


def test_seven_pages_shape_map_and_no_online_map():
    pages = json.loads(FILES[f"{pbip.NAME}.Report/definition/pages/pages.json"])["pageOrder"]
    assert pages == PAGES
    types = {v["visual"]["visualType"] for v in visuals()}
    assert "shapeMap" in types and not types & pbip.ONLINE_MAP_VISUALS
    tmdl = FILES[f"{pbip.NAME}.SemanticModel/definition/tables/state_risk.tmdl"]
    for c in ("boot_low", "boot_high", "too_few", "interval_text", "judgement", "fraud_rate_shown"):
        assert f"\tcolumn {c}\n" in tmdl


def test_every_page_marks_the_test_quarter():
    for page in PAGES:
        vs = [json.loads(v) for k, v in FILES.items() if f"/pages/{page}/visuals/" in k]
        text = json.dumps(vs)
        assert TEST_NOTE in text, page
        if page not in ("p5_state_map", "p6_threshold"):   # all periods / validation curve + published matrix, said in the note
            assert '"Property": "period"' in text, page


def test_data_folder_parameter_and_no_personal_path():
    expr = FILES[f"{pbip.NAME}.SemanticModel/definition/expressions.tmdl"]
    assert expr.startswith("expression DataFolder = ") and "IsParameterQuery = true" in expr
    assert not any("Users" in v for v in FILES.values())


def test_no_data_or_cache_committed():
    tracked = subprocess.run(["git", "ls-files", "powerbi"], cwd=PROJECT_ROOT, capture_output=True, text=True,
                             check=True).stdout.split()
    assert not [t for t in tracked if t.endswith((".abf", ".pbix", ".parquet")) or "/.pbi/" in t]
    ignored = subprocess.run(["git", "check-ignore", "-q", "powerbi/FraudIntelligence.SemanticModel/.pbi/cache.abf"],
                             cwd=PROJECT_ROOT, check=False)
    assert ignored.returncode == 0


@pytest.mark.gold
def test_export_schema_matches_the_parquet_files():
    import pyarrow.parquet as pq
    folder = PROJECT_ROOT / "data" / "powerbi" / "all"
    if not folder.is_dir():
        pytest.skip("gold: run scripts/export_powerbi.py --scope all")
    kinds = {"string": ("string", "large_string"), "int64": ("int64", "int32", "int8"), "double": ("double",),
             "dateTime": ("timestamp[us]",), "boolean": ("bool",)}
    for table, cols in pbip.EXPORT.items():
        schema = pq.read_schema(folder / f"{table}.parquet")
        assert list(schema.names) == list(cols), table
        for name, kind in cols.items():
            assert str(schema.field(name).type) in kinds[kind], (table, name, schema.field(name).type)


# ---------------------------------------------------------------- Phase 9 D5: redesign
EXPECTED_VISUALS = {
    "p0_overview": {"kpi_0", "kpi_1", "kpi_2", "kpi_3", "kpi_4", "kpi_5", "kpi_6", "f_vs_rule", "note"},
    "p1_monthly": {"transactions", "fraud_rate", "fraud_dollars", "note"},
    "p2_categories": {"period", "by_category", "by_channel", "dollars_category", "note"},
    "p3_hour_amount": {"period", "hour_amount", "note"},
    "p4_rule_vs_model": {"period", "f_0", "f_1", "f_2", "rule_0", "rule_1", "rule_2", "by_period", "note"},
    "p5_state_map": {"map", "states", "note"},
    "p6_threshold": {"threshold_curve", "confusion", "confusion_note", "note"},
}


def page_visuals(page):
    return {k.split("/visuals/")[1].split("/")[0]: json.loads(v) for k, v in FILES.items() if f"/pages/{page}/visuals/" in k}


def test_every_page_has_its_visuals_and_the_background_image():
    for page, names in EXPECTED_VISUALS.items():
        assert set(page_visuals(page)) == names, page
        pj = json.loads(FILES[f"{pbip.NAME}.Report/definition/pages/{page}/page.json"])
        assert pbip.BACKGROUND in json.dumps(pj["objects"]["background"]), page
    report = json.loads(FILES[f"{pbip.NAME}.Report/definition/report.json"])
    items = {i["name"]: i["type"] for i in report["resourcePackages"][0]["items"]}
    assert items == {"VelvetRouge.json": "CustomTheme", pbip.BACKGROUND: "Image"}
    png = pbip.binary_files()[f"{pbip.NAME}.Report/StaticResources/RegisteredResources/{pbip.BACKGROUND}"]
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    from PIL import Image
    import io
    assert Image.open(io.BytesIO(png)).size == (1280, 720)


def test_every_visual_has_a_title_and_a_subtitle_and_sits_on_the_grid():
    xs = {round(pbip.MARGIN + c * (pbip.COL_W + pbip.GUTTER)) for c in range(pbip.COLS)}
    for v in visuals():
        vc = v["visual"]["visualContainerObjects"]
        title = vc["title"][0]["properties"]["text"]["expr"]["Literal"]["Value"]
        sub = vc["subTitle"][0]["properties"]["text"]["expr"]["Literal"]["Value"]
        assert len(title) > 2 and len(sub) > 2, v["name"]
        pos = v["position"]
        assert pos["x"] in xs and pos["y"] % 8 == 0 and pos["height"] % 8 == 0, (v["name"], pos)
        assert pos["x"] + pos["width"] <= pbip.PAGE_W - pbip.MARGIN and pos["y"] + pos["height"] <= pbip.PAGE_H - pbip.MARGIN


def test_theme_colours_equal_theme_json_and_glass_containers():
    from dashboard.brand import PALETTE, THEME
    light = json.loads(FILES[f"{pbip.NAME}.Report/StaticResources/RegisteredResources/VelvetRouge.json"])
    dark = json.loads(FILES["themes/VelvetRougeDark.json"])
    for th, mode in ((light, "light"), (dark, "dark")):
        p, t = PALETTE[mode], THEME[mode]
        assert th["background"] == t["page"] and th["foreground"] == t["text"]
        assert th["dataColors"][:4] == [t["model"], t["rule"], t["highlight"], t["success"]]
        assert t["fraud"] not in th["dataColors"] and p["fraud"] not in json.dumps(th)     # red never a series colour
        glass = th["visualStyles"]["*"]["*"]
        assert glass["background"][0]["color"]["solid"]["color"] == t["card"]
        assert 25 <= glass["background"][0]["transparency"] <= 30
        assert glass["border"][0]["radius"] > 0 and glass["dropShadow"][0]["show"] is True


def test_fraud_colour_only_on_fraud_visuals():
    from dashboard.brand import PALETTE
    red = PALETTE["light"]["fraud"]
    for v in visuals():
        if red in json.dumps(v):
            title = v["visual"]["visualContainerObjects"]["title"][0]["properties"]["text"]["expr"]["Literal"]["Value"]
            assert "Fraud" in title, title


def test_overview_kpis_and_page6_numbers_equal_their_sources():
    from src.showcase import charts as CH
    for m, label, shown, path, literal in pbip.OVERVIEW_KPIS:
        if path.startswith("docs/"):
            assert literal in (PROJECT_ROOT / path).read_text(encoding="utf-8"), m
        assert m in {x for x, _, _ in pbip.MEASURES["fact_transactions"]}
    c = CH.confusion()
    rows = {(a, p): n for a, _, p, _, n in pbip.static_tables()["confusion_published"][1]}
    assert rows == {("Actual fraud", "Alerted"): c["tp"], ("Actual fraud", "Not alerted"): c["fn"],
                    ("Legitimate", "Alerted"): c["fp"], ("Legitimate", "Not alerted"): c["tn"]}
    curve = pbip.static_tables()["threshold_curve_validation"][1]
    frozen = [r for r in curve if r[3]]
    f = CH.threshold_curve()["frozen"]
    assert frozen == [(f["alerts_per_day"], f["recall"], f["dollar_recall"], True)] and len(curve) == 21
    p6 = json.dumps(page_visuals("p6_threshold"))
    for s_ in (f"{c['tp']}", f"{c['fn']}", f"{c['fp']}", f"{c['tn']:,}", f"{c['precision']:.3f}", f"{c['recall']:.3f}",
               f"{c['f1']:.3f}", f"{f['alerts']:,} alerts", f"recall {f['recall']:.3f}"):
        assert s_ in p6, s_


@pytest.mark.gold
def test_overview_kpis_equal_reference_numbers():
    """Compares with the export's committed-style summary only; no test-quarter row is read or counted
    here (the alert-based KPIs are checked against the published documents above)."""
    path = PROJECT_ROOT / "data" / "powerbi" / "all" / "reference_numbers.json"
    if not path.is_file():
        pytest.skip("gold: run scripts/export_powerbi.py --scope all")
    refs = json.loads(path.read_text(encoding="utf-8"))["page1_by_period"]["test"]
    shown = {m: v for m, _, v, _, _ in pbip.OVERVIEW_KPIS}
    assert shown["Transactions (test)"] == f"{refs['transactions']:,}"
    assert shown["Fraud (test)"] == f"{refs['fraud']:,}"
    assert shown["Fraud dollars (test)"] == f"${refs['fraud_usd']:,.0f}"
    assert shown["Fraud rate (test)"] == f"{100 * refs['fraud'] / refs['transactions']:.2f}%"


# ---------------------------------------------------------------- found by opening the project in Desktop (2026-12-26)
def test_static_tables_do_not_repeat_the_type_keyword():
    """Desktop: "Token ',' expected". Inside "type table [...]" a field type is "text", not "type text"."""
    found = 0
    for v in FILES.values():
        for spec in re.findall(r"type table \[([^\]]*)\]", v if isinstance(v, str) else ""):
            found += 1
            assert "= type " not in spec, spec
    assert found == 2


def test_report_json_has_the_required_layout_optimization():
    assert json.loads(FILES[f"{pbip.NAME}.Report/definition/report.json"])["layoutOptimization"] == "None"


def test_scored_denominators_keep_the_period_of_the_row():
    """Without KEEPFILTERS the table showed 41.8% recall for the test quarter instead of 85.5%."""
    dax = {m: d for m, d, _ in pbip.MEASURES["fact_transactions"]}
    for m in ("Fraud scored", "Fraud dollars scored", "Days scored"):
        assert "KEEPFILTERS ( fact_transactions[period] IN" in dax[m], m


def test_chart_and_matrix_values_are_aggregated():
    """A bare column on a value axis or in matrix values draws an empty visual."""
    for v in visuals():
        if v["visual"]["visualType"] in ("tableEx", "slicer", "shapeMap", "textbox"):
            continue
        roles = v["visual"]["query"]["queryState"]
        for proj in roles.get("Y", {}).get("projections", []) + roles.get("Values", {}).get("projections", []):
            assert "Column" not in proj["field"], v["name"]


def test_state_map_uses_the_colour_saturation_role():
    """The Shape Map has no "Y" role: with it, Desktop left "Color saturation" empty and drew nothing."""
    roles = page_visuals("p5_state_map")["map"]["visual"]["query"]["queryState"]
    assert set(roles) == {"Category", "Value", "Tooltips"}


def test_notes_show_their_text_not_a_title():
    for v in visuals():
        if v["name"] == "note":
            title = v["visual"]["visualContainerObjects"]["title"][0]["properties"]["show"]
            assert title["expr"]["Literal"]["Value"] == "false"
