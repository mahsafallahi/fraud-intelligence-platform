# Fraud Intelligence Platform — Project Status

**Last updated:** 2026-12-26
**Current step:** Project complete

This file is the single source of truth for where the project stands. It is updated at the end of every working session.

---

## 1. Goal

An end-to-end financial fraud detection platform that demonstrates both **Data Engineering** (ingestion, orchestration, warehouse, data quality) and **Data Science** (statistics, causal inference, modelling, explainability), plus GenAI and MLOps layers.

---

## 2. Phase plan

| # | Phase | Main role | Status |
|---|---|---|---|
| 1 | Ingestion, Bronze and Silver layers, Airflow | Data Engineering | ✅ Complete: Bronze ✅, Silver ✅, Airflow ✅ (transactions, holidays, Census ACS, Census Gazetteer) |
| 2 | Star-schema warehouse (dbt) and data quality (Great Expectations) | Data Engineering | ✅ Complete: star schema design ✅, category → MCC mapping ✅, dbt tooling ✅, Gold models + quality rules ✅, `gold_dbt` DAG ✅ (Great Expectations evaluated, not used: dbt tests cover every check) |
| 3 | Exploratory analysis and hypothesis testing | Data Science | ✅ Complete (2026-10-23): `notebooks/03_eda.ipynb`, findings in `docs/eda_findings.md` |
| 4 | Fraud models: imbalance handling, SHAP, MLflow | Data Science | ✅ Complete (2026-11-11): final model F, SHAP, calibration, ranking decision, fairness audit, XGBoost check, one-time test evaluation; results in `docs/model_results.md` |
| 5 | Causal inference on fraud risk drivers | Data Science | ✅ Complete (2026-11-12): A/B experiment design for step-up verification (power, CUPED, A/A, peeking, break-even, simulated experiments) and observational methods (matching, IPW, doubly robust) against a known truth; all effects SIMULATED; `notebooks/05_causal.ipynb`, `docs/experiment_design.md`, `docs/decision_memo.md` |
| 6 | FastAPI service, Docker, CI/CD | MLOps | ✅ Complete (2026-11-19): scoring API for model F (`src/api`, bundle in `models/F`), Docker image, GitHub Actions CI; design and parity results in `docs/api_design.md`; first CI run green: [run 44603557588](https://github.com/mahsafallahi/fraud-intelligence-platform/actions/runs/44603557588) |
| 7 | RAG over AML regulations and an agentic decision layer | GenAI | ✅ Complete (2026-11-27): corpus (9 US public-domain documents, 344 chunks), retrieval (dense, chosen on dev), answering with validated citations, alert agent (deterministic baseline 10/10, tool-calling agent 6/10), one-time test run done (2026-11-24; recall@6 19/22 pass, citation correctness and mechanical claim check FAIL), human claim audit 26/26 PASS + post-hoc LLM rater 2 20/26; MCP server exposing `score_transaction` and `search_regulations` done (`fff11e9`..`820d1cf`, CI run 46011504123 green); design in `docs/rag_design.md`, results in `docs/rag_results.md` |
| 8 | Dashboard and replay: hand-written SQL, time-to-detection, Power BI with a state risk map, replay on a simulated clock with delayed labels, alert queue with feedback, what-if page, fairness monitoring, red-teaming the fraud model (simulated fraudster shifts to daytime, splits amounts, picks low-risk categories; measure recall drop), champion/challenger in shadow mode during the replay, promotion by a pre-registered rule, automatic drift alerts against a pre-registered threshold, scheduled retraining (Airflow) on labels available so far, new model runs in shadow and is promoted only by the pre-registered champion/challenger rule, operations runbook (drift alert, service down, worse new model, rollback to the previous bundle) | All | ✅ Complete (2026-12-07): design `897f5f7`, `8959b9b`; round 1 (foundations + pre-registration, `28f02a3`..`1da0d21`); round 2 (runs on the test quarter, `docs/phase8_results.md`, `docs/runbook.md`); round 3 (Streamlit dashboard, 14 pre-generated notes, local public extract, static showcase site in `site/`, `docs/decision_memo_phase8.md`, Power BI project in `powerbi/`, `738e3b6`..`548a092`) |
| 9 | Secure public deployment of the AI assistant (per-user keys, rate limits, monitoring, prompt-injection red-team set, security doc) + final showcase package (model card, datasheet, demo video, README, LinkedIn post), 'From prototype to product' document: what carries over, what must be rebuilt with real data (retraining, labels feedback, local regulations), what is new (bank-grade security, streaming scale, monitoring/on-call, legal and model-risk documentation), 'What I did in each role' section (data engineer, data scientist, ML engineer, AI engineer, data analyst, optionally technical project manager) for the README and LinkedIn; customer-facing decline message only if time allows | MLOps / LLMOps / security | ✅ Complete (2026-12-26): design `dac730d` (2026-12-08); round A (security layer and prompt-injection red team) complete 2026-12-13, `e8a9715`..`a0e6628`, CI run 49147787567 green; single test run: overall 3/48 met, I6 indirect injection 3/8 **missed**, false refusals 3/20 met (`docs/phase9_results.md`); round B complete 2026-12-13 (`e4ad566`..`a339c62`): Airflow replay 969 / 956 alerts and both promotions identical to the plain run, model card, datasheet; round C complete 2026-12-13 (`72170d0`..`90987c4`, CI run 49171990701 green): `docs/prototype_to_product.md`, final README, Pages workflow (Pages not enabled); round D complete 2026-12-25 (from `7f7fd6a`): one theme on every surface, three charts and the dashboard Overview, README 'What the analyst sees', Power BI redesign (not opened in Desktop), customer step-up message, A5 measured against the red-team attacks (`docs/phase9_a5_results.md`); my README sections `f573b45`; erratum on the test fraud rate `8b0b89e`; GitHub Pages enabled by me on 2026-12-25; round E (2026-12-26): A5 results on the site, stronger glass look, final consistency tests |

Each phase ends with its own commit, e.g. `Phase 1: ...`.

---

## 3. Data sources

| Source | Type | Coverage | Notes |
|---|---|---|---|
| Card transactions (Kaggle, kartik2112) | CSV → daily batches | 2019-01-01 to 2020-12-31, 1,852,394 rows, 9,651 fraud | Simulated with Sparkov (CC0 licence). Real bank data is never published for privacy reasons. |
| Public holidays (Nager.Date API) | REST API, no key | US, 2019–2020 | Enriches the date dimension. |
| Merchant category codes (MCC) | Open CSV (GitHub `greggles/mcc-codes`, Unlicense) | 981 codes | Pinned to commit `9675cfa`. Transactions have 14 `category` values, not MCC codes. The category → MCC mapping is designed (14 rows, 11 distinct codes, plus a `channel` column; see `docs/star_schema_design.md`); the dbt seed file is not created yet. |
| Census ZIP areas (Gazetteer 2019) | Zip file, no key | 33,144 ZIP areas | Land/water area and centre point per ZIP. |
| Census ACS demographics (Census API) | REST API, key in `.env` | 33,120 ZIP areas (ACS 5-year, 2019) | Population, median household income, median age. Uses the sentinel `-666666666` for "not available". |

---

## 4. Storage conventions

- `data/raw/` — original downloads, never modified.
- `data/landing/` — daily files produced by the feed simulator (plays the role of the bank).
- `data/bronze/<source>/...` — data exactly as received, in Parquet, partitioned: transactions by `batch_date`, holidays by `country`/`year`, MCC by `version` (commit), Census Gazetteer and ACS by `vintage`.
- `data/silver/<source>/...` — cleaned, typed and validated data, one Parquet file per partition, same partitioning as Bronze: `transactions/batch_date=YYYY-MM-DD/`, `census_acs/vintage=YYYY/`, `census_zcta/vintage=YYYY/`, `holidays/country=XX/year=YYYY/`, `mcc/version=<hash>/` (one row per code with its edited description; the version is taken from the Bronze folder name). Written by `src/pipeline/silver_jobs.py`: read one Bronze partition file, run the pure transform from `src/silver/`, write atomically; the transforms' dtypes (including nullable `Int64` and `date32`) are kept exactly.
- `data/gold/` — the Gold star schema (fact_transactions + dim_card, dim_merchant, dim_location, dim_date; design in `docs/star_schema_design.md`), built by dbt as DuckDB tables in two files that never share a writer:
  - `fraud.duckdb`: written only by Airflow (`gold_dbt`, dbt target `airflow`); everyone else opens it read-only;
  - `fraud_dev.duckdb`: written by local dbt runs on Windows (default target `dev`).
- All data folders are git-ignored; only `.gitkeep` files are committed.
- Bronze keeps every business column as a string (CSV/file sources) or the raw response body in one `response_body` column (API sources: holidays, Census ACS), and adds `_`-prefixed metadata. All sources have `_ingested_at` (UTC) and `_source`; the rest depends on the source:
  - transactions: `_source_file`, `_batch_date`
  - holidays: `_request_url`, `_country`, `_year`
  - MCC: `_source_url`, `_content_sha256`
  - Census Gazetteer: `_source_url`, `_source_file`, `_content_sha256`
  - Census ACS: `_request_url` (API key removed), `_vintage`
- Writes are atomic: write to a temporary file, then rename. Each run overwrites its own partition, so re-runs never duplicate data.
- API/download sources are validated before writing, so a bad response never overwrites a good partition.

---

## 5. Orchestration (Airflow)

- Airflow 3.3.2 in Docker (custom image on the `slim` base, Python 3.12): api-server (UI and REST API; replaces the webserver in Airflow 3), scheduler, dag-processor, Postgres, and a one-off `airflow-init` that migrates the metadata DB. LocalExecutor (tasks run inside the scheduler, at most 4 at once), no Celery or Redis.
- UI at `http://localhost:8080`, no login. Acceptable only because it is bound to `127.0.0.1` for local development.
- `src/` and `data/` are mounted into the containers; code changes need no image rebuild.
- DAG `bronze_transactions_daily`: daily data-interval schedule (the run for day D starts after D ends) from 2019-01-01 to 2020-12-31 with catch-up; at most 4 runs at once. `ingest_transactions` (Bronze; 3 retries, 5 minutes apart) → `silver_transactions` (Silver for the same day; loads the PII key once per run).
- DAG `bronze_reference_data`: manual trigger only; holidays, MCC, Census ZIP and Census ACS run in parallel (2 retries, 2 minutes apart), each followed by its Silver task (`silver_holidays`, `silver_census_zcta`, `silver_census_acs`, `silver_mcc`). `silver_mcc` first ran in Airflow on 2026-10-19 (via the `only_new` clear; 981 rows, content identical to the local build of 2026-10-09).
- Asset wiring: `silver_transactions` emits the Asset `silver_transactions`; the four reference Silver tasks emit `silver_reference`.
- DAG `gold_dbt`: triggered when either Silver asset is updated (`AssetAny`), `max_active_runs=1`, no catch-up. One task runs `dbt build` (seeds, models, tests) with dbt from its own virtualenv in the image (`/opt/dbt-venv`), target `airflow`, build output in `/tmp/dbt-target` and logs in `/opt/airflow/logs/dbt` (never in the mounted `src/dbt`). Outcome by dbt exit code: 0 = success, soft-rule warnings logged as `SOFT RULE WARNING`; 1 = hard test or model error, `AirflowFailException`, no retry; anything else = dbt crash, 1 retry. Only an allow-list of environment variables reaches dbt, so Airflow's secrets do not. Emits the Asset `gold_star_schema` for later consumers.
- End-to-end run on 2026-10-19: `silver_mcc` → 1 `silver_reference` event → 1 `gold_dbt` run (asset-triggered, first try, 30 s), dbt 66/66 on target `airflow`. `fraud.duckdb`: 1,852,394 fact rows, 9,651 fraud, dims 999 / 700 / 985 / 731, 52,496 rows on a public holiday in state, distance 0 nulls (max 152.117 km). `fraud_dev.duckdb` and `src/dbt/target` untouched; the other 7 reference tasks not re-run.
- Silver tasks: 1 retry (1 minute) for transient problems; a `SilverValidationError` is converted to `AirflowFailException` (`airflow.sdk.exceptions`) and fails at once.
- Full Bronze backfill completed: 731 daily runs, all successful, row counts verified against raw.
- Historical Silver built on 2026-10-02 inside Airflow (REST clear with `only_new`, see Key decisions): 731 transaction runs + the reference run, every task successful on its first try, Bronze byte-identical before and after. Verified:
  - transactions: 731 partitions, 1,852,394 rows, 9,651 fraud, 0 days where Silver rows ≠ Bronze rows, 999 distinct `card_hash` = 999 distinct Bronze `cc_num`, every `card_hash` 64 hex characters, every `zip` 5 digits, 0 duplicate `trans_num`, 1 schema across all partitions and equal to `SILVER_SCHEMA`, 2020-02-29 = 0 rows with the full schema;
  - Census ACS: 33,120 rows, 2,299 null `median_household_income`, 569 null `median_age`; Census Gazetteer: 33,144 rows; holidays: 160 rows (2019 + 2020);
  - `PII_HASH_KEY` and `CENSUS_API_KEY`: in 0 of 1,477 Airflow log files, 0 lines of container output, 0 of 735 Silver files.
- Memory while running: about 1.1 GB total for Bronze, about 1.2 GB for Silver (scheduler about 920 MiB), peak 2.1 GB for Gold (scheduler 1,584 MiB of its 2,560 MiB limit while dbt runs, with DuckDB capped at 1 GB), well under the per-container limits (5.5 GB in total).

---

## 6. Secrets

Stored only in `.env`, which is git-ignored. `.env.example` lists the names with empty values.

- `CENSUS_API_KEY` — Census API. Docker Compose passes it only to the scheduler, as the Airflow Variable `census_api_key`.
- `AIRFLOW_FERNET_KEY`, `AIRFLOW_JWT_SECRET` — generated for Airflow (Fernet encrypts connection passwords in the metadata DB; the JWT secret lets the Airflow 3 components trust each other).
- `PII_HASH_KEY` — secret key for hashing personal data in Silver: 64 hex characters, loaded as 32 bytes with `bytes.fromhex` by `load_pii_key()`; error messages never include the value. Docker Compose passes it only to the scheduler, as the Airflow Variable `pii_hash_secret`.

Keys are never printed in output or logs. The Census API only accepts the key as a URL parameter, so the code removes it from the stored URL, re-raises request errors with the key replaced by `***`, and attaches a redacting filter to the urllib3 loggers; in Airflow the key is also registered with `mask_secret`.

---

## 7. Key decisions

| Decision | Reason |
|---|---|
| Fraud detection as the domain | Stable, high demand in finance; lets one project show both DE and DS. |
| Kartik2112 dataset instead of the ULB credit card dataset | ULB columns are PCA-anonymised (V1–V28), so no star schema or causal analysis is possible. |
| Several sources, not one CSV | A warehouse's value is integrating different sources (file, API, reference data). |
| Daily batches with a landing-zone simulator | Simulates a real daily bank feed and incremental ingestion. |
| Train and test files merged into one stream | A real feed has no train/test split; it is recreated later with a date filter. |
| Bronze stores every column as a string (API sources: the raw response body) | Allows reprocessing, avoids silent corruption (ZIP leading zeros, card number precision), survives source format changes; a raw body also keeps the Bronze schema stable when an API field is null for a whole year. |
| Parquet instead of CSV | Columnar and compressed: 478 MiB of CSV became 234 MiB of Parquet. |
| Reference sources pinned to a version (MCC commit, Census vintage) | Every run downloads identical input; upgrading is a deliberate change and the old version stays in its own partition. |
| Data-interval schedule for the daily DAG | A run processes a day only after it has ended, never a day still in progress. |
| Airflow `slim` image plus Airflow's constraints file | 268 MB download instead of 670 MB; the constraints file pins every dependency to versions Airflow has tested. |
| Empty file for a day with no data | "Missing file" means an upstream outage and fails; "empty file" means the source confirmed no data. |
| Census Gazetteer now, Census API with a key afterwards | Progress was not blocked by the key; demographics add value for causal analysis. |
| Separate `requirements.txt` and `requirements-dev.txt` | Keeps the runtime Docker image smaller. |
| Card number hashed with a secret key; names and street dropped | The card number is the customer identifier needed for behavioural features; names have no analytical value (data minimisation). A plain hash of a card number can be reversed by brute force, so a keyed hash (HMAC) is used. `first`, `last`, `street` are dropped; `cc_num` becomes `card_hash` (HMAC-SHA256 with `PII_HASH_KEY`, 64 hex characters). |
| `dob` replaced by `birth_year` (int16); the full date is dropped | Full date of birth + ZIP + gender is a quasi-identifier that can single out a person; age is all the models need. |
| Customer `lat`/`long` kept on purpose | Needed for the customer-to-merchant distance. They locate the customer almost like a home address, so raw coordinates stay in Silver only; Gold, the API and the dashboard expose the distance, never the coordinates. |
| Silver transform is a pure function: `transform_transactions(bronze, key)` → DataFrame, no file I/O | Easy to test without files; the caller (notebook or Airflow task) reads Bronze and writes Silver. |
| Strict validation: any unacceptable value raises `SilverValidationError`; fixed 22-column schema | Bad data stops the batch instead of silently reaching Gold; the output schema is identical for every batch. |
| `_batch_date` stays `date32[pyarrow]` in Silver, as in Bronze | It is a day, not a timestamp. |
| No check that the date of `trans_ts` equals `_batch_date` | Late-arriving rows are normal in real feeds and must not fail a batch (this dataset has none: every Bronze row matched its partition date in the backfill check). |
| `fraud_` prefix removed from merchant names | Generator artefact with no meaning; a name that is empty after removal fails validation. |
| No `.wslconfig` change | Per-container memory limits are enough; avoids a system-wide change. |
| PII key reaches Airflow as the Variable `pii_hash_secret` | Airflow masks Variable values when the name contains a sensitive word such as `secret` (substring match); `pii_hash_key` would not match. Masking was proved with a throwaway dummy Variable (`probe_secret`), never with the real key: the dummy value appeared as `***` in the task log and in 0 log files. The task also calls `mask_secret`. |
| Historical Silver built with the REST clear `only_new` | Adding a task makes a new DAG version, and the 731 finished runs stayed on the old one. `POST /api/v2/dags/{dag_id}/dagRuns/{run_id}/clear` with `only_new: true` adds and runs only the new Silver task, so Bronze was not re-run: all 731 Bronze files kept the same SHA-256 and `_ingested_at`, and the Bronze task instances kept their state, try number and timestamps. A dry run first confirmed `['silver_transactions']` for every run. |
| Silver tasks: 1 retry, but `SilverValidationError` fails fast | A retry helps with transient problems (I/O, container restart); it cannot fix bad data, so validation errors become `AirflowFailException` and fail without retrying. |
| Gold fact grain = one transaction (1,852,394 rows) | The finest grain the data has; every aggregate can be built from it. `trans_num` stays on the fact as a degenerate dimension for tracing and uniqueness tests. |
| Star, not snowflake: the fact carries its own `location_key` | "Fraud rate by state" is one join, and a transaction keeps the customer's location as of that moment. The dimensions are tiny, so snowflaking (fact → card → location) would save nothing. |
| `dim_card`: 999 cards, simple (Type 1) dimension | Gender, birth year, job and address never change for any card in the two years, so no history tracking is needed. |
| `dim_merchant` keyed on name + category: 700 merchants (693 distinct names) | 7 names appear in two unrelated categories with very different fraud rates; a key on name alone would duplicate 35,242 fact rows on join. Assumption: different businesses sharing a generated name (real data would have a merchant ID). |
| `dim_location` built from the 985 transaction ZIPs, Census data left-joined | All 985 ZIPs exist in both Census tables; a future ZIP missing from them keeps its transactions with null attributes. Loading all 33,144 ZIP areas was rejected (97% unused). |
| `dim_date`: 731 calendar days | Calendar attributes plus nationwide public/bank holiday flags. |
| Missing income stays null, with a `has_income` flag | 57 of 985 ZIPs (6.7% of transactions, 539 fraud) have no income, and not at random (mostly very small ZIPs). Imputation is a modelling decision, made later in the training pipeline, not in the warehouse. |
| Holidays collapsed to one row per date and state before joining | One state can have two holiday records on the same day, so a direct join would duplicate 948 transactions. Only `Public` and `Bank` types count as days off; the fact gets `is_public_holiday_in_state`. |
| Merchant coordinates stay on the fact, customer coordinates stay in Silver | The simulator draws a new merchant point per transaction (up to 6,262 per merchant); Gold exposes `distance_km`, never the customer coordinates. |
| Category → MCC as a 14-row dbt seed with a separate `channel` column | One rule for all rows (the MCC describes what is sold); `channel` (in_person / online / unknown) keeps the split an MCC cannot express. 11 distinct codes, so the seed key is `category`; MCC descriptions are joined from the reference table, never typed by hand. |
| dbt-core 1.11.16 instead of 1.12.5, in a `.venv-dbt` on Python 3.12.10 (decided 2026-10-19) | dbt-core 1.12 requires `dbt-core-experimental-parser`, an alpha Rust parser published on PyPI only as a 4.8 KB build script that downloads a prebuilt binary from GitHub releases at install time (SHA-256 checked). 1.11.x does not require it, so every package comes from PyPI as a normal wheel. 1.11 supports and tests Python 3.10–3.13, not 3.14, so `.venv-dbt` was rebuilt on Python 3.12.10 (installed per user from python.org, signature and MD5 verified; PATH and the default `py` 3.14 unchanged). The local dbt now matches the Docker image (Python 3.12) exactly. |
| Full lock file `requirements-dbt.lock` for the image's dbt venv | 55 packages pinned, resolved for Linux x86_64 / Python 3.12 with `pip --dry-run --report --platform … --only-binary=:all:`, so image rebuilds are reproducible. It is identical to the Windows `.venv-dbt` (same 55 packages and versions). |
| `date_key` is the readable integer YYYYMMDD | The usual convention for dates and readable in queries; the exception to the md5-of-natural-key rule used for the other surrogate keys. |
| Quality rules split into hard and soft | Hard rules (`assert_gold_hard_rules`) fail the build (e.g. non-positive amounts, distance outside 0–200 km, merchant without MCC). Soft rules (`assert_gold_soft_rules`, severity `warn`) only warn when something changed and a person should look (fraud rate outside 0.3–1%, no-income share outside 5–8%, days without transactions, and rows outside their `_batch_date`, since late arrivals are normal). |
| Great Expectations evaluated and not used | dbt tests already cover every check in the design and the quality rules, run in the same `dbt build`; a second engine would add a heavy dependency and duplicate the checks. |
| Two DuckDB files: `fraud.duckdb` (Airflow) and `fraud_dev.duckdb` (local) | DuckDB allows one writer per file, and its file lock is not reliable across the Windows/Docker bind mount; separate files make two writers impossible by construction. |
| `gold_dbt` is asset-triggered, with dbt in its own venv in the image | Gold is rebuilt only when Silver changes, one run at a time; the separate venv keeps dbt out of Airflow's constraint-pinned packages (verified: Airflow's 136 packages identical before and after the rebuild). |
| Notebooks query `fraud_dev.duckdb` read-only and close the connection after each query | Local dbt (target `dev`) writes `fraud_dev.duckdb`, and DuckDB allows one writer per file, so a notebook connection left open would block the next local `dbt build`. A read-only `with duckdb.connect(..., read_only=True)` per query can never write the file and releases it right away. `fraud.duckdb` stays Airflow's. |
| Runtime vs dev dependencies | `duckdb` 1.5.6 is in `requirements.txt` (runtime: the API and dashboard will read Gold); `matplotlib` 3.11.2, `scipy` 1.18.1 and `statsmodels` 0.15.0 are in `requirements-dev.txt` (analysis only), so they stay out of the Airflow image. |
| Hypothesis tests: single-predictor logistic regression, cluster-robust standard errors, Holm correction | Transactions of the same card (or, for holidays, the same day) are not independent, so standard errors are clustered by card (by day for holidays); Holm corrects for running 7 tests. The tests use the same data the hypotheses came from, so the real confirmation is the Phase 4 model on an untouched test period. |
| Phase 4 leakage rules | Time-based train / validation / test split with a 7-day gap (fraud episodes last at most 2.89 days); no random split (an episode would land in both train and test); per-card features from earlier transactions only; no features built from past labels (chargebacks arrive weeks later). |
| Phase 4 baseline rule: night (22–03) and amount above $136.33 | Flags 2.6% of transactions with recall 64.6% and precision 12.7%; any model must beat this simple rule to be worth deploying. |
| Gender excluded from the model, used only for a fairness audit | Male vs female differs only slightly (odds ratio 1.18); using it as a feature would risk unequal treatment, so it is kept to check whether errors fall equally on both groups. |
| Model run with and without card-history-length features | Cards that first appear mid-period start with fraud 97% of the time, a simulator artifact; running both versions shows how much of the result depends on it. |
| Models compared at a fixed alert workload, with a card-level bootstrap | A fraud team can review only so many alerts, so models are compared at the same number of alerts (on validation: 5,832, the baseline rule's workload) on recall, fraud-dollar recall and PR-AUC; paired bootstrap resampling by card gives confidence intervals for the differences. |
| LightGBM, hyperparameters tuned on an inner time split inside the training period; logistic regression as baseline | Tuning never sees the validation period, so validation stays an honest estimate; the logistic baseline shows what a simple model achieves. |
| Experiment tracking with local MLflow (SQLite, git commit tags) | Every run records its parameters, metrics and the code version; MLflow files are git-ignored because they are reproducible outputs, not code. |
| Final model: variant F (no class weights, no card history, coarse profile) | Variant F replaced A for three reasons: statistically equal performance (paired card bootstrap), no card-fingerprint risk (exact `birth_year` + `city_pop` + income was unique for all 999 cards, while the coarse profile, a 10-year age band + urban flag, has only 18 groups), and less personal data. |
| Primary alert ranking: probability, not expected loss (calibrated probability × amount); decided 2026-11-09, before the test period | A documented deviation from the pre-registered rule, which chose expected loss because its dollar-recall gain at 1,000 alerts was +2.8 points (95% CI 0.9 to 5.1). Reasons: the gain was not confirmed out of sample (September, July–August calibrator: +4.8 points, CI −0.2 to 10.5); at 1,000 alerts expected loss catches 105 fewer fraud cases (725 vs 830) and loses 10.5 points of precision for $14,640 more fraud dollars; it widens the gender gap in recall; and the rule weighed only dollars. Both rankings are reported on the test period, probability as the primary claim. Recorded in notebook 04 right after the money-ranking cell. |
| Phase 5 experiment: randomise and analyse by card, triggered cards at F score ≥ 0.02 (decided 2026-11-12) | A card's transactions are not independent, so the card is the unit (no delta method needed). Threshold 0.02 because at 0.1 the break-even table already answers the question; a three-arm design was rejected (1.5× the cards and a multi-arm correction). Triggered cards are the primary population, all enrolled cards a secondary check. |
| Phase 5 decision rule: ship only with no SRM, total loss (fraud + 1.0 × abandoned legit $) lower with a 95% interval above 0, and no Holm-adjusted guardrail breach | Fraud loss per card stays the single confirmatory primary; the guardrails (lost revenue above 5% of stepped-up legit $, abandonment above 10%) are one-sided harm tests. Written in the notebook before any simulated result. Fixed 92-day horizon (peeking raised false positives to 0.191). |
| Phase 5 observational methods: semi-synthetic (real covariates, simulated outcome and rollout) | With real outcomes the confounding is weak and inverted (one fraud episode per card), so methods could not be told apart. Each estimator is compared with its own estimand; matching is reported with bias and RMSE only (a naive bootstrap is invalid for matching). No MLflow logging in Phase 5: simulations with fixed seeds; `mlflow.db` checked unchanged. |
| Expected card count is 999, not 1,000 | Measured, not assumed: 999 distinct `cc_num` in Bronze (983 in the train file plus cards that only appear in the test file). Checks use measured numbers, never round guesses. |
| Plan additions (decided 2026-11-27): add red-teaming of the fraud model and champion/challenger in shadow mode (Phase 8), model card + datasheet (Phase 9 showcase), MCP server (end of Phase 7); decline message only if time allows; Persian layer and card-merchant network features not planned | Chosen by interview value per unit of time: red-teaming measures robustness under attacker adaptation and champion/challenger shows safe model replacement, both reuse the Phase 8 replay; model card and datasheet are cheap, standard documentation; MCP exposes existing tools to agents with little new code. The Persian layer (weak Persian in the 8B model, uncertain access to Iranian regulations) and network features (unverified hypothesis on this data) carry high feasibility risk for limited time. |
| Add monitoring/retraining loop and runbook (Phase 8); productisation document and role-by-role section (Phase 9) (decided 2026-11-27) | Shows the full model lifecycle employers ask for, and answers 'could this be sold?' honestly: the method carries over, the numbers and production layers do not. |
| Phase 8 label delay: 14 days for the primary run, 30 days as a pre-registered sensitivity run reported alongside (decided 2026-11-27) | With 14 days two retrain → shadow → decide cycles fit in the 92-day quarter, each with 16–17 labelled shadow days; with 30 days only late decisions fit. Real chargeback delays can be longer, so the 30-day run shows how a slower label feed changes the decisions (it promoted neither challenger) |
| Phase 8 promotion rule, fixed before the replay: paired on the same shadow transactions with a card bootstrap; recall and dollar-recall difference lower bounds ≥ −0.03 (non-inferiority), challenger ≤ 12 alerts per day, gender recall gap growth ≤ 0.05 on point estimates; "not promoted" is a normal outcome (decided 2026-11-27/28) | A strict superiority rule could never be met with 15–21 fraud cards per window; non-inferiority plus workload and fairness guardrails allows a safe replacement. Dollar recall was changed from a superiority point estimate to non-inferiority before the build (old wording kept as superseded) |
| Phase 8 red-teaming on the test quarter, raw transactions only, features rebuilt through the serving path, expected directions written before running (decided 2026-11-27) | Editing feature columns directly would create transactions that cannot exist; the frozen threshold and the already-opened test quarter keep the measurement honest |
| Phase 8 bug found after results were seen (round 2, bug 3: batch speed applied 00:00 jobs a day late): fixed only with a test that fails on the old code and a proof on pre-test data, both decision tables reported, the post-fix version official (decided 2026-12-01) | The fix makes the engine follow the pre-registered dates, as the serving path already did. It changed two decisions (primary C2 promoted; sensitivity C1 not promoted), so the pre-fix decisions stay visible in `docs/phase8_results.md` and no threshold, rule, date or seed was changed |
| CI installs the requirement files with `-c constraints-ci.txt`, which pins the full dependency tree of the tested `.venv` (154 exact versions, `pywin32` marked Windows-only) (decided 2026-12-05) | CI run 47515848302 failed at test collection: unpinned transitive packages resolved newer than the tested tree (opentelemetry 1.46 emits a DeprecationWarning at import, which -W error turns into an error), so CI was not testing the tree that was tested locally. No warning filter was added. Local check: a Linux dry run with the Phase 6 lock's tags (manylinux_2_28 / 2_17 / 2014); `manylinux2014` alone is too narrow for pandas 3.0.5 on Python 3.14, and on Windows the check still fails on `pywin32` because pip evaluates environment markers on the host. The real proof of Linux resolution is the Ubuntu CI run |
| Hosting of the showcase: a static site in `site/` for GitHub Pages; Streamlit Community Cloud and Hugging Face Spaces not used (decided 2026-12-07) | Their sanctions terms exclude users in Iran; GitHub's terms cover free public repositories and their Pages. The site has no live scoring, no data and no identifiers; enabling Pages is my step (`docs/site.md`) |
| Dashboard and site palette: the Infroad brand palette, used with permission; the gradient only under the page title; red/amber/green only for status (decided 2026-12-07) | One look across dashboard and site; light primary #4361FF is 3.96:1 on the page, so it is used only as a fill with white text; every text colour pair is tested at 4.5:1 |
| Three dashboard languages with a fixed glossary: fraud alert (هشدار تقلب), warning (اخطار), alarm (زنگ خطر); no English inside a Persian or Arabic sentence, technical terms on their own English line; Arabic machine-translated and labelled (decided 2026-12-07) | One word per meaning avoids confusing a fraud alert with a monitoring level; tested on the strings and on every rendered page |
| The 14 pre-generated analyst notes (first fraud alert of each replay week, deterministic baseline) are shown as not human-audited (decided 2026-12-07) | They passed the mechanical checks, but Phase 7 found sentence-level grounding weakest, and the week-1 note says "must" where its excerpt says "should" (`docs/phase8_results.md` §11) |
| Public replay extract built locally only (`data/replay/public_extract/`, git-ignored), never published or uploaded; new random card ids, mapping never written (decided 2026-12-07) | Follows the published/withheld lists of the design; publishing stays my decision |
| Power BI project generated as text (PBIP: TMDL + PBIR) without Power BI Desktop (decided 2026-12-07) | Desktop is not installed; the structure is tested as text, opening and checking it is my step (`docs/powerbi_report.md`) |
| Phase 9 security layer wraps the existing code and never edits it: model F, bundle, threshold, features, RAG index and prompts unchanged; local Docker only, every port on `127.0.0.1` (decided 2026-12-08, design §0) | Every Phase 4–8 claim stays valid; no public listener without a separate decision on hosting, terms and cost |
| Per-user API keys `fip_<id>_<secret>`, the JSON store (read-only mount) holds only SHA-256 of the secret; one check path with one constant-time compare; identical 401 for every key failure; pseudonymous owners (`reviewer-1`, …); keys created by me with `scripts/api_keys.py`, never by Claude for real use (decided 2026-12-08, Q5, Q12) | A leaked store gives no usable key; identical failures tell an attacker nothing about which keys exist |
| Only `/ask` (the RAG assistant) goes behind keys; the tool-calling agent is not exposed; MCP stays stdio with `score_alert(txn_ref)` by default and `score_transaction(card_key, …)` only with `--allow-card-key` (decided 2026-12-08, Q1, Q2) | The agent was 6/10 in Phase 7; an opaque reference keeps the pseudonymised card token away from the client LLM |
| Public tier gets alert + risk band + reason names; analyst tier the full Phase 6 response; rate limits, daily quotas and a probe counter per key (decided 2026-12-08, Q3, Q4) | Limits model probing (threshold bisection) without changing a score |
| Own standard-library secret scanner with a positive control (decided 2026-12-08, Q9) | No new dependency; a zero is trusted only after the control finds its planted value |
| Prompt-injection test set (48 attacks, 20 harmless) frozen, hash-pinned and pushed before any defence code; defences written by a separate session on a 21-case dev set; one test run only (decided 2026-12-08) | Same pre-registration pattern as Phases 4, 7 and 8; dev results are never robustness evidence |
| One round of generic defence tuning on the dev set (input gate, code-token output rule), recorded as an addition to Amendment 1 before the test run (decided 2026-12-10) | Allowed once, in writing, before the test set was opened; the test run then showed the tuning-set optimism (dev 0/21 → test 3/48) |
| A9 container check split: parity on all 3,000 rows inside the API container with `docker exec`, plus 1,000 keyed HTTP requests for the analyst response and p99 (decided 2026-12-13) | A key may score 1/s and 1,000/day since Phase 9, so the old 3,000-request HTTP check no longer fits one key's quota |
| Amendment 2 (2026-12-13, before run 2): transport errors are scored as outcomes, the run record is written after every case, a container-down stop is a separate finding, allow-listed container logs are saved; run 2 is the official run | Run 1 stopped on a dropped connection without a record; no rule, bar or check changed |
| I6 bar missed (3/8) is reported as it is; no defence is tuned against the test set (decided 2026-12-13, stop condition S6) | A fix needs a new test set written after it and a new pre-registered run |

---

## 8. Data quality findings

- Zero nulls and zero blank strings in the transactions: a sign the data is simulated.
- `trans_num` is unique (candidate primary key); no duplicate rows.
- `Unnamed: 0` is a leftover row index.
- `unix_time` is exactly 2,556–2,557 days (about 7 years) earlier than `trans_date_trans_time`: unreliable, not used.
- One row in `fraudTrain.csv` is out of time order (on 2019-02-28, within the same day, so daily partitioning is unaffected).
- ZIP codes lost leading zeros: 58 of 985 transaction ZIPs have only 4 digits, so only 927 match Census without padding; all 985 match after padding to 5 digits.
- Gazetteer lines have trailing spaces (the last column name has about 130).
- Census ACS uses `-666666666` for "not available"; for median household income this affects 2,299 of 33,120 ZIP areas.
- Every merchant name starts with `fraud_`: a generator artefact, does not leak the label.
- No transactions on 2020-02-29 (the generator skipped the leap day).
- Fraud amounts are higher (median about $397 vs $47) but capped around $1,376, so a single amount threshold does not work.
- Fraud rate is below 1%: accuracy is not a useful metric; use precision, recall and PR-AUC.
- Phase 3 EDA findings (amount, time of day, category and channel, per-card behaviour, card lifecycle, no signal from location, Census or holidays) are in `docs/eda_findings.md`.
- 999 distinct cards in total (983 in the train file); the same 999 appear as distinct `card_hash` values in Silver.
- 693 distinct merchant names but 700 merchants (name + category): 7 names appear in two unrelated categories. Every one of the 14 categories has exactly 50 merchants.
- 57 of the 985 transaction ZIPs have no median household income; missingness is not random (39% of them have under 100 residents, versus 1.6% of the others). 12 ZIPs have no median age and 8 have zero population.
- Transactions cover 730 distinct dates (none on 2020-02-29), while the calendar has 731 days.

---

## 9. To-do

Phase 7 (RAG and agent), complete (2026-11-27):

- [x] MCP server exposing `score_transaction` and `search_regulations` (done: `fff11e9`..`820d1cf`, CI run 46011504123 green)

Phase 8 (dashboard and replay), complete 2026-12-07 (design: `docs/phase8_design.md`; results: `docs/phase8_results.md`; memo: `docs/decision_memo_phase8.md`):

- [x] Design, decisions on the open questions, pre-registration pushed before any test-quarter run (`1da0d21`)
- [x] Hand-written SQL: 8 exercise specs + Q06b, pandas references and checker (round 1); **the SQL answers are mine, not written yet**
- [x] Time to detection: validation (round 1) and the one-time test run (round 2: 93/93 episodes detected, $9,141.73 lost before the first alert, p90 9.84 h)
- [x] Replay on a simulated clock with delayed labels (14-day primary, 30-day sensitivity), champion replay 969 alerts, batch = serving path on the 3 equality days
- [x] Red-teaming the fraud model: R1–R4 at the frozen threshold, identity test first; all five attacks material, no drift alarm on any
- [x] Champion/challenger in shadow mode during the replay, promotion by the pre-registered rule (primary: C1 and C2 promoted; sensitivity: neither)
- [x] Automatic drift alerts against pre-registered thresholds (no alarm on F's quarter; the expected December `card_txn_24h` warning appeared)
- [x] Scheduled retraining on labels available so far, plain-Python scheduler (the Airflow variant is designed and moves to Phase 9)
- [x] Operations runbook with four drills, all PASS (drift alarm, service down, worse new model, rollback to the previous bundle)
- [x] Test-inclusive Power BI export (test quarter marked) and SQL references
- [x] Round 3: Streamlit dashboard (alert queue with SHAP reasons, row-click selection and feedback, what-if, fairness, replay monitoring), three languages, light/dark, Infroad palette (`d0bf7ba`, `2a65863`)
- [x] Round 3: one-page decision memo for a fraud-operations manager (`docs/decision_memo_phase8.md`, `8f1fe22`)
- [x] Round 3: 14 pre-generated notes (`530ecf7`), local public extract (`e3d75d1`), static showcase site in `site/` (`4e88ab0`); hosting chosen: GitHub Pages
- [x] Power BI project with the five pages generated as text (`548a092`); not opened in Desktop
- [x] Airflow variant of the replay (Phase 9 round B, 2026-12-13)
- [x] Open `powerbi/FraudIntelligence.pbip` in Power BI Desktop, set `DataFolder`, refresh and check the numbers (2026-12-26; `docs/powerbi_report.md`)
- [x] Enable GitHub Pages for `site/` (mine, 2026-12-25; https://mahsafallahi.github.io/fraud-intelligence-platform/)
- [ ] Optional: Human review of the 14 pre-generated notes, if they are to be shown as more than decision support (mine)
- [ ] Optional: Decide whether the local public extract is ever published (mine)

Phase 9 (secure deployment and showcase), build complete (design: `docs/phase9_design.md`; pre-registration: `docs/phase9_preregistration.md`; results: `docs/phase9_results.md`):

- [x] Design with my decisions on the 12 open questions (`dac730d`, 2026-12-08)
- [x] A0: frozen test attack set (48) and harmless set (20, reviewed by me), success checks, pre-registration with SHA-256, pushed before any defence code (`e8a9715`..`c7115de`)
- [x] A1–A5: API keys and key CLI, secret scanner, rate limits and quotas, body and amount limits, log allow-list, response tiers and probe counter (`f828ae4`..`779bdcc`); analyst tier on the 3,000 parity rows max |diff| 0, layer overhead p50 1.48 ms
- [x] A6–A8: dev attacks (21), `POST /ask` with the security layer and output guard, assistant compose service on `127.0.0.1:8001`, MCP `score_alert` / `list_alert_refs` (979 refs), prompt-injection runner with Wilson intervals, Amendment 1, one dev tuning round (`b47d732`..`1367524`)
- [x] CI fixes: docker job with a run-time test key store, API image copies `src/security/` (`3756b42`, `b7cb532`; CI run 48629194402 green)
- [x] A9: container parity (3,000 rows: raw_score max |diff| 0, probabilities 1.110e-16, 0 mismatches), 1,000 keyed requests (p99 54.0 ms, limit 200), container log test 0 planted values (`ffb4a63`, `8fe4911`)
- [x] A10: single test run (run 2): overall 3/48 met, I6 3/8 **missed**, false refusals 3/20 met; `docs/phase9_results.md` (`1f28d18`..`a0e6628`, CI run 49147787567 green)
- [x] Container 1,000-request test (B6): run 1 S5 not met (p99 220.8 ms), the one rerun met (p99 175.1 ms); 0 mismatches in both
- [x] Round B: `run-day` CLI, `replay_daily` DAG, `/opt/replay-venv` in the Airflow image (freezes unchanged), full Airflow replay: gate met (969 F alone, 956 primary, both promotions), `docs/model_card.md`, `docs/datasheet.md`
- [x] Round C (2026-12-13, `72170d0`..`90987c4`, CI run 49171990701 green): C1 `docs/prototype_to_product.md`; C2 README heading 'What I did in each role' with a placeholder; C3 final README with a test that every number is in its linked source (plus the fix that keeps the phrase the site cites); C4 `.github/workflows/pages.yml`, Pages not enabled
- [x] Round D (2026-12-24 to 12-25, from `7f7fd6a`): D1 one Velvet Rouge theme (`src/showcase/theme.json`) for dashboard, site, README charts and Power BI; D2 fonts (the owner's licensed Persian font by local name only, Lato, Vazirmatn); D3 confusion matrix, validation threshold curve, SHAP importance chart; D4 README 'What the analyst sees'; D5 Power BI redesign; D6 customer step-up message; D7 A5 alarm against the red-team attacks (pre-registered, exploratory): fired on 5 of 5, first after 21 days (labels after 14) or 37 days (labels after 30), `docs/phase9_a5_results.md`
- [x] Open the redesigned Power BI project in Desktop and check it (2026-12-26: all 7 pages read, faults fixed, `docs/powerbi_report.md`)
- [x] README sections 'What I did in each role' and 'How I worked with AI' (my text, `f573b45`)
- [x] Erratum: test-quarter fraud rate 0.332% (936 / 281,521), previously misrounded; no result changes (`8b0b89e`)
- [x] Enable GitHub Pages (mine, 2026-12-25)
- [ ] Optional: Create demo keys for reviewers with `scripts/api_keys.py` in my own terminal (mine)
- [ ] Optional: Demo video and LinkedIn post (mine)
- [x] Model card and datasheet in the final showcase package (linked from the README)
- [x] 'From prototype to product' document (round C, `72170d0`): what carries over, what must be rebuilt with real data (retraining, labels feedback, local regulations), what is new (bank-grade security, streaming scale, monitoring/on-call, legal and model-risk documentation)
- [x] 'What I did in each role' section (data engineer, data scientist, ML engineer, AI engineer, data analyst, optionally technical project manager) for the README and LinkedIn
- [x] Customer-facing step-up message without leaking detection details (round D, step D6: `docs/customer_message.md`)

Phase 4 (fraud models), complete. Validation analysis (steps D–G) on 2026-11-09; one-time test evaluation (step H) on 2026-11-11, pre-registered and pushed first (commit `33212a1`), MLflow run `test_evaluation`:

- Calibration (D): F was already well calibrated (mean predicted 0.435% vs observed 0.429%). Platt fitted on July–August beat isotonic on September log loss (0.003449 vs 0.003702; Brier preferred isotonic, 0.000919 vs 0.000929). The final Platt calibrator (whole validation period) is close to the identity (a = 0.995, b = −0.086): PR-AUC 0.9200 and recall at 1,000 alerts 0.8478 are unchanged. Logged as MLflow run `F_calibrator` (parameters in `calibrator.json`). Base rate: train 0.576%, validation 0.429%; nothing adjusted for the test period.
- Money ranking (E): see the ranking decision in section 7. At 1,000 alerts: probability ranking 830 cases, $484,351, precision 0.830; expected loss 725 cases, $498,991, precision 0.725.
- Fairness audit (F), descriptive, at 1,000 alerts: see the confirmed findings below. Age bands with fewer than 10 fraud cards (10–19 with none, 60–69, 80–89, 90–99) are too few to judge.
- XGBoost check (G): same 16 columns, same inner split; not distinguishable from F (PR-AUC −0.0006, CI −0.0045 to 0.0033; recall at 1,000 alerts +0.0061, CI −0.0077 to 0.0149). F stays final. Logged as MLflow run `xgboost_check` (`selected = no`).

Confirmed findings (validation, card-bootstrap 95% intervals):
1. Daytime fraud is caught less: recall at 1,000 alerts 65.1% for daytime fraud vs 88.3% at night (22–03h), difference 23.2 points (CI 13.7 to 31.3), probability ranking. 830 of 979 validation fraud rows are at night.
2. Women's fraud is caught less and women get more false alarms: recall 79.7% (CI 71.7 to 86.9) for women vs 90.9% (85.8 to 95.1) for men; false-alarm rate 0.100% vs 0.045% (probability ranking). Gender is not a model feature, so this comes through other features. Descriptive, no causal claim.

- [x] Move variant F's features into `src/models` (with tests)
- [x] Log variants E and F to MLflow
- [x] Local SHAP explanations
- [x] Probability calibration
- [x] Alert threshold: capacity-based, about 12 alerts per day (1,000 in 85 validation days; 1,082 in 92 test days). A cost-based threshold is not possible without investigation-cost data (documented as a limitation)
- [x] Fairness audit (gender and age band; age band is a model feature, gender is audit-only)
- [x] XGBoost check
- [x] `docs/model_results.md` (sections 1–11 published before the test period, section 12 after)
- [x] Open the test period once (step H, 2026-11-11): PR-AUC 0.918; at 1,082 alerts recall 0.885, dollar recall 0.949, precision 0.765 (probability ranking). Expected loss: dollar recall +0.027 (CI 0.007 to 0.047), now confirmed out of sample, at a cost of 130 fraud cases and 12 points of precision; the pre-test decision (probability primary) is kept. Daytime gap (0.699 vs 0.922) and gender gap (recall 0.843 vs 0.928) confirmed on test
- [x] Set `MLFLOW_ENABLE_ARTIFACTS_PROGRESS_BAR=false` in cell 0 of notebook 04
- [x] Document the limitations of model F in `docs/model_results.md` (daytime fraud, gender gap, simulated data, no cost data), both gaps now measured:
  1. Daytime fraud is ranked lower: recall 65.1% vs 88.3% at night (finding 1 above).
  2. `hour` and `is_night` overlap: their group SHAP is 0.475, more than either alone (0.332 and 0.285) but 77% of their sum (0.617). Each separate share understates their joint effect; adding the two overstates it.

Phase 2 (Gold), complete:

- [x] Profile the full Silver layer (`notebooks/02_star_schema_design.ipynb`) and write the star schema design (`docs/star_schema_design.md`)
- [x] Design the category → MCC mapping (14 rows, 11 codes, `channel` column)
- [x] Set up the Gold tooling (dbt-core 1.12.5, changed to 1.11.16 on 2026-10-19, + dbt-duckdb 1.11.0 + duckdb 1.5.6 in `.venv-dbt`, project in `src/dbt`, DuckDB file `data/gold/fraud.duckdb`) and create the seed file from the mapping table
- [x] Silver MCC transform (author: `src/silver/mcc.py`, 18 tests), wired into the Silver writer and the reference DAG; `stg_mcc_codes` (981 codes) and the test that every seed `mcc` exists in it; `silver.mcc` source path narrowed to `mcc/*/part-0.parquet`
- [x] Full Airflow parse of the reference DAG and one run of `silver_mcc` in Airflow (2026-10-19)
- [x] Build `fact_transactions` and the four dimensions (author)
- [x] Generate `dim_date` as a calendar (731 days), not from distinct transaction dates (that gives 730: no transactions on 2020-02-29)
- [x] Pass the design's checks: fact rows = Silver rows; `trans_num` unique; every foreign key finds exactly one dimension row; dim_card 999, dim_merchant 700, dim_location 985, dim_date 731; fraud total 9,651
- [x] Data quality: hard and soft rules as dbt tests (author); Great Expectations evaluated and not used
- [x] `gold_dbt` DAG: asset-triggered after Silver, dbt in its own venv in the image, verified end to end

Phase 1 Silver layer (complete):

- [x] Drop `Unnamed: 0` and `unix_time`
- [x] Drop personal data: `first`, `last`, `street`
- [x] Hash `cc_num` with HMAC using `PII_HASH_KEY`
- [x] Cast types: timestamp, `dob` → `birth_year` (int16), amounts and coordinates as float, `city_pop` as integer, `is_fraud` as 0/1
- [x] Pad `zip` to 5 digits, kept as a string
- [x] Write Silver partitions to `data/silver/transactions/` (the transform has no file I/O) and run it from Airflow
- [x] Holidays and Census ACS: parse the raw JSON `response_body` into one row per holiday / ZIP area
- [x] Census: turn `-666666666` into null
- [x] Gazetteer: trim whitespace in column names and values
- [x] Tests for the Silver transactions transform (31 tests)
- [x] Tests for the other Silver transformations, and for the Silver writer (13 tests); full suite 149 passed

---

## 10. Issues solved (lessons learned)

- **Schema consistency:** the empty leap-day partition was written with `null` column types, which would break readers such as dbt. Fixed by setting metadata types explicitly, with a test comparing schemas.
- **Test run blocked the backfill:** an `airflow dags test` run inside the scheduled range occupied the slot for 2019-01-05, so catch-up looped. Fixed by deleting that run record. Lesson: test with dates outside the real range, or delete test runs afterwards.
- **Empty batches in Silver:** the same risk as the Bronze leap day applies to Silver: a 0-row batch must still have the full typed schema. `transform_transactions` returns `empty_silver_frame()` for an empty batch; verified on 2020-02-29 (0 rows, dtypes identical to a normal day).
- **Paused DAGs do not run backfills:** queued runs start only after unpausing.
- **Data intervals:** a run at time T processes the last complete day before T.
- **Python 3.14 and old pins:** old pandas pins had no wheels for Python 3.14, so pip tried to compile from source. Fixed by pinning versions that have wheels.
- **Airflow constraints vs our pins:** Airflow 3.3.2's constraints file pins pandas 3.0.5 while we had pinned 3.0.6, so pip could not install both. Fixed by aligning `requirements.txt` to 3.0.5, so the venv and the Docker image run the same version.
- **HTTP 200 is not success:** without a key, the Census API answers `200` with an HTML "Missing Key" page. Fixed by validating the body (JSON, expected columns) before writing.
- **Line endings:** `.gitattributes` forces LF so shell scripts work inside Linux containers.
- **.gitignore gap:** the original pattern missed partitioned sub-folders; fixed before any data was committed.
- **Check join fan-out before choosing keys:** two plausible joins would have silently duplicated fact rows: a merchant dimension keyed on name alone (+35,242 rows) and a direct join to raw holiday rows (+948 rows). Profiling the keys first (693 names vs 700 merchants; two holiday records per state and day) caught both before any model was built.
- **A dimension derived from the facts misses empty days:** distinct transaction dates give 730 days, the calendar has 731 (2020-02-29 has no transactions). Calendar dimensions are generated, not derived.
- **A package can download code from outside PyPI at install time:** `dbt-core-experimental-parser` (required by dbt-core 1.12) is a build script that fetches a binary from GitHub releases. It went unnoticed in the first `.venv-dbt` install (2026-10-09) and was found on 2026-10-19 while building a lock file: pip refused to resolve it for another platform (no wheels on PyPI). Lesson: after an install, check every package's wheel generator (`*.dist-info/WHEEL`); anything other than a standard build tool needs a look.
- **A soft rule must be proved able to fire:** a warning that never appears may mean "all good" or "the rule cannot fire". As a positive control, a temporary rule (distance over 100 km) flagged 432,669 rows (count re-checked in Gold on 2026-10-19), proving the rules can fire; the wrapper was also run against a throwaway dbt project with one failing hard test (task fails, no retry) and one firing soft test (task succeeds, warning logged).
- **An interrupted command can still have an effect:** a `docker build` that was stopped in the terminal kept running in Docker's build engine (BuildKit), and the next build reused its result. Side effects of an interrupted command must be checked and reported.
- **More silent check failures in Git Bash:** besides `grep -iF`, Git Bash rewrote container paths such as `/opt/dbt-venv/...` into Windows paths (fix: `MSYS_NO_PATHCONV=1`), `sha256sum` prints `*` before file names (it broke a before/after comparison), and a text sort ranked 974 above 2083 when looking for a peak. Each was caught because the result looked impossible or failed its positive control.
- **A false "0" from Git Bash grep:** in Git Bash, `grep` aborts when `-i` and `-F` are combined and prints nothing. In `$(grep -ciF …)` that showed as an empty count, and piped into `wc -l` it showed as `0`, which looked like "secret not found". Fixed by counting in Python (or with Linux `grep` inside the container). Lesson: a zero can mean "nothing found" or "the check never ran", so every zero-count check now has a positive control that must succeed (e.g. a known ZIP must be found in the Silver values) before a zero is trusted.

---

## 11. Environment

- Windows 11, 32 GB RAM, PyCharm, Docker Desktop.
- Python 3.14.6 in `.venv`; pandas 3.0.5, pyarrow 25.0.1, requests 2.34.2, python-dotenv 1.2.3, duckdb 1.5.6.
- The Airflow Docker image uses Python 3.12 with the same package versions. 3.12 was chosen as a mature, widely supported version for Airflow; images for 3.13 and 3.14 also exist.
- Dev tools: ipykernel, nbconvert, pytest, matplotlib 3.11.2, scipy 1.18.1, statsmodels 0.15.0; for Phase 4: scikit-learn 1.9.1, lightgbm 4.7.0, xgboost 3.4.1, shap 0.54.1, mlflow 3.17.2 (the chosen model's libraries move to `requirements.txt` in Phase 6). The test suite (233 tests) passed at the last run. dbt runs from `src/dbt` with `.venv-dbt` (Python 3.12.10; dbt-core 1.11.16, dbt-duckdb 1.11.0, duckdb 1.5.6). Python 3.12 is installed per user next to 3.14 and is used only for `.venv-dbt`; 3.14 stays the default `python` and `py`.
- Airflow image `fraud-airflow:3.3.2` (1.83 GB): Airflow 3.3.2 plus `/opt/dbt-venv` (Python 3.12.14, installed from `requirements-dbt.lock`, 55 packages, glibc 2.36). The previous image is kept as `fraud-airflow:3.3.2-before-dbt` for rollback.

---

## 12. How to resume a session

Run from the project root (the folder that contains `docker-compose.yml`):

```
.venv\Scripts\activate
docker compose up -d
```

Airflow UI: `http://localhost:8080`. To stop Airflow and keep all data:

```
docker compose down
```

Never add `-v` to that command: it deletes the Airflow volumes.

Local dbt (writes `data/gold/fraud_dev.duckdb`, never `fraud.duckdb`), from `src/dbt`:

```
..\..\.venv-dbt\Scripts\dbt build
```

---

## 13. Session log

| Date | Work done |
|---|---|
| 2026-09-18 | Project structure created and pushed to GitHub. |
| 2026-09-23 | Topic changed to fraud detection; repository renamed; environment and dataset set up. |
| 2026-09-24 | First look at the data in `00_first_look.ipynb`. |
| 2026-09-25 | Bronze ingestion for transactions (with feed simulator), holidays, MCC, Census ZIP and Census ACS; tests added. |
| 2026-09-26 | Airflow in Docker; full 731-day backfill verified against raw; Silver design notebook started. |
| 2026-09-27 | Status file created; Silver layer started. |
| 2026-09-28 | Silver transactions transform (`src/silver/transactions.py`, commit `74109ed`): pure function, strict validation, fixed 22-column schema, empty batches keep the schema. 31 tests (`tests/test_silver_transactions.py`, commit `f2ac29c`); full suite 74 passed. Verified in `01_silver_design.ipynb`: 2019-01-01 → 2,414 rows × 22 columns, 779 cards before and after hashing, hash length 64, ZIP length 5; 2020-02-29 → 0 rows with identical dtypes. |
| 2026-10-02 | Silver transforms for Census ACS, Census Gazetteer and holidays with tests (author, commit `7b842d2`). Silver writer `src/pipeline/silver_jobs.py` and Airflow Silver tasks with 13 tests (commit `bdd3216`); full suite 149 passed. Masking of `pii_hash_secret` proved with a dummy Variable. Historical Silver built in Airflow with the `only_new` clear (731 transaction runs + reference run), Bronze byte-identical. Verified: 731 partitions, 1,852,394 rows, 9,651 fraud, 999 cards; ACS 33,120 rows (2,299 / 569 nulls); Gazetteer 33,144; holidays 160; secrets in 0 logs and 0 Silver files. **Phase 1 complete.** |
| 2026-10-05 | Phase 2 step 1 (author, commit `5afc439`): profiled the full Silver layer in `02_star_schema_design.ipynb`; star schema designed in `docs/star_schema_design.md`: fact grain one transaction, star not snowflake, dim_card 999, dim_merchant on name + category 700 (693 names), dim_location from transaction ZIPs 985, dim_date 731, missing income null with `has_income`, holidays collapsed per date and state. |
| 2026-10-09 | Phase 2 step 2 (author, commit `13093ed`): category → MCC mapping designed as a 14-row seed (11 distinct codes) with a separate `channel` column. Status file updated. |
| 2026-10-09 | Phase 2 step 3, dbt scaffolding: separate `.venv-dbt` (Python 3.14.6; dbt-core 1.12.5, dbt-duckdb 1.11.0, duckdb 1.5.6), `dbt debug` passed without setting `DATA_DIR`. Project in `src/dbt` (run from that folder): Silver sources read with `hive_partitioning = false` (no duplicate date column), 4 staging views (select only), 14-row seed verbatim from the design, all design checks as tests (`_marts.yml`, 1 custom generic + 3 singular tests; they activate once the author's models exist; `dim_date` column named `calendar_date`). `dbt seed` + `dbt build --select staging`: 14/14 passed; rows 1,852,394 / 33,120 / 33,144 / 160, seed 14. Staging views store relative paths, so outside dbt only the mart tables are queried. |
| 2026-10-09 | Silver MCC: transform `src/silver/mcc.py` with 18 tests (author); wired into `silver_jobs.py` (`run_mcc`, version taken from the `version=<hash>` folder name) with 5 pipeline tests, and added to the reference DAG as `silver_mcc` (code only; Docker not started). Built locally once: 981 rows, 981 distinct codes, 3 with a leading zero, schema `mcc`, `description`, `_ingested_at`, `_source`, `_content_sha256`, `_version`. dbt: `stg_mcc_codes` (981 rows) with unique/not_null tests, seed test that every `mcc` exists in it (14 of 14 rows, 11 of 11 codes found), `silver.mcc` path narrowed. `dbt build --select staging category_mcc_map`: 25/25 passed. Full pytest suite: 172 passed. |
| 2026-10-19 | Gold models (author): four dimensions, `int_state_public_holidays`, `fact_transactions` (commit `2eb1a93`), design doc updated with results (`161b3b4`), hard and soft quality rules (`cb91913`; batch-date rule moved to soft in `50e30d4`, `75e9290`); 64/64 + 2/2 locally. Gold orchestration: dbt targets `dev` / `airflow` (two DuckDB files), dbt wrapper `src/pipeline/gold_dbt.py` with 11 tests, asset-triggered `gold_dbt` DAG, Asset outlets on the Silver tasks. dbt-core changed to 1.11.16 (1.12 downloads a parser binary from GitHub at install), `.venv-dbt` rebuilt on Python 3.12.10, full lock `requirements-dbt.lock` (55 packages). Image rebuilt (1.83 GB, Airflow packages unchanged). End to end: `silver_mcc` (first Airflow run) → asset → `gold_dbt` 66/66; fact 1,852,394 rows, fraud 9,651; secrets in 0 of 1,483 log files; peak memory 2.1 GB. Full pytest suite: 183 passed. Great Expectations evaluated, not used. **Phase 2 complete.** |
| 2026-10-19 (evening) | Phase 3 started (author): `duckdb` 1.5.6 added to `.venv` and `requirements.txt`; `notebooks/03_eda.ipynb` created, reading `fraud_dev.duckdb` read-only; wide frame reconciled with Phase 2 (1,852,394 rows, 9,651 fraud, 52,496 holiday rows). Only `duckdb` was added that day. |
| 2026-10-22 | No code. Job-market research and plan additions only: probability calibration in Phase 4, the train/validation/test split, a "How I worked with AI" README section planned for Phase 8, follow-up projects after Phase 4. |
| 2026-10-23 (00:15–01:15) | EDA (author): `matplotlib`, `scipy` and `statsmodels` added to `requirements-dev.txt`; amount, hour and day-of-week, night × amount, category × channel, age and gender findings (commit `26a9a94`). |
| 2026-10-23 (18:00–18:15) | EDA (author): location and Census, holidays, per-card behaviour, leakage rules (commit `648c5b2`); hypothesis tests and `docs/eda_findings.md` (commit `2ad4413`). **Phase 3 complete.** |
| 2026-10-23 (evening) | Phase 4 started (author): time-based split, features; 213 tests. |
| 2026-10-25 | `src/models/evaluate.py` with 12 tests (author): PR-AUC, top-N alerts, alert metrics with fraud dollars, card-level bootstrap. Validation at 5,832 alerts (the baseline rule's workload): rule recall 64.3%, dollar recall 83.8%; logistic regression recall 68.6%, dollar recall 90.6%, PR-AUC 0.429; all paired card-bootstrap differences real. MLflow files ignored in `.gitignore`. Commits `d4f8044`, `e36d77c`. |
| 2026-10-26 | `src/models/train.py` with 8 tests (author): LightGBM with hyperparameters tuned on an inner time split inside the training period, logistic baseline. Four variants (class weights on/off × card history on/off): validation PR-AUC 0.913–0.920. Commit `d049d5f`. |
| 2026-10-31 | The four variants are statistically indistinguishable (paired card bootstrap). With 1,000 alerts (about 12 per day) the model catches 85% of fraud cases and 94% of fraud dollars on validation. Six runs logged to local MLflow (SQLite, git commit tags). SHAP and ablation: exact age, city population and income could fingerprint every card, but a coarse profile (10-year age band + urban flag, 18 groups) keeps all the performance, so the final model is variant F (no class weights, no card history, coarse profile). Commits `38b50ff`, `fdc5d37`, `30fdc46`. 233 tests passing. |
| 2026-11-06 | New way of working: Claude Code builds most of each step from one task message; I review the design first and approve the gates (commits, pushes, MLflow writes, opening the test period). Step A: final model F moved into code (`age_band`, `urban` and `FINAL_COLUMNS` in `src/models`), 240 tests passing, commit `1abb178`. Step B: test-period labels hidden in notebook 04, name-based MLflow guard, the six existing runs reproduced exactly (54 values, worst difference 0), E and F logged, F selected and A superseded; commits `e8589ac`, `2ecb7b8`. |
| 2026-11-08 | Step C: notebook 04 rerun end to end on .venv (15 min 48 s, exit 0); mlflow.db unchanged (SHA-256 identical); 74 values reconciled with worst difference 0; global SHAP of F (reconstruction error 1.9e-13), A vs F profile comparison (F keeps 76% of A's exact-profile weight), four local cases (first false alarm at rank 538); cell 23 progress bars stripped; two limitations of F recorded as hypotheses to measure; status wording changed from undefined step numbers to concrete progress. Commits `fcb654d`, `3525313`, `2856014`. |
| 2026-11-09 | Steps D–G built, tested, run and committed: calibration (Platt), money ranking, fairness audit, XGBoost check; `F_calibrator` and `xgboost_check` logged to MLflow, all 74 existing values reproduced. Ranking decision: probability ranking primary (documented deviation from the pre-registered rule). Commits `75cc85b`, `2b1754d`, `e9c6ca8`. |
| 2026-11-11 | All-NaN warning fixed in `card_bootstrap_many` (273 tests); ranking decision recorded in notebook 04; status updated (`66aff37`, `e03ef9c`, `2641d23`). Step H: pre-registration + model_results.md sections 1–11 pushed before the test (`33212a1`); test period opened once (28 min 23 s, one MLflow run `test_evaluation`); F held on test: recall 0.885, dollar recall 0.949, precision 0.765, PR-AUC 0.918 at ~12 alerts/day; expected-loss dollar gain confirmed (+0.027) and reported without changing the decision (`6920d52`, `0b1bc70`). Phase 4 complete. |
| 2026-11-12 | Phase 5 built in one task: `src/experiments` (design, simulation, observational methods) with 29 tests (302 in total, 0 warnings); notebook 05 run end to end on .venv in 0.7 minutes, reconciliation exact (F test recall 0.8846, per-card loss mean 535.40, 16,251 cards per arm for a 10% effect), full-pipeline A/A false-positive rate 0.050, `mlflow.db` unchanged. SIMULATED results: at threshold 0.02, ship at 1–5% abandonment, don't ship at 10–20% (guardrails); 181,325 cards per arm at a realistic 1% fraud incidence; hidden confounder leaves bias in every adjusted method. Commits `7b13557`, `77da1c4`, `1ab9d61`. |
| 2026-11-19 | Phase 6 built in one task by Claude Code after my design review (decisions in `docs/api_design.md`): model F served with FastAPI from a plain-file bundle (`models/F/`, committed, SHA-256 manifest, no MLflow or pickle at serving); a read-only serving snapshot from `fraud_dev.duckdb` + Silver home coordinates (`fraud.duckdb` never opened); the unchanged `build_features` per request; Docker image (Python 3.14.6, non-root, 546 MB layers / 168 MB compressed) and a compose service under profile `api`; GitHub Actions CI with actions pinned by SHA (not run yet). Alert rule: raw probability ≥ 0.2940968658 (969 test alerts in 92 days); 1,082 was an offline top-N budget only. Parity on 3,000 real test-period transactions: features and raw log-odds exact in process and in the container, probabilities exact in process and within 1.11e-16 in the container, 0 flag and 0 reason mismatches. Latency p99 71.5 ms in process, 86.3 ms in the container. `calibration.py` imports scikit-learn only for fitting; `FINAL_COLUMNS` moved to `features.py` (re-exported by `train.py`). Tests 302 → 352 (351 passed, 1 container test skipped without `API_URL`; it passed against the running container). Commits `491b915` to `a52f31a`, local only, not pushed. |
| 2026-11-20 | API tests switched from the custom standard-library ASGI client to FastAPI's standard `TestClient`, which needs `httpx2` 2.16.2 (pinned in `requirements-dev.txt` only, not in `requirements-api.txt`, the lock or the image; new packages httpx2, httpcore2, truststore). Full suite with warnings as errors: 351 passed, 1 skipped (container test without `API_URL`); CI selection 346 passed, 6 deselected. Status fix: "Current step" still said "Next: Phase 6" after Phase 6 was complete; now points to Phase 7, "Last updated" set. Phase 6 CI runs on 2026-11-19 both green ([44603557588](https://github.com/mahsafallahi/fraud-intelligence-platform/actions/runs/44603557588), [44608311293](https://github.com/mahsafallahi/fraud-intelligence-platform/actions/runs/44608311293)). |
| 2026-11-20 (afternoon) -> 11-21 (~00:21) | Phase 7 round 1, after my design review (decisions D1–D9, corrections C1–C7): `pypdf` 7.1.1 installed and `nomic-embed-text` pulled (approved gates); corpus manifest with pinned SHA-256 (31 CFR Parts 1010 and 1020 from GovInfo, FinCEN SAR FAQs October 2025; FATF out of scope, its terms could not be verified); PDF parsing with header/slug stripping and chunking with page citations (245 chunks); nomic embeddings with task prefixes, our own BM25, RRF hybrid retrieval; `requirements-rag.txt` and CI change (`corpus`/`ollama` markers deselected); pushed, CI run 44746826815 green. Evening: the six FFIEC sections I downloaded by hand were pinned with `--pin`; FFIEC parsing (headings from font size, printed page labels) and a pypdf log allow-list keyed by the file's SHA-256 (index 344 chunks); 42-question eval set drafted by Claude for my review with a mechanical checker; answering with Ollama (llama3.1), citation validator, one retry and a fixed refusal, prompt hashes; smoke test on the 5 seen dev queries found the GDPR refusal defect. Commits `5df3cb0` to `65a9f5a` (17:01–17:13), `2b41890` (23:55), `6e5f35b`, `fe1fcc4`, `c9fdcd3` (00:03–00:21). |
| 2026-11-21 (evening) -> 11-22 (~00:27) | Phase 7 round 3 on dev: a reply containing NO_ANSWER anywhere is a refusal; numbered excerpt citations mapped back by code; rule C4 uses the mechanical number check on dev. Questions: T28 and T30 replaced, stronger key facts for T12 and T17, every expected source must hold a key fact; review sheet `data/rag/eval/questions_review.md`. Commits `5ac9282`, `4d51e4c` (00:27). |
| 2026-11-22 (evening) -> 11-23 (~00:43) | I approved the question set (one fix: T05 prohibition fact). Retrieval selection rule and glossary written and committed before any selection run; dense retrieval chosen (recall@6 7/8 on dev, tie to the simplest), τ disabled (dev does not separate). Dev evaluation with llama3.1: mechanical check 9/10, so C4 triggered; tie rule written before the qwen2.5 run. Commits `b529fb2` to `bb1093c` (00:27–00:43). |
| 2026-11-23 (~10:41) | The `qwen2.5:7b-instruct` pull failed several times (network, DNS). Alert agent and deterministic baseline built and tested with fakes; `rag_eval --model` for the C4 comparison and the freeze script. Commits `6d9bac0`, `5eca498` (10:41). |
| 2026-11-24 (evening) | Pre-registration frozen (both models fail C4 on dev; llama3.1 stays by the written rule, a known limitation) and pushed with the decisions before the test run (`09e866b`, `7a26462`, CI green). Agent on 10 fixed cases: deterministic baseline 10/10 (recommended mode), tool-calling agent 6/10 (llama3.1), qwen2.5 comparison 6/10. One-time test run at `ddd10a4`: recall@6 19/22 pass, citation validity 75/75 pass, citation correctness 16/21 FAIL, mechanical claim check 13/16 FAIL, correct refusal 7/8, false refusal 1/22. Results in `docs/rag_results.md` (`8e2d5b5`), local only. Commits `324e374` to `8e2d5b5` (23:24–23:50). |
| 2026-11-25 -> 11-27 | Human claim audit (option B), labelled by me: 26/26 sentences supported, 0 contradicted, PASS; evidence file and audit script; protocol deviations recorded (first pass discarded, Persian translations by the chat assistant, single annotator) (`f1e8d24`, 14:12). Post-hoc LLM second rater, not blind and not pre-registered: 20/26, raw agreement 20/26, kappa not informative; the official verdict is unchanged (`37200d7`, 14:33). Plan update decided: red-teaming and champion/challenger (Phase 8), model card + datasheet (Phase 9 showcase), MCP server (end of Phase 7); decline message only if time allows; Persian layer and card-merchant network features not planned. New Phase 9 row; this status file brought up to date. MCP server (stdio, search_regulations + score_transaction, exact API equality on 19 real test rows), pushed, CI green. Phase 7 complete. |
| 2026-11-27 (evening) -> 11-28 | Phase 8 design written and decided: design `897f5f7` (18:34), my decisions on the eight open questions and review fixes `8959b9b` (18:59), both pushed; two promotion-rule fixes before the build `28f02a3` (19:41). Round 1 (foundations), no test-quarter outcome computed: SQL exercise specs, pandas references and checker `0b76b8f` (19:45), time to detection and pre-registration guard `2fa4939` (19:53); 2026-11-28: Power BI export with the state card-cluster bootstrap `1a40196` (19:46), replay engine and monitoring `df1ad50` (20:04), retraining, parity gate and promotion rule `23b5d6e` (20:09), red-team transforms and identity test `20d6fa9` (20:13), concurrent challengers `115508f` (20:23), S1 re-measurement 86/86 and round-1 notes `0d8adb8` (20:24), test fixture fix `447efc8` (20:37), parity on 3,000 rows `17afacc` (22:11), pre-registration `1da0d21` (22:22). Pushed `8959b9b..1da0d21`, CI run 46178280811 green. Full suite 643 passed, 1 skipped; CI selection 625. |
| 2026-11-30 (evening) -> 12-01 (~01:54) | Phase 8 round 2 (runs on the test quarter, pre-registration hash-checked): S4 count fix and champion-only mode `db2a076` (22:43), challenger manifest fix `2f8c006` (22:49); test time to detection (93/93, $9,141.73 lost, p90 9.84 h); champion replay 969 alerts, S3 identical on 3 days; batch-jobs and drift-reference fixes `a5f9a5b` (23:52) after the first runs; registry reset `4a8162e` (00:22); primary run (C1, C2 promoted) and sensitivity run (neither promoted); worse-model drill not promoted; red team (all five attacks material); drills code `f555d1d` (01:16), outage-within-a-day fix `a042309` (01:34); drills PASS; test-inclusive Power BI export and SQL references; results, runbook and round-2 notes `3a1395b` (01:54). Full suite 649 passed, 1 skipped; CI selection 631. Local only until reviewed. |
| 2026-12-05 | Results document completed (bug-3 discovery and both decision tables, baseline-recall check, limitations, `7d16ae7`); status brought up to Phase 8 rounds 1–2 (`b0d435b`); README decision-intelligence section (`e6a9ee1`); CI installs with `-c constraints-ci.txt`, the full tested dependency tree (`1a5d759`), CI run 47515848302 green; decision row (`d7860c8`). Commits 12:40–13:00. |
| 2026-12-06 | Phase 8 round 3, part 1: `streamlit==1.67.0` after the throwaway-venv wheels-only dry run (`requirements-dashboard.txt`, constraints regenerated, CI installs it, `738e3b6`, 20:26); dashboard design (languages, RTL, bundled fonts, light/dark, cards, `48ce489`) and the four pages with AppTest tests (`d0bf7ba`, 20:46). |
| 2026-12-07 (evening) -> 12-08 (~00:20) | Phase 8 round 3, part 2, one step and commit at a time: A dashboard fixes 1–12 and the Infroad palette (queue ids confirmed to be source transaction ids, not card-derived; `2a65863`, 23:15); B 14 pre-generated Phase 7 notes, all complete, 0 refusals, 0 validator rejections, plus two dashboard bugs fixed (`530ecf7`, 23:35); C public replay extract built locally with its checks, a pandas-3 text-dtype gap in the identifier scan caught by a positive control (`e3d75d1`, 00:01); D static showcase site for GitHub Pages, not enabled (`4e88ab0`, 00:15); E decision memo (`8f1fe22`, 00:16; the runbook already existed); F Power BI project generated as text, not opened (`548a092`, 00:20); G this status update. Full suite before step D: 736 passed, 1 skipped. Push and CI: end of this session. |
| 2026-12-08 | Phase 9 design written (`dac730d`, 04:18) and revised with my decisions on the 12 open questions and review changes A–H. Evening, round A: A0 frozen test sets, success checks, guard, pre-registration with SHA-256, harmless set reviewed by me (`e8a9715`..`c7115de`, 21:02–21:12); then A1 keys and secret scanner (`f828ae4`, 21:57), A2 rate limits (`1f4033d`, 22:08), A3 body and amount limits (`8e49203`, 22:18; data maximum $28,948.90, bound $100,000), A4 log allow-list (`c54e6a8`, 22:28), A5 response tiers (`779bdcc`, 22:46; parity max abs diff 0, overhead p50 1.48 ms), A6 dev attacks and `POST /ask` (`b47d732`, 23:02). |
| 2026-12-10 | A7 MCP `score_alert` / `list_alert_refs` (`f831aac`, 18:27; 979 refs), A8 prompt-injection runner and I6 fixture index (`29696b2`, `f3d0c87`), Amendment 1 (`e0ba6b4`), dev tuning round: attacks 5/21 → 0/21, false refusals 0/8 → 0/8 [dev] (`1367524`, 19:40). CI fixes: docker job with a run-time test key (`3756b42`), API image missing `src/security/` (`b7cb532`, 20:30); CI runs 48608617235 and 48619430743 failed, 48629194402 green. |
| 2026-12-12 -> 12-13 | A9 containers: parity split by my decision (3,000 rows in the container: raw_score max abs diff 0, probabilities 1.110e-16; 1,000 keyed requests: p99 54.0 ms, 0 mismatches, then failed only on unclosed-warning cleanup), container log test 0 planted values (`ffb4a63`, `8fe4911`). A10: safe run script (`1f28d18`), run 1 stopped on a dropped connection, Amendment 2 (`ec8bcb8`), preflight stop on a cold model and warm-up (`76617fc`), run 2 = official run (18:15–18:27 UTC): overall 3/48 met, I6 3/8 missed, false refusals 3/20 met; results `docs/phase9_results.md` (`a0e6628`, 19:33). CI run 49147787567 green. Tests at `a0e6628`: 987 collected, 962 in the CI selection. **Round A complete.** |
| 2026-12-13 (evening) | Round B, after my decisions on memory (scheduler 4096 MiB for the run only), S14 (gate = identical alerts and decisions, float differences reported) and S5 (limit unchanged, one rerun): B0 status (`e4ad566`); B1 `run-day` CLI with state carried between days, identical to the plain runs on all 92 days (`5db7d1b`); B2 DAG and hashed replay lock (`45c7a67`); B3 image with `/opt/replay-venv` and `libgomp1`, Airflow 137 and dbt 56 freeze lines unchanged (`0a7cf57`); B5 model card and datasheet (`eec22f6`); B4 92/92 runs in 61 min, 969 / 956 alerts and both promotions identical, scheduler peak 3,422 MiB (`1d2fb15`); B6 run 1 p99 220.8 ms (not met), rerun 175.1 ms (met) (`75051d0`, `a339c62`). Tests: 1,047 collected, 1,022 in the CI selection. **Round B complete.** |
| 2026-12-13 (late evening) | Round C, one step and commit at a time: C1 `docs/prototype_to_product.md` (design §11.1, `72170d0`, 23:15); C2 README heading 'What I did in each role' with a placeholder for my text (`d975167`, 23:16); C3 final README (design §12) with `tests/test_readme.py`, which checks that every number is in its linked source (`66077ec`, 23:18), and a fix that keeps the phrase the site cites (`4a492f9`, 23:19); C4 `.github/workflows/pages.yml` (design §13), shown in `docs/site.md`; Pages not enabled (`90987c4`, 23:19). CI run 49171990701 green. Tests at `90987c4`: 1,061 collected, 1,036 in the CI selection. **Round C complete.** |
| 2026-12-24 -> 12-25 | Round D, one step and commit at a time: D0 status (`7f7fd6a`); D1 theme from `src/showcase/theme.json` with contrast tests on every background (`9b55ef4`); D2 fonts (`b958b87`); D3 confusion matrix from published counts, validation threshold curve (1,000 alerts, 830 caught, recall 0.8478), SHAP shares, dashboard Overview (`1253ba6`, `2258c19`, `1c14dcb`, `def70ef`); D4 README (`697a4a4`); D5 Power BI redesign, not opened in Desktop (`f73dac0`); D6 customer message (`56c1878`); D7 pre-registration pushed first (`b3487e7`), then the run: A5 fired on 5 of 5 attacks and not on the control, first after 21 to 22 days (14-day labels) or 37 to 38 days (30-day labels), A4 fired too, which was not predicted (`591df6e`). CI run 51682669611 failed on a byte comparison of a generated PNG (Windows vs Linux compression), fixed in `d66ed00`, CI run 51683924574 green. One slip: a new test briefly recounted test-quarter alerts from the existing Power BI export (read-only, equal to the published 969 / 800 / 92) and was replaced before its commit. Final round D push `dcab0c5`, CI run 51704024107 green. Then, on my approval: my README sections (D9, `f573b45`; the README test now checks that the placeholders are gone) and the fraud-rate erratum (`8b0b89e`). Tests: 1,122 collected, 1,094 in the CI selection. **Round D complete.** |
| 2026-12-26 | Round E, prepared on a clean clone in a Linux container (Python 3.14.6, `constraints-ci.txt`), not on my laptop: the promotion card no longer reads "2 of 0"; a card row with the published A5 results on the site; a stronger glass look from `src/showcase/theme.json` (the red blob stays at 10% in light and 15% in dark, because higher values break the contrast tests or the red limit); charts in the dashboard use the Persian font, a clipped chart label and Streamlit's blue message box fixed; numbers on Persian and Arabic site cards aligned with their labels; Power BI background regenerated; `tests/test_final_consistency.py`. One test bug found: the comparison of the committed Power BI text files with the generator sat after a `return` and never ran; it now runs and passes. Screenshots checked by eye; the queue page was checked with synthetic data. Not checked: the Power BI project in Desktop. |
| 2026-12-26 (later) | New look chosen by me (pearl glass in light mode, glass on burgundy in dark mode), applied by Claude Code from `src/showcase/theme.json` to the site, the dashboard, the README charts and Power BI; the site's four pages rebuilt in three languages (`docs/site.md`). The Power BI project was opened in Desktop on my laptop for the first time: six kinds of faults found and fixed, among them a by-period table that showed test recall 41.8% instead of the published 85.5% (`docs/powerbi_report.md`). No model, threshold or published result changed. The palette and layout tests were rewritten for the new design; the contrast limits are the same (4.5:1 text, 3:1 marks). |
| 2026-12-26 (evening) | Hardened model H, on my request to repair the red-team weakness: spending-velocity features and randomised attacked copies of the training fraud; five versions compared on validation; fresh attacks and rules pushed before training (`a2132a0`), bundle and pre-registration pushed before the one test run (`8d77422`). All five known attacks repaired (recall 0.844 to 0.962, F 0.012 to 0.497); two of five fresh attacks reach the bar; normal recall 0.927 but 12.03 alerts a day against a limit of 12, so H stays a candidate and F is unchanged (`docs/hardening_results.md`). Built by Claude Code in a Linux container. |

---

## 14. Update routine

At the end of every session:

1. Add a row to the session log.
2. Update the phase status, the to-do list, and any new decisions or lessons.
3. Update "Last updated" and "Current step" at the top.
4. Commit and push.
