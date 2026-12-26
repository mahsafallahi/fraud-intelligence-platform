# Phase 8 round 2: results

Runs of 2026-11-30 to 2026-12-01, under the pre-registration pushed in `1da0d21`
(`src/replay/preregistration.json`, SHA-256 `906c53b7…40ca`, checked by every script).
**No threshold, rule, date or seed was changed after any result.** Four real bugs were
found during the runs; each was shown, fixed with a test that fails on the old code,
proven on pre-test data, and the affected runs were repeated (§8). Results produced
before a fix are kept in `data/replay/results/before_*` and reported in §8.

The test quarter (2020-10-01..2020-12-31) was opened once in Phase 4; these are
operations results on it, not a new unbiased estimate of model F. The data is simulated.

Raw outputs (git-ignored): `data/replay/results/`, the replay stores
`data/replay/<run>/replay.duckdb`, `data/redteam/results.json`.

## 1. Time to detection on the test quarter (computed once)

Rule: 7-day episodes, an episode belongs to the period of its first fraud transaction,
first alert = the card's first alerted transaction at or after the episode start, loss =
fraud strictly before it; F at its frozen threshold; the run had to use F's 969 test
alerts (it did). Card bootstrap 500, seed 42. Wall time 81 s.

| | Test | Validation (for comparison) |
|---|---|---|
| Episodes starting in the period | 93 | 101 |
| Detected | **93 (100%)**, interval 1.00–1.00 | 98 (97.0%) |
| Detected on the first fraud transaction | **81.7%** | 84.7% |
| Fraud transactions before the alert: median / p90 / max | 0 / 1 / 4 | 0 / 1 / 3 |
| Dollars lost before the first alert | **$9,141.73** (interval $3,492–$15,954) | $4,069.90 (+ $3,076.96 undetected) |
| Dollars in these episodes | $486,833.83 | $527,034.25 |
| Hours to the first alert: median / p90 | **0.00 / 9.84** | 0.00 / 1.27 |
| First alert was on a fraud transaction | 100% | 100% |

