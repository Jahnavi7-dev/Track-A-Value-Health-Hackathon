# Evaluation and error analysis

The sealed test set is evaluated once, after all merges, and never used for tuning.

## Metric
Decision accuracy (APPROVE / REJECT / NEEDS_INFO) on the sealed test set, reported next to a baseline. Rule-citation accuracy (correct decision and correct rule) is reported alongside.

## Baseline
Regex extraction (`extract_bill_regex`) + single-bill rules only. The SQL rules are not applied (no R5 duplicate check, no R6 daily meal cap). "Always APPROVE" is reported as an extra sanity line only.

`evaluate.py` never writes to the database.

## Predictions file
`predictions/test_predictions.csv`: CSV with header `claim_id,decision,rule_id`, one row per claim in the sealed test set. `decision` is APPROVE, REJECT or NEEDS_INFO; `rule_id` is the cited rule (`R0` for every APPROVE). Same columns as `data/labels/*_labels.csv`.

**Written by** `make predict` (it runs
`python -m src.eval.evaluate --split test --system main --confirm-final`). The committed file has 34 rows,
one for each claim in `data/labels/test_labels.csv`, with no repeats. Two runs give byte-identical files.

## How the numbers were produced
- **Data:** 114 synthetic claims (122 bills) under policy v1.1: **80 dev / 34 sealed test** ([`DATA.md`](../DATA.md)).
  Labels were relabelled for v1.1 **before** any evaluation (DATA.md §12).
- **Extraction:** `LLM_PROVIDER=none` (regex only), the default a judge gets on a fresh clone. Every number
  below is deterministic and can be reproduced without an API key.
- **Commands:**
  ```bash
  LLM_PROVIDER=none python -m src.eval.evaluate --split dev  --system always_approve|baseline|main
  LLM_PROVIDER=none python -m src.eval.evaluate --split test --system always_approve|baseline|main --confirm-final
  ```
  Each run writes a full report to `reports/eval_<split>_<system>.md`, which is gitignored and
  re-created by the command.
- **The sealed test set was run once,** after the dev-set changes below were final. Its results were not
  used to change anything.

## Results
| Split | System | Decision accuracy | Rule-citation accuracy |
|---|---|---|---|
| Dev (n = 80) | Always APPROVE (sanity) | 36.2% (29/80) | 36.2% (29/80) |
| Dev (n = 80) | Baseline | 93.8% (75/80) | 88.8% (71/80) |
| Dev (n = 80) | Expense Claim Checker | **100.0% (80/80)** | **100.0% (80/80)** |
| Test (n = 34) | Always APPROVE (sanity) | 23.5% (8/34) | 23.5% (8/34) |
| Test (n = 34) | Baseline | 88.2% (30/34) | 85.3% (29/34) |
| Test (n = 34) | Expense Claim Checker | **100.0% (34/34)** | **100.0% (34/34)** |

