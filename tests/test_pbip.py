"""The Power BI Project (PBIP) as text: generated = committed, every field a visual uses exists in
the model, the model matches the export, the amount bands equal the Q06 reference, five pages,
the built-in Shape Map only, the test quarter marked, no personal columns, no data committed.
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
    committed = {p.relative_to(OUT).as_posix(): p.read_text(encoding="utf-8").replace("\r\n", "\n")
                 for p in OUT.rglob("*") if p.is_file() and ".pbi" not in p.parts}
    assert set(committed) == set(FILES), sorted(set(committed) ^ set(FILES))
    stale = [k for k in FILES if committed[k] != FILES[k]]
    assert not stale, f"run scripts/build_powerbi_project.py: {stale[:5]}"


def test_json_files_parse():
    for name, text in FILES.items():
        if name.endswith((".json", ".pbir", ".pbism", ".pbip")):
            json.loads(text)


def model_fields() -> dict[str, set]:
    fields = {t: set(c) | set(pbip.DERIVED.get(t, {})) for t, c in pbip.EXPORT.items()}
    for t, ms in pbip.MEASURES.items():
        fields[t] |= {m for m, _, _ in ms}
    return fields


def visuals():
    return [json.loads(v) for k, v in FILES.items() if k.endswith("/visual.json")]


def test_every_field_used_by_a_visual_exists_in_the_model():
    fields = model_fields()
    used = []
    for v in visuals():
        for role in v["visual"].get("query", {}).get("queryState", {}).values():
            for proj in role["projections"]:
                ref = proj["field"].get("Column") or proj["field"].get("Measure")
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


def test_five_pages_shape_map_and_no_online_map():
    pages = json.loads(FILES[f"{pbip.NAME}.Report/definition/pages/pages.json"])["pageOrder"]
    assert pages == ["p1_monthly", "p2_categories", "p3_hour_amount", "p4_rule_vs_model", "p5_state_map"]
    types = {v["visual"]["visualType"] for v in visuals()}
    assert "shapeMap" in types and not types & pbip.ONLINE_MAP_VISUALS
    tmdl = FILES[f"{pbip.NAME}.SemanticModel/definition/tables/state_risk.tmdl"]
    for c in ("boot_low", "boot_high", "too_few", "interval_text", "judgement", "fraud_rate_shown"):
        assert f"\tcolumn {c}\n" in tmdl


def test_every_page_marks_the_test_quarter():
    for page in ("p1_monthly", "p2_categories", "p3_hour_amount", "p4_rule_vs_model", "p5_state_map"):
        vs = [json.loads(v) for k, v in FILES.items() if f"/pages/{page}/visuals/" in k]
        text = json.dumps(vs)
        assert TEST_NOTE in text, page
        if page != "p5_state_map":                 # the map covers all periods and says so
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
