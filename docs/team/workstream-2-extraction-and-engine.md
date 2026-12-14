# Workstream 2: Extraction & Decision Engine

**Owner:** Member 2 · **Branch:** `engine`

Scope: bill extraction (LLM + regex fallback), the rule engine, the baseline, the extract/decide/predict scripts, evaluation, the test predictions file, and rule unit tests.

**Two data versions** ([`event-guide.md`](event-guide.md) §2, [`contracts/interfaces.md`](../../contracts/interfaces.md) §0). The engine design is the same in both; what changes is where the test set comes from and the rule numbering:
- **Version T:** our policy (R0–R13) and our sealed test set. You evaluate on it **once**, after all merges, and commit predictions in our format.
- **Version O:** the organisers' policy and **their rule numbering**, provided dev labels, and an **unlabelled test set released at 17:00**. You tune on dev only. At 17:00 you run the pipeline on the released test set and commit predictions in **their template format** before 18:00. That commit decides 35% of the score, and whether the rest is reviewed at all.

Times are in [`delivery-plan.md`](delivery-plan.md).

---

## 0. Working agreements

- **You do not wait for Member 1.** Start immediately with the 6 mock claims in `contracts/samples/` (expected answers in `expected_decisions.csv`).
- **Test-set rule:**
  - **T:** you may run anything on mocks and on the **dev** set. You may **not** open, read or evaluate on `data/labels/test_labels.csv` until the final evaluation (after all merges, ~16:30). Don't even print it. Judges check commit history.
  - **O:** there are no test labels. Tune on the provided **dev set only**. When the test set arrives at 17:00, run the pipeline unchanged. The only fix allowed is a crash fix that doesn't change any decision logic; note it in `docs/evaluation.md`.
