# Workstream 3: API & Production

**Owner:** Member 3 · **Branch:** `api`

Scope: the REST API, configuration, logging, tests setup, the Makefile, CI, the `docs/` folder, and final integration (README and fresh-clone verification).

**Two data versions** ([`event-guide.md`](event-guide.md) §2, [`contracts/interfaces.md`](../../contracts/interfaces.md) §0). The API is the same in both. What changes for you:
- the Makefile branches on `DATA_VERSION`;
- under **Version O** the repo comes from the organisers' starter template, so you merge our files into theirs;
- under **Version O** the test set arrives at 17:00, so the fresh-clone check runs **after** the predictions are merged.

**At kickoff (09:00–09:45), you ask the coordinator which version applies** and post the answer in the team chat.

Times are in [`delivery-plan.md`](delivery-plan.md).

---

## 0. Working agreements

- **You do not wait for anyone.** Build the API against a **stub** `decide()` that returns a fixed decision matching `contracts/decision.schema.json`. Swap in the real one after PR #2 is merged.
- You may only edit: `src/api/`, `src/config.py`, every `__init__.py`, `tests/test_api*.py`, `tests/conftest.py`, `pytest.ini`, `Makefile`, `Dockerfile`, `.github/`, `requirements.txt`, `.env.example`, `.gitignore`, `README.md`, `docs/architecture.md`, `docs/api.md`, `docs/runbook.md`, `docs/limitations.md`.
- The other two **request** changes to the shared files you own (`.gitignore`, `requirements.txt`, `conftest.py`, `pytest.ini`, `__init__.py` files, `Makefile`). Make them quickly.
- `docker-compose.yml` belongs to Member 1. To add the app service, **ask them** or do it after PR #1 is merged, in your PR.
- Must follow: `contracts/claim_submission.schema.json` (POST body), the endpoint table in `contracts/interfaces.md` §3, env vars in §5.
- **The API is the only HTTP caller that stores decisions:** `POST /claims/{claim_id}/decide` calls `save_decision(..., actor="api")`. `decide()` itself never writes.
- **Python 3.10+.** Code must run on 3.10: no 3.11-only features such as `tomllib`, `ExceptionGroup`/`except*` or `typing.Self`.

---

## 1. Task list (in order)

### Task 3.1: Skeleton + config (09:45–11:00)
- [ ] Clone the repository and create the branch: `git checkout -b api`.
- [ ] **O:** the starter template already has `.env.example`, `docs/` and a README. Merge our content into those files rather than replacing them.
- [ ] `.gitignore`: `.env`, `__pycache__/`, `data/cache/`, `data/extracted/`, `data/history*.csv`, `*.pyc`, `.venv/`. **Do not** ignore `data/claims/`, `data/bills/`, `data/labels/` or `data/provided/`; they are committed.
- [ ] `.env.example` with **every** variable from interfaces.md §5, values blank or dummy, `LLM_PROVIDER=none`, and `DATA_VERSION` set to the version confirmed at kickoff. Commit it.
- [ ] `src/config.py`, the **one** config file: reads env vars (`pydantic-settings` or `os.environ`), with clear errors if a required one is missing. Everyone imports settings from here.
- [ ] `pytest.ini`, `tests/conftest.py` and the `__init__.py` files for every package under `src/`.
- [ ] Logging: one setup function, JSON or `key=value` lines, level from `LOG_LEVEL`. Log every decision (`claim_id, decision, rule_id, model_version`) and every failure. The brief: *"log what the system decides"*.
- [ ] **Check git history for secrets now and again before the freeze:** `git log -p | grep -i -E "api_key|password|secret"` should show only `.env.example` placeholders.

