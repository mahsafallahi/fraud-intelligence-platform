# Power BI report: data, measures and pages (Phase 8, item 3)

Prepared without Power BI Desktop. The owner installs Power BI Desktop and builds the
pages; the Desktop version used is recorded here when it is installed.

## Data

`scripts/export_powerbi.py --scope all` writes Parquet (zstd) to git-ignored
`data/powerbi/all/` (`--scope pretest` is the round-1 check, without test-quarter rows).
Import mode; never DirectQuery (no ODBC driver install).

| File | Rows (all) | Content |
|---|---|---|
| `fact_transactions` | 1,852,394 | Gold fact **without** `merch_lat`, `merch_long`; plus `period` (train / gap / validation / test) and `is_test_quarter` |
| `dim_card` | 999 | `card_key`, `gender`, `age_band_2020` (10-year band in 2020); **no** `card_hash`, `job`, `birth_year` |
| `dim_merchant`, `dim_date` | 700, 731 | as in Gold |
| `dim_location` | 985 | as in Gold (ZIP centroids are public Census data) |
| `state_risk` | 51 | per state: `n_txn`, `n_fraud`, `n_cards`, `n_fraud_cards`, `fraud_rate`, `boot_low`, `boot_high` (card-cluster bootstrap 95%, empty when `too_few`), `too_few` (< 10 fraud cards), `wilson_low_comparison`, `wilson_high_comparison` |
| `fact_scores` | validation + test rows | `trans_num`, F's `probability_raw`, `alert` (frozen threshold), `rule_flag` (night and amt > $136.33) |
| `reference_numbers.json` | — | numbers each page must show, for reconciliation |

Relationships: `fact_transactions` many-to-one to each dimension on its key;
`fact_scores` one-to-one to `fact_transactions` on `trans_num`; `state_risk` to
`dim_location[state]` (many-to-one from location to state, filter direction single).

Pre-test check (round 1, `--scope pretest`): fact 1,570,873 rows (49.9 MB without
coordinates), 51 states, 16 too few; the bootstrap intervals are a median 2.32 times
as wide as the Wilson intervals of the same states, as expected for clustered data.

## Measures (DAX text)

```
Transactions = COUNTROWS ( fact_transactions )
Fraud = SUM ( fact_transactions[is_fraud] )
Fraud rate = DIVIDE ( [Fraud], [Transactions] )
Fraud dollars = CALCULATE ( SUM ( fact_transactions[amt] ), fact_transactions[is_fraud] = 1 )
Alerts F = CALCULATE ( COUNTROWS ( fact_scores ), fact_scores[alert] = TRUE () )
Alerts rule = CALCULATE ( COUNTROWS ( fact_scores ), fact_scores[rule_flag] = TRUE () )
Caught F = CALCULATE ( [Fraud], fact_scores[alert] = TRUE () )
Recall F = DIVIDE ( [Caught F], [Fraud] )
Precision F = DIVIDE ( [Caught F], [Alerts F] )
Days = DISTINCTCOUNT ( fact_transactions[_batch_date] )
Alerts per day F = DIVIDE ( [Alerts F], [Days] )
```

The rule measures mirror the F ones with `rule_flag`. Intervals are never computed in DAX;
they come from `state_risk`.

## Pages

| Page | Visuals | Marking of the test quarter |
|---|---|---|
| 1 Monthly trends | Line: transactions, fraud rate, fraud dollars by month (24 months) | test months shaded; legend from `period` |
| 2 Risky categories | Bars: fraud rate and fraud dollars by category and channel; table: top-3 per month (= SQL Q04) | period slicer, default all, test labelled |
| 3 Hour × amount | Matrix heat map of fraud rate, hour 0–23 × the Q06 amount bands; the rule's cells outlined | period slicer |
| 4 Rule vs model | Cards and bars for validation and test: alerts per day, recall, dollar recall, precision, F vs rule; numbers must equal `docs/model_results.md` §5 and §12 | text box: "test quarter: opened once in Phase 4; shown here retrospectively, not a new evaluation" |
| 5 State risk map | **Shape Map** with the built-in US states map (offline; no Azure Maps, Filled Map or ArcGIS), colour = `fraud_rate`; tooltip = `boot_low`–`boot_high`, cards, fraud cards; `too_few` states shown hatched/grey with "too few to judge" | the map covers all periods; a note says so |

Saved as a Power BI project (PBIP, text files) if the installed version supports it;
only the definition is committed, never the data cache.
