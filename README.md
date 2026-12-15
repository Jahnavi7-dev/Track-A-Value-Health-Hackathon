# Expense Claim Checker

**ValueHealth AI · AI/ML Intern Hiring Hackathon · Track A (LLM / RAG)**

Automated review of employee expense claims. The system reads bills (meals, cabs, hotels, train travel), checks each claim against a numbered reimbursement policy, and returns **APPROVE**, **REJECT** or **NEEDS_INFO**, citing the rule relied on and a one-line reason. Every decision is stored with an audit record.

| | |
|---|---|
| **Deployed URL** | _not deployed_ <!-- replace with live URL if deployed --> |
| **Metric** | Decision accuracy on the test set. **Version O:** the organisers' hidden-label test set, scored by their script. **Version T:** our sealed test set (≥30 claims). Reported next to a baseline on dev |
| **Data version** | _O or T, confirmed at kickoff_ <!-- set to the version in use; see contracts/interfaces.md §0 --> |
| **Stack** | Python 3.10+ · PostgreSQL 16 · FastAPI · LLM-based extraction with regex fallback (regex only by default) |
| **Team** | Member 1 · Member 2 · Member 3 (see [Team and ownership](#team-and-ownership)) |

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

<!-- Member 2: expand with prompt design, validation, baseline definition -->

---

## How to run

**Requirements:** Python 3.10+, Git, `make`; Docker for the database. No LLM key needed.

<!-- Version O: replace the clone URL below with the repo created from the starter template -->

```bash
git clone https://github.com/Jahnavi7-dev/Track-A-Value-Health-Hackathon.git
cd Track-A-Value-Health-Hackathon
make doctor                   # checks Python 3.10+, git, Docker and free ports first
make setup                    # .venv + pinned packages, .env from .env.example (LLM_PROVIDER=none),
                              # Postgres + schema, then the data for DATA_VERSION (see below), extract, load
make run                      # API on http://localhost:8000  (OpenAPI docs at /docs)
make test                     # all automated tests, incl. API contract tests and fuzzing
make decide                   # decide every claim and store decisions (actor='batch')
make eval                     # accuracy on the dev set (read-only)
make predict                  # test-set predictions file (read-only)
```
If `python3` is older than 3.10: `make setup PYTHON=python3.10`. `make help` lists every target
(`lint`, `fuzz`, `docker-build`, `docker-run`, `clean`, …). Database and data steps run once
their files are in the repo; until then setup says which step was skipped, and the API keeps
claims in memory. Details and troubleshooting: [runbook](docs/runbook.md).

**UI:** open <http://localhost:8000/> to submit claims and see decisions, or
<http://localhost:8000/ui/?demo> to run all six contract samples on load (6/6 against `expected_decisions.csv`).

![The UI after running the six contract samples: 6/6 decisions match](docs/img/ui-demo.png)

```bash
curl -s localhost:8000/health        # {"status":"ok","db":...,"storage":...}
curl -s localhost:8000/version       # {"commit_sha":"<short sha>","model_version":"rules-v1+regex"}
curl -s -X POST localhost:8000/claims -H 'Content-Type: application/json' \
     -d @contracts/samples/submission_example.json            # → {"claim_id":"CLM-0001","bill_ids":[...]}
curl -s -X POST localhost:8000/claims/CLM-0001/decide          # → decision, rule_id, one-line reason
```

**Docker:** `make docker-build && make docker-run` (Python 3.10, non-root, `/version` shows the built commit).

- **Version T:** generated claims, bills and labels are committed in `data/`; `make setup` loads them and only regenerates the 50K history (seeded).
- **Version O:** the organisers' claims, bills, dev labels, history and (from 17:00) test set are committed as received in `data/provided/`; `make setup` imports and loads them.


---

## Results

### Dev set
| System | Decision accuracy | Rule-citation accuracy |
|---|---|---|
| Always APPROVE (sanity line) | – | – |
| Baseline (regex + single-bill rules, no SQL rules) | – | – |
| **Expense Claim Checker** | – | – |

### Test set
**Version T: sealed test set (n = __)**

| System | Decision accuracy | Rule-citation accuracy |
|---|---|---|
| Baseline | – | – |
| **Expense Claim Checker** | – | – |

**Version O:** the test labels stay with the judges; the score comes from the organisers' scoring script. We report dev results only.

**Predictions file:**
- **Version T:** [`predictions/test_predictions.csv`](predictions/), CSV with header `claim_id,decision,rule_id`, one row per sealed test claim (`R0` for every APPROVE).
- **Version O:** the file in the organisers' submission-template format for the test set released at 17:00 <!-- path + columns -->.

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

| Query | Index | Plan before → after |
|---|---|---|
| Claims by employee and date range | – | – |
| Duplicate bill check (history) | – | – |
| Daily meal total per employee | – | – |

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
| Member 1 (`@github`) | [Data & Database](docs/team/workstream-1-data-and-database.md) | policy, data (T: synthetic data + sealed split; O: loaders + data-quality check), schema, cross-claim SQL, indexes |
| Member 2 (`@github`) | [Extraction & Decision Engine](docs/team/workstream-2-extraction-and-engine.md) | extraction, rule engine, baseline, batch extract/decide, evaluation, test predictions, rule tests; an early API draft |
| Member 3 (`vijay-sb`) | [API & Production](docs/team/workstream-3-api-and-production.md) | API: app factory with routers, service layer and dependency injection, validated configuration, request-ID middleware and JSON logging, `/health` and `/version`, contract tests over HTTP, Schemathesis fuzzing, docs-drift test, Python 3.10 dependency fixes, Makefile, Dockerfile, CI, `docs/` (architecture, API, runbook, limitations), README assembly |

**API & Production timeline.** Member 3 planned this workstream and started building it first, on the
`api` branch from 00:46 on 15 December: the project `CLAUDE.md` and plan, validated configuration,
JSON logging, pinned requirements and the review tooling in `.claude/`. An early API draft from Member 2
reached `main` at 11:48. Member 3 rebased onto it and, through PRs #1–#5, built the API as it stands:
app factory, routers, service layer and dependency injection, request IDs, contract tests, fuzzing,
Makefile, Docker image, CI and the `docs/` folder. The commit history shows each step.

Workflow: [CONTRIBUTING.md](CONTRIBUTING.md) · Event guide: [docs/team/event-guide.md](docs/team/event-guide.md) · Delivery plan: [docs/team/delivery-plan.md](docs/team/delivery-plan.md) · Submission checklist: [docs/team/submission-checklist.md](docs/team/submission-checklist.md)
