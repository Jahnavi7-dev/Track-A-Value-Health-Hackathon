# AI_USAGE.md

## Tools used
| Member | Tools / agents | Used for |
|---|---|---|
| Member 1 | | |
| Member 2 | Claude Code (VS Code extension), Claude (chat) | Extraction (regex + Gemini), rule engine, tests; planning and reviewing the agent's output |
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

### 3. (Member 3) <short title>
- **What we asked:**
- **What the agent did wrong:**
- **How we caught it:**
- **Fix:**