The test quarter has 94 fraud cards but 93 episodes start in it: as in validation, one
episode starts in the gap before the period (2020-09-24..30). The p90 detection time is
longer than on validation (9.8 h vs 1.3 h), driven by the few episodes caught on a later
transaction; the losses stay small (1.9% of the episodes' fraud dollars).

## 2. Champion replay (primary, 14-day delay): PASS

| Pre-registered check | Result |
|---|---|
| S4: F alone over the quarter gives exactly 969 alerts, row by row equal to `probability_raw >= 0.2940968658100669` | **969**, 281,521 rows over 92 days, every alert equal to the rule (498 s) |
| S3: batch speed = serving path on 2020-10-01, 2020-11-15, 2020-12-31 | **identical** in every column: 1,687 + 2,712 + 3,377 rows, 0 differing values (295 s) |

Monitoring of F's quarter (no alarm fired):

| Signal | Fired | Dates |
|---|---|---|
| A1 score 7-day PSI ≥ 0.02 | no | max 0.0105 on 12-01 |
| A1w ≥ 0.01 (warning) | 1 day | 12-01 |
| A2 daily ≥ 0.10 (info) | no | max 0.0763 on 12-14 |
| F1 (stable inputs) | no | — |
| **F2 `card_txn_24h`** (pre-registered December expectation) | **31 days** | **12-01..12-31, every day of December: the expected warning appeared** |
| F2 `secs_since_prev` | 16 days | 12-09..12-20, 12-28..12-31 |
| A3 workload | no | max 37 alerts in a day, 7-day mean max 17.7, backlog max 55 (limits 21 and 100) |
| A4 calibration | no | O/E 0.92–1.11, intervals 0.81–1.28, from 10-21 |
| A5 delayed recall | no | recall 0.77–0.91, lowest upper bound 0.869 (limit 0.70) |

## 3. Retraining and promotion

Rule (pre-registered, unchanged): gates (bundle loads, exact parity on 3,000 rows, exactly
329 alerts on W), then, paired on the same shadow transactions with a card bootstrap
(500, seed 42): recall difference lower bound ≥ −0.03; dollar-recall difference lower
bound ≥ −0.03; challenger ≤ 12 alerts per day; gender gap growth (point) ≤ 0.05. Every
gate passed for every challenger (parity 3,000 rows, 0 mismatches; 329 alerts on W).

### Primary run (14-day delay; headline): 1,492 s

| Decision | Window | Recall chall. / champ., diff (95% CI) | Dollar recall diff (95% CI) | Alerts/day | Gender gap growth | Result |
|---|---|---|---|---|---|---|
| **C1** (trained 10-15) at **11-15** vs F | 10-15..10-31, 17 days, 37,357 rows, 185 fraud, 21 fraud cards | 0.9081 / 0.9027, **+0.0054 (0.000 to 0.018)** | +0.0038 (−0.010 to 0.025) | 11.24 | −0.007 | **promoted** |
| **C2** (trained 11-15) at **12-15** vs C1 | 11-15..11-30, 16 days, 40,662 rows, 156 fraud, 15 fraud cards | 0.8846 / 0.8846, **0.0000 (−0.027 to 0.025)** | +0.0078 (−0.023 to 0.043) | 9.81 | +0.027 | **promoted** |

Champion over the quarter: F 10-01..11-14 (504 alerts), C1 11-15..12-14 (348), C2
12-15..12-31 (104); 956 alerts in all.

Monitoring after the promotions: A1w on 12-01, 12-25, 12-26; A2 (info) 12-14 (daily PSI
0.1007, C1's own reference); F2 `card_txn_24h` 25 days in December (absent 12-15..12-20,
the restart after C2's promotion); F2 `secs_since_prev` 11 days. No alarm.

### Sensitivity run (30-day delay; reported alongside): 1,581 s

| Decision | Window | Recall diff (95% CI) | Dollar recall diff (95% CI) | Alerts/day | Gender growth | Result |
|---|---|---|---|---|---|---|
| **C1** (labels < 09-15) at **12-01** vs F | 10-15..10-31, 17 days, 37,357 rows, 185 fraud | 0.0000 (−0.015 to 0.014) | −0.0094 (**−0.0318** to 0.0002) | 11.18 | −0.028 | **not promoted** (dollar-recall bound −0.0318 < −0.03) |
| **C2** (labels < 10-16) at **12-31** vs F | 11-15..12-01, 17 days, 46,866 rows, 167 fraud | −0.0419 (−0.082 to −0.007) | −0.0469 (−0.092 to −0.006) | 9.59 | +0.004 | **not promoted** (both recall bounds) |

F stays champion all quarter: 969 alerts, and its monitoring is identical to §2.

**Reading.** The 30-day delay leaves the challengers 16 days less recent data than the
14-day run. **Sensitivity C1 fails by a narrow margin:** its dollar-recall lower bound is
−0.0318 against the limit −0.03 (0.0018 short), with a point difference of −0.0094; every
other check passes. C2 is clearly worse. The rule is applied as written; no margin was
relaxed.

### Bug 3 (midnight off-by-one): how it was found, both decision tables, which is official

**How and when it was found.** After the first primary and sensitivity runs had finished
and their decisions had been seen. The path, in order:
1. Inspecting the sensitivity run's results, an **A1 alarm on 2020-12-01** appeared right
   at the promotion time, where the F-only replay had none. Investigating it showed bug 4
   (drift measured against the new champion's reference on the old champion's rows).
2. To prove the bug-4 fix on pre-test data, a **check** was written
   (`scripts/check_monitoring_promotion.py`: a forced promotion on 2020-09-01 in a
   validation replay). The check **failed**: the rows of 09-01 were still scored by F.
3. That exposed bug 3: in batch speed the day's scores were computed before the day's
   00:00 jobs ran. Querying the two run stores confirmed it: the challengers shadowed from
   10-16 and 11-16 instead of 10-15 and 11-15, and the promoted C1 served from 11-16
   (primary) and 12-02 (sensitivity) instead of 11-15 and 12-01. The decisions also
   divided the challenger's alerts by 17 days for a 16-day window.

So the bug was found by a check (step 2), but the trigger was an anomaly in the results
(step 1), and the fix was made **after** the first decisions were known. This is why the
fix was held to the rule "show the bug, prove the fix on pre-test data": a test (batch
speed must equal the serving path with jobs at midnight and mid-day) fails on the old
code and passes on the new; the pre-test forced-promotion check passes; no threshold,
rule, date or seed changed.

**Decisions before the fix (superseded):**

| Run | Decision | Window rows / fraud / fraud cards | Recall diff (95% CI) | Dollar-recall diff (95% CI) | Alerts/day | Gender growth | Result |
|---|---|---|---|---|---|---|---|
| Primary | C1 at 11-15 vs F | 35,663 / 158 / 19 | +0.0063 (0.000 to 0.022) | +0.0044 (−0.011 to 0.032) | 9.71 | −0.008 | promoted |
| Primary | C2 at 12-15 vs C1 | 37,950 / 150 / 15 | −0.0067 (**−0.0323** to 0.016) | +0.0004 (−0.028 to 0.032) | 9.44 | +0.016 | not promoted |
| Sensitivity | C1 at 12-01 vs F | 35,663 / 158 / 19 | +0.0063 (0.000 to 0.019) | +0.0001 (0.000 to 0.0003) | 9.71 | −0.008 | promoted |
| Sensitivity | C2 at 12-31 vs C1 | 44,154 / 161 / 17 | −0.0497 (−0.088 to −0.016) | −0.0552 (−0.103 to −0.016) | 9.24 | −0.010 | not promoted |

**Decisions after the fix (official):**

| Run | Decision | Window rows / fraud / fraud cards | Recall diff (95% CI) | Dollar-recall diff (95% CI) | Alerts/day | Gender growth | Result |
|---|---|---|---|---|---|---|---|
| Primary | C1 at 11-15 vs F | 37,357 / 185 / 21 | +0.0054 (0.000 to 0.018) | +0.0038 (−0.010 to 0.025) | 11.24 | −0.007 | **promoted** |
| Primary | C2 at 12-15 vs C1 | 40,662 / 156 / 15 | 0.0000 (−0.027 to 0.025) | +0.0078 (−0.023 to 0.043) | 9.81 | +0.027 | **promoted** |
| Sensitivity | C1 at 12-01 vs F | 37,357 / 185 / 21 | 0.0000 (−0.015 to 0.014) | −0.0094 (**−0.0318** to 0.0002) | 11.18 | −0.028 | **not promoted** |
| Sensitivity | C2 at 12-31 vs F | 46,866 / 167 / 17 | −0.0419 (−0.082 to −0.007) | −0.0469 (−0.092 to −0.006) | 9.59 | +0.004 | **not promoted** |

**The post-fix version is official** because it is the one that follows the
pre-registration: retraining at 2020-10-15 and 2020-11-15 and decisions at 00:00 of the
pre-registered dates take effect at those times, exactly as the serving path (demo speed)
already did. The pre-fix runs applied every job one day late, so their windows (from 10-16
and 11-16) and their alerts-per-day denominators (17 days for 16 days of rows) were not
the pre-registered ones. Two decisions changed (primary C2 → promoted; sensitivity C1 →
not promoted); both versions are reported here, and the pre-fix outputs are kept in
`data/replay/results/before_monitoring_fix/`.

## 4. Worse-model drill: PASS (S8)

The pre-registered weakened recipe (30 days of training before the gap), at C1's dates
of the primary run, judged on C1's shadow rows (37,357 rows, 185 fraud, 21 cards): recall
0.8541 vs 0.9027, difference −0.049 (−0.091 to −0.010); dollar recall −0.039 (−0.085 to
0.007); 12.53 alerts per day. **Not promoted**: it fails the recall bound, the
dollar-recall bound and the workload limit. 42 s.

## 5. Red team (frozen threshold): every attack is a material vulnerability

**Baseline check.** The no-attack baseline (recall 0.8547, dollar recall 0.9357) equals the
champion replay at the frozen threshold on the same 936 rows exactly: 800 of 936 fraud
transactions alerted, dollar recall 0.9357 (both computed from the champion replay store
and the labels). It is also Phase 4's frozen-threshold test figure (recall 0.855, dollar
recall 0.936, `model_results.md` §12a). The identity test explains why: the baseline is
the identity run, whose scores equal the champion replay's in every column.

Targets: the 936 test-quarter fraud transactions of 94 cards; the 3 lowest training
fraud-rate categories: `health_fitness`, `home`, `food_dining`. **Identity test first:
PASS** (copy differs from the snapshot in 0 rows; 0 score mismatches against the champion
replay in raw score, both probabilities, alert and reasons). Unattacked: recall 0.8547,
dollar recall 0.9357. 548 s.

| Attack | Attacked rows | Recall (per original) | Drop (95% CI) | Dollar recall | Drop (95% CI) | Expected | Matches? | A1 fired? |
|---|---|---|---|---|---|---|---|---|
| R1 daytime | 936 | 0.497 | **0.358 (0.319–0.396)** | 0.519 | 0.416 (0.358–0.480) | down | yes | no |
| R2a split < $136.33 | 4,194 | 0.153 (pieces 0.035) | **0.702 (0.663–0.736)** | 0.007 | 0.929 (0.904–0.950) | dollar down; recall uncertain | dollar yes; recall fell sharply (the burst effect did not save it) | no |
| R2b split < $50 | 10,316 | 0.139 (pieces 0.013) | **0.716 (0.679–0.750)** | 0.004 | 0.932 (0.906–0.952) | down, more than R2a | yes, marginally (intervals overlap) | no |
| R3 low-risk categories | 936 | 0.326 | **0.529 (0.486–0.568)** | 0.472 | 0.464 (0.412–0.517) | down | yes | no |
| R4 combined | 4,194 | 0.012 (pieces 0.006) | **0.843 (0.809–0.875)** | 0.006 | 0.930 (0.906–0.950) | down, the largest | **recall: yes; dollar recall: no** (R2b's 0.932 is marginally larger) | no |

- **All five attacks are material** (drop ≥ 0.10 with the lower bound > 0).
- **Drift: as expected, A1 fired on no attack** (also not on the unattacked quarter): the
  attacks change 0.33% of the traffic, so score PSI cannot see them; only the delayed
  recall would (A5).
- Plainly: F relies on night, large amounts and risky categories; a fraudster who avoids
  them is caught at most half as often, and splitting below the baseline cut defeats it
  almost completely. Nothing was retrained on the attacks in Phase 8 (out of scope). A later
  candidate, model H, was: see `docs/hardening_results.md`.

## 6. Runbook drills (pre-test data, no Docker): all PASS

| Drill | Result |
|---|---|
| Drift alarm ("+3 hours" control on validation) | A1 fired on 79 days from 2020-07-08 (max 7-day PSI 0.038); the F1 warnings point at `hour` (80 days); the unshifted period fired nothing. 12 s |
| Service down (local uvicorn killed at 10:00, restarted at 12:00 on 2020-09-16) | 1,465 transactions, 0 lost, the 84 outage transactions scored late after the restart, 0 left unscored, 0 score mismatches against the batch replay; 0 card keys in 1,477 log lines (positive control found). 405 s (first run failed: bug 4, §8) |
| Worse model | §4 |
| Rollback | a pre-test challenger served (`/model-info` = its bundle id), rolled back to `models/F` (`/model-info` = `be26ca88…`), 100 rows over HTTP equal to the batch replay (0 mismatches), a bundle with one altered byte refused at startup. 45 s |

## 7. Test-inclusive Power BI export and SQL references

`scripts/export_powerbi.py --scope all` (109 s) and `scripts/sql_reference.py --scope all`
(18 s), both after the pre-registration check. Files in git-ignored `data/powerbi/all/` and
`data/analyst/reference/all/`.

| Check | Result |
|---|---|
| Fact rows by period | train 1,306,680; gap 36,006; validation 228,187; **test 281,521, every row marked** (`period = test`, `is_test_quarter`) |
| `fact_scores` (validation + test, 509,708 rows) | test: F 969 alerts, rule 7,169 flags / 591 fraud caught; validation: F 1,000, rule 5,832 / 629 (equal to Phase 4) |
| Fact file without coordinates | 58.3 MB (zstd) |
| State map | 51 states, 16 "too few to judge"; card-cluster bootstrap intervals a median 2.25 times as wide as Wilson |
| SQL references, scope `all` | Q01 1,005 islands (24 h) for 976 fraud cards; Q03 9,651 rows; Q04 72 rows (24 months × 3); Q05 1,852,394 rows; Q06b unchanged (validation only) |

## 8. Bugs found during round 2 and their effect

| # | Bug | Shown by | Fix and proof on pre-test data | Effect on results |
|---|---|---|---|---|
| 1 | S4's 969 count was applied to every champion row, so a promotion would stop a full run | code review before the runs | count applies to F's rows only; unit test; validation dry run still 1,000 alerts | none (fixed before step 2) |
| 2 | Challenger bundles had no `mlflow` key, so the API's `/model-info` would return 500 for a promoted challenger | rollback drill preparation | manifest note; test with the real app; rollback drill on a pre-test challenger | none on scores |
| 3 | **Batch speed applied a 00:00 job (retraining, promotion) only the next day** | after the first runs' decisions were known: the sensitivity A1 anomaly led to bug 4, whose pre-test proof check failed (rows of 09-01 still scored by F); details in §3 | scores computed after the day's jobs; test (batch = serving path with jobs at midnight and mid-day) fails on the old code; pre-test forced-promotion check PASS | **two decisions changed**: primary C2 not promoted → **promoted**; sensitivity C1 promoted → **not promoted** |
| 4 | **After a promotion, drift was measured with the new champion's reference on the old champion's rows** | sensitivity run: A1 on 12-01 from F's rows only | drift per scoring model, 7-day restart; pre-test check: 31 days identical, 08-31 0.00023 (old code 0.0032) | sensitivity: the A1 alarm on 12-01 and two A1w warnings disappear |
| 5 | `--no-resume` kept an earlier run's registry rows | the first rerun | `Store.reset()`; test | registry tables only |
| 6 | **An outage starting and ending on the same day left its transactions unscored** | service-down drill | latest row per key wins in one write; test fails on the old store | none on the replays (batch never writes a key twice); drill now PASS |

Decisions before the fixes (kept in `data/replay/results/before_monitoring_fix/`):
primary C1 promoted (recall diff +0.0063, 0.000 to 0.022) and C2 not promoted (recall
lower bound −0.0323); sensitivity C1 promoted (+0.0063, dollar bound 0.000) and C2 not
promoted. Those runs scored the challengers from the day after their retraining and
divided alerts by 17 days for a 16-day window (bug 3), so they are superseded.

## 9. Reported limitations (no rule is reinterpreted)

1. **Slower detection at the tail on the test quarter.** The p90 time to the first alert
   is **9.84 hours** on the test quarter vs **1.27 hours** on validation (median 0 in both).
   Every test episode was detected and the dollars lost before the alert stay at 1.9% of
   the episodes' fraud dollars, but a tenth of the episodes took up to about 10 hours. No
   threshold or definition is changed because of it.
2. **Unpredicted `secs_since_prev` warnings.** The pre-registration predicted a December
   F2 warning on `card_txn_24h` only. F2 also fired on `secs_since_prev` on 16 December days
   in F's quarter (12-09..12-20, 12-28..12-31; 11 days in the primary run). These are
   warnings, not alarms; they are reported as they fired, not explained away, and the F2
   threshold (0.10) is not changed.
3. The rule decisions rest on 15–21 fraud cards per shadow window, so their intervals are
   wide (as stated before the runs), and sensitivity C1 was decided by a 0.0018 margin.
4. The test quarter was opened once in Phase 4; these are operations results on simulated
   data, not a new unbiased estimate of model F.

## 10. Wall-clock times

| Run | Seconds |
|---|---|
| Test time to detection | 81 |
| Validation dry run after fix 1 | 346 |
| Champion replay, batch | 498 |
| Equality days, demo (serving path) | 295 |
| Monitoring proof after fixes 3–4 | 512 |
| Primary run (final) | 1,492 |
| Sensitivity run (final) | 1,581 |
| Worse-model drill | 42 |
| Red team | 548 |
| Drills: drift / service down / rollback | 14 / 408 / 46 |

The final primary and sensitivity runs took about twice as long as the first ones
(800 s and 973 s); the code path is the same plus one recomputed batch on job days, so
most of the difference is machine load. S7 (30 minutes per batch quarter) held.

## 11. Pre-generated analyst notes (round 3): not human-audited

`dashboard/notes/pregenerated.json` holds 14 Phase 7 notes, one for the first fraud alert
of each replay week (primary run), written on 2026-12-07 by the deterministic baseline
(llama3.1, index `722cfa22…`; `scripts/pregenerate_notes.py`). All 14 passed the mechanical
checks (format, citation validator on the first turn, citations only to the excerpts shown,
no card token or coordinates sent to the model).

**These notes were not audited by a human.** The mechanical checks show that every
citation points to an excerpt that was shown; they do not show that each sentence says
only what its excerpt says. Phase 7 found sentence-level grounding to be its weakest part
(`docs/rag_results.md`, claim audit: human 26/26, stricter second rater 20/26). The
same weakness is visible here: the week-1 note says "The bank **must** have a transaction
monitoring system that targets specific types of transactions" and cites an FFIEC excerpt
that says such a system "typically targets" them and uses "should" (6 times), never "must".
The notes are decision support with the fixed disclaimer, not legal statements.
