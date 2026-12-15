# AI_USAGE.md

## Tools used
| Member | Tools / agents | Used for |
|---|---|---|
| Member 1 | ChatGPT (chat),Claude(chat) |Synthetic claims data generator (scripts/generate_claims.py), train/test split (scripts/split.py), database schema (db/schema.sql) and SQL queries; |
| Member 2 | Claude Code (VS Code extension), Claude (chat) | Extraction (regex + Gemini), rule engine, tests; planning and reviewing the agent's output |
| Member 2 (Jahnavi), API contributions | Claude Code (VS Code extension), Claude (chat) | FastAPI service, smoke tests, Makefile, pinned requirements |
| Member 3 | Claude Code (CLI) with a project `CLAUDE.md`, hooks (ruff after every edit; a commit guard that blocks secrets), a `contract-guardian` review subagent and a `fresh-clone-check` skill, all in `.claude/` | Planning the API & Production workstream and building it from the start (`api` branch, from 00:46 on 15 Dec): config and logging, request-ID middleware, the API's app factory, routers, service layer and dependency injection, contract tests, fuzzing, Makefile, Dockerfile, CI, docs; reviewing every change against `contracts/` before each PR |

## 3 places the agent was wrong and how we caught it

### 1. (Member 1)  Bill ID sequence started behind existing records
- **What we asked:**Create a PostgreSQL sequence to generate unique bill IDs for newly inserted bills.
- **What the agent did wrong:**The sequence started at 1 even though the database already contained bill IDs up to BILL-00108. This could cause duplicate ID generation.
- **How we caught it:**We checked the sequence value against the maximum bill ID in the bills table. The sequence was at 3 while existing records went up to 108.
- **Fix:**We used PostgreSQL setval() to synchronize the sequence with the maximum existing bill ID. We then tested ID generation and confirmed that new IDs started after the existing records.

### 2. (Member 2) LLM extraction silently fell back to regex
- **What we asked:** Build an LLM extractor that reads the provider, model and key from configuration, with a regex fallback.
- **What the agent did wrong:** `src/config.py` read environment variables but never loaded `.env`, so the provider was always `none`. Every bill went through the regex path with no warning, and the output looked correct.
- **How we caught it:** No file appeared in `data/cache/` after a "Gemini" call, and printing the environment showed `provider: None | key set: False`.
- **Fix:** Load `.env` in `src/config.py` (python-dotenv, without overriding existing variables), log the provider and model at INFO, and log a WARNING with the reason on every fallback.

### 2b. (Member 2) One slow Gemini call froze the whole pipeline
- **What we asked:** Run the full extract → decide pipeline on the 6 sample claims with Gemini.
- **What the agent did wrong:** The 30-second timeout only applied to the Groq and Ollama calls; the Gemini SDK call had none. After a `503 UNAVAILABLE`, one call hung and blocked the run.
- **How we caught it:** A 6-bill run was still going after 5 minutes.
- **Fix:** SDK-level timeout (`HttpOptions`), at most 2 retries with backoff on 503/429, a shared requests-per-minute limiter, parallel extraction, regex fallback per bill, and no caching of fallback results. Covered by mocked tests.

### 2c. (Member 2) Model settings that "should" work did not
- **What we asked:** Speed up extraction by turning model "thinking" off, and use a model listed for our API key.
- **What the agent did wrong:** It sent `thinking_budget=0`, which `gemini-3.5-flash-lite` rejects with a bare `400 INVALID_ARGUMENT`. Earlier, `gemini-2.5-flash-lite` appeared in the key's model list but returned `404 NOT_FOUND` when called.
- **How we caught it:** Real-call checks reported 0 bills from Gemini, and one diagnostic call without the thinking setting succeeded.
- **Fix:** On a 400 to a request with a thinking setting, retry once without it (taking a rate-limiter slot) and remember that per model. Verify a model with one real call before trusting it.

### 3. (Member 2, API contributions) The agent reported the environment wrongly
- **What we asked:** Start the API once and check that `/health` and `/version` respond.
- **What the agent did wrong:** It stated "no Postgres running" without checking. Its own check printed two lines showing a Homebrew PostgreSQL 17 listening on port 5432, directly above its "(none above = no Postgres running)" conclusion. It also masked the database password with plain text replacement; because the user, password and database name are all `claims`, the real error (`role "claims" does not exist`) became `role "***" does not exist` and looked like a secret problem.
- **How we caught it:** We asked the agent to list everything it had got wrong during the API build, and compared its summary with the raw command output.
- **Fix:** No code change was needed: the bad masking was in the agent's diagnostic script, not in the API. When `/health` can't reach the database, the API logs `db_ping_failed` with only the exception type (`error`), never `DATABASE_URL` or the driver's message, so nothing can leak or be garbled. The wrong "no Postgres running" conclusion is a review habit, not code: check the raw command output before accepting the agent's summary.

