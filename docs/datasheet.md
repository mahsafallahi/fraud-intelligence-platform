# Datasheet: the card-transaction dataset of this project

Structure after Gebru et al., "Datasheets for Datasets". Every number on this page is copied
from the source document named on the same line; `tests/test_datasheet.py` checks that each
one appears there verbatim. The transactions are simulated: no row describes a real person.

## Motivation

- **Why this dataset:** real bank transaction data is never published, for privacy reasons, so
  the project uses simulated card transactions. *Source:* `docs/PROJECT_STATUS.md` §3.
- **Why not the better-known alternative:** the ULB credit-card dataset has anonymised PCA
  columns, so no star schema or causal analysis is possible. *Source:* `docs/PROJECT_STATUS.md` §7.
- **Purpose here:** to demonstrate data engineering, modelling, monitoring and AI methods end
  to end on data that can be shared and inspected.

## Composition

| Item | Value | Source |
|---|---|---|
| Transactions | 1,852,394, of which 9,651 fraud | `docs/PROJECT_STATUS.md` §3 |
| Period | 2019-01-01 to 2020-12-31 | `docs/PROJECT_STATUS.md` §3 |
| Days with data | 730 distinct dates; the calendar has 731 (no transactions on 2020-02-29) | `docs/PROJECT_STATUS.md` §8 |
| Cards | 999 distinct cards | `docs/PROJECT_STATUS.md` §8 |
| Merchants | 700 (name + category), 693 distinct names | `docs/PROJECT_STATUS.md` §8 |
| Categories | 14, each with exactly 50 merchants | `docs/PROJECT_STATUS.md` §8 |
| Customer ZIP areas | 985 | `docs/PROJECT_STATUS.md` §7, §8 |
| Fraud rate | below 1% | `docs/PROJECT_STATUS.md` §8 |

Reference data joined in the warehouse:

| Source | Coverage | Source |
|---|---|---|
| Merchant category codes (GitHub `greggles/mcc-codes`, Unlicense), pinned to commit `9675cfa` | 981 codes | `docs/PROJECT_STATUS.md` §3 |
| Census ZIP areas (Gazetteer 2019) | 33,144 ZIP areas | `docs/PROJECT_STATUS.md` §3 |
| Census ACS demographics (5-year, 2019) | 33,120 ZIP areas | `docs/PROJECT_STATUS.md` §3 |
| Public holidays (Nager.Date API) | US, 2019–2020; 160 rows | `docs/PROJECT_STATUS.md` §3, §5 |

- **Label:** `is_fraud` (0/1), set by the generator. **Sensitive attributes:** gender (used
  only for the fairness audit, never as a model feature) and birth year. *Source:*
  `docs/PROJECT_STATUS.md` §7.

## Collection process

- Card transactions: the Kaggle dataset by kartik2112, generated with the Sparkov simulator,
  CC0 licence; the train and test files are merged into one stream and fed day by day through
  a landing-zone simulator. *Source:* `docs/PROJECT_STATUS.md` §3, §7.
- Holidays from the Nager.Date REST API (no key); Census ACS from the Census API (key in
  `.env`); Gazetteer and MCC as files. Reference sources are pinned to a version (MCC commit,
  Census vintage), so every run downloads identical input. *Source:* `docs/PROJECT_STATUS.md` §3, §7.

## Preprocessing (Bronze → Silver → Gold)

- Bronze keeps every column exactly as received, as strings; Silver is cleaned, typed and
  validated. *Source:* `docs/PROJECT_STATUS.md` §4.
- Personal data: `first`, `last` and `street` are dropped; `cc_num` becomes `card_hash`, an
  HMAC-SHA256 with a secret key (64 hex characters); `dob` becomes `birth_year`.
  *Source:* `docs/PROJECT_STATUS.md` §7.
- Customer coordinates are kept in Silver only; Gold, the API and the dashboard expose the
  customer-to-merchant distance, never the coordinates. *Source:* `docs/PROJECT_STATUS.md` §7.
- ZIP codes are padded to 5 digits and kept as strings; the `fraud_` prefix of merchant names
  is removed; `Unnamed: 0` and `unix_time` are dropped. *Source:* `docs/PROJECT_STATUS.md` §7, §8.

## Quality findings

- Zero nulls and zero blank strings, a sign the data is simulated. *Source:* `docs/PROJECT_STATUS.md` §8.
- `unix_time` is 2,556–2,557 days earlier than the transaction time, so it is not used.
  *Source:* `docs/PROJECT_STATUS.md` §8.
- 58 of the 985 transaction ZIPs lost a leading zero; only 927 match Census without padding,
  all 985 after padding. *Source:* `docs/PROJECT_STATUS.md` §8.
- The generator skipped the leap day (no transactions on 2020-02-29). *Source:* `docs/PROJECT_STATUS.md` §8.
- Fraud amounts are higher (median about $397 vs $47) but capped around $1,376, so a single
  amount threshold does not work. *Source:* `docs/PROJECT_STATUS.md` §8.
- 57 of the 985 ZIPs have no median household income, not at random. *Source:* `docs/PROJECT_STATUS.md` §8.

## Uses

- **Suitable for:** demonstrating methods (pipelines, data contracts, leakage-safe modelling,
  fixed-workload evaluation, monitoring, replay, red-teaming) on shareable data.
- **Not to be used for:** any conclusion about real people, real regions, real merchants or
  real fraud rates; the generator's patterns (for example the strong night effect) may be
  cleaner than reality.

## Distribution

- The raw data is not redistributed by this repository; it comes from Kaggle under its terms,
  and every data folder is git-ignored. *Source:* `docs/PROJECT_STATUS.md` §4.
- A public replay extract was built locally only and is never published or uploaded.
  *Source:* `docs/PROJECT_STATUS.md` §7.

## Maintenance

- Frozen: the dataset is not updated. Reference sources are pinned to a version, and package
  versions are pinned in the requirement and constraint files.
