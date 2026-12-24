"""The numbers behind the round-D charts (Phase 9 D3), with the committed document each comes from.

One module feeds every surface: the site's results page (src/showcase/render.py), the dashboard's
Overview page (dashboard/views/overview.py), the README images (scripts/build_readme_charts.py)
and the Power BI pages (src/analyst/pbip.py). tests/test_charts.py checks every literal below
against its source and recomputes the derived confusion matrix from the published counts.
Nothing here touches the model, the threshold, the calibrator or test-quarter data.
"""

import json
from pathlib import Path

MODEL_RESULTS = "docs/model_results.md"
API_DESIGN = "docs/api_design.md"
PHASE8_RESULTS = "docs/phase8_results.md"
CURVE_FILE = Path(__file__).resolve().parent / "threshold_curve.json"

# ---------------------------------------------------------------- a) confusion matrix, test quarter
# Published counts (each with the literal that must appear in its source).
PUBLISHED = {
    "alerts": (969, API_DESIGN, "On the test period this gives 969 alerts in 92 days (10.5 per day)."),
    "fraud_caught": (800, MODEL_RESULTS, "| **F, by probability (primary)** | **10.5** | **800** | **0.855** | **0.936** | **0.826** |"),
    "transactions": (281521, MODEL_RESULTS, "281,521 transactions, 936 fraud"),
    "fraud": (936, MODEL_RESULTS, "281,521 transactions, 936 fraud"),
}
PUBLISHED_RATES = {"recall": 0.855, "precision": 0.826}       # same row of model_results §12a


def confusion() -> dict:
    """Derived from published counts: TP = fraud caught, FP = alerts - TP, FN = fraud - TP,
    TN = transactions - alerts - FN."""
    n, a, f, tp = (PUBLISHED[k][0] for k in ("transactions", "alerts", "fraud", "fraud_caught"))
    fp, fn = a - tp, f - tp
    tn = n - a - fn
    precision, recall = tp / a, tp / f
    return {"tp": tp, "fp": fp, "fn": fn, "tn": tn, "alerts": a, "fraud": f, "transactions": n,
            "precision": round(precision, 3), "recall": round(recall, 3),
            "f1": round(2 * precision * recall / (precision + recall), 3)}


# ---------------------------------------------------------------- b) threshold curve, validation only
def threshold_curve() -> dict:
    """Committed output of src/showcase/threshold_curve.py (validation rows only)."""
    return json.loads(CURVE_FILE.read_text(encoding="utf-8"))


CURVE_SOURCES = {     # the frozen point must equal these published validation figures
    "frozen": (MODEL_RESULTS, "| By probability | 830 | 0.8478 | $484,351 | 0.9382 | 0.830 |"),
    "rows": (MODEL_RESULTS, "| Validation | 2020-07-01 to 2020-09-23 (85 days) | 228,187 | 979 |"),
    "alerts": ("models/F/threshold.json", '"validation_alerts": 1000'),
}

# ---------------------------------------------------------------- c) global SHAP importance (validation)
SHAP_LITERAL = ("amount (27.9%), merchant category (21.1%), amount relative to the card's median (9.5%), "
                "hour (7.3%), time since the card's previous transaction (6.7%), night flag (6.2%), "
                "card transactions in the past 24 hours (5.9%), age band (4.4%)")
SHAP = [("amt", 27.9), ("category", 21.1), ("amt_vs_card_median", 9.5), ("hour", 7.3),
        ("secs_since_prev", 6.7), ("is_night", 6.2), ("card_txn_24h", 5.9), ("age_band", 4.4)]
SHAP_ROWS = (MODEL_RESULTS, "on all 228,187 validation rows")

# ---------------------------------------------------------------- red team (test quarter, Phase 8 §5)
REDTEAM_BASE = (0.855, PHASE8_RESULTS, "It is also Phase 4's frozen-threshold test figure (recall 0.855")
REDTEAM_DROPS = [
    ("r1", 0.358, "| R1 daytime | 936 | 0.497 | **0.358 (0.319–0.396)**"),
    ("r2a", 0.702, "| R2a split < $136.33 | 4,194 | 0.153 (pieces 0.035) | **0.702 (0.663–0.736)**"),
    ("r2b", 0.716, "| R2b split < $50 | 10,316 | 0.139 (pieces 0.013) | **0.716 (0.679–0.750)**"),
    ("r3", 0.529, "| R3 low-risk categories | 936 | 0.326 | **0.529 (0.486–0.568)**"),
    ("r4", 0.843, "| R4 combined | 4,194 | 0.012 (pieces 0.006) | **0.843 (0.809–0.875)**"),
]

# ---------------------------------------------------------------- four explained cases (validation, §10)
CASES = [
    ("a", "$1,319.97", "02:00", "834", "caught", "| a. Caught, highest amount | $1,319.97, 02:00 | 834 |"),
    ("b", "$5.60", "01:00", "828", "caught", "| b. Caught, lowest amount | $5.60, 01:00 | 828 |"),
    ("c", "$1,117.27", "14:00", "1,198", "missed", "| c. Missed, highest amount | $1,117.27, 14:00 | 1,198 |"),
    ("d", "$284.77", "03:00", "538", "false_alarm", "| d. Best-ranked false alarm | $284.77, 03:00 | 538 |"),
]

# ---------------------------------------------------------------- KPI row (test quarter, §12 / §12a)
KPIS = {
    "transactions": ("281,521", MODEL_RESULTS, "281,521 transactions"),
    "fraud": ("936", MODEL_RESULTS, "936 fraud"),
    "fraud_rate": ("0.333%", MODEL_RESULTS, "fraud rate 0.333%"),
    "alerts_per_day": ("10.5", MODEL_RESULTS, "| **F, by probability (primary)** | **10.5** |"),
    "recall": ("85.5%", MODEL_RESULTS, "| **0.855** |"),
    "dollar_recall": ("93.6%", MODEL_RESULTS, "| **0.936** |"),
    "precision": ("82.6%", MODEL_RESULTS, "| **0.826** |"),
}
# Model F vs the rule at their own frozen thresholds (§12a): recall, dollar recall, precision
F_VS_RULE = {"f": (0.855, 0.936, 0.826), "rule": (0.631, 0.835, 0.082)}
F_VS_RULE_SOURCES = {"f": (MODEL_RESULTS, "| **F, by probability (primary)** | **10.5** | **800** | **0.855** | **0.936** | **0.826** |"),
                     "rule": (MODEL_RESULTS, "| Rule | 77.9 | 591 | 0.631 | 0.835 | 0.082 |")}
F_VS_RULE_ALERTS_PER_DAY = {"f": "10.5", "rule": "77.9"}          # same rows of §12a
RULE_AMOUNT_TEXT = ("136.33", PHASE8_RESULTS, "| R2a split < $136.33 |")
SMALL_SPLIT_TEXT = ("50", PHASE8_RESULTS, "| R2b split < $50 |")
CASE_A_RATIO = ("38.7", MODEL_RESULTS, "amount, 38.7× the card's median, night")
CASE_CATEGORIES = {"b": "grocery_net", "d": "grocery_pos"}         # §10 table, cases b and d
CASE_RANK_OF = ("228,187", MODEL_RESULTS, "| Case | Amount, time | Rank (of 228,187) | What drove the score |")
TEST_DAYS = ("92", MODEL_RESULTS, "The test period (2020-10-01 to 2020-12-31, 92 days)")