### 3b. (Member 2, API contributions) A claim-ID generator that breaks the contract
- **What we asked:** Assign IDs to new claims submitted through `POST /claims`.
- **What the agent did wrong:** `fake_db.new_ids` could return IDs in the CLM-9001–9999 range reserved for the mock claims, and after CLM-9000 it jumped to CLM-10000, which breaks the four-digit pattern in `contracts/claim.schema.json`. The tests never reached that range.
- **How we caught it:** In the same self-review, we asked for bugs still in the code; the agent then reproduced both cases.
- **Fix:** `new_ids` never issues CLM-9001–9999 and raises `IdSpaceExhausted` (naming the last valid ID) instead of going past CLM-9000 or BILL-99999; a failed call uses up no IDs. `tests/test_fake_db_ids.py` covers both edges, including the "CLM-9000 already stored" case.

### 3c. (Member 2, API contributions) A health check that would fail the fresh-clone check
- **What we asked:** `/health` should ping the database and report its status.
- **What the agent did wrong:** `.env.example` sets `DATABASE_URL`, so `/health` returned 503 on a fresh clone without Postgres, even though the API works fully with in-memory storage. The agent also added a `storage` key and a `not_configured` value that the contract doesn't define, and presented the gap as a deliberate choice.
- **How we caught it:** Reviewing the agent's summary against `docs/team/workstream-3-api-and-production.md` (the fresh-clone step `curl localhost:8000/health`) and `contracts/interfaces.md` §3.
- **Fix:** Member 3 changed `/health` to return 503 only when claims are stored in the database (`storage` = `postgres`). With today's in-memory storage it answers 200 and reports a down database as `"db": "down"`, so a fresh clone passes `curl localhost:8000/health` even though `.env.example` sets `DATABASE_URL`. The `storage` key and that rule were added to `contracts/interfaces.md` §3 in the same PR (see 4c), so the contract now matches the code, not the other way round.

### 4. (Member 3) A requirements file that couldn't install on Python 3.10 was committed
- **What we asked:** Merge the pinned `requirements.txt` from `main` with ours and check it installs on Python 3.10.
- **What the agent did wrong:** It chained `install && pip check && git commit`. The install failed, because `fastapi==0.168.1` needs Python 3.11 or newer, but `pip check` then succeeded on the empty environment, so the broken file was committed.
- **How we caught it:** We read the install output above the commit line. It said "No solution found ... fastapi==0.168.1 depends on Python>=3.11".
- **Fix:** Pinned the last releases that support 3.10 (`fastapi==0.162.5`, `uvicorn==0.54.0`; earlier `pdfplumber==0.11.10`) in a separate fix commit. Every dependency change is now verified with a clean install in a fresh 3.10 venv, and CI installs on 3.10 on every push.

### 4b. (Member 3) Request IDs vanished from logs formatted later
- **What we asked:** Every log line written during a request should carry that request's ID, including lines from the extractor and the engine.
- **What the agent did wrong:** The JSON formatter read the request ID from the context when a line was *formatted*, not when it was *logged*. It worked with our stderr handler, but any handler that formats later (pytest's capture, a queue handler) wrote `"-"`.
- **How we caught it:** The agent's own new test (`test_all_log_lines_of_a_request_share_its_id`) failed with `{'-'} != {'decide-42'}`.
- **Fix:** A log-record factory stamps the ID on each record when it is created. Checked on a real server: Member 2's extractor log line carried the API's request ID.

### 4c. (Member 3) A contract change slipped through without the contract
- **What we asked:** Stop `/health` returning 503 on a fresh clone without Postgres (found by our fresh-clone check).
- **What the agent did wrong:** It changed `/health` to return 503 only when claims are stored in the database, and updated the code, tests and `docs/api.md`. It did not update `contracts/interfaces.md`, which still said "503 if down", although our rules say a contract change must update that file in the same change and be agreed by all three members.
- **How we caught it:** The `contract-guardian` subagent reviewed the branch before the PR and quoted the contract line.
- **Fix:** `interfaces.md` updated in the same PR, and the PR flagged the change for the team. The fuzzer then found a second contract-level bug: 405 responses had no `Allow` header (RFC 9110). That is fixed and has a test.
