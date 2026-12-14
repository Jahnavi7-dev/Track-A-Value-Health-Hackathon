# Runbook

<!-- Owner: Member 3. Keep in sync with the Makefile. -->

## Setup
<!-- make setup: .env → Postgres → schema, migrations, indexes → generate_history → extract_all → load.
     Committed claims, bills and labels are loaded, never regenerated. -->
## Run
## Test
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
