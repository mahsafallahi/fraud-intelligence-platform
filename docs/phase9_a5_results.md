# Phase 9 D7 results: does the delayed-recall alarm A5 catch the red-team attacks?

**Yes, on all five attacks, but only after a blind window of at least 21 days (labels after 14
days) or 37 days (labels after 30 days).** The population drift alarm A1 stayed silent, as in
Phase 8. The calibration alarm A4 also fired on every attack.

**Exploratory and post hoc**, not a blind test: the attacks' recall drops were known from
`docs/phase8_results.md` §5. Rules, outcomes and expectations: `docs/phase9_a5_preregistration.md`,
pushed as commit `b3487e7` before any D7 run (JSON SHA-256 `37ce5aea560e…`, checked by
`scripts/a5_attack_replay.py`). Run on 2026-12-25; run files in `data/replay/` (git-ignored),
summary `data/replay/a5_results.json`.

## Checks before reading the results

- **Identity test: PASS.** 936 rows removed and re-inserted unchanged: the copy differs from the
  serving snapshot in 0 rows, with 0 score mismatches against the Phase 8 champion replay.
- **Control:** 969 alerts, every score equal to the Phase 8 champion replay.
- **Fast mode equals the serving path: PASS for all five attacks.** Every row of the 94 target
  cards (24,495 to 33,875 rows per attack) was also scored through the serving path, with 0
  mismatches in raw score, both probabilities and the alert; the other 257,026 rows equal the
  Phase 8 store, also with 0 mismatches.

## Labels after 14 days (primary)

Dates are the first monitoring day on which the alarm fired; the alarm is raised at 00:05 of
the next day, and "days" counts from 2020-10-01 to that date.

| Scenario | Fraud rows | Alerts | A1 | A3 | A4 | A5 | Days to first A5 | Fraud dollars missed before A5 | Recall at first A5 (95% interval) |
|---|---|---|---|---|---|---|---|---|---|
| Control | 936 | 969 | no | no | no | no | – | A5 did not fire ($31,476.69 over the whole quarter) | lowest upper bound 0.869 |
| R1 daytime | 936 | 634 | no | no | 2020-10-27 | 2020-10-22 | 22 | $58,828.99 | 0.511 (0.349 to 0.683) |
| R2a split < $136.33 | 4,194 | 315 | no | no | 2020-10-21 | 2020-10-21 | 21 | $138,483.91 | 0.024 (0.014 to 0.038) |
| R2b split < $50 | 10,316 | 301 | no | no | 2020-10-21 | 2020-10-21 | 21 | $138,811.37 | 0.010 (0.006 to 0.017) |
| R3 low-risk categories | 936 | 474 | no | no | 2020-10-21 | 2020-10-21 | 21 | $73,581.97 | 0.362 (0.243 to 0.492) |
| R4 combined | 4,194 | 191 | no | no | 2020-10-21 | 2020-10-21 | 21 | $138,330.01 | 0.016 (0.000 to 0.049) |

## Labels after 30 days (sensitivity, does not replace the primary)

| Scenario | Fraud rows | Alerts | A1 | A3 | A4 | A5 | Days to first A5 | Fraud dollars missed before A5 | Recall at first A5 (95% interval) |
|---|---|---|---|---|---|---|---|---|---|
| Control | 936 | 969 | no | no | no | no | – | A5 did not fire ($31,476.69 over the whole quarter) | lowest upper bound 0.869 |
| R1 daytime | 936 | 634 | no | no | 2020-11-12 | 2020-11-07 | 38 | $100,884.42 | 0.511 (0.349 to 0.683) |
| R2a split < $136.33 | 4,194 | 315 | no | no | 2020-11-06 | 2020-11-06 | 37 | $227,852.65 | 0.024 (0.014 to 0.038) |
| R2b split < $50 | 10,316 | 301 | no | no | 2020-11-06 | 2020-11-06 | 37 | $227,819.91 | 0.010 (0.006 to 0.017) |
| R3 low-risk categories | 936 | 474 | no | no | 2020-11-06 | 2020-11-06 | 37 | $118,536.39 | 0.362 (0.243 to 0.492) |
| R4 combined | 4,194 | 191 | no | no | 2020-11-06 | 2020-11-06 | 37 | $228,158.57 | 0.016 (0.000 to 0.049) |

Recall is per transaction (a split piece counts as one), so R2a, R2b and R4 differ from the
per-original recall in `docs/phase8_results.md` §5. The recall at the first A5 is the same in
both tables because both alarms look at the same first labelled days, only later.

## Expectations, one by one

| Written before the run | Measured |
|---|---|
| Control fires no A5 | Held, both delays |
| Every attack fires A5 | Held, 5 of 5, both delays |
| No A5 earlier than monitoring day 2020-10-21 (14 days) or 2020-11-06 (30 days) | Held; four of the five attacks fired on exactly that first possible day, R1 one day later |
| A1 fires on no scenario | Held |
| A5 fires later with the 30-day delay | Held, by 16 days for every attack |

None of the pre-registered surprises happened.

**Not predicted: A4 fired too.** The pre-registration made no prediction for A4 or A3. A4 fired on
every attack: on the same day as A5 for four of them, five days after A5 for R1. So the sentence in
`docs/phase8_results.md` §5 that "only the delayed recall would (A5)" see the attacks is right
about A5 and too narrow: calibration on the same delayed labels sees them as well. That
sentence is left as it was published. A3 (workload) never fired: the attacks lower the number
of alerts, and A3 watches for too many.

## In plain language

The alarm works, and it is slow because it has to wait for the truth. Until the bank learns
which payments were fraud, nothing in the monitoring shows that the model has stopped catching
it. Four attacks were flagged on the first day the alarm was able to speak, so a faster rule
on the same labels would hardly help; faster labels would. Waiting 30 days for labels instead
of 14 raised the missed fraud before the alarm from $58,828.99 to $100,884.42 for the mildest
attack (R1), and from $138,330.01 to $228,158.57 for the combined one (R4).

## Limits

- Every fraudster switches at once, on the first day. A gradual change was not measured.
- The replay starts empty: A5 waits for 7 labelled days. In steady operation its 28-day window
  would also hold days from before the attack, which could delay the alarm. Not measured.
- "Missed" dollars are the amounts of fraud payments without an alert, including those the
  model misses without any attack; they are not losses after recovery.
- The fraud is simulated and the attacks are ours; amounts and dates do not transfer.
- Nothing was retrained on the attacks, and what to do after the alarm was not tested.
