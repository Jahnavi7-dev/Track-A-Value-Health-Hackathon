# Runbook

Everything goes through the `Makefile` (`make help` lists the targets). It needs Python
3.10+, Git and, for the database, Docker. No LLM key is needed.

## Check the machine
```bash
make doctor PYTHON=python3.10   # Python version, git, Docker, whether ports 8000 and 5432 are free
```

## Setup
```bash
make setup PYTHON=python3.10    # or just `make setup` if python3 is 3.10+
```
In order:
1. `venv`: creates `.venv` and installs the pinned `requirements.txt` (it also works when
   `.venv` was created by `uv`, which has no pip).
2. `env`: copies `.env.example` to `.env` if there is no `.env` (`LLM_PROVIDER=none`).
3. `db`: `docker compose up -d db` and waits until the database is healthy.
4. `schema`: applies `db/schema.sql`, then `db/migrations/*.sql` in order, then `db/indexes.sql`.
5. `data`: for `DATA_VERSION=T`, `scripts/generate_history.py` (seeded); for `O`,
   `scripts/import_provided.py`. Then `scripts/extract_all.py` and `scripts/load.py`.
   Committed claims, bills and labels are loaded, never regenerated.

The database service name and its host port are read from `docker-compose.yml` and `.env`
(`POSTGRES_PORT`, default 5433). If port 5433 is taken, set `POSTGRES_PORT` and the port in
`DATABASE_URL` in `.env` to a free one.

**Storage.** At its first request the API checks `DATABASE_URL`. If the database answers and
the schema is loaded, claims, decisions and audit rows go to PostgreSQL (`"storage":"postgres"`).
Otherwise it keeps them in memory, lost on restart, and logs a `storage_selected` warning with
the reason. The choice is made once per process, so restart the API after `make setup`.
`DATA_VERSION` is read from `.env`, or from `.env.example` on a fresh clone; an exported
variable overrides both.

## Run
```bash
make run                        # http://127.0.0.1:8000, OpenAPI docs at /docs
make run PORT=8001 HOST=0.0.0.0
curl -i localhost:8000/health   # 200 {"status":"ok","db":"ok","storage":"postgres"}
curl localhost:8000/version     # {"commit_sha": "<git short SHA>", "model_version": "rules-v2+regex"}
```
`make run` sets `GIT_SHA` from `git rev-parse --short HEAD`, which `/version` reports.

**UI:** open <http://localhost:8000/>. To present the system, open <http://localhost:8000/ui/?demo>:
it runs the six contract samples on load and shows 6/6 against `expected_decisions.csv` (checked on
the loaded database: the 114 committed claims don't change any sample's decision). Run it once on a
fresh database (`make db-reset`, then restart the API). The claims are stored, so a second run
correctly marks the same bills as duplicates (R5).

## Test
```bash
make test                                   # every automated test (pytest -q), no database or LLM key needed
make lint                                   # ruff lint + format check on the API code (blocking in CI)
make lint-all                               # ruff lint on the whole repo (reported in CI, not blocking)
.venv/bin/pytest tests/test_api_contract.py # API responses checked against contracts/*.schema.json;
                                            # the six contract samples replayed end to end over HTTP
make fuzz                                   # deeper fuzz run: 500 cases per endpoint (default in make test: 60)
```
`tests/test_api_fuzz.py` uses Schemathesis to generate requests from `/openapi.json`, valid and
invalid, and fails on any 5xx, an undocumented status code, or a body that doesn't match
the documented response. Runs are seeded, so a failure reproduces; the failure message
includes a `curl` command for it.

## Decide all claims
```bash
make decide     # scripts/decide_all.py
```
It decides every stored claim in `(submitted_on, claim_id)` order (`get_claim` → `decide` →
`save_decision`), storing each decision and its audit row in one transaction with
`actor='batch'`. Then it prints the counts and how many match `data/labels/all_labels.csv`
(114/114 on the committed data). Each run adds a new decision per claim; `GET /claims/{id}`
shows the latest.

## Evaluate
```bash
make eval       # dev split (80 claims); with no dev data, the six contract samples. Read-only.
```
After changing the extraction prompt or `LLM_PROVIDER`, re-run extraction and loading
(`make data`) before evaluating. Details: [evaluation](evaluation.md).

