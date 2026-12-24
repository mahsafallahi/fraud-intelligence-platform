"""The Power BI report as a Power BI Project (PBIP, text files), written by code (Phase 8, item 3).

Power BI Desktop is NOT installed on the build machine: this project was generated and
checked as text (tests/test_pbip.py) but never opened in Desktop. docs/powerbi_report.md says
how the owner opens and checks it, and what to fix if Desktop rejects part of it.

- Semantic model (TMDL, `powerbi/FraudIntelligence.SemanticModel/definition/`): import mode
  on the git-ignored Parquet export of scripts/export_powerbi.py --scope all, through one
  parameter `DataFolder`; computed in Power Query: hour, the Q06 amount band (and its sort
  order) and the month of each transaction; for the map, the state name, the interval text
  and "too few to judge" (states with fewer than 10 fraud cards show no colour). The
  measures of docs/powerbi_report.md; recall and precision are measured on scored rows only.
- Report (PBIR, `powerbi/FraudIntelligence.Report/definition/`): five pages (monthly trends,
  risky categories, hour x amount, rule vs model, state risk map with the built-in Shape
  Map, no online map service); every page marks the test quarter (period legend or slicer
  and the note); the Velvet Rouge palette (src/showcase/theme.json) as a custom theme.
Only definitions are committed; the data cache (.pbi/cache.abf) and local settings are
git-ignored.
"""

import json
import uuid
from pathlib import Path

from src.analyst.powerbi import TEST_NOTE
from src.analyst.reference import BANDS, RULE_AMOUNT

NAME = "FraudIntelligence"
NS = uuid.UUID("6f1c2a4e-8d0b-4f5e-9a51-3c2d7e1b0a99")
SCHEMA = "https://developer.microsoft.com/json-schemas/fabric"

# The export's columns (scripts/export_powerbi.py --scope all; docs/powerbi_report.md "Data").
EXPORT = {
    "fact_transactions": {"trans_num": "string", "card_key": "string", "merchant_key": "string",
                          "location_key": "string", "date_key": "int64", "trans_ts": "dateTime", "amt": "double",
                          "is_fraud": "int64", "distance_km": "double", "is_public_holiday_in_state": "boolean",
                          "_batch_date": "dateTime", "period": "string", "is_test_quarter": "boolean"},
    "fact_scores": {"trans_num": "string", "probability_raw": "double", "alert": "boolean", "rule_flag": "boolean"},
    "dim_card": {"card_key": "string", "gender": "string", "age_band_2020": "int64"},
    "dim_merchant": {"merchant_key": "string", "merchant": "string", "category": "string", "mcc": "string",
                     "mcc_description": "string", "channel": "string"},
    "dim_date": {"date_key": "int64", "calendar_date": "dateTime", "calendar_year": "int64", "calendar_month": "int64",
                 "day_of_month": "int64", "day_of_week": "int64", "day_name": "string", "is_weekend": "boolean",
                 "is_nationwide_public_holiday": "boolean", "is_bank_holiday": "boolean",
                 "nationwide_holiday_name": "string"},
    "dim_location": {"location_key": "string", "zip": "string", "city": "string", "state": "string",
                     "city_pop": "int64", "population": "int64", "median_household_income": "int64",
                     "has_income": "boolean", "median_age": "double", "land_area_m2": "int64",
                     "water_area_m2": "int64", "centroid_lat": "double", "centroid_long": "double"},
    "state_risk": {"state": "string", "n_txn": "int64", "n_fraud": "int64", "n_cards": "int64",
                   "n_fraud_cards": "int64", "fraud_rate": "double", "boot_low": "double", "boot_high": "double",
                   "too_few": "boolean", "wilson_low_comparison": "double", "wilson_high_comparison": "double"},
}
# columns added in Power Query
DERIVED = {
    "fact_transactions": {"hour": "int64", "amt_band": "string", "amt_band_order": "int64", "month": "dateTime"},
    "state_risk": {"state_name": "string", "fraud_rate_shown": "double", "interval_text": "string",
                   "judgement": "string"},
}
M_TYPES = {"string": "type text", "int64": "Int64.Type", "double": "type number", "dateTime": "type datetime",
           "boolean": "type logical"}
