# Phase 9 D7 pre-registration: does the delayed-recall alarm A5 catch the red-team attacks?

Written 2026-12-24, **before any D7 run**. The machine-readable file is
`src/replay/a5_preregistration.json`, SHA-256 (LF line endings)
`37ce5aea560e69647c4a64cd6d214f01fe76adc2030f41cb7c1e94ac99bb6088`. The run script
`scripts/a5_attack_replay.py` refuses to run unless the file has exactly this hash, is committed
and equals its copy on `origin/main`, and unless the Phase 8 pre-registration it inherits
(`src/replay/preregistration.json`, SHA-256
`906c53b75765111ff80dd2f13cf71c88f4e7d82ec76a69411d2a5177960f40ca`) is pushed and unchanged.

## Why, and what kind of test this is

`docs/phase8_results.md` §5 says the population drift alarm A1 fired on none of the attacks and
that "only the delayed recall would (A5)". That sentence was never measured. This step measures it.

**Label: exploratory and post hoc.** The attacks' recall drops are already known from Phase 8,
so this is not a blind test. It measures *when* and *whether* the pre-registered monitoring
alarm reacts; it changes no rule.

## Scenarios

| Scenario | What changes |
|---|---|
| control | nothing: the unattacked test quarter |
| R1, R2a, R2b, R3, R4 | the Phase 8 red-team transforms (`src/redteam/attacks.py`, seed 42; low-risk categories from training labels only) applied to all 936 test-quarter fraud transactions from 2020-10-01: raw fields perturbed, derived columns rebuilt by the serving resolver (`src/redteam/snapshot.py`), features rebuilt by the replay |

**Identity test first** (as in Phase 8): with zero perturbation the snapshot copy must equal the
serving snapshot and the 936 identity scores must equal the champion replay. If it fails, no
attack scenario runs.

## Setup

- Champion model F only (bundle `be26ca88…`); retraining and promotion switched off, so
  monitoring is isolated. Frozen threshold `probability_raw >= 0.2940968658100669`.
- Original timestamps (attacked timestamps as the transform produces them); window 2020-10-01
  00:00:00 to 2020-12-31 23:59:59.
- Label delay **14 days (primary)** and **30 days (sensitivity, reported alongside, never
  replacing the primary)**.
- Control: the champion must give exactly 969 alerts (Phase 8 stop condition S4).
- Speed: the replay's batch path, used only where proven equal to the serving path. For each
  attack, every transaction of the 94 target cards inside the window is also scored through the
  serving path (`score_one` against the attacked snapshot copy) and must match the batch replay
  exactly (raw score, both probabilities, alert); every other row's batch score must equal the
  Phase 8 champion replay store exactly. A scenario that fails the proof is reported as not
  measured.

## Alarms

Exactly as pre-registered in `docs/phase8_preregistration.md` (Monitoring and alarms); no
threshold changes. Reported: A1 (7-day score PSI ≥ 0.02), A3 (workload), A4 (calibration O/E)
and A5 (trailing 28 labelled days, card-bootstrap 95% upper bound of recall < 0.70, starting once
7 labelled days lie inside the replay). Recall is per transaction: a split piece counts as one
fraud transaction.

## Outcomes per scenario and label delay

- Whether A1, A3, A4 and A5 fire on any monitoring day 2020-10-01 to 2020-12-31 (the run for
  day D happens at D+1 00:05, so the last one is at 2021-01-01 00:05), and the first firing day.
- Days from 2020-10-01 to the date the first A5 alarm is raised (D+1).
- Fraud dollars lost between the start of the attack and the first A5 alarm: the amounts of
  fraud transactions in the scenario stream with no alert, from 2020-10-01 00:00:00 up to D+1
  00:05 of the first A5; if A5 never fires, through 2020-12-31 23:59:59, reported as "A5 did
  not fire".

## Expectations, written before running

1. **Control:** no A5, as in Phase 8 (no alarm fired on F's quarter).
2. **Every attack fires A5**, because each attack's recall in `docs/phase8_results.md` §5 is
   below 0.70 (R1 0.497, R2a 0.153, R2b 0.139, R3 0.326, R4 0.012).
3. **The first A5 cannot come earlier than the label delay allows:** monitoring day 2020-10-21
   (raised 2020-10-22 00:05, 21 days after 2020-10-01) with the 14-day delay, and 2020-11-06
   (raised 2020-11-07 00:05, 37 days) with the 30-day delay.
4. **A1 does not fire** on any scenario.
5. A5 fires later with the 30-day delay than with the 14-day delay in every attack.

**What counts as a surprise:** A5 on the control; no A5 on an attack before the end of the
window; an A5 earlier than the label delay allows; A1 on an attack; an earlier A5 with the
30-day delay than with the 14-day delay. Anything that contradicts these expectations is
reported as measured, not explained away.

## Outputs

Run files under `data/replay/a5-<scenario>-<delay>d/` and `data/replay/a5_results.json`
(git-ignored, like the other replay runs). Results: `docs/phase9_a5_results.md`, one table per
label delay.