## Predict
```bash
make predict    # writes predictions/test_predictions.csv (Version T)
```
Under Version T this runs `python -m src.eval.evaluate --split test --system main --confirm-final`: it
decides every claim in the sealed test split and writes one `claim_id,decision,rule_id` row per test claim.
It also prints the test report, so **run it once, after all tuning**, and never change anything because of
what it shows. The output is deterministic with `LLM_PROVIDER=none`. Under Version O the organisers'
template needs `scripts/predict.py`, and the target says so if it's missing.

## Docker
```bash
make docker-build   # image expense-claim-checker:<sha> and :latest, Python 3.10, non-root (uid 10001)
make docker-run     # port 8000, settings from .env
```
The image contains only `src/` and `contracts/`, has `GIT_SHA` baked in for `/version`, and
has a Docker health check on `/health`.

## CI
`.github/workflows/ci.yml` runs on every push and pull request:

| Job | What it does |
|---|---|
| `lint` | ruff on the API code (blocking) and on the whole repo (reported, not blocking) |
| `test` | `pytest -q` on Python 3.10 and 3.12, with a PostgreSQL 16 service |
| `fresh-clone` | `make doctor`, `make setup`, `make test`, `make run`, then checks `/health` is ok and `/version` shows the commit |
| `docker` | builds the image, runs it, checks `/health` and that it does not run as root |

## Deploy
Not deployed at present. The image runs on any container host (Render, Railway, Fly.io):
build from the `Dockerfile` with the build argument `GIT_SHA=<commit>`, expose port 8000, set the
variables from `.env.example` in the host's settings (never commit them), and use `/health`
as the health check. `/version` must show the last commit before the freeze.

## Reset the database
```bash
make db-reset   # drops the database volume, then db + schema + data again (asks first)
```
Without a database the API keeps claims in memory, so restarting it resets them.

## Configuration and secrets
- `src/config.py` is the only module that reads environment variables. Each value is
  validated at start-up, and a bad one fails with a message naming the variable.
- `.env` is gitignored; `.env.example` lists every variable with safe defaults.
- **Switch LLM provider:** set `LLM_PROVIDER` (`none` | `gemini` | `groq` | `ollama`),
  `LLM_API_KEY` and `LLM_MODEL` in `.env`, restart the API, and check `/version`
  (`model_version` names the model).
- **Rotate the key:** create a new key with the provider, put it in `.env` (and in the
  deployment's settings), restart, then revoke the old key.
- Commits made with Claude Code are checked by `.claude/hooks/guard_commit.sh`, which
  blocks staged keys, tokens and `.env` files. Check history with
  `git log -p | grep -i -E "api_key|password|secret"`.

## Logs
The API writes one JSON object per line to stderr, with level from `LOG_LEVEL`. Every
response has an `X-Request-ID` header; find everything that happened for a request with:
```bash
make run 2> api.log
grep '"request_id": "<id>"' api.log
```
Events are listed in [the API reference](api.md#request-ids-and-logs).

## Troubleshooting
| Symptom | Cause | Action |
|---|---|---|
| `make setup` fails: "Python 3.10+ needed" | `python3` is older than 3.10 | `make setup PYTHON=python3.10` (or 3.11, 3.12) |
| `make setup` fails installing packages | Python too new or too old for a pin | Use Python 3.10–3.12; `make clean && make setup` |
| `make run`: address already in use | Something else is on port 8000 | `make run PORT=8001` (`make doctor` shows the ports) |
| Database container won't start: "port is already allocated" | Another PostgreSQL is on port 5433 | Set `POSTGRES_PORT` and the port in `DATABASE_URL` in `.env` to a free port (e.g. 5435), then `make setup` |
| `/health` 503 | Claims are stored in PostgreSQL and it is down | `docker compose ps`, `docker compose logs db`, then `make db` |
| `/health` shows `"storage":"memory"` | The database wasn't usable when the API started (see the `storage_selected` warning in the log) | `make db schema data`, then restart the API |
| Extraction falls back to regex | LLM unavailable, rate-limited, or `LLM_PROVIDER=none` | Look for the fallback WARNING in the log; check the key and `LLM_RPM`; the API still answers |
| A 500 response | Unexpected error | Take the request ID from `detail` and `grep` the log for it; the traceback is there |
| Bill stored with `is_duplicate = true` | Same vendor, bill number, date and amount as an earlier bill or history row | Expected: R5 rejects the claim; `duplicate_of` names the original |