STATE_NAMES = {
    "AL": "Alabama", "AK": "Alaska", "AZ": "Arizona", "AR": "Arkansas", "CA": "California", "CO": "Colorado",
    "CT": "Connecticut", "DE": "Delaware", "DC": "District of Columbia", "FL": "Florida", "GA": "Georgia",
    "HI": "Hawaii", "ID": "Idaho", "IL": "Illinois", "IN": "Indiana", "IA": "Iowa", "KS": "Kansas",
    "KY": "Kentucky", "LA": "Louisiana", "ME": "Maine", "MD": "Maryland", "MA": "Massachusetts", "MI": "Michigan",
    "MN": "Minnesota", "MS": "Mississippi", "MO": "Missouri", "MT": "Montana", "NE": "Nebraska", "NV": "Nevada",
    "NH": "New Hampshire", "NJ": "New Jersey", "NM": "New Mexico", "NY": "New York", "NC": "North Carolina",
    "ND": "North Dakota", "OH": "Ohio", "OK": "Oklahoma", "OR": "Oregon", "PA": "Pennsylvania",
    "RI": "Rhode Island", "SC": "South Carolina", "SD": "South Dakota", "TN": "Tennessee", "TX": "Texas",
    "UT": "Utah", "VT": "Vermont", "VA": "Virginia", "WA": "Washington", "WV": "West Virginia",
    "WI": "Wisconsin", "WY": "Wyoming",
}
SCORED = '{ "validation", "test" }'
MEASURES = {   # table: [(name, DAX, format)]
    "fact_transactions": [
        ("Transactions", "COUNTROWS ( fact_transactions )", "#,0"),
        ("Fraud", "SUM ( fact_transactions[is_fraud] )", "#,0"),
        ("Fraud rate", "DIVIDE ( [Fraud], [Transactions] )", "0.000%"),
        ("Fraud dollars", "CALCULATE ( SUM ( fact_transactions[amt] ), fact_transactions[is_fraud] = 1 )", "$#,0"),
        ("Days", "DISTINCTCOUNT ( fact_transactions[_batch_date] )", "#,0"),
        ("Fraud scored", f"CALCULATE ( [Fraud], fact_transactions[period] IN {SCORED} )", "#,0"),
        ("Fraud dollars scored", f"CALCULATE ( [Fraud dollars], fact_transactions[period] IN {SCORED} )", "$#,0"),
        ("Days scored", f"CALCULATE ( [Days], fact_transactions[period] IN {SCORED} )", "#,0"),
        ("Alerts F", "CALCULATE ( COUNTROWS ( fact_scores ), fact_scores[alert] = TRUE () )", "#,0"),
        ("Alerts rule", "CALCULATE ( COUNTROWS ( fact_scores ), fact_scores[rule_flag] = TRUE () )", "#,0"),
        ("Caught F", "CALCULATE ( [Fraud], fact_scores[alert] = TRUE () )", "#,0"),
        ("Caught rule", "CALCULATE ( [Fraud], fact_scores[rule_flag] = TRUE () )", "#,0"),
        ("Dollars caught F", "CALCULATE ( [Fraud dollars], fact_scores[alert] = TRUE () )", "$#,0"),
        ("Dollars caught rule", "CALCULATE ( [Fraud dollars], fact_scores[rule_flag] = TRUE () )", "$#,0"),
        ("Recall F", "DIVIDE ( [Caught F], [Fraud scored] )", "0.0%"),
        ("Recall rule", "DIVIDE ( [Caught rule], [Fraud scored] )", "0.0%"),
        ("Dollar recall F", "DIVIDE ( [Dollars caught F], [Fraud dollars scored] )", "0.0%"),
        ("Dollar recall rule", "DIVIDE ( [Dollars caught rule], [Fraud dollars scored] )", "0.0%"),
        ("Precision F", "DIVIDE ( [Caught F], [Alerts F] )", "0.0%"),
        ("Precision rule", "DIVIDE ( [Caught rule], [Alerts rule] )", "0.0%"),
        ("Alerts per day F", "DIVIDE ( [Alerts F], [Days scored] )", "0.0"),
        ("Alerts per day rule", "DIVIDE ( [Alerts rule], [Days scored] )", "0.0"),
    ],
}
RELATIONSHIPS = [   # (from table.column (many side), to table.column (one side), one-to-one)
    ("fact_transactions.card_key", "dim_card.card_key", False),
    ("fact_transactions.merchant_key", "dim_merchant.merchant_key", False),
    ("fact_transactions.date_key", "dim_date.date_key", False),
    ("fact_transactions.location_key", "dim_location.location_key", False),
    ("fact_scores.trans_num", "fact_transactions.trans_num", True),
    ("dim_location.state", "state_risk.state", False),
]
SUMMARIZE = {"amt": "sum", "distance_km": "sum"}
FORBIDDEN_COLUMNS = {"merch_lat", "merch_long", "card_hash", "job", "birth_year", "home_lat", "home_long"}
ONLINE_MAP_VISUALS = {"map", "filledMap", "azureMap", "esriVisual", "arcGISMap"}


