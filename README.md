# Expense Claim Checker

**ValueHealth AI · AI/ML Intern Hiring Hackathon · Track A (LLM / RAG)**

Automated review of employee expense claims. The system reads bills (meals, cabs, hotels, train travel), checks each claim against a numbered reimbursement policy, and returns **APPROVE**, **REJECT** or **NEEDS_INFO**, citing the rule relied on and a one-line reason. Every decision is stored with an audit record.

| | |
|---|---|
| **Deployed URL** | _not deployed_ <!-- replace with live URL if deployed --> |
| **Metric** | Decision accuracy on a sealed test set (≥30 claims), reported next to a baseline |
| **Stack** | Python 3.11 · PostgreSQL 16 · FastAPI · LLM-based extraction with regex fallback (regex only by default) |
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
Rule engine ─ one function per policy rule (R1–R13), read-only
   │          cross-claim daily meal cap evaluated in SQL
   ▼
Decision (R0 = all rules passed) + audit record, saved by the caller in one transaction
   │
   ▼
REST API (FastAPI)
```

- **Level 1: Extract.** Vendor, date, time, amount, category and GST number are pulled from each bill's text into one JSON record per claim ([`contracts/claim.schema.json`](contracts/claim.schema.json)). Claims arrive through the API as [`contracts/claim_submission.schema.json`](contracts/claim_submission.schema.json).
- **Level 2: Decide.** Each rule in [`policy/POLICY.md`](policy/POLICY.md) is a deterministic check. When several rules fire, a fixed precedence order selects the cited rule: missing data → duplicate → rule violations → missing documents → R0 approve ([`contracts/interfaces.md`](contracts/interfaces.md) §4). The daily meal cap is a SQL aggregate over this claim, the employee's earlier claims and history. Duplicate bills are caught by a partial unique index and stored with `is_duplicate = true`, so R5 rejects them without a crash.
- **Level 3: Ship.** Evaluated on a dev set and a sealed test set against a baseline, wrapped in a documented, tested API.

Why this split: deterministic rules give correct rule citations, can be unit-tested, and are explainable to a finance reviewer. The LLM is used only where it adds value, reading unstructured bills.

<!-- Member 2: expand with prompt design, validation, baseline definition -->

---

## How to run

**Requirements:** Python 3.11, Docker, Git, `make`.

```bash
git clone https://github.com/Jahnavi7-dev/Track-A-Value-Health-Hackathon.git
cd Track-A-Value-Health-Hackathon
cp .env.example .env          # LLM_PROVIDER=none (regex only) by default; set gemini/groq/ollama + key to use an LLM
make setup                    # start Postgres, create schema, regenerate the 50K history, extract + load the committed claims
make run                      # API on http://localhost:8000  (OpenAPI docs at /docs)
make test                     # all automated tests
make decide                   # decide every claim and store decisions (actor='batch')
make eval                     # accuracy on the dev set (read-only)
```

Generated claims, bills and labels are committed in `data/`; `make setup` loads them and never regenerates them.

<!-- Member 3: keep these commands in sync with the Makefile -->

---

## Results

### Dev set
| System | Decision accuracy | Rule-citation accuracy |
|---|---|---|
| Always APPROVE (sanity line) | – | – |
| Baseline (regex + single-bill rules, no SQL rules) | – | – |
| **Expense Claim Checker** | – | – |

### Sealed test set (n = __)
| System | Decision accuracy | Rule-citation accuracy |
|---|---|---|
| Baseline | – | – |
| **Expense Claim Checker** | – | – |

Predictions: [`predictions/test_predictions.csv`](predictions/), CSV with header `claim_id,decision,rule_id`, one row per sealed test claim (`R0` for every APPROVE). Full evaluation and error analysis: [`docs/evaluation.md`](docs/evaluation.md).

---

## Schema and index rationale

**Store:** PostgreSQL. Claims → bills → decisions are relational with foreign keys. Cross-claim rules are aggregates, which suit SQL. Duplicate bills are enforced by the database itself: a partial unique index on `(vendor, bill_number, bill_date, amount) WHERE is_duplicate = false`, with later copies stored as `is_duplicate = true` and `duplicate_of` set. Raw extraction output is kept as JSONB for flexibility without a second store.

| Table | Purpose |
|---|---|
| `claims` | one row per claim form |
| `bills` | one row per bill, FK to claims; raw text, extracted fields, `is_duplicate`, `duplicate_of` |
| `decisions` | decision, rule ID, reason, model version |
| `audit_log` | trace of every decision (rule hits, input hash, actor `api`/`batch`) |
| `claims_history` | 50,000 synthetic past claims |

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
policy/POLICY.md      reimbursement policy with numbered rules (R0 = all rules passed)
data/                 generated claims, bills, labels (committed); history, extracted, cache (gitignored)
db/                   schema, indexes, migrations, query plans
scripts/              data generation, split, history, extract_all, load, decide_all
Makefile              setup, run, test, decide, eval
src/
  db/                 database access (parameterised queries)
  extract/            LLM and regex extraction
  rules/              one module per policy rule
  engine/             decision engine
  eval/               evaluation
  api/                FastAPI application
tests/                automated tests
predictions/          predictions for the sealed test set
docs/                 architecture, data model, API, evaluation, runbook, limitations
DATA.md               data sources, generation, split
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
| [DATA.md](DATA.md) | data generation, fields, gaps, sealed split |
| [AI_USAGE.md](AI_USAGE.md) | AI tools used, three documented agent mistakes |

---

## Team and ownership

| Member | Workstream | Built |
|---|---|---|
| Member 1 (`@github`) | [Data & Database](docs/team/workstream-1-data-and-database.md) | policy, synthetic data, sealed split, schema, cross-claim SQL, indexes |
| Member 2 (`@github`) | [Extraction & Decision Engine](docs/team/workstream-2-extraction-and-engine.md) | extraction, rule engine, baseline, batch extract/decide, evaluation, rule tests |
| Member 3 (`@github`) | [API & Production](docs/team/workstream-3-api-and-production.md) | API, configuration, logging, test setup, Makefile, CI, documentation |

Workflow: [CONTRIBUTING.md](CONTRIBUTING.md) · Delivery plan: [docs/team/delivery-plan.md](docs/team/delivery-plan.md) · Submission checklist: [docs/team/submission-checklist.md](docs/team/submission-checklist.md)
