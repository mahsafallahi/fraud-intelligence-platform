# From prototype to product

What it would take to turn this project into something a bank could run. Every measured number
on this page is copied from the document named on the same line
(`tests/test_prototype_to_product.py` checks it); numbers marked *(estimate)* are judgements,
not measurements.

## 1. What this is and what it is not

- **It is** a complete, working method on one laptop, built by one person with an AI coding
  assistant: ingestion, warehouse, a fraud model, a scoring API, a regulation assistant, a
  replay of a held-out quarter with monitoring and retraining, and a security layer.
- **It is not** a bank system. The transactions are simulated (the Sparkov generator,
  1,852,394 transactions of 999 cards), so no number here says how well the model would do on real
  customers. *Source:* `docs/PROJECT_STATUS.md` §3, §8.
- Nothing runs on a public server; every service listens on `127.0.0.1` only.
  *Source:* `docs/phase9_design.md` §0.

## 2. What carries over unchanged

These are methods, not numbers; they would be kept as they are.

| Practice | Where it is shown here |
|---|---|
| Bronze / Silver / Gold layers with data contracts: strict validation that stops a bad batch, hard rules that fail the build and soft rules that warn | `docs/PROJECT_STATUS.md` §7; `docs/star_schema_design.md` |
| Leakage rules: time-based splits with a gap, features from strictly earlier transactions only, no features from past labels | `docs/model_results.md` §2–3 |
| Evaluation at a fixed alert workload, with intervals from a card-level bootstrap | `docs/model_results.md` §5 |
| Pre-registration: rules, thresholds and test sets pushed before any result is seen; one run on the held-out data | `docs/model_results.md` §12; `docs/phase8_preregistration.md`; `docs/phase9_preregistration.md` |
| Training–serving parity by reuse: the API calls the same feature function as training | `docs/api_design.md` §2 |
| A plain-file model bundle with a hash per file, checked at startup; rollback to the previous bundle | `docs/api_design.md` §2; `docs/runbook.md` |
| Challengers in shadow mode, promoted only by a pre-registered rule; "not promoted" is a normal outcome | `docs/phase8_results.md` §3 |
| A runbook with drills (drift alarm, service down, worse model, rollback) | `docs/runbook.md` |
| A logging rule: an allow-list of fields, never card data, amounts or keys, with a positive control | `docs/phase9_design.md` §6 |

## 3. What must be rebuilt with real data

- **Features and retraining on the bank's own history.** The model's strongest signals here
  (night, amount, category) may be artefacts of the generator; real data needs its own feature
  analysis. *Source:* `docs/model_results.md` §11.
- **A real label feed.** Chargebacks and analyst outcomes, with their delays **measured**, not
  assumed: the replay used a 14-day delay and showed that a 30-day delay changes the promotion
  decisions. *Source:* `docs/phase8_results.md` §3.
- **Thresholds from investigation cost.** Here the threshold is capacity-based (about 12 alerts
  per day) because no cost data exists. *Source:* `docs/model_results.md` §7.
- **A fairness audit on real groups,** with the legally protected attributes the bank may use
  for auditing; here women's fraud was caught less (test recall 0.843 vs 0.928 for men).
  *Source:* `docs/model_results.md` §12.
- **A regulation corpus for the bank's jurisdiction.** The assistant indexes 9 US public-domain
  documents (344 chunks); another country needs its own sources, licences and evaluation set.
  *Source:* `docs/PROJECT_STATUS.md` §2.
- **New evaluation and red-team sets** written by people who did not build the defences
  (here the same AI tool wrote both). *Source:* `docs/phase9_results.md`.

## 4. What is new in a product

| Area | What a bank would need | What this project has instead |
|---|---|---|
| Security | Keys in an HSM or KMS, single sign-on, network zones, an external penetration test | Hashed API keys in a JSON file, rate limits, loopback-only ports (`docs/phase9_design.md` §1–3) |
| Scale | A stream (Kafka or similar), a feature store, sub-50 ms p99 under load (`docs/phase9_design.md` §11) | Daily batches; one API worker, p99 175.1 ms on a laptop over 1,000 requests (`docs/phase9_results.md`) |
| Operations | Monitoring dashboards, alert routing, on-call rotation, incident reviews | Drift alarms and a runbook with four drills (`docs/phase8_results.md` §6) |
| Model risk | Independent validation (for example SR 11-7 style, `docs/phase9_design.md` §11), a model inventory, periodic review | Pre-registration and a model card (`docs/model_card.md`) |
| Legal | GDPR or local data law, a DPIA, retention rules, duties to explain decisions | Data minimisation choices only (`docs/datasheet.md`) |
| Vendors and licences | Review of every model and package licence, including the Llama licence for the assistant's model | Pinned versions and hashed locks |
| Prompt injection | Provenance checks on retrieved text, a larger independent test set, several runs | One pre-registered run; the indirect-injection bar was missed, 3 of 8 (`docs/phase9_results.md`) |

## 5. Effort and team *(estimate)*

Rough person-months for a first production version at one bank, after data access is granted.
These are judgements for planning, not measurements.

| Role | Main work | Person-months *(estimate)* |
|---|---|---|
| Data engineer (2) | Real feeds, streaming ingestion, feature store, data contracts | 12 *(estimate)* |
| Data scientist (1) | Features and model on real data, cost-based thresholds, fairness audit | 6 *(estimate)* |
| ML engineer (1) | Serving at scale, CI/CD, monitoring, retraining pipeline | 6 *(estimate)* |
| AI engineer (1) | Assistant on the bank's corpus, red team, guardrails | 4 *(estimate)* |
| Security engineer (1) | Key management, network design, penetration test follow-up | 3 *(estimate)* |
| Model risk and legal (part-time) | Independent validation, DPIA, documentation | 3 *(estimate)* |
| Product owner (part-time) | Priorities with fraud operations, acceptance | 3 *(estimate)* |

## 6. Risks, and what I would do first

| Risk | First step |
|---|---|
| The real data does not show the simulator's patterns | A two-week data study on real history before any modelling, reusing the hypothesis tests of `docs/eda_findings.md` |
| Label delays are longer than assumed | Measure the delay distribution from the bank's chargeback data; re-run the replay with it |
| Fraudsters adapt (the red team showed every tested attack was material) | Add the attack transforms to monitoring and retraining reviews; watch delayed recall, not only score drift (`docs/phase8_results.md` §5) |
| The assistant cites injected text | Check each retrieved chunk against the hash-pinned source before it reaches the model (`docs/phase9_results.md`) |
| Security gaps in a first deployment | Keep everything internal until an external penetration test has passed |
