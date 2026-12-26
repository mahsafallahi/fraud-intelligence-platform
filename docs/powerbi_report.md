# Power BI report: data, measures and pages (Phase 8, item 3)

The Power BI Project in `powerbi/` is generated as text (`src/analyst/pbip.py`) and tested as
text (`tests/test_pbip.py`). **It was opened, refreshed and read page by page in Power BI Desktop
on the owner's laptop on 2026-12-26.** The first opening found faults that the text tests had
missed; they are listed under "What opening it in Desktop found" below, each with a test now.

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
| 0 Overview (Phase 9 D5) | Seven KPI cards for the test quarter (transactions, fraud, fraud rate, fraud dollars, alerts per day, recall, precision; measures with "(test)") and a table of F vs the rule by period | the cards are fixed to the test quarter (`is_test_quarter`); note |
| 1 Monthly trends | Line: transactions, fraud rate, fraud dollars by month (24 months) | test months shaded; legend from `period` |
| 2 Risky categories | Bars: fraud rate and fraud dollars by category and channel; table: top-3 per month (= SQL Q04) | period slicer, default all, test labelled |
| 3 Hour × amount | Matrix heat map of fraud rate, hour 0–23 × the Q06 amount bands; the rule's cells outlined | period slicer |
| 4 Rule vs model | Cards and bars for validation and test: alerts per day, recall, dollar recall, precision, F vs rule; numbers must equal `docs/model_results.md` §5 and §12 | text box: "test quarter: opened once in Phase 4; shown here retrospectively, not a new evaluation" |
| 5 State risk map | **Shape Map** with the built-in US states map (offline; no Azure Maps, Filled Map or ArcGIS), colour = `fraud_rate`; tooltip = `boot_low`–`boot_high`, cards, fraud cards; `too_few` states shown hatched/grey with "too few to judge" | the map covers all periods; a note says so |
| 6 Threshold and confusion (Phase 9 D5) | Line: recall and dollar recall vs alerts per day on **validation only** (static table `threshold_curve_validation`, from `src/showcase/threshold_curve.json`); matrix: the test-quarter confusion matrix **derived from published counts** (static table `confusion_published`: 800 / 136 / 169 / 280,416) | note: validation dates for the curve, the test-quarter note for the matrix |

**Look (Phase 9 D5, colours of 2026-12-26).** Theme `VelvetRouge.json` from
`src/showcase/theme.json` (pearl glass in light mode; a burgundy dark variant
`powerbi/themes/VelvetRougeDark.json` to import by hand). Every page has the background image
`background_light.png` (1280x720, pre-blurred soft glows, generated by `src/analyst/pbip.py`
with Pillow, in RegisteredResources). The theme's `visualStyles` make every visual container
semi-transparent (28% transparency over the card colour), with a rounded thin border and a soft
shadow. All visuals sit on one 12-column grid (24 px margins, 16 px
gutters, 8 px baseline) and carry a title and a one-line subtitle. The fraud colour is not a
data colour; only fraud measures (fraud rate, fraud dollars, the fraud KPI cards) and the heat
map's top colour (a lighter tint, so the dark numbers on it stay readable) use it. Fonts: Persian titles name the owner's licensed Persian font (by name
only, no file), falling back to Segoe UI; numbers and labels use Lato (installed on the owner's
laptop), falling back to Segoe UI. The overview's fraud rate is shown with two decimals
(0.33%): 936 / 281,521 = 0.332% (`docs/model_results.md` §12).

## Power BI Project (PBIP)

`powerbi/FraudIntelligence.pbip` with `FraudIntelligence.SemanticModel/` (TMDL) and
`FraudIntelligence.Report/` (PBIR), written by `scripts/build_powerbi_project.py`
(`src/analyst/pbip.py`). Only definitions are committed; `.pbi/` (data cache `cache.abf`,
local settings) and `*.pbix` are git-ignored.

- **Data:** import mode on the Parquet files above through one parameter, `DataFolder`
  (default `C:\fraud-intelligence-platform\data\powerbi\all`, a placeholder). Power Query adds
  `hour`, `amt_band` (the Q06 bands, sorted by `amt_band_order`) and `month` to
  `fact_transactions`, and `state_name`, `fraud_rate_shown` (empty when too few),
  `interval_text` and `judgement` ("too few to judge (fewer than 10 fraud cards)") to
  `state_risk`.
- **Measures:** as listed above, plus `Fraud scored`, `Fraud dollars scored`, `Days scored`
  (validation and test rows only, the rows that have scores), the dollar-caught measures, and
  recall, dollar recall, precision and alerts per day for F and for the rule.
- **Relationships:** fact to each dimension (many-to-one); `fact_scores` one-to-one with
  `fact_transactions` on `trans_num` (both directions); `dim_location[state]` many-to-one to
  `state_risk[state]`.
