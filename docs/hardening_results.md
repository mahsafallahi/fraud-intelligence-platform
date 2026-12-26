# Hardened model H: results

One run on the test quarter, 2026-12-26, after the bundle and the rules were pushed (`8d77422`).
Every number here is in [hardening_results.json](hardening_results.json), written by
`scripts/hardening_eval.py`. Design and rules: [hardening_design.md](hardening_design.md).

**Outcome: all five known attacks are repaired. H also catches more fraud on normal traffic, but
raises 1,107 alerts in 92 days, 3 more than the limit of 12 a day allows (1,104).** By the rule
written before the run this counts as "partly repaired" and H is not promoted automatically. Of
the five fresh attacks all improved, two reach the bar and three do not. Model F is unchanged and
its published numbers stand.

Both checks passed: F reproduces the published recall under R1-R4 exactly, and H scored through
the API's code path equals H scored offline on every attacked row.

## 1. The five known attacks

The same 936 fraud payments of 94 cards. A payment counts as caught when at least one of its
pieces raises an alert. Repaired means a sure gain and recall of at least 0.70.

| Attack | Rows | Recall F | Recall H (95% CI) | Gain (95% CI) | Dollar recall F | Dollar recall H | Improved | Repaired |
|---|---|---|---|---|---|---|---|---|
| R1 day hours | 936 | 0.497 | **0.844** (0.806–0.879) | 0.347 (0.302–0.395) | 0.519 | 0.873 | yes | yes |
| R2a pieces under $136.33 | 4,194 | 0.153 | **0.917** (0.896–0.939) | 0.764 (0.735–0.794) | 0.007 | 0.909 | yes | yes |
| R2b pieces under $50 | 10,316 | 0.139 | **0.962** (0.945–0.975) | 0.823 (0.799–0.849) | 0.004 | 0.969 | yes | yes |
| R3 low-risk categories | 936 | 0.326 | **0.893** (0.866–0.921) | 0.567 (0.528–0.609) | 0.472 | 0.979 | yes | yes |
| R4 all combined | 4,194 | 0.012 | **0.923** (0.896–0.945) | 0.911 (0.886–0.933) | 0.006 | 0.947 | yes | yes |

## 2. Fresh attacks

Settings that H never saw in training, fixed and pushed before H was trained.

| Attack | Rows | Recall F | Recall H (95% CI) | Gain (95% CI) | Dollar recall F | Dollar recall H | Improved | Repaired |
|---|---|---|---|---|---|---|---|---|
| N1 early morning and evening | 936 | 0.515 | **0.793** (0.756–0.828) | 0.278 (0.244–0.310) | 0.519 | 0.802 | yes | yes |
| N2 slow, uneven pieces | 6,672 | 0.137 | **0.848** (0.815–0.877) | 0.712 (0.674–0.747) | 0.005 | 0.698 | yes | yes |
| N3 next categories | 936 | 0.309 | **0.631** (0.589–0.674) | 0.323 (0.287–0.360) | 0.457 | 0.792 | yes | **no** |
| N4 half amounts | 936 | 0.182 | **0.426** (0.373–0.477) | 0.245 (0.205–0.283) | 0.155 | 0.476 | yes | **no** |
| N5 N1, N2 and N3 combined | 6,708 | 0.004 | **0.666** (0.612–0.716) | 0.661 (0.609–0.712) | 0.000 | 0.460 | yes | **no** |

Dollar recall is measured against the attacked amounts, so in N4 against half of the money.

## 3. Normal traffic

| | F | H |
|---|---|---|
| Fraud payments caught, of 936 | 800 | **868** |
| Recall | 0.855 | 0.927 |
| Dollar recall | 0.936 | 0.959 |
| Alerts | 969 | 1,107 |
| Alerts a day | 10.53 | **12.03** |
| Precision | 0.826 | 0.784 |
| Recall gap, men minus women | 0.092 | 0.056 |

| Rule (Phase 8, unchanged) | Value | Pass |
|---|---|---|
| Recall difference, lower bound at least -0.03 | +0.049 | yes |
| Dollar-recall difference, lower bound at least -0.03 | +0.004 | yes |
| At most 12 alerts a day | 12.03 | **no** |
| Gender gap grows by at most 0.05 | -0.035 | yes |

The threshold was not moved after the run. A higher threshold would meet the limit, but
choosing it now would be choosing it on the test quarter.

## 4. What is still weak

- **Half amounts (N4): recall 0.426.** A fraudster who settles for less money is missed more often than
  not. Amount is still the strongest signal, and the training copies never lower the total.
- **Other ordinary categories (N3): recall 0.631.** H learned the three categories it was shown
  better than the idea behind them. In the combined fresh attack (N5) recall is 0.666.
- **The victim's own payments.** In the 72 hours after an attack with pieces, H raises more alerts on
  the owner's genuine payments: 27 of 797 under R2b and 36 of 863 under N2, against 1 for F.
- **Precision is lower** on normal traffic: 0.784 against 0.826.

## 5. Limits of this result

- The test quarter was already used for F, normal and attacked, and that result is the reason for
  this work. This is a before and after comparison, not a first look at unseen data.
- The attacks and the repair were written by the same project. A real fraudster will try
  something else, so the attacks have to be repeated with new ideas.
- The data is simulated. Its genuine customers almost never make several payments within a few
  minutes, so pieces are easier to spot here than they would be in real card data.
- One pass of the five known attacks through retraining does not make a model safe for good. The
  delayed-recall alarm (`docs/phase9_a5_results.md`) is still needed.
