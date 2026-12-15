# Known limitations

Collected from all members. Evaluation details: [evaluation.md](evaluation.md#where-the-system-fails).

- **Synthetic data:** all 114 claims and the 50,000-row history come from our own seeded generator
  ([DATA.md](../DATA.md)). The bills use a few fixed layouts with clear labels (`Total Amount:`,
  `Bill Date:`), so they are much neater than real bills: no OCR noise, no handwriting, few odd formats.
  The 100% dev and test scores show the system agrees with our own labels on our own formats, not that it
  would handle real bills. We also wrote the policy, so a boundary case is labelled the way we read it.
- **Small test set:** 34 sealed claims, so one claim is about 3 percentage points. Most rules have only
  1–2 test claims each ([per-rule table](evaluation.md#accuracy-by-category-and-rule)), so a rule can pass
  the test set and still have gaps.
- **LLM extraction is not evaluated:** every reported number uses `LLM_PROVIDER=none` (regex only), the
  default, so results are deterministic and need no key. The LLM path (Gemini, Groq or Ollama, with a
  regex fallback per bill) is not deterministic and is rate-limited (`LLM_RPM`, 5/min on Gemini's free
  tier). It is meant for bill layouts the regex doesn't know, and that case has no labelled data here.
- **Regex extraction depends on layout:** it relies on labels such as `Total`, `Bill Date` and `Route:`.
  A bill that words them differently gives a missing field, so the claim becomes NEEDS_INFO (R2) rather
  than a wrong APPROVE. Category comes from keywords (a restaurant inside a hotel can be read as a hotel).
- **PDF bills:** generated PDFs carry the text the generator rendered as `raw_text`, so the PDF-to-text step is only exercised by API uploads.
- **Meal cap counts earlier claims whatever their decision:** an earlier claim's meals count towards the daily cap even if that claim was rejected, so a later claim can be rejected because of meals that were never reimbursed.
- **Order dependence:** duplicates and the meal cap depend on `(submitted_on, claim_id)` order; the first copy of a bill is treated as the original.
- **Policy interpretation:** boundaries are fixed in `policy/POLICY.md` (cab 21:00 is not a night ride, 21:01–05:59 is; exactly ₹800 is within the cap; exactly 30 days is on time; ±1 day around the trip is inclusive). Time granularity is minutes.

## API and production
- **Storage is chosen once, at the first request:** if the database isn't ready then (for
  example the API was started before `make setup`), the API keeps claims in memory until it is
  restarted. The `storage_selected` warning in the log and `/health` (`"storage":"memory"`)
  show it.
- **One connection per request, no pool:** fine for a demo. Under load a connection pool
  (psycopg_pool) would avoid connecting on every request.
- **Extraction runs inside the request:** with an LLM provider, `POST /claims` waits for
  extraction, rate-limited to `LLM_RPM` calls per minute (Gemini free tier: 5). A claim
  with several bills can take tens of seconds. A job queue would be the production fix;
  with `LLM_PROVIDER=none` the call takes milliseconds.
- **No authentication or rate limiting:** the API is meant for a trusted network. Anyone
  who can reach it can submit and decide claims.
- **No request size limit in the app:** a very large `pdf_base64` is read into memory.
  In production a reverse proxy should cap the body size.
- **`/health` with in-memory storage** returns 200 even when a configured database is down
  (reported as `"db":"down"`), because the API doesn't use it.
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