- **Pages:** 0 Overview (test-quarter KPI cards and F vs the rule); 1 Monthly trends (lines and columns by month, coloured by `period`); 2 Risky
  categories (bars by category and channel, table, period slicer); 3 Hour x amount (matrix,
  period slicer); 4 Rule vs model (cards for F and the rule, a table by period, period
  slicer); 5 State risk map (Shape Map of `fraud_rate_shown` by state with the interval, cards
  and judgement as tooltips, and a table); 6 Threshold curve (validation) and confusion matrix
  (test, published counts). Every page has the note "test quarter: opened once
  in Phase 4; shown here retrospectively, not a new evaluation". Theme: the Velvet Rouge palette
  (custom theme `VelvetRouge.json`, generated from `src/showcase/theme.json`).

### How to open and check it (owner)

1. Install Power BI Desktop (Microsoft Store or the Microsoft download page) and record its
   version here.
2. In Desktop: File → Options and settings → Options → Preview features: turn on **Power BI
   Project (.pbip) save option**, **Store semantic model using TMDL format**, **Store reports
   using enhanced metadata format (PBIR)** and **Shape map visual** (the Shape Map is still a
   preview feature: without it page 5's map shows as an unsupported visual); click OK and
   restart Desktop.
3. Make sure the data exists: `.venv\Scripts\python.exe scripts\export_powerbi.py --scope all`
   (writes `data\powerbi\all\`, git-ignored).
4. File → Open → `powerbi\FraudIntelligence.pbip`.
5. Home → Transform data → Edit parameters → `DataFolder` = the full path of your
   `data\powerbi\all` folder (for example
   `C:\Users\<you>\Desktop\fraud-intelligence-platform\data\powerbi\all`) → Apply changes →
   Refresh.
6. Check the numbers against `data\powerbi\all\reference_numbers.json` and the result documents:
   - page 1: transactions and fraud per month and per period (`page1_monthly`,
     `page1_by_period`, e.g. test 281,521 transactions and 936 fraud);
   - page 4 with the period slicer on **validation**: F 11.8 alerts per day, recall 0.848,
     dollar recall 0.938, precision 0.830; rule 68.6 per day, recall 0.643, dollar recall
     0.838, precision 0.108 (`docs/model_results.md` §5); on **test**: F 10.5, 0.855, 0.936,
     0.826; rule 77.9, 0.631, 0.835, 0.082 (§12a);
   - page 5: 51 states, 16 of them grey and marked "too few to judge" (`page5_states`,
     `page5_states_too_few`); the Shape Map must use its built-in US states map (Format →
     Map settings → Map type: USA: States), no online map service.
   - page 0: transactions 281,521, fraud 936, fraud rate 0.33%, fraud dollars $489,894,
     alerts per day 10.5, recall 85.5%, precision 82.6% (`reference_numbers.json` `page1_by_period.test`;
     `docs/model_results.md` §12, §12a);
   - page 6: frozen threshold on the curve at 1,000 validation alerts, recall 0.848; matrix
     800 / 136 / 169 / 280,416 (`docs/model_card.md`, derived from published counts);
   - the look: the background image on every page, translucent rounded visuals; if the
     Persian font is not installed, titles fall back to Segoe UI. For dark mode, View → Themes →
     Browse for themes → `powerbi\themes\VelvetRougeDark.json`.
7. Save. Desktop writes `.pbi/` (ignored) and may reformat the text files; commit only the
   definition changes.

### What opening it in Desktop found (2026-12-26)

The published results did not change; these were faults of the report.

| Fault | Effect | Fix |
|---|---|---|
| Two static tables used `[actual = type text]` in their M type | the queries failed ("Token ',' expected") | `[actual = text]` |
| `report.json` had no `layoutOptimization` | Desktop refused the report | property added |
| The scored-row measures replaced the `period` filter instead of adding to it | the by-period table showed test recall 41.8% and 5.5 alerts per day; the cards were right (85.5%, 10.5) | `KEEPFILTERS` |
| Chart axes and matrix values were bare columns | threshold curve and confusion matrix empty | sum aggregation |
| Heat map gradient without the `expr` wrapper, map colour in the wrong role | no heat map, blank state map | corrected rule and role |
| The fraud rate line was black, the note text hidden behind an empty title | wrong colour, missing note | per-measure colour, title off |

After the fixes all 7 pages were read in Desktop: the table by period equals
`docs/model_results.md` §5 and §12a, and the matrix is 800 / 136 / 169 / 280,416. After that
reading, only names and one tint changed (legend and column names, the heat map's top colour).
The project files also validate against Microsoft's published JSON schemas, and every Power Query
expression parses with Microsoft's parser.