- You may only edit: `src/extract/`, `src/rules/`, `src/engine/`, `src/eval/`, `scripts/extract_all.py`, `scripts/decide_all.py`, `scripts/predict.py`, `data/extracted/`, `data/cache/`, `tests/test_rules*.py`, `predictions/`, `docs/evaluation.md`.
- Need a change to `.gitignore`, `requirements.txt`, `conftest.py`, `pytest.ini`, an `__init__.py`, `src/config.py` or the `Makefile`? Ask Member 3.
- You must follow: `contracts/claim.schema.json` (input), `contracts/decision.schema.json` (output), rule precedence, rule details and the Version O mapping in `contracts/interfaces.md` §4, and the rule IDs in `policy/POLICY.md` (**O:** the organisers' policy).
- **Key design decision: the LLM extracts, the code decides.** The LLM only turns bill text into fields. Every approve/reject decision is made by deterministic Python + SQL rules. That gives correct citations, tests, and explainable decisions. Write this in your README section.
- **`decide()` only reads.** It never writes to the database. The API and `scripts/decide_all.py` store decisions with `save_decision`; `evaluate.py` and `predict.py` never store anything.

---

## 1. Task list (in order)

### Task 2.1: Setup (09:45–10:30)
- [ ] Clone the repository and create the branch: `git checkout -b engine`.
- [ ] Check your LLM access works: free tier (Gemini / Groq) or a local model through Ollama. Set `LLM_PROVIDER` and the key in `.env` (never committed). The default is `LLM_PROVIDER=none` (regex only), and everything must still work that way.
- [ ] **O:** read their policy and dev labels. With Member 1, fill in the rule-number mapping in `interfaces.md` §4. Open their submission template and note the exact predictions format: file name, columns, ID format, rule-ID format.

### Task 2.2: Baseline extractor (regex) (10:30–11:15)
`src/extract/regex_extract.py` → `extract_bill_regex(raw_text) -> dict`
- Regex for dates (3+ formats), amounts (`Rs`, `₹`, `INR`, `/-`), the GSTIN pattern, the "TOTAL" line, time `HH:MM`, keywords for category (hotel/cab/train/meal), alcohol words (beer, wine, whisky…), airport/station.
- If two different "total" values → `amount_ambiguous = True`.
- This is (a) the **baseline** extractor and (b) the **fallback** when the LLM fails, rate-limits or `LLM_PROVIDER=none`.
- Commit.

### Task 2.3: LLM extractor (11:15–12:15) → Level 1
`src/extract/extract.py` → `extract_bill(raw_text) -> dict` (signature fixed in interfaces.md)
- [ ] Input is **text only**. Bills already carry `raw_text`: under T the generator writes it, and under O `import_provided.py` writes it. The extractor never opens a PDF.
- [ ] Prompt asks for **JSON only** with exactly the fields in `claim.schema.json → extracted`. Tell it: "use null if not present; do not guess; if more than one total appears and you can't tell which is payable, set amount_ambiguous true".
- [ ] **Validate** the output (pydantic or jsonschema). On invalid JSON: retry once, then fall back to the regex extractor and log `extraction_fallback`.
- [ ] **Normalise**: dates → `YYYY-MM-DD`, time → `HH:MM`, amount → float, category lower-case.
- [ ] **Cache** every result in `data/cache/<sha256(raw_text)>.json` so re-runs are free and fast (this protects you from free-tier rate limits on the day, and at 17:00). The cache is gitignored.
- [ ] Never raise on a bad bill: missing → `None`.
- [ ] `src/extract/pdf_text.py` → `pdf_to_text(pdf_bytes) -> str` (`pdfplumber` or `pypdf`). Used by the API for uploaded PDFs and, under Version O, by Member 1's `import_provided.py` for provided PDF bills.
- [ ] `scripts/extract_all.py`: reads every `data/claims/*.json`, fills each bill's `extracted` block, writes `data/extracted/<claim_id>.json` (Level 1 output; gitignored). `make setup` runs it before `load.py`. It extracts test claims too, but never reads test labels.
- [ ] Commit: `feat(extract): LLM extraction with schema validation, cache, regex fallback`.

### Task 2.4: Rules (12:15–13:00, then 13:45–14:30) → Level 2
`src/rules/`: **one file/function per rule**, each returning `None` (didn't fire) or a hit:
```python
# src/rules/r06_meal_cap.py   (Version O: named after their rule number)
RULE_ID = "R6"                # Version O: their rule ID
def check(claim: dict, db) -> dict | None:
    # for each meal day in this claim -> db.meal_total_for_day(emp, day, claim["claim_id"])  (SQL, from Member 1)
    # if total > MEAL_CAP_PER_DAY: return {"rule_id": RULE_ID, "decision": "REJECT", "bill_id": ...,
    #   "reason": f"Meal total on {day} is Rs {total:,.0f}, above the Rs 800/day cap ({RULE_ID})."}
    return None
```
- [ ] **T:** rules R1–R13 from our policy, with the details fixed in interfaces.md §4: R3 inclusive ±1 day, R4 ≤ 30 days on time, R7 null = false, R8 night window 21:01–05:59, R11 class ranks, and R2 requires `bill_time` on cab bills.
- [ ] **O:** one rule per rule in **their** policy, using their IDs, their thresholds and their precedence (or our five categories if they give none). Their boundaries win; ours are defaults only where their policy is silent. APPROVE cites whatever their dev labels use (R0 if nothing). Rename rule files, tests and the mock `expected_decisions.csv` rows to their numbering using the mapping in `interfaces.md` §4.
- [ ] Thresholds go in **one** file, `src/rules/thresholds.py` (800, 1500, 4000, 1000, 30 days, 21:00/05:59 … or theirs), never scattered. Environment config stays in `src/config.py` (Member 3).
- [ ] **Duplicate rule (R5):** fires on any bill with `is_duplicate = true`. The flag is set by Member 1's `insert_claim`; the rule doesn't search for duplicates itself.
- [ ] **Meal-cap rule (R6):** calls Member 1's `meal_total_for_day(conn, employee_id, day, claim_id)`, which counts this claim, the employee's earlier claims (by `(submitted_on, claim_id)`) and history, without duplicates. **Do not** reimplement it with Python loops over all claims. The brief explicitly wants this in SQL.
- [ ] **Before Member 1's PR is merged**, use a fake: `src/engine/fake_db.py` with `insert_claim` (sets `is_duplicate`/`duplicate_of`) and `meal_total_for_day` working on a list of mock claims in `(submitted_on, claim_id)` order. Swap to the real one after merge.

`src/engine/decide.py` → `decide(claim, conn=None) -> dict`
- [ ] Run all rules, collect hits, pick `rule_id` by the **precedence order** (interfaces.md §4), and put all hits in `all_rule_hits`.
- [ ] No hits → APPROVE, citing **R0** ("all rules passed"). **O:** use their APPROVE convention if they have one.
- [ ] Reason = **one line with the actual numbers**.
- [ ] **Read-only:** never call `save_decision` or write anything. The caller stores the result.
- [ ] `MODEL_VERSION = "rules-v1+<llm-model>"` (`"rules-v1+regex"` with `LLM_PROVIDER=none`). Bump to `rules-v2` when you add kickoff rules.
- [ ] `baseline_decide(claim)`: regex extraction from `raw_text` + single-bill rules only. No SQL rules (no duplicate rule, no meal-cap rule), no DB. This is what you beat.

`scripts/decide_all.py`: for every ID from `list_claim_ids(conn)` (already in `(submitted_on, claim_id)` order): `get_claim` → `decide` → `save_decision(conn, decision, decision["all_rule_hits"], input_hash, actor="batch")`.

**Tests (CORE for Track A: "automated tests for the core logic: policy rule checks"):**
`tests/test_rules.py`: for every rule at least one **fires** case and one **doesn't fire** case, plus the cases below. They're written with our rule IDs; **O:** use their IDs and their boundaries.
- [ ] Meal cap split across 2 bills (fires) / exactly ₹800 (doesn't fire: boundary)
- [ ] Meal cap split across 2 claims: the earlier claim doesn't fire, the later one does; a duplicate bill isn't counted
- [ ] Cab at 21:00 fires R8; 21:01 and 05:59 don't; 06:00 fires; airport route at 15:00 doesn't
- [ ] Cab bill without `bill_time` → NEEDS_INFO R2
- [ ] Missing amount → NEEDS_INFO R2, not a crash
- [ ] R4: 30 days doesn't fire, 31 fires. R3: bill exactly 1 day before start/after end doesn't fire, 2 days fires
- [ ] R11: G1 in 2A fires, G1 in CC doesn't, G2 in EC doesn't, any grade in 1A with `prior_approval_id` doesn't
- [ ] R7 with `has_alcohol = null` doesn't fire
- [ ] Precedence: missing employee ID **and** over the cap → R1 wins; hotel without approval **and** alcohol → R7 wins over R10; clean claim → APPROVE R0
- [ ] All 6 mock claims give `expected_decisions.csv`
Run with `pytest -q`. Commit after each 2–3 rules.

### Task 2.5: Switch to the real DB + PR (after PR #1 merges, ~14:30–15:15)
- [ ] After PR #1 (data-layer) is merged: `git fetch && git rebase origin/main`.
- [ ] Replace `fake_db` with `src/db/queries.py`. Run on the full **dev** set.
- [ ] **Open PR #2 `engine → main`** (target ~15:15). Ask Member 3 to review.

### Task 2.6: Evaluation on dev (15:15–16:30)
`src/eval/evaluate.py --split dev|test` (`test` only under Version T). It loads claims with `get_claim`, calls `decide(claim, conn)` and `baseline_decide(claim)`, and compares them to the labels. **It never writes to the database.**
- [ ] **Decision accuracy** (the brief's metric) for **your system** vs the **baseline** (regex + single-bill rules). "Always APPROVE" is reported as an extra sanity line only. **O:** if the starter repo's baseline notebook gives a dev number, report it too.
- [ ] Also report: rule-citation accuracy (right decision **and** right rule), per-class precision/recall, confusion matrix 3×3.
- [ ] Per-category accuracy (meal/cab/hotel/train) and per-rule accuracy. **T:** also per-scenario accuracy (the provided labels under O have no scenarios).
- [ ] **Error table**: every wrong claim → expected vs predicted, rule, *why* (extraction error? rule bug? ambiguous policy? label error?).
- [ ] Iterate on **dev only**: fix prompt, fix rules. After a prompt change, re-run `extract_all.py` + `load.py` so the DB holds the new extraction. Note each fix in the error analysis ("v1 → v2: date format DD/MM misread; fixed normaliser; +6% dev").

### Task 2.7: Kickoff rules (announced 09:00–09:45)
- [ ] Wait for Member 1's commit with the new rule text, its place in the precedence and the mapping, and new labelled claims (**T:** dev + test; **O:** dev only).
- [ ] Implement them as new rule files, add them to the precedence, add tests, bump `MODEL_VERSION`, re-run dev eval, and report before/after.

### Task 2.8: Predictions script + dry run (by 16:30)
`scripts/predict.py` (`make predict`): imports test claims → extracts → reloads all claims → decides → writes the predictions file. It never writes decisions to the database.
- **Version T:** reads the sealed test claim IDs from `split_manifest.json` and writes `predictions/test_predictions.csv` (`claim_id,decision,rule_id`, `R0` for APPROVE).
- **Version O:** runs `import_provided.py --split test` and `extract_all.py`, reloads **all** claims (dev + test) in `(submitted_on, claim_id)` order so duplicates and the meal cap see the full set, and writes the file in the **organisers' template format**.
- Both: validate before writing. Check there is one row per test claim and no extras, that decisions are valid, that rule IDs exist in the policy, and that the columns match the format exactly.
- [ ] **Dry run before 16:30:** run it on the dev set (as if it were the test set), score the output against the dev labels, and time it. It must finish in well under 15 minutes, and also with `LLM_PROVIDER=none`.

### Task 2.9: FINAL test predictions
**Version T: once only (~16:30, after all PRs are merged)**
- [ ] On merged `main`: `python -m src.eval.evaluate --split test`, then `make predict`.
- [ ] Commit `predictions/test_predictions.csv`: `eval: final sealed test-set evaluation`. **Do not tune after this.** If you find a bug now, report it in the error analysis instead of fixing it for the test score.

**Version O: 17:00, the most important commit of the day**
1. **17:00:** the test set is released. Copy it into `data/provided/test/` exactly as received.
2. **First safe file:** run `LLM_PROVIDER=none make predict`. Check the row count and format, then commit the test inputs and predictions together: `eval: predictions for released test set (regex)`. Open PR #4 `engine → main`; Member 3 or Member 1 reviews it **immediately** (row count, format), and you merge **by ~17:15**.
3. **If time allows:** run `make predict` with the LLM and compare it with the regex file. If it finishes and validates, commit and merge it as PR #5 **by ~17:40**. Otherwise keep the regex file. Never leave `main` without a valid predictions file.
4. Do not change prompts, rules or thresholds after seeing the test set. A crash fix is the only exception; note it in `docs/evaluation.md`.

### Task 2.10: `docs/evaluation.md` (draft by 17:00; finish after the predictions are merged)
Sections:
- metric definition, baseline definition, predictions file format (**T:** ours; **O:** the template);
- results table: dev for both versions; test for **T** only, while under **O** the test score comes from the organisers' script and isn't known to us;
- confusion matrix, per-rule/per-category accuracy;
- **error analysis** (**T:** each test error and its cause; **O:** each dev error);
- where the system fails and why (e.g. handwritten corrections, unusual date formats, policy ambiguity), and what you'd do next.

---

## 2. Definition of done
- [ ] Extraction → JSON per claim in `data/extracted/`; text-only input; never crashes; cached; regex fallback; works with `LLM_PROVIDER=none`
- [ ] `pdf_to_text` available for the API (and the Version O import)
- [ ] One function per rule, rule IDs match the policy in use (**O:** their numbering), thresholds in `src/rules/thresholds.py`
- [ ] Duplicate rule reads `is_duplicate`; meal-cap rule uses Member 1's SQL function
- [ ] `decide()` is read-only and returns a decision matching `decision.schema.json`
- [ ] `scripts/decide_all.py` stores decisions with `actor='batch'`; `predict.py` dry-run passed
- [ ] `pytest` rule tests pass
- [ ] Dev accuracy vs baseline (**T:** plus the sealed test, evaluated once, after sealing, never tuned on)
- [ ] Predictions file committed on `main` before 18:00 (**T:** `predictions/test_predictions.csv`; **O:** template format, released test set)
- [ ] `docs/evaluation.md` honest and matches the code
- [ ] Your README section ("Approach" + "Results on dev set" + "Member 2 built: …") sent to Member 3
- [ ] Your `AI_USAGE.md` entry (e.g. "the agent's prompt let the LLM decide approve/reject; we caught it when citations didn't match the policy")
- [ ] Packages sent to Member 3 (pinned)

## 3. Review topics
Be able to:
- explain why the LLM only extracts;
- add a new rule live in 5 minutes;
- explain the precedence order and why violations outrank missing documents;
- explain why `decide()` never writes;
- walk through one wrong prediction and its cause;
- explain why the test set was never used for tuning (**O:** why the 17:00 run used the pipeline unchanged).
