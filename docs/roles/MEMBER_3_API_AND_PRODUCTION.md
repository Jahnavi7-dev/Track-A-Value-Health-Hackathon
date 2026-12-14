# Member 3: API & Production

**Name:** ________________ **GitHub:** ________________ **Branch:** `api`

You turn our pieces into something "a ValueHealth engineer could pick up and run on Monday". Code quality, documentation & reproducibility is 20% of the score and is almost all yours, and every CORE production item in the brief is on your list. You are also the **integrator**: the final README and the fresh-clone check are yours.

---

## 0. Before you start (read once)

- **You do not wait for anyone.** Build the API against a **stub** `decide()` that returns a fixed decision matching `contracts/decision.schema.json`. Swap in the real one after PR #2 is merged.
- You may only edit: `src/api/`, `src/config.py`, `tests/test_api*.py`, `Dockerfile`, `.github/`, `requirements.txt`, `.env.example`, `.gitignore`, `scripts/setup.sh` (or `Makefile`), `README.md`, `docs/architecture.md`, `docs/api.md`, `docs/runbook.md`, `docs/limitations.md`.
- `docker-compose.yml` belongs to Member 1. To add the app service, **ask them** or do it after PR #1 is merged, in your PR.
- Must follow: endpoint table in `contracts/interfaces.md` §3, env vars in §5.

---

## 1. Task list (in order)

### Task 3.1: Skeleton + config (10:15–11:00)
- [ ] Clone the official repo, `git checkout -b api`.
- [ ] `.gitignore`: `.env`, `__pycache__/`, `data/cache/`, `data/history*.csv`, `*.pyc`, `.venv/`.
- [ ] `.env.example` with **every** variable from interfaces.md §5, values blank or dummy. Commit it.
- [ ] `src/config.py`: reads env vars (`pydantic-settings` or `os.environ`), with clear errors if a required one is missing.
- [ ] Logging: one setup function, JSON or `key=value` lines, level from `LOG_LEVEL`. Log every decision (`claim_id, decision, rule_id, model_version`) and every failure. The brief: *"log what the system decides"*.
- [ ] **Check git history for secrets now and again before the freeze:** `git log -p | grep -i -E "api_key|password|secret"` should show only `.env.example` placeholders.

### Task 3.2: API with a stub engine (11:00–13:00)
`src/api/main.py` (FastAPI):
- [ ] `GET /health` → `{"status":"ok","db":"ok"|"down"}`. Actually ping the DB (`SELECT 1`); return 503 if down.
- [ ] `GET /version` → `{"commit_sha": ..., "model_version": ...}`. Commit SHA from env `GIT_SHA` (set by the setup script/Dockerfile via `git rev-parse --short HEAD`), fallback to calling git, fallback `"unknown"`. `model_version` imported from the engine.
- [ ] `POST /claims`: validate with pydantic models generated from `contracts/claim.schema.json`. Reject bad input with **422 and a clear message** (missing fields in the *form* are allowed through, because the rules must return NEEDS_INFO, but malformed JSON / wrong types are 422).
- [ ] `POST /claims/{claim_id}/decide` → decision JSON. 404 if the claim is unknown.
- [ ] `GET /claims/{claim_id}`, `GET /employees/{employee_id}/claims?start=&end=` (validate dates).
- [ ] Global exception handler: return JSON `{"error": ..., "detail": ...}` and log it. **No stack traces to the client, no crashes.**
- [ ] LLM down / rate-limited → the engine falls back to regex; the API still answers. Log a warning.
- [ ] Parameterised queries only (you mostly call Member 1's functions, so don't write raw SQL strings yourself).
- [ ] OpenAPI at `/docs`: add a `summary`, `description` and an example body to every endpoint.

