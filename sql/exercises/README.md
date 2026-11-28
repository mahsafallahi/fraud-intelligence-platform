# Hand-written SQL exercises (Phase 8, item 1)

**Authorship rule.** The answers in `sql/answers/q01.sql` … `q08.sql` (and `q06b.sql`)
are written only by the project owner, by hand, without AI. This folder holds only the
questions. Claude wrote these specs, the pandas reference answers
(`src/analyst/reference.py`) and the checker (`scripts/sql_check.py`); it never writes,
edits or suggests SQL for `sql/answers/`.

## How to check an answer

```bash
# once per scope: compute the reference answers in pandas and store them as files
.venv/Scripts/python.exe scripts/sql_reference.py --scope pretest
# compare your queries with them (all, or some)
.venv/Scripts/python.exe scripts/sql_check.py --scope pretest
.venv/Scripts/python.exe scripts/sql_check.py --scope pretest q01 q05
```

- Your query reads the five mart tables by their plain names: `fact_transactions`,
  `dim_card`, `dim_merchant`, `dim_location`, `dim_date`. Write it as if it ran on the
  whole Gold database.
- **Scope** is applied by the checker, not by you: it opens `data/gold/fraud_dev.duckdb`
  read-only and exposes `fact_transactions` filtered to the scope.
  - `pretest`: transactions before 2020-10-01 (train, gaps, validation). Used in Phase 8
    round 1, because no test-quarter labels may be computed in that round.
  - `all`: all 1,852,394 transactions (available after round 1).
- One statement per file, ending with or without `;`. The checker prints PASS, FAIL (with
  the first differing row) or NOT ATTEMPTED (file missing or empty).
- Comparison: the same column names in the same order; rows compared in the order given
  under "Order"; integers, strings, booleans, dates and timestamps exact; floating-point
  numbers with relative tolerance 1e-9 (sums can differ in the last bits between engines).
  A NULL must be NULL in both.

Common definitions:
- "Fraud transaction": `is_fraud = 1`.
- Time order of a card's transactions: `trans_ts`, then `trans_num` (two transactions of
  one card can share a second).
- Fraud rate = fraud transactions / transactions (a fraction, not a percentage).

---

## Q01 Fraud episodes per card (gaps and islands)

Take each card's **fraud** transactions in time order. A new episode starts at a card's
first fraud transaction and whenever the time since the previous fraud transaction of the
same card is **more than 24 hours** (strictly greater than 86,400 seconds).

| Column | Type | Meaning |
|---|---|---|
| `card_key` | varchar | |
| `episode_no` | bigint | 1, 2, … per card, in time order |
| `start_ts` | timestamp | first fraud transaction of the episode |
| `end_ts` | timestamp | last fraud transaction of the episode |
| `n_txn` | bigint | fraud transactions in the episode |
| `fraud_usd` | double | sum of their `amt` |

Order: `card_key`, `episode_no`.

Note (added 2026-11-28, wording only; the rule and the reference are unchanged): the
24-hour gap is chosen on purpose and is **not** the project's episode definition used for
time to detection (7 days, docs/phase8_design.md item 2). On the pre-test scope Q01 gives
**910** islands for 883 fraud cards: 856 cards have one island and 27 cards have two,
because 27 within-card gaps between fraud transactions are longer than 24 hours (the
longest is 42 h 59 min 55 s). No gap reaches 3 days, so a 3-, 7- or 30-day gap gives 883,
one per fraud card. With 24 hours the exercise is not trivial.

## Q02 Time since the card's previous transaction

For **every** transaction, the seconds since the same card's previous transaction (time
order as above; the previous one may be in the same second, giving 0; the card's first
transaction has none). Then summarise by `is_fraud`.

| Column | Type | Meaning |
|---|---|---|
| `is_fraud` | integer | 0 or 1 |
| `n_with_prev` | bigint | transactions that have a previous transaction |
| `median_secs` | double | median of the seconds since the previous transaction (transactions without one left out) |

Order: `is_fraud`.

## Q03 Running fraud loss within an episode

For every fraud transaction, the cumulative fraud dollars of its Q01 episode up to and
including it.

| Column | Type | Meaning |
|---|---|---|
| `card_key` | varchar | |
| `episode_no` | bigint | as in Q01 |
| `trans_num` | varchar | |
| `trans_ts` | timestamp | |
| `amt` | double | |
| `running_fraud_usd` | double | sum of `amt` of the episode's fraud transactions up to and including this one, in time order |

Order: `card_key`, `episode_no`, `trans_ts`, `trans_num`.

## Q04 Top-3 risky categories per month

