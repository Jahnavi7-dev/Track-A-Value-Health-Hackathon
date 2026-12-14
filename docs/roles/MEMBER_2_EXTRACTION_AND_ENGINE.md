# Member 2: Extraction & Decision Engine

**Name:** ________________ **GitHub:** ________________ **Branch:** `engine`

You own the "AI" part: reading bills, applying the policy, making the decision, and proving how well it works. The biggest scoring block (Results 35%) and Evaluation & error analysis (20%) come mostly from your work.

---

## 0. Before you start (read once)

- **You do not wait for Member 1.** Start immediately with the 6 mock claims in `contracts/samples/` (expected answers in `expected_decisions.csv`).
- **One hard rule:** you may run anything on mocks and on the **dev** set. You may **not** open, read or evaluate on `data/labels/test_labels.csv` until the final evaluation (after all merges, ~16:30). Don't even print it. Judges check commit history.
- You may only edit: `src/extract/`, `src/rules/`, `src/engine/`, `src/eval/`, `tests/test_rules*.py`, `predictions/`, `docs/evaluation.md`.
- You must follow: `contracts/claim.schema.json` (input), `contracts/decision.schema.json` (output), rule precedence in `contracts/interfaces.md` §4, rule IDs in `policy/POLICY.md`.
- **Key design decision: the LLM extracts, the code decides.** The LLM only turns bill text into fields. Every approve/reject decision is made by deterministic Python + SQL rules. That gives correct citations, tests, and explainable decisions. Write this in the README.

---

## 1. Task list (in order)

### Task 2.1: Setup (10:15–10:30)
- [ ] Clone the official repo, `git checkout -b engine`.
- [ ] Copy `contracts/samples/` in if Member 1 hasn't yet (same files; no conflict if identical).
- [ ] Check your LLM access works: free tier (Gemini / Groq) or a local model through Ollama. The key goes in `.env` (never committed).

### Task 2.2: Baseline extractor (regex) (10:30–11:15)
`src/extract/regex_extract.py` → `extract_bill_regex(raw_text) -> dict`
- Regex for dates (3+ formats), amounts (`Rs`, `₹`, `INR`, `/-`), the GSTIN pattern, the "TOTAL" line, time `HH:MM`, keywords for category (hotel/cab/train/meal), alcohol words (beer, wine, whisky…), airport/station.
- If two different "total" values → `amount_ambiguous = True`.
- This is (a) the **baseline** the brief requires and (b) a **fallback** when the LLM fails or rate-limits.
- Commit.

### Task 2.3: LLM extractor (11:15–12:15) → Level 1
`src/extract/extract.py` → `extract_bill(raw_text) -> dict` (signature fixed in interfaces.md)
- [ ] Prompt asks for **JSON only** with exactly the fields in `claim.schema.json → extracted`. Tell it: "use null if not present; do not guess; if more than one total appears and you can't tell which is payable, set amount_ambiguous true".
- [ ] **Validate** the output (pydantic or jsonschema). On invalid JSON: retry once, then fall back to the regex extractor and log `extraction_fallback`.
- [ ] **Normalise**: dates → `YYYY-MM-DD`, amount → float, category lower-case.
- [ ] **Cache** every result in `data/cache/<sha256(raw_text)>.json` so re-runs are free and fast (this protects you from free-tier rate limits on the day). Gitignore the cache.
- [ ] PDFs: get the text with `pdfplumber` (or `pypdf`) first, then the same function.
- [ ] Never raise on a bad bill: missing → `None`.
- [ ] Output: one JSON record per claim (Level 1 output), written to `data/extracted/CLM-XXXX.json`.
- [ ] Commit: `feat(extract): LLM extraction with schema validation, cache, regex fallback`.

