# Expense Claim Checker

**ValueHealth AI · AI/ML Intern Hiring Hackathon · Track A (LLM / RAG)**

Automated review of employee expense claims. The system reads bills (meals, cabs, hotels, train travel), checks each claim against a numbered reimbursement policy, and returns **APPROVE**, **REJECT** or **NEEDS_INFO**, citing the rule relied on and a one-line reason. Every decision is stored with an audit record.

| | |
|---|---|
| **Deployed URL** | _not deployed_ <!-- replace with live URL if deployed --> |
| **Metric** | Decision accuracy on a sealed test set (≥30 claims), reported next to a baseline |
| **Stack** | Python 3.11 · PostgreSQL 16 · FastAPI · LLM-based extraction with regex fallback |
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
bill (.txt / .pdf)
   │
   ▼
Extraction ── LLM → JSON (schema-validated, cached)
   │          └─ fallback: regex extractor
   ▼
PostgreSQL ── claims · bills · claims_history (50K rows)
   │
   ▼
Rule engine ─ one function per policy rule (R1–R13)
   │          cross-claim rules (duplicates, daily meal cap) evaluated in SQL
   ▼
Decision + audit record (written in one transaction)
   │
   ▼
REST API (FastAPI)
```

- **Level 1: Extract.** Vendor, date, amount, category and GST number are pulled from each bill into one JSON record per claim ([`contracts/claim.schema.json`](contracts/claim.schema.json)).
- **Level 2: Decide.** Each rule in [`policy/POLICY.md`](policy/POLICY.md) is a deterministic check. When several rules fire, a fixed precedence order selects the cited rule ([`contracts/interfaces.md`](contracts/interfaces.md) §4). Cross-claim rules use SQL aggregates, and duplicate bills are blocked by a unique index.
- **Level 3: Ship.** Evaluated on a dev set and a sealed test set against a baseline, wrapped in a documented, tested API.

Why this split: deterministic rules give correct rule citations, can be unit-tested, and are explainable to a finance reviewer. The LLM is used only where it adds value, reading unstructured bills.

<!-- Member 2: expand with prompt design, validation, baseline definition -->

---

## How to run

**Requirements:** Python 3.10+, Docker, Git.

```bash
git clone https://github.com/Jahnavi7-dev/Track-A-Value-Health-Hackathon.git
cd Track-A-Value-Health-Hackathon
cp .env.example .env          # add an LLM key, or set LLM_PROVIDER=none to use regex extraction only
make setup                    # start Postgres, create schema, generate + load data
make run                      # API on http://localhost:8000  (OpenAPI docs at /docs)
make test                     # all automated tests
make eval                     # accuracy on the dev set
```

<!-- Member 3: keep these commands in sync with the Makefile / setup script -->

---

## Results

### Dev set
| System | Decision accuracy | Rule-citation accuracy |
|---|---|---|
| Baseline (regex + single-bill rules) | – | – |
| **Expense Claim Checker** | – | – |

### Sealed test set (n = __)
| System | Decision accuracy | Rule-citation accuracy |
|---|---|---|
| Baseline | – | – |
| **Expense Claim Checker** | – | – |

Predictions: [`predictions/test_predictions.csv`](predictions/). Full evaluation and error analysis: [`docs/evaluation.md`](docs/evaluation.md).

---

## Schema and index rationale

**Store:** PostgreSQL. Claims → bills → decisions are relational with foreign keys. Cross-claim rules are aggregates, which suit SQL. Duplicate bills are enforced by the database itself. Raw extraction output is kept as JSONB for flexibility without a second store.

| Table | Purpose |
|---|---|
| `claims` | one row per claim form |
| `bills` | one row per bill, FK to claims |
| `decisions` | decision, rule ID, reason, model version |
| `audit_log` | trace of every decision |
| `claims_history` | 50,000 synthetic past claims |

| Query | Index | Plan before → after |
|---|---|---|
| Claims by employee and date range | – | – |
| Duplicate bill check | – | – |
| Daily meal total per employee | – | – |

Plans: [`db/plans/`](db/plans/). Full rationale: [`docs/data_model.md`](docs/data_model.md).

---

## Known limitations

See [`docs/limitations.md`](docs/limitations.md).

---

## Repository layout

```
contracts/            shared data formats and interfaces (claim, decision, DB functions)
policy/POLICY.md      reimbursement policy with numbered rules
data/                 generated claims, bills, labels (recreated by scripts)
db/                   schema, indexes, migrations, query plans
scripts/              data generation, split, load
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
CONTRIBUTING.md       branching, pull requests, merge order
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
| Member 2 (`@github`) | [Extraction & Decision Engine](docs/team/workstream-2-extraction-and-engine.md) | extraction, rule engine, baseline, evaluation, rule tests |
| Member 3 (`@github`) | [API & Production](docs/team/workstream-3-api-and-production.md) | API, configuration, logging, tests, setup, CI, documentation |

Workflow: [CONTRIBUTING.md](CONTRIBUTING.md) · Delivery plan: [docs/team/delivery-plan.md](docs/team/delivery-plan.md) · Submission checklist: [docs/team/submission-checklist.md](docs/team/submission-checklist.md)
