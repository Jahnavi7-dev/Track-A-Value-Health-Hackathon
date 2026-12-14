# Known limitations

<!-- Collected from all members. -->

- **Synthetic data:** <!-- -->
- **Small test set:** <!-- one claim ≈ 3 percentage points of accuracy -->
- **LLM extraction:** <!-- non-determinism, rate limits; LLM_PROVIDER=none (regex only) is the default -->
- **PDF bills:** generated PDFs carry the text the generator rendered as `raw_text`, so the PDF-to-text step is only exercised by API uploads.
- **Meal cap counts earlier claims whatever their decision:** an earlier claim's meals count towards the daily cap even if that claim was rejected, so a later claim can be rejected because of meals that were never reimbursed.
- **Order dependence:** duplicates and the meal cap depend on `(submitted_on, claim_id)` order; the first copy of a bill is treated as the original.
- **Policy interpretation:** boundaries are fixed in `policy/POLICY.md` (cab 21:00 is not a night ride, 21:01–05:59 is; exactly ₹800 is within the cap; exactly 30 days is on time; ±1 day around the trip is inclusive). Time granularity is minutes.