def tag(*parts) -> str:
    return str(uuid.uuid5(NS, "/".join(parts)))


def q(name: str) -> str:
    """A TMDL object name, quoted when needed."""
    return name if name.replace("_", "").isalnum() else "'" + name.replace("'", "''") + "'"


# ---------------------------------------------------------------- Power Query
def m_query(table: str) -> str:
    cols = EXPORT[table]
    types = ", ".join(f'{{"{c}", {M_TYPES[t]}}}' for c, t in cols.items())
    steps = [f'Source = Parquet.Document(File.Contents(DataFolder & "\\{table}.parquet"))',
             f"Typed = Table.TransformColumnTypes(Source, {{{types}}})"]
    last = "Typed"
    if table == "fact_transactions":
        band = " else ".join(f'if [amt] {"<=" if b.endswith(str(RULE_AMOUNT)) else "<"} {b.split("-")[-1].lstrip("<")} '
                             f'then "{b}"' for b in BANDS[:-1]) + f' else "{BANDS[-1]}"'
        order = " else ".join(f'if [amt_band] = "{b}" then {i}' for i, b in enumerate(BANDS[:-1])) + f" else {len(BANDS) - 1}"
        steps += [
            "Hour = Table.AddColumn(Typed, \"hour\", each Time.Hour([trans_ts]), Int64.Type)",
            f"Band = Table.AddColumn(Hour, \"amt_band\", each {band}, type text)",
            f"BandOrder = Table.AddColumn(Band, \"amt_band_order\", each {order}, Int64.Type)",
            "Month = Table.AddColumn(BandOrder, \"month\", each DateTime.From(Date.StartOfMonth(DateTime.Date([trans_ts]))), type datetime)",
        ]
        last = "Month"
    if table == "state_risk":
        names = ", ".join(f'{k} = "{v}"' for k, v in STATE_NAMES.items())
        steps += [
            f"Names = [{names}]",
            "Named = Table.AddColumn(Typed, \"state_name\", each Record.FieldOrDefault(Names, [state], [state]), type text)",
            "Shown = Table.AddColumn(Named, \"fraud_rate_shown\", each if [too_few] then null else [fraud_rate], type number)",
            "Interval = Table.AddColumn(Shown, \"interval_text\", each if [too_few] or [boot_low] = null then \"-\" else "
            "Number.ToText([boot_low] * 100, \"0.000\") & \"% to \" & Number.ToText([boot_high] * 100, \"0.000\") & \"%\", type text)",
            "Judged = Table.AddColumn(Interval, \"judgement\", each if [too_few] then \"too few to judge (fewer than 10 fraud cards)\" "
            "else \"enough data\", type text)",
        ]
        last = "Judged"
    body = ",\n".join(steps)
    return f"let\n{body}\nin\n{last}"


def indent(text: str, tabs: int) -> str:
    return "\n".join("\t" * tabs + line if line else line for line in text.split("\n"))


