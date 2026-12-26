# Hardened model H: design and rules

Written 2026-12-26, before model H was trained and before any fresh attack was run on any data.

## 1. The problem

Phase 8 attacked model F on the test quarter by changing only what a fraudster controls: the
time, the amount and the merchant category (`docs/phase8_results.md` §5). All five attacks
worked. Recall fell from 0.855 to between 0.497 (day hours) and 0.012 (all changes combined).
Phase 8 measured the weakness and did not repair it. This work repairs it as far as it can.

F, its threshold, its calibrator and every published number stay as they are. H is a separate
bundle (`models/H`), a candidate. Replacing F is a separate decision.

## 2. Why F is weak

- F learned the simulator's fraudster: large amounts, at night, in a few categories. Every
  attack removes one of these signals.
- F counts a card's recent payments but does not see how much money they add up to, so a
  payment cut into small pieces looks like several small payments.

## 3. The changes

1. **Spending velocity** (`src/models/features.py`): the card's own spending in the last 1, 24
   and 72 hours including this payment, and the 24-hour sum relative to the card's median
   payment. Past-only like every other feature, exact to the cent, and built by the same function
   offline and in the API. Cutting a payment into pieces does not lower these sums.
2. **Adversarial training** (`src/models/hardening.py`): copies of the training-period fraud in
   which the fraudster changes behaviour, with random settings per card: day hours (10..17),
   equal pieces below a random limit of $40..$200 every 1 to 5 minutes, and the three
   lowest-risk categories. Each copy also keeps the owner's genuine payments in the 72 hours
   after an attack, labelled genuine, so the model does not learn to block the victim.

Merchant coordinates are not used as a signal. In this simulated data they almost never
repeat, so a repeated location would be an artefact and the result would be too good.

## 4. What is chosen on which data

| Step | Data |
|---|---|
| Training, low-risk categories | training period, 2019-01-01 to 2020-06-23 |
| Number of trees | inner split inside the training period |
| Which changes to keep, weight of the copies | validation, 2020-07-01 to 2020-09-23, normal and under R1-R4 |
| Threshold | the 1,000th highest raw probability on normal validation, the rule F used |
| Calibrator | Platt on normal validation, F's method |
| Final result | test quarter, once, after the bundle's hash is committed and pushed |

Four versions are compared on validation: F's columns and data (reference), velocity only,
adversarial training only, and both.

**The test quarter is reused.** F's results on it, normal and attacked, are already known, and
this work exists because of them. H's test result is therefore a before and after comparison on
the same quarter, not a first look at unseen data. The fresh attacks are new to both models.

## 5. Fresh attacks

R1-R4 inspired the training copies, so good results on them could be memorised. The fresh attacks
in `src/redteam/fresh.py` use settings that never appear in the copies. They are not run on
validation, and they do not influence any choice.

| Attack | Change |
|---|---|
| N1 | hour drawn from 6..9 and 18..21 |
| N2 | uneven pieces of $40..$120, 20 to 90 minutes apart |
| N3 | categories with the 4th to 6th lowest training fraud rate |
| N4 | every amount halved |
| N5 | N1, N2 and N3 together |

## 6. Rules, fixed before the test run

For each attack the unit is the original fraud payment, caught when at least one of its pieces
raises an alert. F and H are compared on the same payments with a bootstrap over cards.

- **Improved:** recall of H minus recall of F has a 95% lower bound above 0.
- **Repaired:** improved, and recall of H under the attack is at least 0.70.
- **Normal traffic not worse** (the Phase 8 promotion rule, unchanged): recall and dollar-recall
  difference with a 95% lower bound of at least -0.03, at most 12 alerts a day, and a gender
  recall gap that grows by at most 0.05.

The weakness counts as repaired only if all five of R1, R2a, R2b, R3 and R4 are repaired and
normal traffic is not worse. Anything else is reported as partly repaired or not repaired, with
the attacks that still work. Fresh attacks are read with the same two rules and always reported.
Alerts on the owner's genuine payments in the 72 hours after an attack are reported too.

Two checks must pass before any number is reported: F under R1-R4 reproduces the published
recall exactly, and H scored through the API's code path equals H scored offline.

## 7. Choice on validation

Recall on the 979 validation frauds, each version at its own 1,000-alert threshold:

| Version | Normal | R1 | R2a | R2b | R3 | R4 | Precision, normal |
|---|---|---|---|---|---|---|---|
| F (reference) | 0.848 | 0.471 | 0.133 | 0.116 | 0.353 | 0.002 | 0.830 |
| velocity only | 0.939 | 0.702 | 0.137 | 0.111 | 0.715 | 0.000 | 0.919 |
| copies only, weight 0.2 | 0.850 | 0.655 | 0.876 | 0.969 | 0.796 | 0.874 | 0.832 |
| copies only, weight 1.0 | 0.841 | 0.708 | 0.906 | 0.974 | 0.814 | 0.898 | 0.823 |
| **both, weight 0.2 = H** | 0.932 | 0.816 | 0.908 | 0.969 | 0.893 | 0.902 | 0.912 |
| both, weight 1.0 | 0.916 | 0.834 | 0.932 | 0.967 | 0.898 | 0.910 | 0.897 |

- Velocity alone helps on normal traffic but not against small pieces: without examples the
  model never learned that several small payments can be fraud.
- The copies alone repair splitting. Both changes together are better than either alone on
  day hours and low-risk categories, and as good on splitting.
- Weight 0.2 was chosen over 1.0: 1.0 gains about one point on average under attack and loses
  almost two points on normal traffic, which is what happens every day.

H is version "both" with weight 0.2 (`models/H`). An original row has weight 1, and the weight
is shared by the five copies, so a row of one copy has weight 0.04. H uses 2,000 trees, the cap set in Phase 4. Its
threshold is the same rule as F's. The final rules are in `src/replay/hardening_preregistration.json`.
