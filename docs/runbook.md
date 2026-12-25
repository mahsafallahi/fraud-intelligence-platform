# Operations runbook (Phase 8, item 10)

For the fraud-scoring service of this project: model F (bundle `be26ca88…`) behind the
Phase 6 API, monitored by the Phase 8 replay's daily job. Commands are for the plain
Python setup (no Docker). Docker commands are marked **needs approval** (Docker Desktop
can restart unrelated containers on this machine).

Alarm codes and thresholds are pre-registered (`docs/phase8_preregistration.md`); each
alarm row in the replay store names its section here (`runbook` column).

| Signal | Level | Section |
|---|---|---|
| A1 score drift (7-day PSI ≥ 0.02) | alarm | [Drift alarm](#drift-alarm) |
| A1w (≥ 0.01), A2 (daily ≥ 0.10), F1, F2 | warning / info | [Drift alarm](#drift-alarm) (watch only) |
| A3 workload (7-day mean > 21 alerts/day or backlog > 100) | alarm | [Workload](#workload) |
| A4 calibration (O/E interval outside [0.67, 1.5]) | alarm | [Drift alarm](#drift-alarm) |
| A5 delayed recall (upper bound < 0.70) | alarm | [Worse model](#worse-model) |
| `/health` not 200, `unscored` rows growing | incident | [Service down](#service-down) |
| a promotion followed by A5, or a failed gate | incident | [Worse model](#worse-model), [Rollback](#rollback) |

---

## Drift alarm

**Signal.** An `alarms` row with A1 (page) or A4 (page); A1w, A2, F1, F2 are warnings
shown next to it and never page.

**First five minutes.**
1. Is it the data, not the population? Check the day's row count against the usual
   1,500–4,100 transactions, the category list (14 values), and the snapshot's
   `source_max_trans_ts` (`GET /model-info`). A half-loaded day looks like drift.
2. Read the F1 / F2 warnings of the same day: they say which inputs moved (for example
   `hour` for a time shift, `card_txn_24h` for holiday spending).
3. Check the model that scored the day: since round 2 the monitoring measures the rows of
   the model that scored them against that model's own reference (`psi_bundle` in the
   day's metrics). A promotion restarts the 7-day value for 7 days.

**Diagnosis.**
- Drift with stable delayed recall (A5 silent) and calibration (A4 silent): **watch**.
  Seasonal moves (December spending) are expected (pre-registered: the `card_txn_24h`
  warning in December).
- Drift with falling recall or a calibration alarm: **retrain early** through the
  challenger path (never a direct swap): `src/replay/retrain.py` recipe, shadow, the
  pre-registered promotion rule.

**Who decides.** The model owner. A drift alarm never changes a threshold by itself.

## Workload

**Signal.** A3: the 7-day mean of alerts per day above 21, or the FIFO backlog at 12
reviews per day above 100.

**Action.** The alert rule does not change (the threshold is frozen). Options for the
fraud-operations manager: more review capacity for the backlog (the what-if page shows
recall and backlog per capacity), or a pre-registered re-derivation of the threshold for
a new capacity on validation data (a model-owner change, never an ad-hoc edit).

## Service down

**Signal.** `GET /health` not 200, connection errors in the replay's HTTP scorer, rows
with `status = unscored`.

**First five minutes.**
1. Payments are **not** blocked: the scorer fails open; transactions are written
   `unscored` and scored as soon as the service answers (`scored_late`).
2. Restart the API:
   ```
   .venv/Scripts/python.exe -m uvicorn src.api.main:create_app_from_env --factory --port 8000
   ```
   (Docker, **needs approval**: `docker compose --profile api up -d api`.)
3. If it does not start, read the one-line `startup_failed` reason: a bundle hash
   mismatch, a missing snapshot table or a schema version. Never edit a bundle file to
   make it start; restore it from git (`git checkout -- models/F`).

**Verify.** `unscored` back to 0, the late rows' scores equal what the batch replay gives
for them, and the time between arrival and `scored_at` is reported as detection delay.

## Worse model

**Signal.** A promotion gate fails (bundle load, exact parity, k alerts on W), the
promotion rule rejects a challenger, or A5 fires after a promotion.

**Action.**
- A rejected challenger is **not** promoted; keep its bundle (content-addressed in
  `data/replay/<run>/bundles/`) and the decision record for analysis.
- A5 after a promotion: [roll back](#rollback) first, analyse second.
- **A5 without a promotion, with A1 silent: suspect fraudsters who changed their behaviour.** A
  rollback is unlikely to help, because an older model probably has the same blind spots (not
  tested). Read the newest
  labelled missed fraud (hour, amount, category, bursts of small payments on one card) and take
  the pattern to the model owner; a new model still goes through the challenger path.
  **Blind window:** in the measured replay of the five red-team attacks
  (`docs/phase9_a5_results.md`), A5 was first raised 21 to 22 days after the attack began with
  labels after 14 days, and 37 to 38 days with labels after 30 days. A silent A1 during that time
  is not evidence that the model still catches fraud; faster labels shorten the window, a
  tighter threshold hardly does. A4 fired on the same attacks and is the second signal to read.
- Never relax a rule after seeing a result; a rule change is a new pre-registration.

## Rollback

**When.** The current champion is worse (A5, a failed gate found later) or a bundle is
damaged.

**Steps.**
1. Find the previous champion: the replay's `models` table (`role = 'previous'`), or
   `models/F` for the pre-registered champion.
2. Serve it:
   ```
   $env:BUNDLE_DIR = "models/F"; .venv/Scripts/python.exe -m uvicorn src.api.main:create_app_from_env --factory --port 8000
   ```
   The API verifies every file hash at startup and refuses a damaged bundle (fail fast).
3. Verify: `GET /model-info` shows the expected `bundle_id`; score a fixed sample and
   compare with the batch replay (must be identical).
4. Record the rollback (date, from, to, reason) in the registry.

---

## Drill results (round 2, 2026-12-01; pre-test data, no Docker)

`scripts/runbook_drills.py` (drift, service down, rollback) and
`scripts/worse_model_drill.py`. All four PASS.

| Drill | What was done | Result |
|---|---|---|
| Drift alarm | every validation transaction 3 hours later, features rebuilt | A1 from 2020-07-08 (79 days, max 7-day PSI 0.038); F1 warnings name `hour`; unshifted period: nothing |
| Service down | local API killed at 10:00 and restarted at 12:00 on 2020-09-16 while the replay scored through it | 1,465 transactions, 0 lost; the 84 outage transactions scored late after the restart, equal to the batch replay; no card key in the API log |
| Worse model | the pre-registered weakened challenger at C1's dates | not promoted: recall bound −0.091, dollar-recall bound −0.085, 12.53 alerts/day |
| Rollback | a pre-test challenger served, then `models/F`; a bundle with one altered byte | `/model-info` showed each bundle id; F's scores over HTTP equal the batch replay on 100 rows; the altered bundle never started |

Lessons from the drills (fixed, see `docs/phase8_results.md` §8): an outage that starts
and ends on the same day used to leave its transactions unscored; on Windows, stopping the
API must kill the process tree (the venv's `python.exe` starts a child that keeps the
port).
