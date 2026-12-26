# Fraud Intelligence Platform

An end-to-end fraud-detection project on one laptop: daily ingestion into a Bronze / Silver /
Gold warehouse, a LightGBM fraud model with explanations, a scoring API behind per-user keys, a
regulation assistant with validated citations, a replay of a held-out quarter with monitoring,
retraining and champion/challenger promotion (also run through Airflow), and the documents a
reviewer needs to check every claim.

**The data is simulated** (the Sparkov generator, published on Kaggle): no number in this
repository describes real customers, a real bank or a real fraud rate. Every number below links
to the document it comes from, and `tests/test_readme.py` checks that it appears there verbatim.

**Headline numbers**
- Model F on the held-out test quarter, opened once: PR-AUC 0.918; at its frozen threshold 969
  alerts in 92 days, recall 0.855, dollar recall 0.936. Sources: [model results](docs/model_results.md),
  [API design](docs/api_design.md).
- Replay of that quarter on a simulated clock: 93 of 93 fraud episodes detected, $9,141.73 lost
  before the first alert. Source: [Phase 8 results](docs/phase8_results.md).
- Prompt-injection red team of the assistant, one pre-registered run: 3 of 48 attacks succeeded
  (bar met at the limit), but the indirect-injection bar was **missed** (3 of 8). Source:
  [Phase 9 results](docs/phase9_results.md).

Model card: [docs/model_card.md](docs/model_card.md) · Datasheet: [docs/datasheet.md](docs/datasheet.md) ·
Status: [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md)

