# Model card: fraud model F

Structure after Mitchell et al., "Model Cards for Model Reporting". Every number on this page
is copied from the source document named on the same line; `tests/test_model_card.py` checks
that each one appears there verbatim. The data is simulated: no number here describes real
people, a real bank or a real fraud rate.

## Model details

| Item | Value | Source |
|---|---|---|
| Model | LightGBM gradient-boosted trees, variant F (`F_coarse_profile`): no class weights, no card-history feature, coarse customer profile | `docs/model_results.md` §4; `models/F/manifest.json` |
| Features | 16, all computed from the transaction and from that card's strictly earlier transactions | `docs/model_results.md` §3 |
| Bundle | Plain files in `models/F/`: native LightGBM text model, calibrator, column and category lists, threshold, manifest with a SHA-256 per file; bundle id `be26ca88…`; no MLflow, pickle or skops at serving | `docs/api_design.md` §2; `models/F/manifest.json` |
| Alert rule | Raw probability ≥ 0.2940968658100669, the 1,000th highest raw probability on the validation period | `docs/api_design.md` §1, §2; `models/F/threshold.json` |
| Calibration | Platt scaling on the raw probability, close to the identity: a = 0.995, b = −0.086 | `docs/model_results.md` §6 |
| Request | Card token (pseudonymised upstream), time, amount, category, merchant location; everything else is looked up in a read-only snapshot | `docs/api_design.md` §2 |
| Versions | LightGBM 4.7.0, Python 3.14.6 at export | `models/F/manifest.json` |

## Intended use

- Decision support for a fraud analyst queue: the model ranks card transactions and raises an
  alert; a person investigates and decides. The threshold is capacity-based, about 12 alerts
  per day. *Source:* `docs/model_results.md` §7.
- On the test period the frozen threshold gave 969 alerts in 92 days (10.5 per day).
  *Source:* `docs/api_design.md` §2.
- Only for the replay calendar of this project, 2019-01-01 to 2020-12-31; other dates are
  refused. *Source:* `docs/api_design.md` §5.

## Out of scope

- Real card data, other banks or other customer populations.
- Automatic declines or any decision taken without a person.
- Credit, pricing or any decision about a customer other than "investigate this transaction".

## Training data

| Period | Dates | Transactions | Fraud | Fraud rate | Source |
|---|---|---|---|---|---|
| Train | 2019-01-01 to 2020-06-23 | 1,306,680 | 7,528 | 0.576% | `docs/model_results.md` §2 |
| Gap (7 days) | between train and validation | 36,006 | 208 | 0.578% | `docs/model_results.md` §2 |
| Validation | 2020-07-01 to 2020-09-23 (85 days) | 228,187 | 979 | 0.429% | `docs/model_results.md` §2 |
| Test, opened once | 2020-10-01 to 2020-12-31 (92 days) | 281,521 | 936 | 0.332% | `docs/model_results.md` §2, §12 |

- Simulated card transactions (the Sparkov generator), loaded through this project's Bronze,
  Silver and Gold layers. *Source:* `docs/model_results.md` §1. The dataset itself is described
  in `docs/datasheet.md`.
- A time-based split with a 7-day gap, so that no fraud episode spans two periods.
  *Source:* `docs/model_results.md` §2.
- Customer profile: a 10-year age band and an urban flag (city population of at least
  50,000), 18 groups; exact age, city population and income are left out, and so is gender.
  *Source:* `docs/model_results.md` §3.

## Metrics on validation

| Metric | Value | Source |
|---|---|---|
| PR-AUC | 0.9200 | `docs/model_results.md` §5 |
| Recall at 1,000 alerts (11.8 per day) | 0.8478: 830 of 979 fraud cases | `docs/model_results.md` §5 |
| Dollar recall at 1,000 alerts | 0.9382: $484,351 of fraud dollars | `docs/model_results.md` §5 |
| Precision at 1,000 alerts | 0.830 | `docs/model_results.md` §5 |
| Calibration (raw F) | mean predicted 0.435% vs 0.429% observed | `docs/model_results.md` §6 |

## Metrics on the test period (opened once, pre-registered)

| Setting | Recall | Dollar recall | Precision | PR-AUC | Source |
|---|---|---|---|---|---|
| Frozen threshold, as served: 969 alerts, 10.5 per day | 0.855 | 0.936 | 0.826 | — | `docs/model_results.md` §12; `docs/api_design.md` §2 |
| Fixed budget of 1,082 alerts (11.8 per day), offline comparison only | 0.885 | 0.949 | 0.765 | 0.918 | `docs/model_results.md` §12 |

- Confusion matrix at the frozen threshold on the test quarter, *derived from published counts*
  (969 alerts, `docs/api_design.md` §2; 800 fraud caught, recall 0.855 and precision 0.826,
  `docs/model_results.md` §12a; 281,521 transactions and 936 fraud, `docs/model_results.md` §12):
  TP 800, FP 169, FN 136, TN 280,416; precision 0.826, recall 0.855, F1 0.840. Not a new
  evaluation: FP = alerts − TP, FN = fraud − TP, TN = transactions − alerts − FN, recomputed by
  `tests/test_charts.py`.