# ---------------------------------------------------------------- TMDL
def table_tmdl(table: str) -> str:
    out = [f"table {table}", f"\tlineageTag: {tag(table)}", ""]
    for name, dax, fmt in MEASURES.get(table, []):
        out += [f"\tmeasure {q(name)} = {dax}", f"\t\tformatString: {fmt}", f"\t\tlineageTag: {tag(table, 'm', name)}", ""]
    cols = {**EXPORT[table], **DERIVED.get(table, {})}
    for col, dtype in cols.items():
        out += [f"\tcolumn {q(col)}", f"\t\tdataType: {dtype}", f"\t\tlineageTag: {tag(table, col)}",
                f"\t\tsummarizeBy: {SUMMARIZE.get(col, 'none')}", f"\t\tsourceColumn: {col}"]
        if col == "amt_band":
            out.append("\t\tsortByColumn: amt_band_order")
        if dtype == "dateTime":
            out.append("\t\tformatString: yyyy-mm-dd")
        out.append("")
    out += [f"\tpartition {table} = m", "\t\tmode: import", "\t\tsource =", indent(m_query(table), 4), ""]
    return "\n".join(out)


def model_files() -> dict[str, str]:
    files = {
        "definition/database.tmdl": "database\n\tcompatibilityLevel: 1567\n",
        "definition/model.tmdl": "model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"
                                 "\tsourceQueryCulture: en-US\n\n" + "".join(f"ref table {t}\n" for t in EXPORT),
        "definition/expressions.tmdl": (
            'expression DataFolder = "C:\\fraud-intelligence-platform\\data\\powerbi\\all" '
            'meta [IsParameterQuery = true, Type = "Text", IsParameterQueryRequired = true]\n'
            f"\tlineageTag: {tag('DataFolder')}\n"),
        "definition/relationships.tmdl": "\n".join(
            f"relationship {tag('rel', a, b)}\n" + ("\tfromCardinality: one\n\tcrossFilteringBehavior: bothDirections\n"
                                                     if one else "") + f"\tfromColumn: {a}\n\ttoColumn: {b}\n"
            for a, b, one in RELATIONSHIPS),
        "definition.pbism": json.dumps({"$schema": f"{SCHEMA}/item/semanticModel/definitionProperties/1.0.0/schema.json",
                                        "version": "4.2", "settings": {}}, indent=2) + "\n",
    }
    for t in EXPORT:
        files[f"definition/tables/{t}.tmdl"] = table_tmdl(t)
    return files


# ---------------------------------------------------------------- report (PBIR)
def col(table: str, column: str) -> dict:
    return {"field": {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": column}},
            "queryRef": f"{table}.{column}", "nativeQueryRef": column}


def measure(name: str, table: str = "fact_transactions") -> dict:
    return {"field": {"Measure": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}},
            "queryRef": f"{table}.{name}", "nativeQueryRef": name}


def visual(name: str, vtype: str, pos: tuple, roles: dict | None = None, title: str | None = None,
           text: str | None = None) -> dict:
    x, y, w, h = pos
    v = {"visualType": vtype}
    if roles:
        v["query"] = {"queryState": {r: {"projections": p} for r, p in roles.items()}}
    if text is not None:
        v["objects"] = {"general": [{"properties": {"paragraphs": [{"textRuns": [{"value": text}]}]}}]}
    if title:
        v["visualContainerObjects"] = {"title": [{"properties": {
            "show": {"expr": {"Literal": {"Value": "true"}}},
            "text": {"expr": {"Literal": {"Value": "'" + title.replace("'", "''") + "'"}}}}}]}
    return {"$schema": f"{SCHEMA}/item/report/definition/visualContainer/1.0.0/schema.json", "name": name,
            "position": {"x": x, "y": y, "z": 0, "width": w, "height": h}, "visual": v}


PERIOD = col("fact_transactions", "period")


