# Expense Claim Checker

**ValueHealth AI · AI/ML Intern Hiring Hackathon · Track A (LLM / RAG)**

Automated review of employee expense claims. The system reads bills (meals, cabs, hotels, train travel), checks each claim against a numbered reimbursement policy, and returns **APPROVE**, **REJECT** or **NEEDS_INFO**, citing the rule relied on and a one-line reason. Every decision is stored with an audit record.

| | |
|---|---|
| **Deployed URL** | _not deployed_ <!-- replace with live URL if deployed --> |
| **Metric** | Decision accuracy on our sealed test set (34 claims), next to a baseline and an "always APPROVE" line, on dev and test. **Result: 100% (34/34) on test, baseline 88.2%** ([Results](#results)) |
| **Data version** | **T**: we generated the data (114 synthetic claims, 80 dev / 34 sealed test, 50K-row history) and wrote the policy; see [DATA.md](DATA.md) and [`contracts/interfaces.md`](contracts/interfaces.md) §0 |
| **Stack** | Python 3.10+ · PostgreSQL 16 · FastAPI · LLM-based extraction with regex fallback (regex only by default) |
| **Team** | Member 1 (`krishna-veni28`) · Member 2 (`Jahnavi7-dev`) · Member 3 (`vijay-sb`) (see [Team and ownership](#team-and-ownership)) |

---

## Contents
1. [Approach](#approach)
2. [How to run](#how-to-run)
3. [Results](#results)
4. [Schema and index rationale](#schema-and-index-rationale)
5. [Known limitations](#known-limitations)
6. [Repository layout](#repository-layout)
7. [Documentation](#documentation)
8. [Team and ownership](#team-and-ownership)

---

## Approach

**Design principle: the LLM extracts, the code decides.**

```
bill (.txt / .pdf; PDFs via the API are turned into text first)
   │
   ▼
Extraction ── LLM → JSON (schema-validated, cached)
   │          └─ fallback: regex extractor (default: LLM_PROVIDER=none)
   ▼
PostgreSQL ── claims · bills · claims_history (50K rows)
   │          duplicates flagged at insert (is_duplicate) by a partial unique index
   ▼
Rule engine ─ one function per policy rule (rule IDs of the policy in use), read-only
   │          cross-claim daily meal cap evaluated in SQL
   ▼
Decision (rule ID + one-line reason) + audit record, saved by the caller in one transaction
   │
   ▼
REST API (FastAPI)
```

- **Level 1: Extract.** Vendor, date, time, amount, category and GST number are pulled from each bill's text into one JSON record per claim ([`contracts/claim.schema.json`](contracts/claim.schema.json)). Claims arrive through the API as [`contracts/claim_submission.schema.json`](contracts/claim_submission.schema.json).
- **Level 2: Decide.** Each rule in [`policy/POLICY.md`](policy/POLICY.md) is a deterministic check. The policy is ours (R0–R16) under Version T, and the organisers' policy with their rule numbering under Version O. When several rules fire, a fixed precedence order selects the cited rule: missing data → duplicate → rule violations → missing documents → approve ([`contracts/interfaces.md`](contracts/interfaces.md) §4). The daily meal cap is a SQL aggregate over this claim, the employee's earlier claims and history. Duplicate bills are caught by a partial unique index and stored with `is_duplicate = true`, so R5 rejects them without a crash.
- **Level 3: Ship.** Evaluated on the dev set against a baseline (Version T: also on our sealed test set). Predictions for the test set are committed (Version O: the set released at 17:00, in the organisers' template format). Wrapped in a documented, tested API.

### Policy additions (v1.1)

The brief says 2–3 new rules are added at kickoff, and teams must update the policy, write claims that exercise them, and re-evaluate. No rules were announced to our team, so we added three ourselves to [`policy/POLICY.md`](policy/POLICY.md) (Section H), without renumbering existing rules:

| Rule | What it checks | Decision | Precedence category |
|---|---|---|---|
| **R14** Weekend manager note | A bill dated Saturday or Sunday needs a `manager_note` on the claim form | NEEDS_INFO | Missing documents |
| **R15** Claims in INR only | Every bill must be in INR, since all limits are in INR | NEEDS_INFO | Unreadable or missing data |
| **R16** Hotel nights within the trip | Hotel nights on a bill ≤ nights in the trip + 1 (`travel_end − travel_start + 1`, matching R3's one-day tolerance) | REJECT | Rule violations |

These also give the brief's required **data-layer change**: two new columns, `claims.manager_note` (text, nullable) and `bills.currency` (text, default `'INR'`), added without rewriting existing tables, queries or indexes. Exact boundaries are in [`contracts/interfaces.md`](contracts/interfaces.md) §4.

Why this split: deterministic rules give correct rule citations, can be unit-tested, and are explainable to a finance reviewer. The LLM is used only where it adds value, reading unstructured bills.

**Extraction in detail.** `extract_bill(raw_text)` returns the `extracted` block of
[`claim.schema.json`](contracts/claim.schema.json). With an LLM provider (Gemini, Groq or Ollama) the model
is asked for that JSON only. The answer is validated against the schema, cached by the bill's hash, and
replaced by the regex result for that bill if the call fails or the JSON is invalid (logged as
`extraction_fallback`). The regex extractor is the default and needs no key. The **baseline** is the regex
extractor plus single-bill rules only: no SQL, so no duplicate check (R5) and no daily meal cap (R6).

---

## How to run

**Requirements:** Python 3.10+, Git, `make`; Docker for the database. No LLM key needed.

```bash
git clone https://github.com/Jahnavi7-dev/Track-A-Value-Health-Hackathon.git
cd Track-A-Value-Health-Hackathon
make doctor                   # checks Python 3.10+, git, Docker and free ports first
make setup                    # .venv + pinned packages, .env from .env.example (LLM_PROVIDER=none),
                              # Postgres + schema, then the data for DATA_VERSION (see below), extract, load
make run                      # API on http://localhost:8000  (OpenAPI docs at /docs)
make test                     # all automated tests, incl. API contract tests and fuzzing
make decide                   # decide every stored claim; decision + audit row per claim (actor='batch')
make eval                     # accuracy on the dev set (read-only)
make predict                  # test-set predictions file (read-only)
```
If `python3` is older than 3.10: `make setup PYTHON=python3.10`. `make help` lists every target
(`lint`, `fuzz`, `docker-build`, `docker-run`, `clean`, …). After `make setup` the API stores
claims, decisions and audit rows in PostgreSQL (`/health` shows `"storage":"postgres"`). Without
Docker the API still runs, keeping claims in memory, and logs why. Details and troubleshooting:
[runbook](docs/runbook.md).

**UI:** open <http://localhost:8000/> to submit claims and see decisions, or
<http://localhost:8000/ui/?demo> to run all six contract samples on load (6/6 against `expected_decisions.csv`).

![The UI after running the six contract samples: 6/6 decisions match](docs/img/ui-demo.png)

```bash
curl -s localhost:8000/health        # {"status":"ok","db":...,"storage":...}
curl -s localhost:8000/version       # {"commit_sha":"<short sha>","model_version":"rules-v2+regex"}
curl -s -X POST localhost:8000/claims -H 'Content-Type: application/json' \
     -d @contracts/samples/submission_example.json            # → {"claim_id":"CLM-0001","bill_ids":[...]}
curl -s -X POST localhost:8000/claims/CLM-0001/decide          # → decision, rule_id, one-line reason
```

**Docker:** `make docker-build && make docker-run` (Python 3.10, non-root, `/version` shows the built commit).

- **Version T:** generated claims, bills and labels are committed in `data/`; `make setup` loads them and only regenerates the 50K history (seeded).
- **Version O:** the organisers' claims, bills, dev labels, history and (from 17:00) test set are committed as received in `data/provided/`; `make setup` imports and loads them.


---

## Results

Regex extraction (`LLM_PROVIDER=none`, the default), so every number is deterministic and reproducible
without a key. Commands and full reports: [`docs/evaluation.md`](docs/evaluation.md).

### Dev set (n = 80)
| System | Decision accuracy | Rule-citation accuracy |
|---|---|---|
| Always APPROVE (sanity line) | 36.2% (29/80) | 36.2% (29/80) |
| Baseline (regex + single-bill rules, no SQL rules) | 93.8% (75/80) | 88.8% (71/80) |
| **Expense Claim Checker** | **100.0% (80/80)** | **100.0% (80/80)** |

### Test set
**Version T: sealed test set (n = 34)**, run once, after all tuning.

| System | Decision accuracy | Rule-citation accuracy |
|---|---|---|
| Always APPROVE (sanity line) | 23.5% (8/34) | 23.5% (8/34) |
| Baseline | 88.2% (30/34) | 85.3% (29/34) |
| **Expense Claim Checker** | **100.0% (34/34)** | **100.0% (34/34)** |

- **What the baseline misses:** every one of its errors needs the database: R6, the daily meal cap across
  claims (an SQL aggregate), and R5, duplicate bills (the partial unique index). That is **+11.8 points**
  on test.
- **On dev,** the system started at 97.5% decision and 92.5% rule-citation accuracy. Three extraction and
  field-check fixes took it to 100%:
  - `Alcohol: Yes` wasn't read.
  - A cab bill with "Airport to Hotel" in its route was read as a hotel.
  - Several disagreeing totals cited R2 instead of R13.

  Details are in [evaluation](docs/evaluation.md#iterations-on-the-dev-set).
- **Read 100% with care:** the bills come from our own generator in a few clean layouts, and 34 claims make
  one claim about 3 points. See [limitations](docs/limitations.md).

**Predictions file:** [`predictions/test_predictions.csv`](predictions/test_predictions.csv), CSV with
header `claim_id,decision,rule_id`, one row per sealed test claim (`R0` for every APPROVE), written by
`make predict`.

Full evaluation and error analysis: [`docs/evaluation.md`](docs/evaluation.md).

---

## Schema and index rationale

**Store:** PostgreSQL. Claims → bills → decisions are relational with foreign keys. Cross-claim rules are aggregates, which suit SQL. Duplicate bills are enforced by the database itself: a partial unique index on `(vendor, bill_number, bill_date, amount) WHERE is_duplicate = false`, with later copies stored as `is_duplicate = true` and `duplicate_of` set. Raw extraction output is kept as JSONB for flexibility without a second store.

| Table | Purpose |
|---|---|
| `claims` | one row per claim form |
| `bills` | one row per bill, FK to claims; raw text, extracted fields, `is_duplicate`, `duplicate_of` |
| `decisions` | decision, rule ID, reason, model version |
| `audit_log` | trace of every decision (rule hits, input hash, actor `api`/`batch`) |
| `claims_history` | 50,000 past claims (Version T: synthetic; Version O: provided) |

Measured with `EXPLAIN (ANALYZE, BUFFERS)` on the loaded database (114 claims, 122 bills, 50,000 history
rows), each index dropped for "before" and created for "after":

| Query (`src/db/queries.py`) | Index | Plan before → after | Verdict |
|---|---|---|---|
| Duplicate bill check, history part (`find_duplicate_bill`) | `idx_history_duplicate` (vendor, bill_number, claim_date, amount) | Seq Scan, 49,998 rows filtered, **1.578 ms** → Index Scan, **0.006 ms** | kept |
| Daily meal total per employee (`meal_total_for_day`, history part) | `idx_history_employee_date_category` (employee_id, claim_date, category) | Seq Scan, **1.685 ms** → Index Scan, **0.042 ms** | kept |
| Bills of a claim (`get_claim`; also in `meal_total_for_day`) | `idx_bills_claim` (claim_id) | Seq Scan 0.010 ms → Bitmap Index Scan 0.007 ms | kept: chosen by the planner; matters as `bills` grows |
| Claims by employee and date range (`claims_by_employee`) | `idx_claims_employee_submitted` (employee_id, submitted_on) | Seq Scan → **still Seq Scan** (114 rows fit in one page) | **dropped**: no unused indexes |

The whole `meal_total_for_day` query goes from **1.605 ms to 0.026 ms**. The partial unique index
`ux_bills_dup` enforces duplicates rather than speeding up a query. The partitioning design for 50M history rows is in the
[data model](docs/data_model.md#partitioning-design-50m-rows).

Plans: [`db/plans/`](db/plans/). Full rationale: [`docs/data_model.md`](docs/data_model.md).

---

## Known limitations

See [`docs/limitations.md`](docs/limitations.md).

---

## Repository layout

```
contracts/            shared data formats and interfaces (claim, claim submission, decision, DB functions)
policy/POLICY.md      reimbursement policy with numbered rules (ours under T; the organisers' under O)
data/                 claims, bills, labels (committed); provided/ (O: organisers' files as received);
                      history (T), extracted, cache (gitignored)
db/                   schema, indexes, migrations, query plans
scripts/              T: generation, split, history · O: import_provided, check_data · both: extract_all, load, decide_all, predict
Makefile              the only entry point: doctor, setup, run, test, lint, fuzz, decide, eval, predict, docker
Dockerfile            API image (Python 3.10, non-root, GIT_SHA for /version)
.github/workflows/    CI: lint, tests (3.10 + 3.12, Postgres), fresh-clone run, Docker image
src/
  db/                 database access (parameterised queries)
  extract/            LLM and regex extraction
  rules/              one module per policy rule
  engine/             decision engine
  eval/               evaluation
  api/                FastAPI application, request-ID middleware, JSON logging, storage adapter;
                      ui/ the showcase page served at /ui/
  config.py           the only module that reads environment variables
tests/                automated tests (rules, extraction, engine, API smoke, contract, fuzz, docs drift)
predictions/          test-set predictions (T: our format; O: the organisers' template)
docs/                 architecture, data model, API, evaluation, runbook, limitations
DATA.md               data generation and split (Version T only)
AI_USAGE.md           AI tools used and where they were wrong
CONTRIBUTING.md       branching, pull requests, merge order, file ownership
```

---

## Documentation

| Document | Contents |
|---|---|
| [Architecture](docs/architecture.md) | components, data flow, design decisions |
| [Data model](docs/data_model.md) | schema, constraints, index and partition rationale, query plans |
| [API reference](docs/api.md) | endpoints, request/response examples, errors |
| [Evaluation](docs/evaluation.md) | metric, baseline, results, error analysis |
| [Runbook](docs/runbook.md) | setup, operation, troubleshooting |
| [Known limitations](docs/limitations.md) | where the system fails and why |
| [DATA.md](DATA.md) | data generation, fields, gaps, sealed split (Version T only; under O the provided data is described in the data model) |
| [AI_USAGE.md](AI_USAGE.md) | AI tools used, three documented agent mistakes |

---

## Team and ownership

| Member | Workstream | Built |
|---|---|---|
| Member 1 (`krishna-veni28`) | [Data & Database](docs/team/workstream-1-data-and-database.md) | policy, data (T: synthetic data + sealed split; O: loaders + data-quality check), schema, cross-claim SQL, indexes |
| Member 2 (`Jahnavi7-dev`) | [Extraction & Decision Engine](docs/team/workstream-2-extraction-and-engine.md) | extraction, rule engine, baseline, batch extract/decide, evaluation, test predictions, rule tests; an early API draft |
| Member 3 (`vijay-sb`) | [API & Production](docs/team/workstream-3-api-and-production.md) | API: app factory with routers, service layer and dependency injection, validated configuration, request-ID middleware and JSON logging, `/health` and `/version`, contract tests over HTTP, Schemathesis fuzzing, docs-drift test, Python 3.10 dependency fixes, Makefile, Dockerfile, CI, `docs/` (architecture, API, runbook, limitations), README assembly; the showcase UI; dev-set error fixes (three extraction and field-check causes, with tests), the one sealed test run and the predictions file |

**API & Production timeline.** Member 3 planned this workstream and started building it first, on the
`api` branch from 00:46 on 15 December: the project `CLAUDE.md` and plan, validated configuration,
JSON logging, pinned requirements and the review tooling in `.claude/`. An early API draft from Member 2
reached `main` at 11:48. Member 3 rebased onto it and, through PRs #1–#5, built the API as it stands:
app factory, routers, service layer and dependency injection, request IDs, contract tests, fuzzing,
Makefile, Docker image, CI and the `docs/` folder. The commit history shows each step.

Workflow: [CONTRIBUTING.md](CONTRIBUTING.md) · Event guide: [docs/team/event-guide.md](docs/team/event-guide.md) · Delivery plan: [docs/team/delivery-plan.md](docs/team/delivery-plan.md) · Submission checklist: [docs/team/submission-checklist.md](docs/team/submission-checklist.md)