### Task 3.3: Tests + one command (13:00–14:30)
- [ ] `tests/test_api_smoke.py` (CORE): with FastAPI `TestClient`, `/health` 200, `/version` has both keys, post a mock claim → decide → response matches `decision.schema.json`, bad input → 422, unknown claim → 404.
- [ ] One command to run **all** tests: `pytest -q` (or `make test`). Rule tests (Member 2) + API smoke (you) + query tests (Member 1).
- [ ] **One command to set up and run** (CORE "reproducible setup"): `scripts/setup.sh` or `Makefile`:
  ```
  make setup   # cp .env.example .env (if missing) → docker compose up -d db → wait for healthy
               # → pip install -r requirements.txt → psql schema.sql + indexes.sql
               # → generate_claims → split → generate_history → load
  make run     # uvicorn src.api.main:app
  make test    # pytest -q
  make eval    # python -m src.eval.evaluate --split dev
  ```
  Everything must work with **no LLM key** (`LLM_PROVIDER=none` → regex), so judges can run it.
- [ ] `requirements.txt` **pinned** (`fastapi==x.y.z`). Collect packages from Member 1 and 2. Check with `pip freeze`.

### Task 3.4 (STRETCH): Docker + CI (14:30–15:15)
- [ ] `Dockerfile` for the app (python:3.11-slim, non-root user, `GIT_SHA` build arg). Add an `app` service to `docker-compose.yml` with `depends_on: db: condition: service_healthy`.
- [ ] `.github/workflows/ci.yml`: on every push: set up Python, `pip install`, `ruff check .`, `pytest -q` with a Postgres service container.

### Task 3.5: Integrate (after PR #2, ~15:00–16:00)
- [ ] `git fetch && git rebase origin/main`, swap the stub for the real `decide()`, and run the smoke test against the real DB.
- [ ] **Open PR #3 `api → main`.** Ask Member 1 to review.
- [ ] Optional: deploy (Render / Railway / HF Spaces). URL at the top of the README. It must serve the last commit before 18:00. Don't spend more than 30 min on this; unavailable is not penalised.

### Task 3.6: Docs folder (14:00–17:00, write as you go)
Each must describe **only what exists in the repo** (the brief marks down docs that describe things the repo doesn't contain):
- [ ] `docs/architecture.md`: diagram (text/mermaid): bill → extract (LLM/regex) → claims/bills tables → rules (Python + SQL) → decision + audit (one transaction) → API. Why LLM-extract + rule-decide.
- [ ] `docs/api.md`: every endpoint, request/response examples, error codes.
- [ ] `docs/runbook.md`: setup, run, test, eval, reset the DB, rotate the key, what to do if the LLM is down / DB is down / a duplicate error appears.
- [ ] `docs/limitations.md`: collect from all three (synthetic data, small test set: 1 claim ≈ 3%, LLM non-determinism, policy ambiguity…).
- [ ] Links to `docs/data_model.md` (M1) and `docs/evaluation.md` (M2).

### Task 3.7: Final README + fresh-clone check (16:30–17:45)
README sections required by the brief (item 8): **approach · deployed URL (if any) · how to run it · results on the dev set · known limitations · schema and index rationale with query plans · which member built which part.** Get each member's section by 16:45, then assemble.

**17:30 fresh-clone check (do not skip):**
```bash
cd /tmp && git clone <repo> check && cd check
make setup && make test && make run   # in another terminal: curl localhost:8000/health
```
If anything fails, fix it before 18:00. **Last commit must be before 18:00 on `main`.**

---

## 2. Definition of done
- [ ] `/health`, `/version` (commit SHA + model version), all endpoints documented in OpenAPI
- [ ] Input validation, clear errors, no crashes, decisions logged
- [ ] No secrets in the repo or its history; `.env.example` committed
- [ ] Pinned `requirements.txt`; one command to set up, one to test, works on a fresh clone without an LLM key
- [ ] API smoke test + all tests run with one command
- [ ] docs/: architecture, data model (link), API reference, evaluation (link), runbook, limitations
- [ ] README complete with all item-8 sections
- [ ] Stretch: Dockerfile + CI, deployed URL
- [ ] Your `AI_USAGE.md` entry

## 3. Face-to-face prep
Be ready to: add a new endpoint live; explain how `/version` gets the SHA; show how a bad request is handled; explain the setup script line by line; explain how secrets are kept out of git.