For each calendar month of `trans_ts`, the three merchant categories (`dim_merchant.category`)
with the highest fraud rate. Ties: higher fraud dollars first, then category name A–Z.

| Column | Type | Meaning |
|---|---|---|
| `month` | varchar | `YYYY-MM` |
| `rank` | bigint | 1, 2, 3 |
| `category` | varchar | |
| `n_txn` | bigint | transactions of that category in that month |
| `n_fraud` | bigint | fraud transactions |
| `fraud_usd` | double | sum of `amt` of the fraud transactions |
| `fraud_rate` | double | `n_fraud / n_txn` |

Order: `month`, `rank`.

## Q05 Rolling 24-hour transaction count per card

For every transaction at time t, the number of the **same card's** transactions with
`trans_ts` **strictly after t − 24 hours and strictly before t**. Transactions in the same
second as t do not count (they are not "earlier"). This is the model feature
`card_txn_24h`; the reference is the model's own feature code.

| Column | Type | Meaning |
|---|---|---|
| `trans_num` | varchar | |
| `card_txn_24h` | bigint | the count |

Order: `trans_num`.

## Q06 Fraud rate by hour and amount band

Hour = the hour of `trans_ts` (0–23). Amount bands (lower bound included unless stated):

| Band label | Rule |
|---|---|
| `<20` | amt < 20 |
| `20-50` | 20 ≤ amt < 50 |
| `50-100` | 50 ≤ amt < 100 |
| `100-136.33` | 100 ≤ amt ≤ 136.33 |
| `136.33-300` | 136.33 < amt < 300 |
| `300-500` | 300 ≤ amt < 500 |
| `500-1000` | 500 ≤ amt < 1000 |
| `>=1000` | amt ≥ 1000 |

| Column | Type | Meaning |
|---|---|---|
| `hour` | bigint | |
| `amt_band` | varchar | label above |
| `n_txn` | bigint | |
| `n_fraud` | bigint | |
| `fraud_rate` | double | |

Only (hour, band) cells that have transactions. Order: `hour`, then the band order of the
table above (not alphabetical).

## Q06b The baseline rule on the validation period

The Phase 4 baseline rule flags a transaction when it is at night (hour 22, 23, 0, 1, 2
or 3) **and** `amt > 136.33`. On the validation period (`trans_ts` from 2020-07-01 00:00:00
up to and including 2020-09-23 23:59:59), one row:

| Column | Type | Meaning |
|---|---|---|
| `alerts` | bigint | flagged transactions |
| `fraud_caught` | bigint | flagged fraud transactions |
| `recall` | double | fraud_caught / fraud transactions |
| `precision` | double | fraud_caught / alerts |

Control: `docs/model_results.md` §5 reports recall 0.6425 and precision 0.1079 (5,832
alerts, 629 of 979 fraud transactions). Phase 3 (`docs/eda_findings.md`) reports 64.6% /
12.7% for the same rule over **all two years** (49,021 flagged, 6,232 of 9,651 fraud); the
difference is the period, not the rule (reconciled in docs/phase8_design.md, round 1 notes).

## Q07 Merchant names in more than one category

Merchant names (`dim_merchant.merchant`) that occur with more than one category, with each
of their categories.

| Column | Type | Meaning |
|---|---|---|
| `merchant` | varchar | |
| `category` | varchar | |
| `n_txn` | bigint | transactions of this merchant name in this category |
| `n_fraud` | bigint | |
| `fraud_rate` | double | |

Order: `merchant`, `category`. Control: 7 names (PROJECT_STATUS §8), so 14 rows.

## Q08 State risk with a Wilson 95% interval

Per state of the transaction's location (`dim_location.state`):

| Column | Type | Meaning |
|---|---|---|
| `state` | varchar | |
| `n_txn` | bigint | transactions |
| `n_fraud` | bigint | fraud transactions |
| `n_cards` | bigint | distinct cards |
| `n_fraud_cards` | bigint | distinct cards with at least one fraud transaction |
| `fraud_rate` | double | n_fraud / n_txn |
| `wilson_low`, `wilson_high` | double | Wilson score interval for n_fraud out of n_txn, z = 1.959964 |
| `too_few` | boolean | n_fraud_cards < 10 |

Wilson interval with p = k/n: centre = (p + z²/(2n)) / (1 + z²/n), half-width =
z·√(p(1−p)/n + z²/(4n²)) / (1 + z²/n); low = centre − half, high = centre + half.

Order: `state`.

Note: the Wilson interval treats transactions as independent, which they are not (a
card's transactions are correlated). The Power BI map therefore uses a card-cluster
bootstrap; this exercise keeps Wilson as SQL practice and as a comparison column.