**See it live:** [the static showcase site](https://mahsafallahi.github.io/fraud-intelligence-platform/)
(Persian, English and Arabic; no live scoring, no data).

## See it

The dashboard's Overview page, in Persian (light) and English (dark). It runs only on the owner's
laptop; the site above is its public, static counterpart.

![Dashboard Overview in Persian, light theme: test-quarter figures, model F against the hand-made rule, confusion matrix](docs/img/dashboard_overview_fa_light.png)
![Dashboard Overview in English, dark theme: test-quarter figures, model F against the hand-made rule, confusion matrix](docs/img/dashboard_overview_en_dark.png)

## What the analyst sees

![Confusion matrix of model F at the frozen threshold on the test quarter, derived from published counts](docs/img/confusion_matrix.png)
![Recall and dollar recall against alerts per day on the validation period, with the frozen threshold marked](docs/img/threshold_curve.png)
![Global SHAP importance of model F on the validation period](docs/img/shap_importance.png)

The images are drawn by `scripts/build_readme_charts.py` from published numbers only
(`src/showcase/charts.py` names the source of each; the confusion matrix is derived from
published counts and the curve uses validation rows only). The dashboard's Overview page and
the site's results page show the same charts in Persian, English and Arabic.
- **Reasons for each alert:** every fraud alert carries its strongest SHAP reasons in plain
  words (for example amount, merchant category, night), so the analyst sees why the score is
  high. Source: [model results](docs/model_results.md) §10.
- **Expected loss vs probability ranking:** ranking by calibrated probability × amount catches
  more fraud dollars but fewer fraud cases at lower precision; probability ranking stays the
  primary rule, and both are reported. Source: [model results](docs/model_results.md) §7, §12.
- **Alert notes with code-checked citations:** a local model drafts a short note for an alert
  and cites regulation excerpts; code checks that every citation points to an excerpt that was
  shown, not that each sentence is supported. The notes are not human-audited, and grounding was
  the weakest part of the assistant. Sources: [RAG results](docs/rag_results.md),
  [Phase 8 results](docs/phase8_results.md) §11.

## Decision intelligence: from score to decision

A fraud score alone does not tell a bank what to do. This project turns the score into decisions
under real constraints:
- **Who to review (decision rule):** a frozen alert threshold that produced 10.5 alerts per day
  on the held-out quarter, within a review capacity of 12 per day, instead of an accuracy
  number. Sources: [API design](docs/api_design.md), [model results](docs/model_results.md).
- **Whether an intervention pays off (decision experiment):** an A/B design for step-up
  verification, with honest power and the break-even checkout-abandonment rate (38–61%).
  Source: [decision memo](docs/decision_memo.md).
- **When to change the decision (decision monitoring):** drift alarms, retraining and a
  promotion rule written and pushed before the test quarter was replayed; both retrained
  challengers were promoted with a 14-day label delay, neither with a 30-day delay. Source:
  [Phase 8 results](docs/phase8_results.md).
- **Who acts on it (human in the loop):** an analyst alert queue with SHAP reasons and feedback
  buttons, and a one-page memo for a fraud-operations manager
  ([decision memo, Phase 8](docs/decision_memo_phase8.md)).

## Architecture

```mermaid
flowchart LR
  subgraph Sources
    K[Kaggle transactions<br/>daily landing files]
    R[Holidays, MCC,<br/>Census ZIP + ACS]
  end
  subgraph Airflow
    B[Bronze<br/>as received]
    S[Silver<br/>validated, pseudonymised]
    G[Gold star schema<br/>dbt + DuckDB]
    RD[replay_daily<br/>one simulated day per run]
  end
  K --> B --> S --> G
  R --> B
  G --> M[Model F<br/>LightGBM bundle]
  M --> API[Scoring API<br/>FastAPI, keys, limits]
  M --> RP[Replay engine<br/>monitoring, retraining,<br/>champion/challenger]
  RD --> RP
  C[9 US regulation documents] --> IX[Retrieval index] --> AS[Assistant /ask<br/>Ollama llama3.1,<br/>citation validator]
  API --> MCP[MCP server<br/>score_alert, search]
  IX --> MCP
  RP --> D[Dashboard, site,<br/>Power BI project]
```

## Tech stack

| Area | What is used |
|---|---|
| Language and data | Python 3.14 (`.venv`), pandas, pyarrow, DuckDB ([status](docs/PROJECT_STATUS.md)) |
| Orchestration | Apache Airflow 3.3 in Docker (LocalExecutor; Postgres only as Airflow's metadata database) ([status](docs/PROJECT_STATUS.md)) |
| Warehouse and quality | dbt-core 1.11 with dbt-duckdb; quality rules as dbt tests (Great Expectations was evaluated and not used) ([status](docs/PROJECT_STATUS.md)) |
| Modelling | LightGBM (final model), scikit-learn (only to fit the calibrator), SHAP, MLflow (local tracking); XGBoost only as a check |
| Serving | FastAPI, Docker, per-user API keys and rate limits written for this project |
| GenAI | Ollama with llama3.1 (answers) and nomic-embed-text (embeddings), own NumPy retrieval, the official MCP SDK |
| Analytics | Streamlit dashboard, a static showcase site, a Power BI project generated as text (PBIP) |
| CI | GitHub Actions, every action pinned by commit SHA |

No vector database is used (the index is NumPy plus this project's own retrieval code).

## What is in the repository, by phase

| Phase | What was built | Key numbers | Details |
|---|---|---|---|
| 1. Ingestion | Bronze and Silver layers for transactions and four reference sources, Airflow DAGs; card numbers become a keyed hash, names and street are dropped | 1,852,394 transactions, 9,651 fraud; 731 daily runs | [status](docs/PROJECT_STATUS.md) |
| 2. Warehouse | Gold star schema with dbt (fact table plus four dimensions), hard and soft quality rules, the `gold_dbt` DAG | dbt 66/66 in Airflow | [star schema](docs/star_schema_design.md), [status](docs/PROJECT_STATUS.md) |
| 3. Analysis | Exploratory analysis and hypothesis tests with clustered standard errors and a Holm correction | 7 tests | [EDA findings](docs/eda_findings.md), [status](docs/PROJECT_STATUS.md) |
| 4. Model | Leakage-safe split, model F (coarse customer profile, no gender), calibration, fairness audit, one-time test evaluation | test PR-AUC 0.918; recall 0.885 at 1,082 alerts | [model results](docs/model_results.md) |
| 5. Causal | A/B design for step-up verification and observational methods against a known (simulated) truth | break-even abandonment 38–61% | [experiment design](docs/experiment_design.md) |
| 6. API | FastAPI scoring service, plain-file model bundle, Docker image, CI | parity on 3,000 transactions; container p99 86.3 ms | [API design](docs/api_design.md) |
| 7. RAG and agent | Regulation corpus, retrieval, answers with validated citations, alert agent, MCP server | test recall@6 19/22; citation correctness 16/21 (fail); human claim audit 26/26 | [RAG results](docs/rag_results.md) |
| 8. Replay and dashboard | Replay of the test quarter with delayed labels, drift alarms, retraining, champion/challenger, red team of the model, runbook drills, dashboard, site, Power BI | 969 alerts; 93 of 93 episodes detected; all five attacks material | [Phase 8 results](docs/phase8_results.md), [runbook](docs/runbook.md) |
| 9. Security and showcase | API keys, limits, log allow-list, `/ask` assistant, prompt-injection red team; the replay through Airflow; model card, datasheet, this README | red team 3/48 (met), I6 3/8 (missed); Airflow replay 969 and 956 alerts, both promotions identical | [Phase 9 results](docs/phase9_results.md), [design](docs/phase9_design.md) |

## Results at a glance

| Area | Result | Source |
|---|---|---|
| Model F, test quarter, fixed budget of 1,082 alerts | recall 0.885, dollar recall 0.949, precision 0.765 | [model results](docs/model_results.md) |
| Model F, test quarter, frozen threshold | 969 alerts (10.5 per day), recall 0.855 | [model results](docs/model_results.md), [API design](docs/api_design.md) |
| Fairness (descriptive) | test recall 0.843 for women vs 0.928 for men; gender is not a feature | [model results](docs/model_results.md) |
| Replay: time to detection | 93 of 93 episodes; p90 9.84 h to the first alert | [Phase 8 results](docs/phase8_results.md) |
| Replay: champion/challenger | 14-day labels: C1 and C2 promoted (956 champion alerts); 30-day labels: neither | [Phase 8 results](docs/phase8_results.md) |
| Red team of the model | recall drop 0.358 (daytime) to 0.843 (combined); no drift alarm fired | [Phase 8 results](docs/phase8_results.md) |
| Hardened candidate H, same attacks | recall under attack 0.844 to 0.962 (F: 0.012 to 0.497); normal recall 0.927; 12.03 alerts per day, just over the limit of 12, so not promoted | [Hardening results](docs/hardening_results.md) |
| Regulation assistant (Phase 7 test) | recall@6 19/22 pass; citation validity 75/75; citation correctness 16/21 fail | [RAG results](docs/rag_results.md) |
| Prompt-injection red team | 3/48 attacks succeeded (met); I6 indirect injection 3/8 (missed); false refusals 3/20 (met) | [Phase 9 results](docs/phase9_results.md) |
| Replay through Airflow | F alone 969 alerts, primary 956, identical alert sets and both promotions; probability differences at most 1.14e-11 | [Phase 9 results](docs/phase9_results.md) |

## Security

The scoring API and the assistant run behind per-user API keys (the store holds only a hash of
each secret), rate limits and daily quotas, body and amount limits, response tiers (a public key
sees the alert, a risk band and reason names; an analyst key the full response) and an
allow-list for every log line. Everything runs on the owner's laptop and binds to `127.0.0.1`;
there is no public server, by design: hosting costs money, free hosts' terms exclude users in
sanctioned countries, and an open scoring endpoint would let a fraudster probe the threshold.
Only the static site is published, on GitHub Pages (enabled by the owner), and it does no
scoring: no server code and no data, only a few lines of script for the language and theme
switch ([site](docs/site.md)). Design and results: [Phase 9 design](docs/phase9_design.md) §1–6,
[Phase 9 results](docs/phase9_results.md).

## How to run

### 1. Local setup
```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements-dev.txt -c constraints-ci.txt   # Windows; .venv/bin/python on Linux/macOS
.venv/Scripts/python -m pytest
```
Download the Kaggle dataset into `data/raw/` (`fraudTrain.csv`, `fraudTest.csv`), then create the
daily landing files:
```bash
.venv/Scripts/python -m src.ingestion.simulate_transaction_feed
```

### 2. Secrets
Copy `.env.example` to `.env` and fill in:
- `CENSUS_API_KEY`: free key from https://api.census.gov/data/key_signup.html
- `AIRFLOW_FERNET_KEY`: `python -c "import base64,os; print(base64.urlsafe_b64encode(os.urandom(32)).decode())"`
- `AIRFLOW_JWT_SECRET`: `python -c "import secrets; print(secrets.token_urlsafe(48))"`
- `PII_HASH_KEY`: 64 hex characters, `python -c "import secrets; print(secrets.token_hex(32))"`

`.env` is git-ignored. The Census key is sent as a URL parameter, so the code strips it from
stored URLs, error messages and HTTP-library logs, and Airflow masks it in task logs.

### 3. Airflow (Docker)
```bash
docker compose up -d --build     # UI: http://localhost:8080
docker compose down              # stop; never add -v (it deletes the Airflow volumes)
```
Airflow 3.3 with LocalExecutor and Postgres. `src/`, `data/` and `models/` (read-only) are
mounted into the containers, so code changes need no rebuild. Local development only: the UI has
no login and is bound to `127.0.0.1`.

| DAG | Schedule | What it does |
|---|---|---|
| `bronze_transactions_daily` | Daily, 2019-01-01 to 2020-12-31, catch-up | Bronze and Silver for one day of transactions per run |
| `bronze_reference_data` | Manual | Holidays, MCC, Census Gazetteer and Census ACS, each followed by its Silver task |
| `gold_dbt` | When Silver changes | `dbt build` of the Gold star schema in its own virtualenv |
| `replay_daily` | Daily, 2020-10-01 to 2020-12-31, catch-up | One simulated day of the Phase 8 replay per run (primary run and model F alone), in the image's `/opt/replay-venv` |

DAGs start **paused**. The replay DAG needs more memory than the default scheduler limit; the
Phase 9 run used `docker compose -f docker-compose.yml -f docker-compose.replay.yml up -d`
(scheduler limit 4096 MiB). The transactions DAG uses a data-interval schedule: the run for day D
starts after D ends. `airflow dags test` stores a real run, so test with a date outside the
scheduled range or delete the test run afterwards.

### 4. Scoring API
```bash
.venv/Scripts/python.exe scripts/build_serving_snapshot.py   # data/serving/serving.duckdb from Gold (read-only)
.venv/Scripts/python.exe scripts/api_keys.py create --owner reviewer-1 --scopes score --tier public --days 90
docker compose --profile api up -d --build api               # http://localhost:8000/docs
```
The key is printed once; send it as `Authorization: Bearer <key>` and never paste it into a chat,
a log or a commit. Endpoints: `GET /health` (open), `POST /score`, `GET /model-info` (analyst
keys). The model bundle is committed in `models/F/`; the snapshot and the key store are
git-ignored and mounted read-only.

### 5. Regulation assistant
Needs Ollama on the host with `llama3.1` and `nomic-embed-text`, and the index in `data/rag/index/`
(`scripts/rag_build_index.py`).
```bash
docker compose --profile assistant up -d --build assistant   # POST http://localhost:8001/ask with a key that has the "ask" scope
```

### 6. MCP server, dashboard, site
```bash
.venv/Scripts/python.exe -m pip install -r requirements-mcp.txt
.venv/Scripts/python.exe scripts/mcp_server.py               # stdio; started by the MCP client
.venv/Scripts/python.exe -m streamlit run dashboard/app.py   # the analyst dashboard
.venv/Scripts/python.exe scripts/build_site.py               # rebuild the static site in site/
```
The site is published with GitHub Pages; publishing a new version is a manual step for the owner:
[site](docs/site.md).

## What I did in each role

| Role | What I built and decided | Where to check |
|---|---|---|
| Data engineer | Daily ingestion of five sources into Bronze, Silver and Gold with Airflow; a strict Silver layer that fails loudly, with keyed hashing of card numbers and data minimisation; a dbt star schema with hard and soft quality rules, each "must be zero" check paired with a positive control. | [star schema design](docs/star_schema_design.md) |
| Data scientist | Exploratory analysis with cluster-robust tests; a time split with gaps and past-only features protected by a leakage test; the final LightGBM model chosen with paired card-level comparisons; a suspected card-fingerprint shortcut found with SHAP and removed; calibration and a fairness audit; an A/B experiment design and a causal benchmark with a known answer. | [EDA findings](docs/eda_findings.md), [model results](docs/model_results.md), [experiment design](docs/experiment_design.md) |
| ML engineer | A hashed model bundle; a FastAPI scoring service with exact training–serving parity; a non-root Docker image and pinned CI; a replay of the held-out quarter with delayed labels, drift monitoring, retraining in shadow and a pre-registered promotion rule; an operations runbook with drills. | [API design](docs/api_design.md), [Phase 8 results](docs/phase8_results.md), [runbook](docs/runbook.md) |
| AI engineer | A RAG assistant over US anti-money-laundering regulations with citations rendered by code; a one-time pre-registered test, a human claim audit and a second rater; a tool-calling agent benchmarked against a deterministic baseline; an MCP server; a prompt-injection red team against the assistant behind per-user keys. | [RAG results](docs/rag_results.md), [Phase 9 results](docs/phase9_results.md) |
| Data analyst | A Power BI report on the star schema; an analyst dashboard with an alert queue, what-if, fairness and monitoring pages; one-page decision memos for non-technical readers. | [Power BI report](docs/powerbi_report.md), [decision memo](docs/decision_memo_phase8.md) |
| Technical project manager | A phase plan with written decisions and rejected alternatives; pre-registration before every gated step (test set, red team, promotion); approval gates for secrets, pushes and the one-time test; directing and reviewing AI coding tools. | [Project status](docs/PROJECT_STATUS.md) |

## How I worked with AI

I built this project with AI coding assistants as part of my daily workflow, the way many teams now work. I want to be precise about who did what.

### What I decided
Every data, modelling and evaluation decision: the data model and cleaning rules, the time split and leakage rules, the choice of the final model, which numbers to pre-register and when to open the test set, what to publish and what to keep private. I wrote the pass bars before each one-time test, labelled every sentence of the human claim audit myself, and never let an AI tool decide anything that changes a result.

### What Claude Code built
Most of the infrastructure and much of the code: Docker and Airflow wiring, the API, CI, the replay engine, the dashboard and the site, plus the tests around them. Each piece started from a design that I reviewed and approved before any code was written. In the early phases I reviewed each change before it was committed; in the later rounds I approved the scope, the stop conditions and the pushes in advance, and reviewed every round's report afterwards.

### How I checked it
- Every number in the documentation is reconciled against an independent calculation, and the README is tested against its sources.
- Every "must be zero" check has a positive control, because a check that cannot find a known value proves nothing.
- I kept a log of every time an AI tool was wrong and how it was caught. Examples: a design that ignored the correlation between transactions of the same card, a promotion rule made stricter than I asked, an off-by-one date bug that flipped two decisions, and a privacy scan that silently skipped every text column after a library upgrade. Each was caught by review, a guard or a planted test value, fixed, and documented.

What I never delegate: opening the test set, anything involving secrets, publishing, the final model choice, and my own understanding of the work.

## Limitations

- **Simulated data.** The generator's patterns (for example the strong night effect) may be
  cleaner than real card data; results may not transfer. Source: [model results](docs/model_results.md).
- **Known model weaknesses.** Daytime fraud is caught less (test recall 0.699 vs 0.922 at night);
  women's fraud is caught less (0.843 vs 0.928). Source: [model results](docs/model_results.md).
- **Every red-team attack on the model was material,** and the population drift alarm fired on none
  of them. The delayed-recall alarm fired on all five, but only after a blind window of at least
  21 days with labels after 14 days, or 37 days with labels after 30 days (exploratory check).
  Sources: [Phase 8 results](docs/phase8_results.md), [A5 results](docs/phase9_a5_results.md).
- **The repair is a candidate, not the live model.** Model H withstands all five attacks, but halved
  amounts (recall 0.426) and other ordinary categories (0.631) still get past it too often.
  Source: [Hardening results](docs/hardening_results.md).
- **The assistant's indirect-injection bar was missed** in the single pre-registered run: 3 of 8
  planted-instruction cases succeeded by citing a planted chunk. The overall bar (3 of 48) and the
  false-refusal bar (3 of 20) were met exactly at their limits, and one attack case was not
  measured because of a dropped connection. The same AI tool wrote the attacks and the defences.
  Source: [Phase 9 results](docs/phase9_results.md).
- **Latency on a laptop.** The container's 1,000-request test failed its p99 limit of 200 ms once
  (220.8 ms, likely load on the machine, unproven) and met it on the one rerun (175.1 ms).
  Source: [Phase 9 results](docs/phase9_results.md).
- **Platform differences.** Retrained challengers are not bit-identical between Windows and the
  Linux image (scores differ at most 1.51e-10); alerts and decisions were identical. Source:
  [Phase 9 results](docs/phase9_results.md).
- **Not a product.** No public server, no real security review, no streaming scale; what a bank
  would need is in [From prototype to product](docs/prototype_to_product.md).
- **Phase 7:** citation correctness and the mechanical claim check failed on the test set.
  Source: [RAG results](docs/rag_results.md).

## Licence and data terms

This repository has no licence file yet. The transaction data is the Kaggle dataset by kartik2112
(Sparkov generator, CC0); it is not redistributed here, and every data folder is git-ignored.
Sources: [datasheet](docs/datasheet.md), [status](docs/PROJECT_STATUS.md).
