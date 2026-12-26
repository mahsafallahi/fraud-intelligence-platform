"""Every number on the showcase site, with the committed document it comes from.

Each entry names a source file and a literal that must appear in it (tests/test_site.py
checks every one), so no number on the site can drift from the results documents.
"""

MODEL_RESULTS = "docs/model_results.md"
PHASE8_RESULTS = "docs/phase8_results.md"
A5_RESULTS = "docs/phase9_a5_results.md"

SOURCES = {
    # Phase 4: test quarter, thresholds from validation applied unchanged (model_results §12a)
    "p4_f": (MODEL_RESULTS, "| **F, by probability (primary)** | **10.5** | **800** | **0.855** | **0.936** | **0.826** |"),
    "p4_rule": (MODEL_RESULTS, "| Rule | 77.9 | 591 | 0.631 | 0.835 | 0.082 |"),
    "p4_logistic": (MODEL_RESULTS, "| Logistic regression | 12.9 | 443 | 0.473 | 0.718 | 0.373 |"),
    "p4_daytime": (MODEL_RESULTS, "recall 0.699 for daytime fraud vs 0.922 at night"),
    "p4_gender": (MODEL_RESULTS, "recall 0.843 (0.774 to 0.900) for women vs 0.928 (0.882 to 0.955) for men"),
    "p4_capacity": ("README.md", "within a review capacity of 12 per day"),
    # Phase 8 (phase8_results)
    "ttd_detected": (PHASE8_RESULTS, "| Detected | **93 (100%)**"),
    "ttd_lost": (PHASE8_RESULTS, "| Dollars lost before the first alert | **$9,141.73**"),
    "ttd_share": (PHASE8_RESULTS, "(1.9% of the episodes' fraud dollars)"),
    "ttd_hours": (PHASE8_RESULTS, "| Hours to the first alert: median / p90 | **0.00 / 9.84** | 0.00 / 1.27 |"),
    "replay_969": (PHASE8_RESULTS, "| **969**, 281,521 rows over 92 days"),
    "no_alarm": (PHASE8_RESULTS, "Monitoring of F's quarter (no alarm fired):"),
    "f2_december": (PHASE8_RESULTS, "**12-01..12-31, every day of December: the expected warning appeared**"),
    "redteam_base": (PHASE8_RESULTS, "Unattacked: recall 0.8547"),
    "redteam_r1": (PHASE8_RESULTS, "| R1 daytime | 936 | 0.497 | **0.358 (0.319–0.396)**"),
    "redteam_r2a": (PHASE8_RESULTS, "| R2a split < $136.33 | 4,194 | 0.153 (pieces 0.035) | **0.702 (0.663–0.736)**"),
    "redteam_r2b": (PHASE8_RESULTS, "| R2b split < $50 | 10,316 | 0.139 (pieces 0.013) | **0.716 (0.679–0.750)**"),
    "redteam_r3": (PHASE8_RESULTS, "| R3 low-risk categories | 936 | 0.326 | **0.529 (0.486–0.568)**"),
    "redteam_r4": (PHASE8_RESULTS, "| R4 combined | 4,194 | 0.012 (pieces 0.006) | **0.843 (0.809–0.875)**"),
    "redteam_all": (PHASE8_RESULTS, "**All five attacks are material**"),
    "promo_p_c1": (PHASE8_RESULTS, "0.9081 / 0.9027, **+0.0054 (0.000 to 0.018)**"),
    "promo_p_c2": (PHASE8_RESULTS, "0.8846 / 0.8846, **0.0000 (−0.027 to 0.025)**"),
    "promo_s_c1": (PHASE8_RESULTS, "| 0.0000 (−0.015 to 0.014) | −0.0094 (**−0.0318** to 0.0002)"),
    "promo_s_c2": (PHASE8_RESULTS, "| −0.0419 (−0.082 to −0.007) | −0.0469 (−0.092 to −0.006)"),
    "promo_p_both": (PHASE8_RESULTS, "| 9.81 | +0.027 | **promoted** |"),
    "promo_s_neither": (PHASE8_RESULTS, "**not promoted** (both recall bounds)"),
    # Phase 9 D7: the delayed-recall alarm A5 under attack (exploratory; phase9_a5_results)
    "a5_all": (A5_RESULTS, "| Every attack fires A5 | Held, 5 of 5, both delays |"),
    "a5_control": (A5_RESULTS, "| Control fires no A5 | Held, both delays |"),
    "a5_no_a1": (A5_RESULTS, "| A1 fires on no scenario | Held |"),
    "a5_14_low": (A5_RESULTS, "| 2020-10-22 | 22 | $58,828.99 |"),
    "a5_14_high": (A5_RESULTS, "| 2020-10-21 | 21 | $138,811.37 |"),
    "a5_30_low": (A5_RESULTS, "| 2020-11-07 | 38 | $100,884.42 |"),
    "a5_30_high": (A5_RESULTS, "| 2020-11-06 | 37 | $228,158.57 |"),
    "drills": (PHASE8_RESULTS, "## 6. Runbook drills (pre-test data, no Docker): all PASS"),
    "notes_audit": (PHASE8_RESULTS, "**These notes were not audited by a human.**"),
}

# Phase 4 cards (test quarter, frozen threshold)
P4 = {"alerts_per_day": 10.5, "recall": 0.855, "dollar_recall": 0.936, "precision": 0.826, "capacity": 12,
      "rule_precision": 0.082}
# the hand-made rule (night and amount) on the same quarter, at its own threshold from validation
RULE = {"alerts_per_day": 77.9, "caught": 591, "recall": 0.631}
# chart: fraud caught by approach (recall, dollar recall)
MODELS = [("rule", 0.631, 0.835), ("logistic", 0.473, 0.718), ("f", 0.855, 0.936)]
# Phase 8 time to detection
TTD = {"detected": 93, "episodes": 93, "lost": 9141.73, "lost_share": "1.9%",
       "median_test": 0.00, "p90_test": 9.84, "median_val": 0.00, "p90_val": 1.27}
# red team: recall per original fraud transaction (no attack = the baseline)
REDTEAM = [("none", 0.8547), ("r1", 0.497), ("r2a", 0.153), ("r2b", 0.139), ("r3", 0.326), ("r4", 0.012)]
# promotion decisions: recall difference (challenger - champion) with its 95% interval, rule limit -0.03
PROMOTIONS = [("p_c1", 0.0054, 0.000, 0.018, True), ("p_c2", 0.0000, -0.027, 0.025, True),
              ("s_c1", 0.0000, -0.015, 0.014, False), ("s_c2", -0.0419, -0.082, -0.007, False)]
PROMOTION_LIMIT = -0.03
# Phase 9 D7: days to the first A5 alarm and fraud dollars missed before it, lowest and highest of the five attacks
A5 = {"fired": 5, "attacks": 5, 14: {"days": (21, 22), "missed": (58828.99, 138811.37)},
      30: {"days": (37, 38), "missed": (100884.42, 228158.57)}}
TEST_END = "2020-12-31"
REPO = "https://github.com/mahsafallahi/fraud-intelligence-platform"