### Task 2.4: Rules (12:15–14:00) → Level 2
`src/rules/`: **one file/function per rule**, each returning `None` (didn't fire) or a hit:
```python
# src/rules/r06_meal_cap.py
RULE_ID = "R6"
def check(claim: dict, db) -> dict | None:
    # for each (employee, meal day) -> db.meal_total_for_day(emp, day)  (SQL, from Member 1)
    # if total > 800: return {"rule_id": "R6", "decision": "REJECT", "bill_id": ..., 
    #   "reason": f"Meal total on {day} is Rs {total:,.0f}, above the Rs 800/day cap (R6)."}
    return None
```
- [ ] Rules R1–R13 from the policy. Thresholds in **one** `src/rules/config.py` (800, 1500, 4000, 30 days…), never scattered.
- [ ] Cross-claim rules (**R5 duplicate, R6 meal cap**) call Member 1's functions: `find_duplicate_bill`, `meal_total_for_day`. **Do not** reimplement them with Python loops over all claims. The brief explicitly wants these in SQL.
- [ ] **Before Member 1's PR is merged**, use a fake: `src/engine/fake_db.py` with the same two function names working on a list of mock claims. Swap to the real one after merge.

`src/engine/decide.py` → `decide(claim, conn=None) -> dict`
- [ ] Run all rules, collect hits, pick `rule_id` by the **precedence order** (interfaces.md §4), and put all hits in `all_rule_hits`.
- [ ] No hits → APPROVE, citing the category rule.
- [ ] Reason = **one line with the actual numbers**.
- [ ] If `conn` is given: call `save_decision(...)` (decision + audit row in one transaction).
- [ ] `MODEL_VERSION = "rules-v1+<llm-model>"`. Bump to `rules-v2` when you add kickoff rules.
- [ ] `baseline_decide(claim)`: regex extraction + only the single-bill rules (no SQL, no cross-claim). This is what you beat.

**Tests (CORE for Track A: "automated tests for the core logic: policy rule checks"):**
`tests/test_rules.py`: for every rule at least one **fires** case and one **doesn't fire** case, plus:
- [ ] Meal cap split across 2 bills (fires) / exactly ₹800 (doesn't fire: boundary)
- [ ] Cab at 21:00 vs 21:01 (decide what "after 9 pm" means and test it)
- [ ] Missing amount → NEEDS_INFO R2, not a crash
- [ ] Precedence: a claim with missing employee ID **and** over the cap → R1 wins
- [ ] All 6 mock claims give `expected_decisions.csv`
Run with `pytest -q`. Commit after each 2–3 rules.

### Task 2.5: Switch to the real DB + PR (14:00–15:00)
- [ ] After PR #1 (data-layer) is merged: `git fetch && git rebase origin/main`.
- [ ] Replace `fake_db` with `src/db/queries.py`. Run on the full **dev** set.
- [ ] **Open PR #2 `engine → main`** (target ~15:00). Ask Member 3 to review.

### Task 2.6: Evaluation on dev (15:00–16:15)
`src/eval/evaluate.py --split dev|test`
- [ ] **Decision accuracy** (the brief's metric) for: **your system** vs the **baseline** (and also "always APPROVE" majority class as a sanity line).
- [ ] Also report: rule-citation accuracy (right decision **and** right rule), per-class precision/recall, confusion matrix 3×3.
- [ ] Per-category accuracy (meal/cab/hotel/train) and per-scenario accuracy.
- [ ] **Error table**: every wrong claim → expected vs predicted, rule, *why* (extraction error? rule bug? ambiguous policy? label error?).
- [ ] Iterate on **dev only**: fix prompt, fix rules. Note each fix in the error analysis ("v1 → v2: date format DD/MM misread; fixed normaliser; +6% dev").

### Task 2.7: Kickoff rules (when announced)
- [ ] Wait for Member 1's commit with the new rule text + new labelled claims.
- [ ] Implement R14–R16 as new rule files, add tests, bump `MODEL_VERSION`, re-run dev eval, and report before/after.

### Task 2.8: FINAL test evaluation, once only (~16:30, after all PRs are merged)
- [ ] On merged `main`: `python -m src.eval.evaluate --split test`.
- [ ] Write `predictions/test_predictions.csv` **in the organisers' template format** (one decision + rule per claim in the sealed test set).
- [ ] Commit: `eval: final sealed test-set evaluation`. **Do not tune after this.** If you find a bug now, report it in the error analysis instead of fixing it for the test score.

### Task 2.9: `docs/evaluation.md` (by 17:15)
Sections: metric definition · baseline · results table (dev + test, system vs baseline) · confusion matrix · per-rule/per-category accuracy · **error analysis** (each test error and its cause) · where the system fails and why (e.g. handwritten corrections, unusual date formats, policy ambiguity at 21:00) · what you'd do next.

---

## 2. Definition of done
- [ ] Extraction → JSON per claim; never crashes; cached; regex fallback
- [ ] One function per rule, rule IDs match the policy, thresholds in one config
- [ ] Cross-claim rules use Member 1's SQL functions
- [ ] `decide()` returns a decision matching `decision.schema.json`, stored with audit
- [ ] `pytest` rule tests pass
- [ ] Dev + test accuracy vs baseline; test evaluated once, after sealing, never tuned on
- [ ] `predictions/test_predictions.csv` committed in template format
- [ ] `docs/evaluation.md` honest and matches the code
- [ ] Your README section ("Approach" + "Results on dev set" + "Member 2 built: …")
- [ ] Your `AI_USAGE.md` entry (e.g. "the agent's prompt let the LLM decide approve/reject; we caught it when citations didn't match the policy")
- [ ] Packages sent to Member 3 (pinned)

## 3. Face-to-face prep
Be ready to: explain why the LLM only extracts; add a new rule live in 5 minutes; explain the precedence order; walk through one wrong test prediction and its cause; explain why the test set was never used for tuning.