### Task 3.2: API with a stub engine (11:00–13:00)
`src/api/main.py` (FastAPI):
- [ ] `GET /health` → `{"status":"ok","db":"ok"|"down"}`. Actually ping the DB (`SELECT 1`); return 503 if down.
- [ ] `GET /version` → `{"commit_sha": ..., "model_version": ...}`. Commit SHA from env `GIT_SHA` (set by the Makefile/Dockerfile via `git rev-parse --short HEAD`), fallback to calling git, fallback `"unknown"`. `model_version` imported from the engine.
- [ ] `POST /claims`: body validated against `contracts/claim_submission.schema.json` (pydantic models in `src/api/schemas.py`). Missing or null claim-form fields are allowed through, because the claim-form rule must return NEEDS_INFO. Wrong types, bad date/ID formats, unknown fields, or a bill with neither or both of `raw_text`/`pdf_base64` → **422 with a clear message**. Flow:
  1. `new_ids(conn, len(bills))` → `claim_id`, `bill_ids` (the client never sends IDs)
  2. for PDF bills: `pdf_to_text(base64-decoded bytes)` (Member 2)
  3. `extract_bill(raw_text)` per bill (falls back to regex if the LLM is down)
  4. build a `claim.schema.json` object (`source_file` = `filename`) → `insert_claim(conn, claim)`
  5. return `{"claim_id": ..., "bill_ids": [...]}` (201)
- [ ] `POST /claims/{claim_id}/decide`: `get_claim` (404 if unknown) → `decide(claim, conn)` → `save_decision(conn, decision, decision["all_rule_hits"], input_hash, actor="api")` → return the decision. `input_hash` = sha256 of the claim JSON with sorted keys.
- [ ] `GET /claims/{claim_id}` → `{"claim": get_claim(...), "decision": latest_decision(...) or null}`; 404 if unknown.
- [ ] `GET /employees/{employee_id}/claims?start=&end=` (validate dates).
- [ ] Global exception handler: return JSON `{"error": ..., "detail": ...}` and log it. **No stack traces to the client, no crashes.**
- [ ] LLM down / rate-limited → the extractor falls back to regex; the API still answers. Log a warning.
- [ ] Parameterised queries only. You call Member 1's functions, so don't write raw SQL strings yourself.
- [ ] OpenAPI at `/docs`: add a `summary`, `description` and an example body to every endpoint (use `contracts/samples/submission_example.json`).

### Task 3.3: Tests + one command (by 13:00, then after lunch)
- [ ] `tests/test_api_smoke.py` (CORE): with FastAPI `TestClient`, `/health` 200, `/version` has both keys, post `submission_example.json` → decide → response matches `decision.schema.json`, bad input → 422, unknown claim → 404.
- [ ] One command to run **all** tests: `make test` (`pytest -q`). Rule tests (Member 2) + API smoke (you) + query tests (Member 1).
- [ ] **One command to set up and run** (CORE "reproducible setup"), a `Makefile` only (no `scripts/setup.sh`):
  ```
  make setup   # cp .env.example .env (if missing) → docker compose up -d db → wait for healthy
               # → pip install -r requirements.txt
               # → psql db/schema.sql, db/migrations/*.sql (in order), db/indexes.sql
               # → DATA_VERSION=T: python scripts/generate_history.py   (seeded; claims/labels are committed)
               #   DATA_VERSION=O: python scripts/import_provided.py    (provided data → our formats)
               # → python scripts/extract_all.py                        (data/claims/ → data/extracted/)
               # → python scripts/load.py                               (claims + history: generated or provided)
               # never runs generate_claims.py or split.py
  make run     # uvicorn src.api.main:app
  make test    # pytest -q
  make decide  # python scripts/decide_all.py  (stores decisions with actor='batch')
  make eval    # python -m src.eval.evaluate --split dev  (never writes to the DB)
  make predict # python scripts/predict.py  (T: sealed test set; O: released test set → template format)
  ```
  Everything must work with **no LLM key** (`LLM_PROVIDER=none` is the default → regex), so judges can run it.
- [ ] `requirements.txt` **pinned** (`fastapi==x.y.z`). Collect packages from Members 1 and 2. Check with `pip freeze` on Python 3.10, the lowest version we support.