- The frozen-threshold figures were reproduced by the Phase 8 replay: recall 0.8547, dollar
  recall 0.9357. *Source:* `docs/phase8_results.md` §5.
- Calibration on test: mean predicted 0.352% raw and 0.346% calibrated vs 0.332% observed;
  Brier 0.000722 raw vs 0.000718 calibrated. *Source:* `docs/model_results.md` §12.
- The evaluation was pre-registered and pushed before any test row was loaded (commit
  `33212a1`); nothing was tuned afterwards. *Source:* `docs/model_results.md` §12.

## Fairness (descriptive; gender is not a model feature)

| Group | Recall, validation | False-alarm rate, validation | Recall, test | False-alarm rate, test | Source |
|---|---|---|---|---|---|
| Women | 0.797 | 0.100% | 0.843 | 0.123% | `docs/model_results.md` §8, §12 |
| Men | 0.909 | 0.045% | 0.928 | 0.051% | `docs/model_results.md` §8, §12 |

- Women's fraud is caught less and women get more false alarms, on both periods. Because
  gender is not a feature, the gap comes through other features. No causal claim is made.
  *Source:* `docs/model_results.md` §8.

## Known weaknesses

- **Daytime fraud is caught less:** test recall 0.699 for daytime fraud vs 0.922 at night,
  a difference of 0.223; on validation 0.651 vs 0.883. *Source:* `docs/model_results.md` §11, §12.
- **Red team on the test quarter, frozen threshold:** every attack was material. Recall drop:
  daytime shift 0.358; amounts split below $136.33 0.702; split below $50 0.716; low-risk
  categories 0.529; combined 0.843. The score-drift alarm fired on none of them.
  *Source:* `docs/phase8_results.md` §5.
- **A hardened candidate exists, F is unchanged.** Model H (`models/H`) raises recall under the same
  attacks to between 0.844 and 0.962, but misses the limit of 12 alerts a day (12.03) and is still
  weak when amounts are halved (0.426). *Source:* `docs/hardening_results.md`.
- **Small number of fraud episodes:** 102 fraud cards in validation, so intervals are wide and
  small groups cannot be judged. *Source:* `docs/model_results.md` §11.
- **No cost data:** the threshold is capacity-based, not cost-based; dollar amounts are
  transaction amounts, not losses after recovery. *Source:* `docs/model_results.md` §11.
- **Simulated data:** patterns such as the night effect may be cleaner than in real card data.

## Operations (replay of the test quarter on a simulated clock)

- Model F alone at its frozen threshold: 969 alerts over 92 days. *Source:* `docs/phase8_results.md` §2.
- Time to detection: 93 of 93 fraud episodes detected; $9,141.73 lost before the first alert;
  p90 9.84 hours to the first alert. *Source:* `docs/phase8_results.md` §1.
- Champion/challenger with a 14-day label delay: both retrained challengers promoted by the
  pre-registered rule (956 champion alerts in all); with a 30-day delay neither was promoted.
  *Source:* `docs/phase8_results.md` §3.
- Replayed again through Airflow, one simulated day per task in a Python 3.12 image: F alone
  969 alerts and the primary run's 956 champion alerts, identical alert sets and the same two
  promotions; probabilities differ only at float level (platform builds), never across a
  threshold. *Source:* `docs/phase9_results.md`.
- A deliberately weakened challenger was not promoted; the runbook drills (drift alarm,
  service down, worse model, rollback) all passed. *Source:* `docs/phase8_results.md` §4, §6.

- Monitoring against the red-team attacks (exploratory, post hoc): the delayed-recall alarm A5
  fired on all five attacks and not on the unattacked quarter, first 21 to 22 days after the
  attack began with labels after 14 days and 37 to 38 days with labels after 30 days. The
  population drift alarm A1 never fired; the calibration alarm A4 did. *Source:* `docs/phase9_a5_results.md`,
  `docs/phase9_results.md`.

## Explanations

- Every alert carries the top 3 positive SHAP contributions with the feature values.
  *Source:* `docs/api_design.md` §2.
- Largest mean contributions: amount 27.9%, merchant category 21.1%.
  *Source:* `docs/model_results.md` §10.
- `hour` and `is_night` overlap: together 0.475, alone 0.332 and 0.285, so each separate share
  understates their joint effect. *Source:* `docs/model_results.md` §10.

## Provenance

- The bundle was exported from a clean tree (`git_dirty` false in the manifest); the MLflow
  run that trained F carries `git_dirty=True`, recorded as it is. *Source:*
  `docs/api_design.md` §5; `models/F/manifest.json`.
- Training-serving parity: on 3,000 test-period transactions, raw log-odds identical in
  process and in the container (probabilities within 1.11e-16 in the container).
  *Source:* `docs/api_design.md` §3.

## Ethical considerations

- Gender is used only to audit fairness, never as a feature. *Source:* `docs/PROJECT_STATUS.md` §7.
- Data minimisation: the exact profile could single out a card, so the coarse profile with
  only 18 groups is used; names and street are dropped; the card number becomes a keyed hash;
  the full date of birth becomes the birth year. *Source:* `docs/PROJECT_STATUS.md` §7.
- An alert is a reason to look, not a verdict: the person reviewing it decides.
