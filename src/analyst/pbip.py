"""The Power BI report as a Power BI Project (PBIP, text files), written by code (Phase 8, item 3).

Power BI Desktop is not installed on the build machine: the files are generated and checked as
text (tests/test_pbip.py). The project was opened and read in Desktop on the owner's laptop on
2026-12-26; docs/powerbi_report.md lists what that found and how to open it again.

- Semantic model (TMDL, `powerbi/FraudIntelligence.SemanticModel/definition/`): import mode
  on the git-ignored Parquet export of scripts/export_powerbi.py --scope all, through one
  parameter `DataFolder`; computed in Power Query: hour, the Q06 amount band (and its sort
  order) and the month of each transaction; for the map, the state name, the interval text
  and "too few to judge" (states with fewer than 10 fraud cards show no colour). The
  measures of docs/powerbi_report.md; recall and precision are measured on scored rows only.
- Report (PBIR, `powerbi/FraudIntelligence.Report/definition/`), redesigned in Phase 9 D5: seven
  pages (0 overview with test-quarter KPI cards, 1 monthly trends, 2 risky categories, 3 hour x
  amount heat map, 4 rule vs model, 5 state risk map with the built-in Shape Map, no online map
  service, 6 validation threshold curve and the test confusion matrix from published counts);
  every page marks the test quarter; one 12-column grid with fixed margins and gutters; a title
  and a one-line subtitle on every visual; the Velvet Rouge theme (src/showcase/theme.json) with
  semi-transparent, rounded, shadowed visual containers on a generated, pre-blurred background
  image; a dark theme variant in powerbi/themes/.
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
TESTQ = "fact_transactions[is_test_quarter] = TRUE ()"
MEASURES = {   # table: [(name, DAX, format)]
    "fact_transactions": [
        ("Transactions", "COUNTROWS ( fact_transactions )", "#,0"),
        ("Fraud", "SUM ( fact_transactions[is_fraud] )", "#,0"),
        ("Fraud rate", "DIVIDE ( [Fraud], [Transactions] )", "0.000%"),
        ("Fraud dollars", "CALCULATE ( SUM ( fact_transactions[amt] ), fact_transactions[is_fraud] = 1 )", "$#,0"),
        ("Days", "DISTINCTCOUNT ( fact_transactions[_batch_date] )", "#,0"),
        # KEEPFILTERS: without it the IN filter replaces the period of the row or slicer, and recall on
        # the test quarter would be divided by the fraud of both scored periods
        ("Fraud scored", f"CALCULATE ( [Fraud], KEEPFILTERS ( fact_transactions[period] IN {SCORED} ) )", "#,0"),
        ("Fraud dollars scored", f"CALCULATE ( [Fraud dollars], KEEPFILTERS ( fact_transactions[period] IN {SCORED} ) )", "$#,0"),
        ("Days scored", f"CALCULATE ( [Days], KEEPFILTERS ( fact_transactions[period] IN {SCORED} ) )", "#,0"),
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
        # Overview page (Phase 9 D5): the test quarter only, whatever the slicers say
        ("Transactions (test)", f"CALCULATE ( [Transactions], {TESTQ} )", "#,0"),
        ("Fraud (test)", f"CALCULATE ( [Fraud], {TESTQ} )", "#,0"),
        ("Fraud rate (test)", "DIVIDE ( [Fraud (test)], [Transactions (test)] )", "0.00%"),
        ("Fraud dollars (test)", f"CALCULATE ( [Fraud dollars], {TESTQ} )", "$#,0"),
        ("Alerts per day F (test)", f"CALCULATE ( [Alerts per day F], {TESTQ} )", "0.0"),
        ("Recall F (test)", f"CALCULATE ( [Recall F], {TESTQ} )", "0.0%"),
        ("Precision F (test)", f"CALCULATE ( [Precision F], {TESTQ} )", "0.0%"),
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
STATIC_NAMES = ("threshold_curve_validation", "confusion_published")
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
        if col in ("fraud_rate", "fraud_rate_shown"):
            out.append("\t\tformatString: 0.000%")
        out.append("")
    out += [f"\tpartition {table} = m", "\t\tmode: import", "\t\tsource =", indent(m_query(table), 4), ""]
    return "\n".join(out)


def model_files() -> dict[str, str]:
    files = {
        "definition/database.tmdl": "database\n\tcompatibilityLevel: 1567\n",
        "definition/model.tmdl": "model Model\n\tculture: en-US\n\tdefaultPowerBIDataSourceVersion: powerBI_V3\n"
                                 "\tsourceQueryCulture: en-US\n\n" + "".join(f"ref table {t}\n" for t in [*EXPORT, *STATIC_NAMES]),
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
    for t, (cols, rows) in static_tables().items():
        files[f"definition/tables/{t}.tmdl"] = static_tmdl(t, cols, rows)
    return files


# ---------------------------------------------------------------- static tables (Phase 9 D5)
def static_tables() -> dict[str, tuple[dict, list[tuple]]]:
    """Two small literal tables for page 6, from src/showcase/charts.py (no data file, no test-quarter
    computation): the validation threshold curve and the confusion matrix derived from published counts."""
    from src.showcase import charts as CH
    curve = CH.threshold_curve()
    f = curve["frozen"]
    rows = [(p["alerts_per_day"], p["recall"], p["dollar_recall"], False) for p in curve["points"]]
    rows.append((f["alerts_per_day"], f["recall"], f["dollar_recall"], True))
    c = CH.confusion()
    cm = [("Actual fraud", 1, "Alerted", 1, c["tp"]), ("Actual fraud", 1, "Not alerted", 2, c["fn"]),
          ("Legitimate", 2, "Alerted", 1, c["fp"]), ("Legitimate", 2, "Not alerted", 2, c["tn"])]
    return {
        "threshold_curve_validation": ({"alerts_per_day": "double", "recall": "double", "dollar_recall": "double",
                                        "is_frozen_threshold": "boolean"}, sorted(rows)),
        "confusion_published": ({"actual": "string", "actual_order": "int64", "predicted": "string",
                                 "predicted_order": "int64", "transactions": "int64"}, cm),
    }


def m_literal(v) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, str):
        return '"' + v.replace('"', '""') + '"'
    return repr(v)


def static_tmdl(table: str, cols: dict, rows: list[tuple]) -> str:
    out = [f"table {table}", f"\tlineageTag: {tag(table)}", ""]
    for col_name, dtype in cols.items():
        out += [f"\tcolumn {q(col_name)}", f"\t\tdataType: {dtype}", f"\t\tlineageTag: {tag(table, col_name)}",
                "\t\tsummarizeBy: none", f"\t\tsourceColumn: {col_name}"]
        if col_name in ("actual", "predicted"):
            out.append(f"\t\tsortByColumn: {col_name}_order")
        if col_name in ("recall", "dollar_recall"):
            out.append("\t\tformatString: 0.0%")
        if col_name == "transactions":
            out.append("\t\tformatString: #,0")
        out.append("")
    # inside "type table [...]" the keyword is not repeated: "actual = type text" is a syntax error
    typ = ", ".join(f"{c_} = {M_TYPES[t].removeprefix('type ')}" for c_, t in cols.items())
    body = ", ".join("{" + ", ".join(m_literal(v) for v in r) + "}" for r in rows)
    m = f"let\nSource = #table(type table [{typ}], {{{body}}})\nin\nSource"
    out += [f"\tpartition {table} = m", "\t\tmode: import", "\t\tsource =", indent(m, 4), ""]
    return "\n".join(out)


# ---------------------------------------------------------------- layout grid
PAGE_W, PAGE_H, MARGIN, GUTTER, COLS = 1280, 720, 24, 16, 12
COL_W = (PAGE_W - 2 * MARGIN - (COLS - 1) * GUTTER) / COLS          # 88 px
NOTE_Y, NOTE_H = 648, 48


def grid(col0: int, span: int, y: int, h: int) -> tuple:
    """Position on the 12-column grid: x and width from columns; y and height on an 8 px baseline."""
    assert 0 <= col0 and col0 + span <= COLS and y % 8 == 0 and h % 8 == 0 and y >= MARGIN and y + h <= PAGE_H - MARGIN
    x = MARGIN + col0 * (COL_W + GUTTER)
    return (round(x), y, round(span * COL_W + (span - 1) * GUTTER), h)


# ---------------------------------------------------------------- report (PBIR)
def col(table: str, column: str) -> dict:
    return {"field": {"Column": {"Expression": {"SourceRef": {"Entity": table}}, "Property": column}},
            "queryRef": f"{table}.{column}", "nativeQueryRef": column}


def total(table: str, column: str) -> dict:
    """The sum of a numeric column: chart axes and matrix values need an aggregation, not a bare column."""
    return {"field": {"Aggregation": {"Expression": col(table, column)["field"], "Function": 0}},
            "queryRef": f"Sum({table}.{column})", "nativeQueryRef": column}


def measure(name: str, table: str = "fact_transactions") -> dict:
    return {"field": {"Measure": {"Expression": {"SourceRef": {"Entity": table}}, "Property": name}},
            "queryRef": f"{table}.{name}", "nativeQueryRef": name}


def named(projection: dict, shown: str) -> dict:
    """The same field with a readable name on the page (a legend or a column header)."""
    return projection | {"displayName": shown}


def lit(v) -> dict:
    return {"expr": {"Literal": {"Value": v}}}


def text_lit(s_: str) -> dict:
    return lit("'" + s_.replace("'", "''") + "'")


def solid(colour: str) -> dict:
    return {"solid": {"color": text_lit(colour)}}


def visual(name: str, vtype: str, pos: tuple, roles: dict | None = None, title: str | None = None,
           text: str | None = None, subtitle: str = "", fraud: bool = False, objects: dict | None = None,
           header: bool = True) -> dict:
    """A visual container with a title and a one-line subtitle. fraud=True colours its data points in
    the fraud colour (used only for fraud measures). header=False hides the title and subtitle (the
    one-line note has no room for them)."""
    from dashboard.brand import PALETTE
    x, y, w, h = pos
    v = {"visualType": vtype}
    if roles:
        v["query"] = {"queryState": {r: {"projections": p} for r, p in roles.items()}}
    obj = dict(objects or {})
    if text is not None:
        obj["general"] = [{"properties": {"paragraphs": [{"textRuns": [{"value": text}]}]}}]
    if fraud:
        point = {"properties": {"fill": solid(PALETTE["light"]["fraud"])}}
        if vtype == "lineChart":      # a line takes its colour per series, named by its measure
            point["selector"] = {"metadata": roles["Y"][0]["queryRef"]}
        if vtype == "card":
            obj["labels"] = [{"properties": CARD_LABEL | {"color": solid(PALETTE["light"]["fraud"])}}]
        else:
            obj["dataPoint"] = [point]
    if vtype == "card":
        obj.setdefault("labels", [{"properties": CARD_LABEL}])
        obj["categoryLabels"] = [{"properties": {"show": lit("false")}}]      # the title already names it
    if obj:
        v["objects"] = obj
    v["visualContainerObjects"] = {
        "title": [{"properties": {"show": lit("true" if header else "false"), "text": text_lit(title or name)}}],
        "subTitle": [{"properties": {"show": lit("true" if header else "false"), "text": text_lit(subtitle or "")}}]}
    return {"$schema": f"{SCHEMA}/item/report/definition/visualContainer/1.0.0/schema.json", "name": name,
            "position": {"x": x, "y": y, "z": 0, "width": w, "height": h}, "visual": v}


CARD_LABEL = {"fontSize": lit("26D"), "fontFamily": text_lit("'Lato', 'Segoe UI', sans-serif"), "bold": lit("true")}
PERIOD = col("fact_transactions", "period")
NO_TOTALS = {"total": [{"properties": {"totals": lit("false")}}]}      # a row over two periods would mislead
PERIOD_COLOURS = {"train": "#A9A9A3", "gap": "#D0D0CA", "validation": "#73736E", "test": "#252525"}     # neutrals


def period_points() -> list[dict]:
    """One neutral per period, darkest for the test quarter."""
    return [{"properties": {"fill": solid(c)}, "selector": {"data": [{"scopeId": {"Comparison": {
        "ComparisonKind": 0, "Left": PERIOD["field"], "Right": {"Literal": {"Value": f"'{name}'"}}}}}]}}
        for name, c in PERIOD_COLOURS.items()]


BACKGROUND = "background_light.png"
# What each Overview KPI card must show on the test quarter, and where that number comes from.
OVERVIEW_KPIS = [
    ("Transactions (test)", "Transactions", "281,521", "docs/model_results.md", "281,521 transactions"),
    ("Fraud (test)", "Fraud", "936", "docs/model_results.md", "936 fraud"),
    ("Fraud rate (test)", "Fraud rate", "0.33%", "docs/model_results.md", "fraud rate 0.332%"),
    ("Fraud dollars (test)", "Fraud dollars", "$489,894", "data/powerbi/all/reference_numbers.json", "489893.84"),
    ("Alerts per day F (test)", "Alerts per day", "10.5", "docs/model_results.md", "| **10.5** |"),
    ("Recall F (test)", "Recall", "85.5%", "docs/model_results.md", "| **0.855** |"),
    ("Precision F (test)", "Precision", "82.6%", "docs/model_results.md", "| **0.826** |"),
]


def note(text_: str = "") -> dict:
    return visual("note", "textbox", grid(0, 12, NOTE_Y, NOTE_H), text=(text_ or TEST_NOTE + ". Data is simulated."),
                  title="Note", subtitle="Where the numbers come from", header=False)


def pages() -> list[tuple[str, str, list[dict]]]:
    slicer = lambda n, pos: visual(n, "slicer", pos, {"Values": [PERIOD]}, "Period",  # noqa: E731
                                   subtitle="test quarter = test")
    month = col("fact_transactions", "month")
    # 0 Overview: seven KPI cards (4 + 3), then model F vs the rule on the test quarter
    p0 = []
    for i, (m, label, _, _, _) in enumerate(OVERVIEW_KPIS):
        pos = grid(3 * i, 3, 24, 120) if i < 4 else grid(4 * (i - 4), 4, 160, 120)
        p0.append(visual(f"kpi_{i}", "card", pos, {"Values": [measure(m)]}, label, subtitle="Test quarter, model F",
                         fraud=label.startswith("Fraud")))
    p0.append(visual("f_vs_rule", "tableEx", grid(0, 12, 296, 336), {"Values": [PERIOD, measure("Recall F"),
        measure("Recall rule"), measure("Dollar recall F"), measure("Dollar recall rule"), measure("Precision F"),
        measure("Precision rule"), measure("Alerts per day F"), measure("Alerts per day rule")]},
        "Model F vs the night-and-amount rule", subtitle="Each at its own threshold frozen on validation",
        objects=NO_TOTALS))
    p0.append(note())
    p1 = [visual("transactions", "columnChart", grid(0, 6, 24, 304), {"Category": [month], "Series": [PERIOD],
              "Y": [measure("Transactions")]}, "Transactions by month", subtitle="Coloured by period",
              objects={"dataPoint": period_points()}),
          visual("fraud_rate", "lineChart", grid(6, 6, 24, 304), {"Category": [month], "Y": [measure("Fraud rate")]},
                 "Fraud rate by month", subtitle="All periods; the test quarter is the last three months", fraud=True),
          visual("fraud_dollars", "clusteredColumnChart", grid(0, 12, 344, 288), {"Category": [month],
                 "Y": [measure("Fraud dollars")]}, "Fraud dollars by month", subtitle="All periods", fraud=True),
          note()]
    p2 = [slicer("period", grid(0, 3, 24, 200)),
          visual("by_category", "clusteredBarChart", grid(3, 5, 24, 608), {"Category": [col("dim_merchant", "category")],
              "Y": [measure("Fraud rate")]}, "Fraud rate by category", subtitle="Use the period slicer", fraud=True),
          visual("by_channel", "clusteredBarChart", grid(8, 4, 24, 288), {"Category": [col("dim_merchant", "channel")],
              "Y": [measure("Fraud rate")]}, "Fraud rate by channel", subtitle="Online vs in person", fraud=True),
          visual("dollars_category", "tableEx", grid(8, 4, 328, 304), {"Values": [col("dim_merchant", "category"),
              measure("Fraud"), measure("Fraud dollars"), measure("Fraud rate")]}, "Fraud and fraud dollars by category",
              subtitle="Counts, dollars and rate"),
          note()]
    heat = {"values": [{"properties": {"backColor": {"solid": {"color": {"expr": {"FillRule": {
        "Input": measure("Fraud rate")["field"], "FillRule": {"linearGradient2": {
            "min": {"color": lit("'#FAFAF7'")["expr"]}, "max": {"color": lit("'#DB7685'")["expr"]},     # dark text stays readable
            "nullColoringStrategy": {"strategy": lit("'asZero'")["expr"]}}}}}}}}},
        "selector": {"data": [{"dataViewWildcard": {"matchingOption": 1}}], "metadata": measure("Fraud rate")["queryRef"]}}]}
    p3 = [slicer("period", grid(0, 3, 24, 200)),
          visual("hour_amount", "pivotTable", grid(3, 9, 24, 608), {"Rows": [col("fact_transactions", "hour")],
              "Columns": [col("fact_transactions", "amt_band")], "Values": [measure("Fraud rate")]},
              "Fraud rate by hour x amount band", subtitle="Heat map; the rule is hours 22-3 and amount above $136.33",
              objects=heat),
          note()]
    p4 = [slicer("period", grid(9, 3, 24, 256))]
    cards = [("Alerts per day F", 0), ("Recall F", 1), ("Dollar recall F", 2)]
    for i, (m, c_) in enumerate(cards):
        p4.append(visual(f"f_{i}", "card", grid(3 * c_, 3, 24, 120), {"Values": [measure(m)]}, m.replace(" F", " (model F)"),
                         subtitle="Choose a period"))
        r = m.replace(" F", " rule")
        p4.append(visual(f"rule_{i}", "card", grid(3 * c_, 3, 160, 120), {"Values": [measure(r)]},
                         r.replace(" rule", " (rule)"), subtitle="Night and amount above $136.33"))
    p4.append(visual("by_period", "tableEx", grid(0, 12, 296, 336), {"Values": [PERIOD, measure("Alerts per day F"),
        measure("Alerts per day rule"), measure("Recall F"), measure("Recall rule"), measure("Dollar recall F"),
        measure("Dollar recall rule"), measure("Precision F"), measure("Precision rule")]},
        "Model F vs the night-and-amount rule", subtitle="Validation and test quarter", objects=NO_TOTALS))
    p4.append(note())
    state = col("state_risk", "state_name")
    shown = total("state_risk", "fraud_rate_shown")
    # white to the fraud colour; states without a judged rate keep the grey default
    shade = {"dataPoint": [
        {"properties": {"defaultColor": solid("#A9A9A3")}},
        {"properties": {"fill": {"solid": {"color": {"expr": {"FillRule": {"Input": shown["field"], "FillRule": {
            "linearGradient2": {"min": {"color": lit("'#F3D9DC'")["expr"]}, "max": {"color": lit("'#B21E35'")["expr"]},
                                "nullColoringStrategy": {"strategy": lit("'noColor'")["expr"]}}}}}}}}},
         "selector": {"data": [{"dataViewWildcard": {"matchingOption": 0}}]}}]}
    p5 = [visual("map", "shapeMap", grid(0, 7, 24, 608), {"Category": [state], "Value": [shown],
              "Tooltips": [col("state_risk", "interval_text"), col("state_risk", "n_cards"),
                           col("state_risk", "n_fraud_cards"), col("state_risk", "judgement")]},
              "Fraud rate by state", subtitle="Grey = too few to judge; all periods incl. the test quarter", objects=shade),
          visual("states", "tableEx", grid(7, 5, 24, 608), {"Values": [named(col("state_risk", "state"), "State"),
              named(col("state_risk", "fraud_rate"), "Fraud rate"), named(col("state_risk", "interval_text"), "95% interval"),
              named(col("state_risk", "n_cards"), "Cards"), named(col("state_risk", "n_fraud_cards"), "Fraud cards"),
              named(col("state_risk", "judgement"), "Judgement")]},
              "States with their intervals", subtitle="Card-cluster bootstrap 95% interval (500 draws)",
              objects=NO_TOTALS),
          note("All periods, test quarter included (" + TEST_NOTE +
               "). Built-in US states Shape Map, no online map service. Data is simulated.")]
    tc, cm = "threshold_curve_validation", "confusion_published"
    p6 = [visual("threshold_curve", "lineChart", grid(0, 7, 24, 608), {"Category": [col(tc, "alerts_per_day")],
              "Y": [named(total(tc, "recall"), "Recall"), named(total(tc, "dollar_recall"), "Dollar recall")]}, "Threshold curve (validation only)",
              subtitle="Recall and dollar recall vs alerts per day; frozen threshold: 1,000 alerts, recall 0.848"),
          visual("confusion", "pivotTable", grid(7, 5, 24, 296), {"Rows": [col(cm, "actual")], "Columns": [col(cm, "predicted")],
              "Values": [total(cm, "transactions")]}, "Confusion matrix (test quarter)",
              subtitle="Derived from published counts, not a new evaluation"),
          visual("confusion_note", "textbox", grid(7, 5, 336, 296), title="How to read it",
                 subtitle="Precision 0.826, recall 0.855, F1 0.840",
                 text="Fraud caught 800, fraud missed 136, false alerts 169, legitimate without an alert 280,416. "
                      "Sources: docs/api_design.md (969 alerts), docs/model_results.md sections 12 and 12a."),
          note("Curve: validation 2020-07-01..2020-09-23 only. Matrix: " + TEST_NOTE + ". Data is simulated.")]
    return [("p0_overview", "0 Overview", p0), ("p1_monthly", "1 Monthly trends", p1),
            ("p2_categories", "2 Risky categories", p2), ("p3_hour_amount", "3 Hour x amount", p3),
            ("p4_rule_vs_model", "4 Rule vs model", p4), ("p5_state_map", "5 State risk map", p5),
            ("p6_threshold", "6 Threshold and confusion", p6)]


# Fonts: Persian titles in the owner's local Persian font by NAME only (never a file; falls back
# to Segoe UI where it is not installed); numbers and labels in Lato, installed in Windows on
# the owner's laptop, with Segoe UI as the fallback.
PERSIAN_TITLE_FONT = "'Shazde-NoEn', 'Shazde', 'Segoe UI'"
NUMBER_FONT = "'Lato', 'Segoe UI'"
TEXT_FONTS = {"title": PERSIAN_TITLE_FONT, "header": PERSIAN_TITLE_FONT, "callout": NUMBER_FONT, "label": NUMBER_FONT}
TABLE_TEXT = {part: [{"fontSize": 11, "fontFamily": NUMBER_FONT}] for part in ("columnHeaders", "rowHeaders", "values", "total")}
GLASS_TRANSPARENCY = 28          # percent: visual containers are semi-transparent over the page background


def theme(mode: str = "light") -> dict:
    """Velvet Rouge from src/showcase/theme.json. The fraud colour is not a data colour (so no
    ordinary series turns red); visuals that show fraud set it explicitly. visualStyles give every
    visual the glass look: semi-transparent card colour, rounded thin border, soft shadow."""
    from dashboard.brand import PALETTE, THEME
    p, t = PALETTE[mode], THEME[mode]
    return {"name": "Velvet Rouge" + (" dark" if mode == "dark" else ""),
            "dataColors": [p["model"], p["rule"], p["highlight"], p["ok"], p["muted"], p["line"]],
            "background": p["page"], "foreground": p["text"], "tableAccent": p["model"],
            "good": p["ok"], "neutral": p["warning"], "bad": p["alarm"],
            "textClasses": {k: {"fontFace": face, "color": p["text"] if k != "label" else p["muted"]}
                            for k, face in TEXT_FONTS.items()},
            "visualStyles": {"*": {"*": {
                "background": [{"show": True, "color": {"solid": {"color": t["card"]}}, "transparency": GLASS_TRANSPARENCY}],
                "border": [{"show": True, "color": {"solid": {"color": t["glass_line"]}}, "radius": 16}],
                "dropShadow": [{"show": True, "preset": "Custom", "shadowSpread": 0, "angle": 90, "color": {"solid": {"color": "#000000"}}, "transparency": 90,
                                "shadowBlur": 18, "shadowDistance": 6, "position": "Outer"}],
                "title": [{"show": True, "fontFamily": PERSIAN_TITLE_FONT, "fontSize": 13, "fontColor": {"solid": {"color": p["text"]}}}],
                "subTitle": [{"show": True, "fontFamily": NUMBER_FONT, "fontSize": 10, "fontColor": {"solid": {"color": p["muted"]}}}],
                "padding": [{"top": 12, "bottom": 12, "left": 14, "right": 14}]}},
                "tableEx": {"*": TABLE_TEXT}, "pivotTable": {"*": TABLE_TEXT},
                "page": {"*": {"background": [{"color": {"solid": {"color": p["page"]}}, "transparency": 0}]}}}}


def background_png(mode: str = "light") -> bytes:
    """The page background, 1280x720: the soft blobs of theme.json, pre-blurred (Pillow), PNG bytes."""
    import io

    from PIL import Image, ImageDraw, ImageFilter

    from dashboard.brand import BLOB_PLACES, THEME, hex_rgb
    t = THEME[mode]
    img = Image.new("RGB", (PAGE_W, PAGE_H), hex_rgb(t["page"]))
    for (cx, cy, r), blob in zip(BLOB_PLACES, t["blobs"]):
        layer = Image.new("RGB", (PAGE_W, PAGE_H), hex_rgb(blob["colour"]))
        mask = Image.new("L", (PAGE_W, PAGE_H), 0)
        rad = r * PAGE_W * 0.55
        ImageDraw.Draw(mask).ellipse([cx * PAGE_W - rad, cy * PAGE_H - rad, cx * PAGE_W + rad, cy * PAGE_H + rad],
                                     fill=round(255 * blob["opacity"]))
        img = Image.composite(layer, img, mask.filter(ImageFilter.GaussianBlur(90)))
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def page_background() -> dict:
    return {"background": [{"properties": {
        "image": {"image": {"name": text_lit(BACKGROUND),
                            "url": {"expr": {"ResourcePackageItem": {"PackageName": "RegisteredResources", "PackageType": 1,
                                                                     "ItemName": BACKGROUND}}},
                            "scaling": text_lit("Fit")}},
        "transparency": lit("0D")}}]}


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
            "layoutOptimization": "None",          # required by the schema; Desktop refuses the report without it
            "resourcePackages": [{"name": "RegisteredResources", "type": "RegisteredResources",
                                  "items": [{"name": "VelvetRouge.json", "path": "VelvetRouge.json", "type": "CustomTheme"},
                                            {"name": BACKGROUND, "path": BACKGROUND, "type": "Image"}]}]}),
        "StaticResources/RegisteredResources/VelvetRouge.json": dump(theme("light")),
    }
    ps = pages()
    files["definition/pages/pages.json"] = dump({"$schema": f"{SCHEMA}/item/report/definition/pagesMetadata/1.0.0/schema.json",
                                                 "pageOrder": [p[0] for p in ps], "activePageName": ps[0][0]})
    for name, display, visuals in ps:
        files[f"definition/pages/{name}/page.json"] = dump({
            "$schema": f"{SCHEMA}/item/report/definition/page/1.0.0/schema.json", "name": name, "displayName": display,
            "displayOption": "FitToPage", "height": PAGE_H, "width": PAGE_W, "objects": page_background()})
        for v in visuals:
            files[f"definition/pages/{name}/visuals/{v['name']}/visual.json"] = dump(v)
    return files


def project_files() -> dict[str, str]:
    files = {f"{NAME}.pbip": json.dumps({"$schema": f"{SCHEMA}/pbip/pbipProperties/1.0.0/schema.json", "version": "1.0",
                                         "artifacts": [{"report": {"path": f"{NAME}.Report"}}],
                                         "settings": {"enableAutoRecovery": True}}, indent=2) + "\n"}
    files |= {f"{NAME}.SemanticModel/{k}": v for k, v in model_files().items()}
    files |= {f"{NAME}.Report/{k}": v for k, v in report_files().items()}
    # the dark variant: not registered in the report; import it in Desktop (View > Themes > Browse)
    files["themes/VelvetRougeDark.json"] = json.dumps(theme("dark"), indent=2, ensure_ascii=False) + "\n"
    return files


def binary_files() -> dict[str, bytes]:
    return {f"{NAME}.Report/StaticResources/RegisteredResources/{BACKGROUND}": background_png("light")}


def write(out: Path) -> list[Path]:
    """Write the project into `out` (its .pbi caches and local settings are left alone)."""
    written = []
    for rel, text in project_files().items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8", newline="\n")
        written.append(p)
    for rel, data in binary_files().items():
        p = out / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        written.append(p)
    return written
