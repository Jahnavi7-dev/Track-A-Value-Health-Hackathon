# AI_USAGE.md

## Tools used
| Member | Tools / agents | Used for |
|---|---|---|
| Member 1 | | |
| Member 2 | Claude Code (VS Code extension), Claude (chat) | Extraction (regex + Gemini), rule engine, tests; planning and reviewing the agent's output |
| Jahnavi (API, built in place of Member 3) | Claude Code (VS Code extension), Claude (chat) | FastAPI service, smoke tests, Makefile, pinned requirements |
| Member 3 | | |

## 3 places the agent was wrong and how we caught it

### 1. (Member 1) <short title>
- **What we asked:**
- **What the agent did wrong:**
- **How we caught it:** (test failed / query plan showed Seq Scan / numbers didn't add up / review…)
- **Fix:**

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

### 3. (Jahnavi, API work in place of Member 3) The agent reported the environment wrongly
- **What we asked:** Start the API once and check that `/health` and `/version` respond.
- **What the agent did wrong:** It stated "no Postgres running" without checking. Its own check printed two lines showing a Homebrew PostgreSQL 17 listening on port 5432, directly above its "(none above = no Postgres running)" conclusion. It also masked the database password with plain text replacement; because the user, password and database name are all `claims`, the real error (`role "claims" does not exist`) became `role "***" does not exist` and looked like a secret problem.
- **How we caught it:** We asked the agent to list everything it had got wrong during the API build, and compared its summary with the raw command output.
- **Fix:** Checks now read the actual port or process output before drawing conclusions, and only the password field of `DATABASE_URL` is masked.

### 3b. (Jahnavi, API work in place of Member 3) A claim-ID generator that breaks the contract
- **What we asked:** Assign IDs to new claims submitted through `POST /claims`.
- **What the agent did wrong:** `fake_db.new_ids` could return IDs in the CLM-9001–9999 range reserved for the mock claims, and after CLM-9000 it jumped to CLM-10000, which breaks the four-digit pattern in `contracts/claim.schema.json`. The tests never reached that range.
- **How we caught it:** In the same self-review, we asked for bugs still in the code; the agent then reproduced both cases.
- **Fix:** `new_ids` refuses to issue reserved IDs or go past the ID space (clear error instead), with tests for both edges.

### 3c. (Jahnavi, API work in place of Member 3) A health check that would fail the fresh-clone check
- **What we asked:** `/health` should ping the database and report its status.
- **What the agent did wrong:** `.env.example` sets `DATABASE_URL`, so `/health` returned 503 on a fresh clone without Postgres, even though the API works fully with in-memory storage. The agent also added a `storage` key and a `not_configured` value that the contract doesn't define, and presented the gap as a deliberate choice.
- **How we caught it:** Reviewing the agent's summary against `docs/team/workstream-3-api-and-production.md` (the fresh-clone step `curl localhost:8000/health`) and `contracts/interfaces.md` §3.
- **Fix:** Aligned `/health` with the contract and with how the service is actually run (see the README run instructions).
