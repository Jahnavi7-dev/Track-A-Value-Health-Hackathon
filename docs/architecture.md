# Architecture

## Overview
An employee submits a claim: the claim form plus one or more bills (text or PDF). The
system reads each bill into structured fields (vendor, date, time, amount, category, GST
number and so on), checks the claim against every numbered rule in `policy/POLICY.md`, and
returns **APPROVE**, **REJECT** or **NEEDS_INFO** with the single rule relied on and a
one-line reason. Every decision is stored with an audit record. **The LLM extracts; the
code decides.**

## Components
| Component | Location | Responsibility | Status |
|---|---|---|---|
| API app | `src/api/main.py` | `create_app()`: middleware, error handlers, routers | in repo |
| Routes | `src/api/routes/system.py`, `claims.py` | HTTP only: parse the request, call one service, return its result | in repo |
| Services | `src/api/services.py` | What the API does, without HTTP: create a claim, decide and store, health rules | in repo |
| Dependencies | `src/api/deps.py` | The injected collaborators: storage, extractor, decision engine, database ping | in repo |
| Submission contract | `src/api/submission.py` | Validation against `contracts/claim_submission.schema.json`; bill text from PDFs | in repo |
| Errors | `src/api/errors.py` | One JSON error shape for every status; 500s never show a traceback | in repo |
| Showcase UI | `src/api/ui/`, mounted by `main.mount_ui` | One static page at `/ui/` that calls the public endpoints | in repo |
| Request context | `src/api/middleware.py`, `logging_setup.py` | `X-Request-ID` on every response; JSON logs carrying the request ID | in repo |
| Storage adapter | `src/api/storage.py` | The one place that decides where claims live (PostgreSQL, or memory without a database); `/health` reports it | in repo |
| Extraction | `src/extract/` | LLM extraction (Gemini, Groq or Ollama) validated against `claim.schema.json`, with cache and regex fallback; `pdf_to_text` | in repo |
| Rule engine | `src/rules/`, `src/engine/` | One function per rule, precedence order, `decide()` (read-only) | in repo |
| Evaluation | `src/eval/` | Accuracy and rule-citation accuracy against labels and baselines; never writes | in repo |
| Configuration | `src/config.py` | The only module that reads environment variables; validates every value | in repo |
| Database access | `src/db/queries.py` | Parameterised queries, duplicate index, meal-cap SQL (`contracts/interfaces.md` §3) | Member 1, not in repo yet |
| Batch scripts | `scripts/` | Load data, extract, decide and predict in batch | Members 1 and 2, not in repo yet |
| Setup and delivery | `Makefile`, `Dockerfile`, `.github/workflows/ci.yml` | One-command setup, container image, CI | in repo |

## Data flow (API)
```mermaid
flowchart LR
  C[Client] -->|POST /claims| V[Validate against claim_submission.schema.json]
  V -->|422 on bad input| C
  V --> P[pdf_to_text for PDF bills]
  P --> X[extract: LLM, regex fallback]
  X --> I[insert_claim: duplicate flag]
  I --> S[(Storage: PostgreSQL; memory without a database)]
  C -->|POST /claims/id/decide| G[get_claim]
  S --> G
  G --> D[decide: rules + precedence, read-only]
  D --> SD[save_decision: decision + audit, actor=api]
  SD --> S
  D -->|decision.schema.json| C
```

Storage goes through one adapter (`storage.open_db()`, the `get_db` dependency). It returns an
object with Member 1's function signatures (`contracts/interfaces.md` §3), either
`src/db/queries.py` on a per-request connection or the in-memory `src/engine/fake_db.py`.
- **Choosing a backend:** PostgreSQL when the database answers and has the schema, decided once
  per process.
- **Transactions:** the API opens one for each write (`storage.transaction`). `new_ids` and
  `insert_claim` share one, and so do `save_decision`'s decision and audit rows.
- **IDs:** `new_ids` takes a transaction-scoped advisory lock, so two requests never get the same
  claim ID.
- **Extraction happens first:** it can be a slow LLM call, so it runs before that transaction
  opens.

## API layers
```
routes/ (HTTP: paths, status codes, OpenAPI docs)
   │  calls
services.py (what the API does; no HTTP)
   │  receives, through FastAPI Depends
deps.py → storage.get_db() · extract_claim · engine.decide · ping_database
```
Routes never import the engine or the extractor directly. They get them from `deps.py`, so
the production wiring is in one file, and tests replace a collaborator with
`app.dependency_overrides[deps.get_decider] = ...` instead of patching module internals.
The services are plain functions, unit-tested without HTTP (`tests/test_api_services.py`).

## Request handling
Each request passes through `RequestContextMiddleware`, which assigns a request ID (the
caller's `X-Request-ID` if it is a safe token), puts it in a context variable, and logs one
`request` line with status and latency when the request ends. A log-record factory stamps
the ID on every log record at creation, so lines from the extractor and the engine, which
know nothing about HTTP, can still be traced to the request. Errors always come back as
JSON `{"error", "detail"}`. A 500 never contains a traceback: its `detail` quotes the request
ID, and the traceback is in the server log under that ID.

## Design decisions
- **LLM for extraction only; deterministic rules for decisions.** Reading free-text bills is
  where an LLM adds value. Decisions must be repeatable, cite the right rule and be
  unit-tested, so each rule is plain Python with tests, and the same claim always gets the
  same decision.
- **The contract is the validator.** `POST /claims` validates the body against
  `contracts/claim_submission.schema.json` directly, and OpenAPI shows that same schema, so
  the documentation, the validation and the contract cannot drift apart. Tests check every
  response against `contracts/*.schema.json`.
- **Missing form fields are not an HTTP error.** A claim with a missing employee ID is
  stored, and the engine returns NEEDS_INFO under R1. That is a business answer the
  submitter can act on, not a malformed request.
- **Duplicates are flagged at insert, not rejected.** A duplicate bill is stored with
  `is_duplicate = true`, and R5 rejects the claim with a reason. Nothing crashes, and the
  audit trail keeps both copies.
- **`decide()` is read-only; the caller saves.** Only `POST /claims/{id}/decide` (actor
  `api`) and the batch script (actor `batch`) store decisions, so evaluation can never
  change the database.
- **`/health` reports what the service needs.** It returns 503 only when claims are stored
  in a database that is down. With in-memory storage (no database at start-up) it reports
  the database state but stays 200 (`contracts/interfaces.md` §3).
- **Works with no LLM key.** `LLM_PROVIDER=none` is the default, so setup, tests, the API and
  CI run on regex extraction alone.
- **Python 3.10 everywhere.** It is the lowest supported version: dependencies are pinned to
  the last releases that support it, and CI and the Docker image run it.

See also: [data model](data_model.md) · [API reference](api.md) · [evaluation](evaluation.md) ·
[runbook](runbook.md) · [known limitations](limitations.md).
