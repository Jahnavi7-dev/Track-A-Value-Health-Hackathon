# Known limitations

<!-- Collected from all members. -->

- **Synthetic data:** <!-- -->
- **Small test set:** <!-- one claim ≈ 3 percentage points of accuracy -->
- **LLM extraction:** <!-- non-determinism, rate limits; LLM_PROVIDER=none (regex only) is the default -->
- **PDF bills:** generated PDFs carry the text the generator rendered as `raw_text`, so the PDF-to-text step is only exercised by API uploads.
- **Meal cap counts earlier claims whatever their decision:** an earlier claim's meals count towards the daily cap even if that claim was rejected, so a later claim can be rejected because of meals that were never reimbursed.
- **Order dependence:** duplicates and the meal cap depend on `(submitted_on, claim_id)` order; the first copy of a bill is treated as the original.
- **Policy interpretation:** boundaries are fixed in `policy/POLICY.md` (cab 21:00 is not a night ride, 21:01–05:59 is; exactly ₹800 is within the cap; exactly 30 days is on time; ±1 day around the trip is inclusive). Time granularity is minutes.

## API and production
- **In-memory storage until the database layer is merged:** claims and decisions submitted
  through the API live in process memory (`src/api/storage.py`) and are lost when the API
  restarts. The swap to PostgreSQL is one line in `storage.get_db()`.
- **Extraction runs inside the request:** with an LLM provider, `POST /claims` waits for
  extraction, rate-limited to `LLM_RPM` calls per minute (Gemini free tier: 5). A claim
  with several bills can take tens of seconds. A job queue would be the production fix;
  with `LLM_PROVIDER=none` the call takes milliseconds.
- **No authentication or rate limiting:** the API is meant for a trusted network. Anyone
  who can reach it can submit and decide claims.
- **No request size limit in the app:** a very large `pdf_base64` is read into memory.
  In production a reverse proxy should cap the body size.
- **`/health` with in-memory storage** returns 200 even when a configured database is down
  (reported as `"db":"down"`). This is deliberate while the database isn't used.
- **The Docker image includes the test tools:** `requirements.txt` is the single pinned
  list, so the image (294 MB) also contains pytest, ruff and Schemathesis.
- **CI blocks only on lint of the API code.** Lint findings elsewhere in the repo are
  reported but don't fail the build.
- **The UI is a showcase, not a product:** one page with no sign-in, which keeps its history only
  in the browser tab. Rule names are shown for our rule numbering; under Version O an unknown
  rule ID is shown as the ID alone.
- **Fuzzing is bounded:** the default run generates 60 cases per endpoint (`make fuzz`: 500).
  It finds crashes and contract violations, not business-logic errors; those are covered by
  the rule tests and the end-to-end contract test.
- **R14 on hotel bills:** the weekend check uses the bill date, which on hotel bills is the check-out date. A Friday–Sunday stay that checks out on Monday does not trigger R14.