def pages() -> list[tuple[str, str, list[dict]]]:
    note = visual("note", "textbox", (20, 660, 1240, 50), text=TEST_NOTE + ". Data is simulated.")
    slicer = lambda n, pos: visual(n, "slicer", pos, {"Values": [PERIOD]}, "Period (test quarter = test)")  # noqa: E731
    month = col("fact_transactions", "month")
    p1 = [visual("transactions", "lineChart", (20, 20, 620, 300), {"Category": [month], "Series": [PERIOD],
              "Y": [measure("Transactions")]}, "Transactions by month, coloured by period"),
          visual("fraud_rate", "lineChart", (660, 20, 600, 300), {"Category": [month], "Series": [PERIOD],
              "Y": [measure("Fraud rate")]}, "Fraud rate by month"),
          visual("fraud_dollars", "clusteredColumnChart", (20, 340, 1240, 300), {"Category": [month], "Series": [PERIOD],
              "Y": [measure("Fraud dollars")]}, "Fraud dollars by month"), note]
    p2 = [slicer("period", (20, 20, 220, 200)),
          visual("by_category", "clusteredBarChart", (260, 20, 500, 620), {"Category": [col("dim_merchant", "category")],
              "Y": [measure("Fraud rate")]}, "Fraud rate by category"),
          visual("by_channel", "clusteredBarChart", (780, 20, 480, 300), {"Category": [col("dim_merchant", "channel")],
              "Y": [measure("Fraud rate")]}, "Fraud rate by channel"),
          visual("dollars_category", "tableEx", (780, 340, 480, 300), {"Values": [col("dim_merchant", "category"),
              measure("Fraud"), measure("Fraud dollars"), measure("Fraud rate")]}, "Fraud and fraud dollars by category"),
          note]
    p3 = [slicer("period", (20, 20, 220, 200)),
          visual("hour_amount", "pivotTable", (260, 20, 1000, 620), {"Rows": [col("fact_transactions", "hour")],
              "Columns": [col("fact_transactions", "amt_band")], "Values": [measure("Fraud rate")]},
              "Fraud rate by hour x amount band (rule: hours 22-3 and amount above $136.33)"),
          note]
    cards = [("Alerts per day F", 20), ("Recall F", 230), ("Dollar recall F", 440), ("Precision F", 650)]
    p4 = [slicer("period", (1060, 20, 200, 200))]
    for i, (m, x) in enumerate(cards):
        p4.append(visual(f"f_{i}", "card", (x, 20, 200, 120), {"Values": [measure(m)]}, m.replace(" F", ", model F")))
        r = m.replace(" F", " rule")
        p4.append(visual(f"rule_{i}", "card", (x, 160, 200, 120), {"Values": [measure(r)]}, r.replace(" rule", ", rule")))
    p4.append(visual("by_period", "tableEx", (20, 300, 1240, 340), {"Values": [PERIOD, measure("Alerts per day F"),
        measure("Alerts per day rule"), measure("Recall F"), measure("Recall rule"), measure("Dollar recall F"),
        measure("Dollar recall rule"), measure("Precision F"), measure("Precision rule")]},
        "Validation and test quarter: model F vs the night-and-amount rule (choose validation or test)"))
    p4.append(note)
    state = col("state_risk", "state_name")
    p5 = [visual("map", "shapeMap", (20, 20, 760, 620), {"Category": [state], "Y": [col("state_risk", "fraud_rate_shown")],
              "Tooltips": [col("state_risk", "interval_text"), col("state_risk", "n_cards"),
                           col("state_risk", "n_fraud_cards"), col("state_risk", "judgement")]},
              "Fraud rate by state (grey = too few to judge); all periods incl. the test quarter"),
          visual("states", "tableEx", (800, 20, 460, 620), {"Values": [col("state_risk", "state"),
              col("state_risk", "fraud_rate"), col("state_risk", "interval_text"), col("state_risk", "n_cards"),
              col("state_risk", "n_fraud_cards"), col("state_risk", "judgement")]},
              "Card-cluster bootstrap 95% interval (500 draws); no interval when too few"),
          visual("note", "textbox", (20, 660, 1240, 50), text="All periods, test quarter included (" + TEST_NOTE +
                 "). Built-in US states Shape Map, no online map service. Data is simulated.")]
    return [("p1_monthly", "1 Monthly trends", p1), ("p2_categories", "2 Risky categories", p2),
            ("p3_hour_amount", "3 Hour x amount", p3), ("p4_rule_vs_model", "4 Rule vs model", p4),
            ("p5_state_map", "5 State risk map", p5)]