**How to read 100%:**
- **The data is synthetic.** The generator writes bills in a few fixed layouts, and we wrote both the
  policy and the labels. A perfect score shows that the rules and the regex extractor agree with *our*
  labelling on *our* bill formats. It doesn't show they would handle real-world bills (see
  [Where the system fails](#where-the-system-fails)).
- **The test set is small.** One claim is about 3 percentage points. Several rules have only 1 or 2 test
  claims (table below).

## LLM extraction check (Gemini)
The published dev and test results use regex extraction, so judges can reproduce them without a key; with a
key, set `LLM_PROVIDER=gemini`. To check the LLM path, we ran the six contract samples once through real
Gemini extraction on 2026-12-15:

```bash
LLM_PROVIDER=gemini python -m src.eval.evaluate --split samples --system main --extract fresh
```

- **Model:** `gemini-3.5-flash-lite` (`model_version` `rules-v2+gemini-3.5-flash-lite`). The extraction cache
  started empty, so every bill went to Gemini.
- **Source:** all 7 bills were extracted by Gemini, and none fell back to regex.
- **Fields:** 84 of 84 (100%) match the `extracted` blocks in `contracts/samples/`. That is 12 fields per bill;
  `currency` is not compared because the sample blocks predate v1.1.
- **Decisions:** 6 of 6 correct, with the right rule each time.
- **Time:** 84.8 s for the run. Most of it is the default rate limit of 5 calls a minute (`LLM_RPM`). The run
  made 8 calls: the first was refused with a 400 for its thinking setting and was retried without it.

| Claim | Bills | Decision | Rule |
|---|---|---|---|
| CLM-9001 | 1 | APPROVE | R0 |
| CLM-9002 | 2 | REJECT | R6 |
| CLM-9003 | 1 | REJECT | R8 |
| CLM-9004 | 1 | NEEDS_INFO | R10 |
| CLM-9005 | 1 | NEEDS_INFO | R1 |
| CLM-9006 | 1 | REJECT | R5 |

## Confusion matrix (test)
Expense Claim Checker, sealed test set:

| Actual \ Predicted | APPROVE | REJECT | NEEDS_INFO |
|---|---|---|---|
| APPROVE | 8 | 0 | 0 |
| REJECT | 0 | 16 | 0 |
| NEEDS_INFO | 0 | 0 | 10 |

Baseline, same claims: every error is a REJECT that the baseline misses, because it has no SQL rules.

| Actual \ Predicted | APPROVE | REJECT | NEEDS_INFO |
|---|---|---|---|
| APPROVE | 8 | 0 | 0 |
| REJECT | 3 | 12 | 1 |
| NEEDS_INFO | 0 | 0 | 10 |

## Accuracy by category and rule
**By bill category.** The category comes from regex extraction and is the same for every system.

| Category | Dev: baseline | Dev: ours | Test: baseline | Test: ours |
|---|---|---|---|---|
| meal | 84.4% (27/32) | 100.0% (32/32) | 78.9% (15/19) | 100.0% (19/19) |
| cab | 100.0% (13/13) | 100.0% (13/13) | 100.0% (5/5) | 100.0% (5/5) |
| hotel | 100.0% (20/20) | 100.0% (20/20) | 100.0% (8/8) | 100.0% (8/8) |
| train | 100.0% (15/15) | 100.0% (15/15) | 100.0% (2/2) | 100.0% (2/2) |

The baseline loses only on meals: R6 (the daily meal cap across claims) and R5 (duplicates) need the
database.

**By rule**, as labelled. Ours cites the expected rule for every claim in both splits.

| Rule | R0 | R1 | R2 | R3 | R4 | R5 | R6 | R7 | R8 | R9 | R10 | R11 | R12 | R13 | R14 | R15 | R16 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| Dev claims | 29 | 4 | 5 | 1 | 3 | 5 | 4 | 1 | 4 | 1 | 3 | 3 | 3 | 4 | 6 | 3 | 1 |
| Test claims | 8 | 2 | 1 | 3 | 1 | 1 | 4 | 2 | 1 | 2 | 2 | 1 | 1 | 1 | 2 | 1 | 1 |

## Error analysis
**Expense Claim Checker:** no errors on either split after the dev iterations below. The errors it made on
dev *before* them are in the [next section](#iterations-on-the-dev-set).

**Baseline, test set (5 rule-citation errors, 4 of them wrong decisions):**

| Claim | Expected | Predicted | Cause |
|---|---|---|---|
| CLM-0059 | REJECT R5 | REJECT R4 | Duplicate of an earlier bill; the baseline has no duplicate check, so the next REJECT rule (late submission) is cited: right decision, wrong rule |
| CLM-0066, 0067, 0068 | REJECT R6 | APPROVE R0 | Each bill is under the ₹800 meal cap, but the day's total across claims is over it. Only the SQL aggregate sees that |
| CLM-0069 | REJECT R6 | NEEDS_INFO R14 | Same daily-cap miss; the next rule that fires is R14 (weekend bill, no manager note) |

**Baseline, dev set:** the same two causes. R5 is missed on CLM-0058, 0060–0063 (4 of them still REJECT
through R4) and R6 on CLM-0064, 0065, 0070, 0071. This is what the database layer adds over single-bill
rules: **+6.2 points on dev and +11.8 on test.**

## Iterations on the dev set
| Step | Dev decision | Dev rule citation | Change |
|---|---|---|---|
| rules-v2 + regex, as merged | 97.5% (78/80) | 92.5% (74/80) | starting point (policy v1.1, R14–R16) |
| + three regex/rule fixes | **100.0% (80/80)** | **100.0% (80/80)** | below; `tests/test_dev_error_fixes.py` |

The six dev errors came from three causes, all in extraction or field checks, not in the rule logic:

| Claims | Expected | Was | Cause | Fix |
|---|---|---|---|---|
| CLM-0072 | REJECT R7 | NEEDS_INFO R14 | The bill says `Alcohol: Yes`, but the extractor only knew drink names (beer, wine, …), so R7 never fired and the weekend rule was cited | Read a labelled `Alcohol: Yes/No` field; a labelled "No" wins over a drink word elsewhere on the bill |
| CLM-0082 | REJECT R9 | NEEDS_INFO R12 | A taxi bill with `Route: Airport to Hotel` was classed as a **hotel** (the word "hotel"), so the hotel GST rule fired instead of the cab cap | Route, pickup and drop lines are ignored when looking for hotel words. This also moved 9 dev claims from "hotel" to "cab" in the category table |
| CLM-0097–0100 | NEEDS_INFO R13 | NEEDS_INFO R2 | Bills with several disagreeing totals were correctly marked `amount_ambiguous`, but R2 ("amount missing") is checked first and fired. Right decision, wrong rule | R2 doesn't count the amount as missing when it is ambiguous: that is R13's case. R2 still fires when no total is found at all, or when other fields are missing |

Each fix has tests for the pattern **and** for the cases it must not change (a hotel bill is still a hotel,
`Alcohol: No` is not alcohol, a bill with no total is still R2).

## Where the system fails
The scores above are on bills from our own generator. These are the known ways it breaks:
- **Extraction depends on layout.** The regex extractor relies on labels such as `Total`, `Bill Date` and
  `Route:`. A bill that words them differently (for example `Grand Tot.`, or a handwritten total on a
  scan) gives `amount = None`, so the claim becomes NEEDS_INFO R2. The LLM extractor is meant for this
  case but **was not evaluated** here: every reported number is regex-only, so it is deterministic and
  needs no key.
- **Category from keywords.** A bill that mentions another category's words on a line other than the
  route (for example a restaurant inside a hotel) can be misclassified, and then the wrong rule family
  applies.
- **Order dependence.** R5 (duplicates) and R6 (daily meal cap) depend on `(submitted_on, claim_id)` order.
  The first copy of a bill is the original.
- **The policy is ours.** Boundary choices (cab 21:00, exactly ₹800, ±1 day) are fixed in
  `policy/POLICY.md`. A different reading of the same text would give different labels.
- **Small per-rule support.** R3, R5, R8, R11, R12, R13, R15 and R16 have one to three test claims each, so a
  rule can be right on the test set and still have gaps.

More in [limitations.md](limitations.md).