### Task 3.4 (STRETCH): Docker + CI (14:30–15:15)
- [ ] `Dockerfile` for the app (`python:3.10-slim` or newer, non-root user, `GIT_SHA` build arg). Add an `app` service to `docker-compose.yml` with `depends_on: db: condition: service_healthy`.
- [ ] `.github/workflows/ci.yml`: on every push: set up Python 3.10, `pip install`, `ruff check .`, `pytest -q` with a Postgres service container.

### Task 3.5: Integrate (after PR #2, ~15:15–16:15)
- [ ] `git fetch && git rebase origin/main`, swap the stub for the real `decide()`, and run the smoke test against the real DB.
- [ ] **Open PR #3 `api → main` (target ~16:15; all PRs merged by ~16:30).** Ask Member 1 to review.
- [ ] Optional: deploy (Render / Railway / HF Spaces). URL at the top of the README. `/version` must show the last commit before 18:00 (the judges check). Don't spend more than 30 min on this; unavailable is not penalised.

### Task 3.6: Docs folder (14:00–17:00, write as you go)
Each must describe **only what exists in the repo** (the brief marks down docs that describe things the repo doesn't contain). **O:** fill in the starter template's `docs/` files.
- [ ] `docs/architecture.md`: diagram (text/mermaid): submission → PDF-to-text (API only) → extract (LLM/regex) → `insert_claim` (duplicate flag) → claims/bills tables → `decide()` (Python rules + SQL, read-only) → `save_decision` by the caller (decision + audit, one transaction) → API. Why LLM-extract + rule-decide.
- [ ] `docs/api.md`: every endpoint, request/response examples, error codes.
- [ ] `docs/runbook.md`: set up, run, test, eval, batch decide, predict, **deploy**, reset the DB, switch LLM provider / rotate the key, what to do if the LLM is down / DB is down, how duplicates show up.
- [ ] `docs/limitations.md`: collect from all three (synthetic or provided data quality, small test set: 1 claim ≈ 3%, LLM non-determinism, meal cap counts earlier claims whatever their decision, …).
- [ ] Links to `docs/data_model.md` (M1) and `docs/evaluation.md` (M2).

### Task 3.7: Final README, predictions support, fresh-clone check (16:30–17:45)
README sections required by the brief: **approach · deployed URL (if any) · how to run it · results on the dev set · known limitations · schema and index rationale with query plans · which member built which part.** Each member sends you their section by 16:45; you paste it in and assemble.

**17:00 (Version O):** review the predictions PR **immediately** when Member 2 opens it (row count, format matches the template), so it is merged by ~17:15. Nothing else merges before it.

**Fresh-clone check (do not skip).** T: ~17:00. O: right after the predictions merge, ~17:20.
```bash
cd /tmp && git clone <repo> check && cd check
make setup && make test && make run   # in another terminal: curl localhost:8000/health
ls predictions/                       # the predictions file is on main
```
If anything fails, fix it before 18:00. **Last commit must be on `main` well before 18:00.**

---

## 2. Definition of done
- [ ] `/health`, `/version` (commit SHA + model version), all endpoints documented in OpenAPI
- [ ] `POST /claims` validates against `claim_submission.schema.json`, assigns IDs, extracts, stores
- [ ] Input validation, clear errors, no crashes, decisions logged and stored with `actor='api'`
- [ ] No secrets in the repo or its history; `.env.example` committed with `LLM_PROVIDER=none` and `DATA_VERSION`
- [ ] Pinned `requirements.txt`; `make setup` / `make test` / `make predict` work on a fresh clone without an LLM key, on Python 3.10+, for the data version in use
- [ ] API smoke test + all tests run with one command
- [ ] docs/: architecture, data model (link), API reference, evaluation (link), runbook (incl. deploy), limitations
- [ ] README complete with all required sections
- [ ] Stretch: Dockerfile + CI, deployed URL
- [ ] Your `AI_USAGE.md` entry

## 3. Review topics
Be able to: add a new endpoint live; explain how `/version` gets the SHA; show how a bad request is handled; explain the Makefile line by line, how it branches on `DATA_VERSION`, and why it doesn't regenerate claims; explain how secrets are kept out of git.
