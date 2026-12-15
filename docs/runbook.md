# Runbook

<!-- Owner: Member 3. Keep in sync with the Makefile. -->

## Setup
<!-- make setup: .env → Postgres → schema, migrations, indexes → generate_history → extract_all → load.
     Committed claims, bills and labels are loaded, never regenerated. -->
## Run
## Test
```bash
make test                                   # every automated test (pytest -q), no database or LLM key needed
.venv/bin/pytest tests/test_api_contract.py # API responses checked against contracts/*.schema.json;
                                            # the six contract samples replayed end to end over HTTP
FUZZ_EXAMPLES=500 .venv/bin/pytest tests/test_api_fuzz.py   # deeper fuzz run (default 60 cases per endpoint)
```
`tests/test_api_fuzz.py` uses Schemathesis to generate requests from `/openapi.json`, valid and
invalid, and fails on any 5xx, an undocumented status code, or a body that doesn't match
the documented response. Runs are seeded, so a failure reproduces; the failure message
includes a `curl` command for it.
## Decide all claims
<!-- make decide: stores decisions with actor='batch'. -->
## Evaluate
<!-- make eval: read-only. After changing the extraction prompt or LLM_PROVIDER, re-run extract_all + load. -->
## Reset the database
## Configuration and secrets
<!-- src/config.py is the only config file. LLM_PROVIDER=none by default. -->
## Troubleshooting
| Symptom | Cause | Action |
|---|---|---|
| `/health` returns 503 | Database down | |
| Extraction falls back to regex | LLM unavailable, rate-limited, or `LLM_PROVIDER=none` | |
| Bill stored with `is_duplicate = true` | Same vendor, bill number, date and amount as an earlier bill or history row | Expected: R5 rejects the claim; `duplicate_of` names the original |
