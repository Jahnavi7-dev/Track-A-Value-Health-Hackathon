# Expense Claim Checker

[![CI](https://github.com/Jahnavi7-dev/Track-A-Value-Health-Hackathon/actions/workflows/ci.yml/badge.svg)](https://github.com/Jahnavi7-dev/Track-A-Value-Health-Hackathon/actions/workflows/ci.yml)
![Track A](https://img.shields.io/badge/ValueHealth%20hackathon-Track%20A%20%28LLM%20%2F%20RAG%29-6f42c1)
![Python](https://img.shields.io/badge/Python-3.10%2B-3776ab)
![PostgreSQL](https://img.shields.io/badge/PostgreSQL-16-336791)
![FastAPI](https://img.shields.io/badge/FastAPI-0.162-009688)

Reviews employee expense claims automatically. The system reads each bill (meals, cabs, hotels, train
travel), checks the claim against a numbered reimbursement policy, and returns **APPROVE**, **REJECT** or
**NEEDS_INFO**, together with the one rule it relied on and a one-line reason. Every decision is stored with
an audit record. **The LLM extracts; the code decides.**

| | |
|---|---|
| **Deployed URL** | **<https://expense-claim-checker-cwg8.onrender.com/>**: the UI and the API on one Render service. Live demo: [`/ui/?demo`](https://expense-claim-checker-cwg8.onrender.com/ui/?demo) (6/6) · API docs: [`/docs`](https://expense-claim-checker-cwg8.onrender.com/docs) · [`/health`](https://expense-claim-checker-cwg8.onrender.com/health) · [`/version`](https://expense-claim-checker-cwg8.onrender.com/version). Free plan: the first request after 15 idle minutes takes about a minute |
| **Metric** | Decision accuracy on our sealed test set (34 claims), next to a baseline and an "always APPROVE" line |
| **Results** | Test **100.0% (34/34)** vs baseline 88.2% · Dev **100.0% (80/80)** vs baseline 93.8% ([details](#results)) |
| **Stack** | Python 3.10+ · PostgreSQL 16 · FastAPI · regex extraction by default, optional LLM (Gemini, Groq, Ollama) |

## Architecture

```mermaid
flowchart TB
    subgraph RUN["1 · Request path: FastAPI"]
        direction TB
        U["Client or UI<br/>POST /claims<br/>POST /claims/{id}/decide"]
        EXT["Extraction<br/>Gemini, regex fallback<br/>cache + rate limiter"]
        ENG["Rule engine<br/>R1 to R16, fixed precedence"]
        OUT["Decision + one-line reason<br/>APPROVE · REJECT · NEEDS_INFO"]
        U --> EXT --> ENG --> OUT
    end

    subgraph DB["2 · PostgreSQL 16"]
        direction TB
        T1[("claims + bills")]
        T2[("claims_history<br/>50,000 rows")]
        T3[("decisions + audit_log")]
        T1 ~~~ T2
    end

    subgraph OFF["3 · Offline: data and evaluation"]
        direction LR
        GEN["generate_claims<br/>seeded"] --> SPLIT["split<br/>dev + sealed test"] --> EVAL["evaluate<br/>dev, then test once"] --> PRED["test_predictions.csv"]
    end

    EXT -- "store claim" --> T1
    T1 -. "meal-cap SUM<br/>duplicate index" .-> ENG
    T2 -. "history lookups" .-> ENG
    OUT -- "one transaction" --> T3
    SPLIT -- "load" --> T1

    classDef api fill:#e8f0fe,stroke:#4a6fd8,color:#1a1a1a
    classDef db fill:#e6f4ea,stroke:#2e8b57,color:#1a1a1a
    classDef off fill:#fef7e0,stroke:#c9a227,color:#1a1a1a
    class U,EXT,ENG,OUT api
    class T1,T2,T3 db
    class GEN,SPLIT,EVAL,PRED off
```

Solid arrows write, dotted arrows read. The LLM only extracts fields; every decision is made by the rules.

## How it works
- **The LLM extracts.** Each bill's text becomes one JSON record ([`claim.schema.json`](contracts/claim.schema.json)):
  vendor, date, time, amount, category, GSTIN, currency and so on. The regex extractor is the default and
  needs no key. An LLM can be switched on; its answer is schema-validated and cached, and a failed or
  invalid call falls back to regex for that bill.
- **The rules decide.** Each policy rule is a small deterministic Python function with unit tests. When
  several fire, a fixed precedence picks the one cited: missing data → duplicate → rule violation →
  missing document → approve (R0).
- **Cross-claim rules run in SQL.** The daily meal cap is one SQL aggregate over this claim, the
  employee's earlier claims and the 50K history. Duplicate bills are caught by a partial unique index and
  stored with `is_duplicate = true`, so R5 rejects them without a crash.
- **Decision and audit are written together.** `decide()` only reads. The API (or `make decide`) stores the
  decision and its audit row (rule hits, input hash, actor) in one transaction.

## Quick start
Needs Python 3.10+, Git, `make` and Docker (for PostgreSQL). No LLM key: `.env.example` sets
`LLM_PROVIDER=none`.

```bash
git clone https://github.com/Jahnavi7-dev/Track-A-Value-Health-Hackathon.git
cd Track-A-Value-Health-Hackathon
make doctor   # checks Python 3.10+, git, Docker and free ports
make setup    # .venv + pinned packages, .env, PostgreSQL (host port 5433), schema, data
make run      # UI: http://localhost:8000/ui/   API docs: http://localhost:8000/docs
```
In a second terminal:
```bash
make test     # every automated test
make eval     # accuracy on the dev split (read-only)
```
- **Older default Python?** If `python3` is older than 3.10, run `make setup PYTHON=python3.10`.
- **No Docker?** `make venv env && make run` starts the API with claims kept in memory.
- **The UI** at `/ui/` submits claims and shows each decision; `/ui/?demo` runs the six contract samples
  (6/6).
- **More:** `make help` lists every target. The [runbook](docs/runbook.md) covers Docker, CI, deploy and
  troubleshooting.

![The UI after running the six contract samples: 6/6 decisions match](docs/img/ui-demo.png)

## Results
All numbers use regex extraction (`LLM_PROVIDER=none`), so they are deterministic and reproducible without
a key. The sealed test set was run once, after all dev-set changes.

| System | Dev (n = 80): decision | Dev: rule citation | Test (n = 34): decision | Test: rule citation |
|---|---|---|---|---|
| Always APPROVE (sanity line) | 36.2% (29/80) | 36.2% (29/80) | 23.5% (8/34) | 23.5% (8/34) |
| Baseline: regex + single-bill rules (no SQL) | 93.8% (75/80) | 88.8% (71/80) | 88.2% (30/34) | 85.3% (29/34) |
| **Expense Claim Checker** | **100.0% (80/80)** | **100.0% (80/80)** | **100.0% (34/34)** | **100.0% (34/34)** |

- **The database layer is the difference.** Every baseline error is a duplicate (R5) or a daily meal cap
  across claims (R6), and both need SQL: +11.8 points on test.
- **The dev set was fixed, not the test set.** On dev the system started at 97.5% decision accuracy (78/80).
  Three extraction and field-check fixes, each with tests, took it to 100%.
- **Predictions:** [`predictions/test_predictions.csv`](predictions/test_predictions.csv) has
  `claim_id,decision,rule_id`, one row per sealed test claim, written by `make predict`.

> **Read 100% with care.** The bills come from our own generator in a few clean layouts, and we wrote both
> the policy and the labels. The score shows the system agrees with our labelling on our formats, not that
> it handles real bills. With 34 test claims, one claim is about 3 points. See
> [evaluation](docs/evaluation.md) and [limitations](docs/limitations.md).

## Policy
[`policy/POLICY.md`](policy/POLICY.md), version 1.1. Every decision cites exactly one rule.

| Rule | Checks | Decision |
|---|---|---|
| R0 | All rules passed | APPROVE |
| R1 | Claim form complete: employee ID, grade, trip purpose, travel dates | NEEDS_INFO |
| R2 | Bill readable: vendor, date, total (cabs: also the ride start time) | NEEDS_INFO |
| R3 | Bill dated within the trip, ±1 day | REJECT |
| R4 | Submitted within 30 days of the latest bill | REJECT |
| R5 | No duplicate bill (same vendor, number, date, amount) | REJECT |
| R6 | Meals at most ₹800 per employee per day, across claims and history | REJECT |
| R7 | No alcohol | REJECT |
| R8 | Cabs only at night (21:01–05:59) or to/from an airport or railway station | REJECT |
| R9 | A single cab ride at most ₹1,500 | REJECT |
| R10 | Hotel above ₹4,000 per night needs a prior approval ID | NEEDS_INFO |
| R11 | Train class within the grade's entitlement | REJECT |
| R12 | Hotel bill above ₹1,000 shows a GSTIN | NEEDS_INFO |
| R13 | Total is clear (not several disagreeing totals) | NEEDS_INFO |
| **R14** *(v1.1)* | A Saturday or Sunday bill needs a manager's note | NEEDS_INFO |
| **R15** *(v1.1)* | Every bill in INR | NEEDS_INFO |
| **R16** *(v1.1)* | Hotel nights at most the trip's nights + 1 | REJECT |

R14–R16 were added during the build without renumbering. They came with a data-layer change
(`claims.manager_note`, `bills.currency`) made by a migration, with no rewrite of existing tables, queries
or indexes. Exact boundaries are in [`contracts/interfaces.md`](contracts/interfaces.md) §4.

## Data layer
**Store:** PostgreSQL ([`db/schema.sql`](db/schema.sql)). Claims, bills and decisions are relational with
foreign keys. The cross-claim rules are aggregates, which suit SQL, and duplicates are enforced by the
database itself.

| Table | Holds | Rows |
|---|---|---|
| `claims` | one claim form each | 114 |
| `bills` | bill text, extracted fields, `is_duplicate` / `duplicate_of` | 122 |
| `decisions` | decision, rule ID, reason, model version | one per decide call |
| `audit_log` | rule hits, input hash, actor (`api` / `batch`) | one per decision |
| `claims_history` | past claims, synthetic | 50,000 |

Each index was measured with `EXPLAIN (ANALYZE, BUFFERS)`: dropped for "before", created for "after", on
the loaded database. Plans are in [`db/plans/`](db/plans/).

| Query | Index | Plan before → after |
|---|---|---|
| Duplicate check against history (`find_duplicate_bill`) | `idx_history_duplicate` | Seq Scan **1.578 ms** → Index Scan **0.006 ms** |
| Daily meal total, history part (`meal_total_for_day`) | `idx_history_employee_date_category` | Seq Scan **1.685 ms** → Index Scan **0.042 ms** |
| Bills of a claim (`get_claim`) | `idx_bills_claim` | Seq Scan 0.010 ms → Bitmap Index Scan 0.007 ms |
| Claims by employee and dates (`claims_by_employee`) | `idx_claims_employee_submitted` | Seq Scan → still Seq Scan (114 rows): **dropped** |

The whole `meal_total_for_day` query goes from 1.605 ms to 0.026 ms. **Partitioning at 50M rows:** range
by month on `claim_date`, demonstrated on a copy of the history with partition pruning
([design](docs/data_model.md#partitioning-design-50m-rows)).

## Repository layout
```
contracts/    data formats and interfaces every member codes against
policy/       the reimbursement policy (R0–R16)
data/         synthetic claims, bills and labels (committed); history and caches are recreated
db/           schema, migrations, indexes, query plans, partitioning demo
scripts/      generate, split, relabel, extract_all, load, decide_all, capture_plans
src/
  extract/    regex and LLM extraction
  rules/      one module per rule
  engine/     decide() with precedence; the baseline
  eval/       evaluation against labels
  db/         parameterised queries (PostgreSQL)
  api/        FastAPI app, services, storage, UI at /ui/
tests/        rules, extraction, engine, queries, API contract, fuzzing, docs drift
predictions/  the sealed test set's predictions
docs/         architecture, data model, API, evaluation, runbook, limitations
```

## Documentation
| Document | Contents |
|---|---|
| [Architecture](docs/architecture.md) | components, data flow, design decisions |
| [Data model](docs/data_model.md) | schema, constraints, duplicates, cross-claim SQL, indexes, partitioning |
| [API reference](docs/api.md) | endpoints, request and response examples, errors, logs |
| [Evaluation](docs/evaluation.md) | metric, baselines, results, error analysis, dev iterations |
| [Runbook](docs/runbook.md) | setup, run, test, Docker, CI, deploy, troubleshooting |
| [Known limitations](docs/limitations.md) | where the system fails and why |
| [DATA.md](DATA.md) | how the data was generated, relabelled and split |
| [AI_USAGE.md](AI_USAGE.md) | AI tools used and where the agent was wrong |
| [CONTRIBUTING.md](CONTRIBUTING.md) · [team plan](docs/team/) | branching, PRs and ownership; how we planned the day |

## Team and ownership
| Member | Workstream owned | Built |
|---|---|---|
| Member 1 (`krishna-veni28`) | [Data & Database](docs/team/workstream-1-data-and-database.md) | The data layer the system runs on: a seeded synthetic claims generator (100 claims with scenario-based labels and messy cases such as missing fields, unclear or conflicting totals and duplicate bills); the sealed dev/test split; the 50,000-row history generator; the loader; `db/schema.sql` with its constraints and the partial unique index that catches duplicate bills; `src/db/queries.py`, including the cross-claim SQL (duplicate lookup, daily meal total); the first indexes; and `DATA.md` |
| Member 2 (`Jahnavi7-dev`) | [Extraction & Decision Engine](docs/team/workstream-2-extraction-and-engine.md) | The policy and contracts; extraction (regex, and Gemini with regex fallback, a cache and rate limiting); the 16-rule engine with fixed precedence; the baseline; the evaluation harness; policy v1.1 (R14–R16) end to end; the v1.1 data-layer additions built on Member 1's generator and schema (migration, relabelling, v1.1 claims, history loading, before/after index plans); an early API draft; the final README and docs polish |
| Member 3 (`vijay-sb`) | [API & Production](docs/team/workstream-3-api-and-production.md) | The API architecture (app factory, routers, services, dependency injection, config, request-ID logging), PostgreSQL storage, contract tests and fuzzing, the UI, Makefile, Dockerfile, CI; contract-conformant queries and `decide_all`; dev-set error fixes, the sealed test run and the predictions file; the data-model docs and partitioning design; the Render deploy setup |

Work moved between workstreams during the day; each row lists what that member committed.

## Known limitations
- **Synthetic data:** our own generator, policy and labels. The 100% shows agreement with our labelling on
  clean layouts, not robustness to real bills.
- **Small test set:** 34 claims, one or two per rule for most rules.
- **The LLM path isn't evaluated:** every reported number uses regex extraction.
- **Regex extraction depends on layout:** an unusual label gives a missing field, so the claim becomes
  NEEDS_INFO (R2) rather than a wrong approval.

More, including API and production limits: [docs/limitations.md](docs/limitations.md).