# Fonts: Persian titles in the owner's local Persian font by NAME only (never a file; falls back
# to Segoe UI where it is not installed); numbers and labels in Lato, installed in Windows on
# the owner's laptop, with Segoe UI as the fallback.
PERSIAN_TITLE_FONT = "'Shazde-NoEn', 'Shazde', 'Segoe UI'"
NUMBER_FONT = "'Lato', 'Segoe UI'"
TEXT_FONTS = {"title": PERSIAN_TITLE_FONT, "header": PERSIAN_TITLE_FONT, "callout": NUMBER_FONT, "label": NUMBER_FONT}


def theme() -> dict:
    """Velvet Rouge light from src/showcase/theme.json. The fraud colour is not a data colour (so no
    ordinary series turns red); visuals that show fraud set it explicitly."""
    from dashboard.brand import PALETTE
    p = PALETTE["light"]
    return {"name": "Velvet Rouge", "dataColors": [p["model"], p["rule"], p["highlight"], p["ok"], p["muted"], p["line"]],
            "background": p["page"], "foreground": p["text"], "tableAccent": p["model"],
            "good": p["ok"], "neutral": p["warning"], "bad": p["alarm"],
            "textClasses": {k: {"fontFace": face, "color": p["text"] if k != "label" else p["muted"]}
                            for k, face in TEXT_FONTS.items()}}


def report_files() -> dict[str, str]:
    dump = lambda o: json.dumps(o, indent=2, ensure_ascii=False) + "\n"  # noqa: E731
    files = {
        "definition.pbir": dump({"$schema": f"{SCHEMA}/item/report/definitionProperties/1.0.0/schema.json",
                                 "version": "4.0", "datasetReference": {"byPath": {"path": f"../{NAME}.SemanticModel"}}}),
        "definition/version.json": dump({"$schema": f"{SCHEMA}/item/report/definition/versionMetadata/1.0.0/schema.json",
                                         "version": "2.0.0"}),
        "definition/report.json": dump({
            "$schema": f"{SCHEMA}/item/report/definition/report/1.0.0/schema.json",
            "themeCollection": {"customTheme": {"name": "VelvetRouge.json", "reportVersionAtImport": "5.59",
                                                "type": "RegisteredResources"}},
            "resourcePackages": [{"name": "RegisteredResources", "type": "RegisteredResources",
                                  "items": [{"name": "VelvetRouge.json", "path": "VelvetRouge.json", "type": "CustomTheme"}]}]}),
        "StaticResources/RegisteredResources/VelvetRouge.json": dump(theme()),
    }
    ps = pages()
    files["definition/pages/pages.json"] = dump({"$schema": f"{SCHEMA}/item/report/definition/pagesMetadata/1.0.0/schema.json",
                                                 "pageOrder": [p[0] for p in ps], "activePageName": ps[0][0]})
    for name, display, visuals in ps:
        files[f"definition/pages/{name}/page.json"] = dump({
            "$schema": f"{SCHEMA}/item/report/definition/page/1.0.0/schema.json", "name": name, "displayName": display,
            "displayOption": "FitToPage", "height": 720, "width": 1280})
        for v in visuals:
            files[f"definition/pages/{name}/visuals/{v['name']}/visual.json"] = dump(v)
    return files


def project_files() -> dict[str, str]:
    files = {f"{NAME}.pbip": json.dumps({"$schema": f"{SCHEMA}/pbip/pbipProperties/1.0.0/schema.json", "version": "1.0",
                                         "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
                                         "settings": {"enableAutoRecovery": True}}, indent=2) + "\n"}
    files |= {f"{NAME}.SemanticModel/{k}": v for k, v in model_files().items()}
    files |= {f"{NAME}.Report/{k}": v for k, v in report_files().items()}
    return files


def write(out: Path) -> list[Path]:
    """Write the project into `out` (its .pbi caches and local settings are left alone)."""
    written = []
    for rel, text in project_files().items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        written.append(p)
    return written
