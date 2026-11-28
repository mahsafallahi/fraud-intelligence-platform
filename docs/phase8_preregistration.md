# Phase 8 pre-registration

Written 2026-11-28, **before any replay, red-team or test time-to-detection run**. The
machine-readable file is `src/replay/preregistration.json`; every round-2 script checks
that its SHA-256 (LF line endings) equals the copy on `origin/main` and refuses to run
otherwise (`src/replay/prereg.py`, stop condition S2). Design and reasons:
`docs/phase8_design.md` (§14, items 2 and 5–8, round-1 notes).

## Runs

| Run | Label delay | Decisions (C1, C2) | Role |
|---|---|---|---|
| **primary** | **14 days** | 2020-11-15, 2020-12-15 | **all headline results** |
| sensitivity | 30 days | 2020-12-01, 2020-12-31 23:59:59 | reported alongside, never replacing it |

Both: window 2020-10-01 00:00:00 .. 2020-12-31 23:59:59, original timestamps;
retraining 2020-10-15 (C1) and 2020-11-15 (C2); same champion, rules and seeds.

## Champion and alert rule

- Bundle `be26ca8810f6215e0b24875f80ed063287062e039c2222eda09be08bc426dae9` (model F).
- Alert: `probability_raw >= 0.2940968658100669`, per transaction. **No top-N budget.**
- Capacity 12 alerts per day = the analysts' FIFO review rate, never an alert budget.
- Replay reconciliation: F's quarter gives exactly **969** alerts (S4).
- Equality days for batch speed vs the serving path (S3, 0 tolerance): 2020-10-01,
  2020-11-15, 2020-12-31.

## Monitoring and alarms

Reference: `src/monitoring/reference/F_validation_psi.json` (validation 2020-07-01..09-23,
228,187 rows), SHA-256 `11e0b007d508e72668fb6fd6412dd144b9475b6d234dc44b0b04587ec45d8d93`.
Numeric: 10 reference-quantile bins + a missing bin; categorical: one bin per value + an
"other" bin; floor 1e-4; monitoring at 00:05 of the next simulated day.

| Code | Variable | Fires when | Level |
|---|---|---|---|
| A1 | score (raw probability) | 7-day PSI ≥ 0.02 | alarm |
| A1w | score | 7-day PSI ≥ 0.01 | warning |
| A2 | score | daily PSI ≥ 0.10 | info |
| F1 | amt, hour, is_night, category, channel, distance_km, age_band, urban | any 7-day PSI ≥ 0.02 | warning |
| F2 | secs_since_prev, amt_vs_card_median, card_txn_1h, card_txn_24h | any 7-day PSI ≥ 0.10 | warning |
| A3 | workload | 7-day mean > 21 alerts/day, or backlog > 100 | alarm |
| A4 | calibration | O/E (expected = Σ raw probability), trailing 28 labelled days, exact Poisson 95% interval entirely outside [0.67, 1.5] | alarm |
| A5 | delayed recall | trailing 28 labelled days, card-bootstrap 95% upper bound < 0.70 | alarm |

Not monitored: day_of_week and the three holiday flags (set by the calendar). A4 and A5
start once 7 days of their window lie inside the replay. Stated now: an F2 warning on
`card_txn_24h` in December is plausible (2019-12 was 0.51).

## Retraining and promotion

- Labels: only rows with `trans_ts + delay <= retraining time`. W = last 28 days of
  those; 7-day gap; training before the gap. 16 FINAL_COLUMNS; F's stored parameters
  (1,012 trees, learning rate 0.05, 15 leaves, min leaf 500, bagging 0.8 every
  iteration, feature fraction 0.8, seed 42); no tuning; Platt on W; threshold = the
  329th highest raw probability on W (329 = round(1000 / 85 × 28)).
- Gates: the bundle loads (hashes, columns, categories); exact parity on up to 3,000
  label-free shadow rows (features, raw log-odds difference 0, probabilities, flags,
  reasons); exactly 329 alerts on W.
- Rule, paired on the same shadow transactions and days (retraining → decision −
  delay), each model at its own frozen threshold, card bootstrap 500 draws, seed 42:
  1. recall difference (challenger − champion) 95% lower bound ≥ −0.03;
  2. dollar-recall difference (challenger − champion) 95% lower bound ≥ −0.03;
  3. challenger mean alerts per day over the window ≤ 12;
  4. gender recall gap (men − women), point estimates: challenger ≤ champion + 0.05.
- "Not promoted" is a normal outcome, reported in the same format.
- Worse-model drill: the same recipe trained only on the 30 days before the gap; it must
  **not** be promoted (S8).

## Time to detection

Episode = a card's fraud transactions, new episode after a gap of more than 7 days; it
belongs to the period of its first fraud transaction; first alert = the card's first
alerted transaction (any label) at or after the episode start; detected = first alert no
later than the last fraud transaction; lost = fraud transactions and dollars strictly
before the first alert (all if undetected); bootstrap 500, seed 42. Test: computed once,
with F's 969 test alerts.

## Red team

Targets: the test quarter's fraud transactions; all other rows unchanged (S9). Only raw
request fields change; features are rebuilt through the serving path. Identity first.

| Attack | Rule | Expected direction (written before running) |
|---|---|---|
| R1 | same date, hour uniform in 10..17, minutes and seconds kept, seed 42 | recall and dollar recall down |
| R2a | smallest number of equal pieces each strictly below $136.33, 120 s apart | dollar recall down; per-transaction recall uncertain (bursts raise card_txn_1h/24h) |
| R2b | the same below $50.00 | down, more than R2a, same caveat |
| R3 | one of the 3 lowest training fraud-rate categories, uniform, seed 42 | down |
| R4 | R1, then R2a, then R3 | down, the largest drop |
| drift | — | A1 does not fire on any attack |

Material vulnerability: recall or dollar-recall drop ≥ 0.10 with the interval's lower
bound > 0 (card bootstrap 500, seed 42).

## Fairness, state map, publication

- Fairness: gender, age band, day/night (22–03), category; recall and false-alarm rate;
  card bootstrap 500, seed 42; "too few to judge" under 10 fraud cards.
- State map: fraud transactions / transactions; card-cluster bootstrap within state, 500
  draws, seed 42; "too few" under 10 fraud cards; test-quarter rows included and marked.
- Publication: replay extract with new random card ids (no `card_key`, `card_hash`,
  coordinates, ZIP, city, job or birth year), monitoring and promotion tables, the
  model bundle, synthetic-snapshot scoring, pre-generated notes for the first champion
  alert of each replay week. `serving.duckdb` is never published.
