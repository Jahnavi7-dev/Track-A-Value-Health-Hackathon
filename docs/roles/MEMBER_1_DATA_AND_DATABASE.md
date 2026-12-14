# Member 1: Data & Database

**Name:** ________________ **GitHub:** ________________ **Branch:** `data-layer`

You own the foundation: the policy, all synthetic data, the sealed test set, and everything inside PostgreSQL. Two of the four scoring criteria (Results: "how sound the split is"; Approach: "realistic data … schema, index and storage choices justified") depend heavily on your work.

---

## 0. Before you start (read once)

- **You do not wait for anyone.** Start the moment the repo exists.
- **Others wait on you for exactly one thing:** the sealed test set. Commit it **by ~11:30**. Member 2 must not tune on real data before that commit exists.
- You may only edit: `data/`, `scripts/`, `db/`, `src/db/`, `docker-compose.yml`, `policy/`, `DATA.md`, `docs/data_model.md`, `tests/test_queries.py`.
- You must follow: `contracts/claim.schema.json`, `contracts/interfaces.md` (table names + function signatures).
- Everything synthetic. **No real people, companies or bills.** Fake vendor names, fake GSTINs in the valid format.
- **Parameterised queries only.** Never build SQL with f-strings.

---

## 1. Task list (do them in this order)

### Task 1.1: Repo setup (10:15–10:30)
- [ ] Clone the official repo (created by the owner from the starter template). `git checkout -b data-layer`
- [ ] Copy `contracts/` and `policy/` from this planning repo into it. Commit: `chore: add contracts and policy draft`.
- [ ] `docker-compose.yml` with a `postgres:16` service, credentials from env (`${POSTGRES_PASSWORD}`), a named volume, port 5432, and a healthcheck (`pg_isready`).
- [ ] `docker compose up -d` works. Commit.

### Task 1.2: Finalise the policy (10:30–10:50)
- [ ] Rename `policy/POLICY_DRAFT.md` → `policy/POLICY.md`. Keep it about 2 pages, rules numbered R1–R13 (from the draft).
- [ ] Do **not** renumber. If you change a number (e.g. cap ₹800 → something else), tell Member 2 immediately.
- [ ] Commit: `docs: finalise reimbursement policy v1`.

### Task 1.3: Generate ~100 claims with bills + labels (10:50–11:30)
Write `scripts/generate_claims.py` (seeded: `random.seed(SEED)`, `SEED` from env, default 42).

**How to make labels automatic and correct:** generate each claim **from a scenario**. Pick a scenario first (e.g. "meal over cap"), then build a claim that triggers exactly that rule. The scenario *is* the label. Then hand-check 15–20 of them.

Scenario mix (~100 claims, adjust freely):

| Scenario | Expected | Rule | Count |
|---|---|---|---|
| Clean meal / cab / hotel / train | APPROVE | R6/R8/R10/R11 | ~35 |
| Missing claim form field | NEEDS_INFO | R1 | 6 |
| Bill missing vendor/date/amount | NEEDS_INFO | R2 | 6 |
| Bill outside travel dates | REJECT | R3 | 4 |
| Submitted > 30 days late | REJECT | R4 | 4 |
| **Duplicate bill** (same as an earlier claim or a history row) | REJECT | R5 | 6 |
| Meal day total > ₹800 (**split over 2+ bills or 2 claims**, so a single-bill check misses it) | REJECT | R6 | 8 |
| Alcohol on bill | REJECT | R7 | 3 |
| Cab before 21:00, not airport/station | REJECT | R8 | 5 |
| Cab > ₹1,500 | REJECT | R9 | 3 |
| Hotel > ₹4,000/night, no approval ID | NEEDS_INFO | R10 | 5 |
| Hotel > ₹1,000 without GSTIN | NEEDS_INFO | R12 | 4 |
| Train above grade entitlement | REJECT | R11 | 4 |
| **Unclear total** (subtotal ≠ total, corrected figure) | NEEDS_INFO | R13 | 5 |

**Messy bills (required by the brief, and they make the error analysis realistic):**
- Vary formats: `03/11/2026`, `3 Nov 2026`, `2026-11-03`; `Rs 540`, `₹540.00`, `INR 540/-`.
- Some bills as **PDF** (use `reportlab`), most as `.txt`.
- Typos in vendor names, a missing GSTIN line, a total written twice with different values.
- Some claims with 2–4 bills.

Output:
- `data/claims/CLM-XXXX.json`: claim form + bills with `raw_text`, and the `extracted` block left **all null** (Member 2 fills it).
- `data/bills/BILL-XXXXX.txt|pdf`
- `data/labels/all_labels.csv`: `claim_id,decision,rule_id,scenario`

Commit: `feat(data): seeded claim + bill generator with scenario labels`.

### Task 1.4: SEAL THE TEST SET (by 11:30, the most important commit of the day)
Write `scripts/split.py`:
- [ ] Seeded, **stratified by decision** so the test set has all three classes.
- [ ] At least **30 claims in test**, the rest in dev (e.g. 35 test / 65 dev).
- [ ] **Duplicate pairs stay together** (the original and its duplicate go in the same split), otherwise you leak.
- [ ] Writes `data/labels/dev_labels.csv` and `data/labels/test_labels.csv`, plus `data/split_manifest.json` (claim IDs per split, seed, timestamp).
- [ ] Commit **only the split** in its own commit: `data: seal test set (seed=42, n_test=35)`. Copy the commit hash into `DATA.md`.
- [ ] Tell Member 2: "test set sealed at commit abc123. Use dev only."

> After this commit, **never edit test claims or test labels.** Kickoff rules: add **new** claims (new IDs) to both splits, labelled before anyone tunes on them, in a separate commit `data: add kickoff-rule claims (dev+test)`.

### Task 1.5: Generate 50,000-row claims history (11:30–12:00)
`scripts/generate_history.py` (seeded):
- Columns: `employee_id, claim_date, vendor, bill_number, amount, category` (exactly as the brief).
- ~500 employees, ~300 vendors, dates across 2 years, realistic amounts per category, **skewed** (some employees claim far more often; this makes indexes matter).
- Plant **a few rows that duplicate bills in your current claims** (for R5 scenarios) and a few meals on the same employee-day as current claims (for R6 across history).
- Do **not** commit the CSV (gitignore it); the script recreates it.

### Task 1.6: Schema + constraints (12:00–12:45)
`db/schema.sql`, using the table names in `contracts/interfaces.md`:
- [ ] PKs, FKs (`bills.claim_id → claims`, `decisions.claim_id → claims`, `audit_log.decision_id → decisions`).
- [ ] CHECK constraints: `amount >= 0`, `category IN (...)`, `decision IN ('APPROVE','REJECT','NEEDS_INFO')`, `grade IN ('G1','G2','G3')`, `travel_end >= travel_start`.
- [ ] Nullable columns where messy bills can have missing values (vendor/date/amount can be NULL; the rules decide NEEDS_INFO, the DB must not crash).
- [ ] **Duplicate guard (CORE):** `CREATE UNIQUE INDEX ux_bills_dup ON bills (vendor, bill_number, bill_date, amount) WHERE vendor IS NOT NULL AND bill_number IS NOT NULL;` plus the duplicate lookup across `claims_history`.
- [ ] **Why relational (README section):** claims → bills → decisions is relational with FKs; cross-claim rules are aggregates (SQL is the natural fit); the unique constraint enforces duplicates in the DB itself. Raw extraction is kept as JSONB in `bills.raw_extracted` (gives document-style flexibility without a second database).

`scripts/load.py`: loads claims, bills and history (use `COPY` for the 50K rows, which is fast). On a duplicate conflict at insert: **catch `UniqueViolation`**, keep the bill flagged as a duplicate, and log it. Never crash.

### Task 1.7: Query functions for Member 2 (12:45–13:30)
`src/db/queries.py`: exactly the signatures in `contracts/interfaces.md` §3.

**Daily meal cap in SQL, not a Python loop (CORE):**
```sql
-- meal_total_for_day
SELECT COALESCE(SUM(b.amount), 0)
FROM bills b JOIN claims c ON c.claim_id = b.claim_id
WHERE c.employee_id = %s AND b.bill_date = %s AND b.category = 'meal';
```
Also provide the window-function version for the report (shows each bill with its day total):
```sql
SELECT b.bill_id, c.employee_id, b.bill_date, b.amount,
       SUM(b.amount) OVER (PARTITION BY c.employee_id, b.bill_date) AS day_meal_total
FROM bills b JOIN claims c USING (claim_id)
WHERE b.category = 'meal';
```
Decide (and write in the docs) whether `claims_history` meals also count toward the day cap. Recommended: **yes**, via `UNION ALL`.

`save_decision()`: insert into `decisions` and `audit_log` **inside one transaction** (`with conn.transaction():`). This covers the stretch ACID item for free.

- [ ] `tests/test_queries.py` (optional but good): meal total sums across two claims; duplicate found in history.
- [ ] **Open PR #1 `data-layer → main` (target 13:30).** Use the PR template. Ask Member 2 to review.

### Task 1.8: Indexes with EVIDENCE (13:30–15:00)
The brief: *"Every index … backed by query plans before and after … Indexes added by habit and not used by any query count against you."*

Pick the 2–3 queries the system **actually runs**:
1. `claims_by_employee`: history by employee + date range → composite `(employee_id, claim_date)`, or covering with `INCLUDE (amount, category)`.
2. `find_duplicate_bill` on history → composite `(vendor, bill_number, claim_date, amount)`.
3. `meal_total_for_day`: partial index `ON bills (bill_date) WHERE category = 'meal'` **only if** the plan shows it's used.

For each:
- [ ] Run `ANALYZE;` then `EXPLAIN (ANALYZE, BUFFERS)` **before**, and save it to `db/plans/q1_before.txt`.
- [ ] Add the index in `db/indexes.sql`, run `ANALYZE`, run again → `db/plans/q1_after.txt`.
- [ ] Note Seq Scan → Index Scan / Index Only Scan, and the time before/after.
- [ ] If an index is **not** used, drop it and say so. That's honest, and it scores.

`docs/data_model.md`: ER table list, why relational, constraints, each index with the query it serves + plan excerpt + timing, and the duplicate-handling flow.

### Task 1.9 (STRETCH): Partitioning design
In `docs/data_model.md`: how you'd partition `claims_history` at **50 million** rows.
- Recommended: **RANGE by month on `claim_date`**. It speeds up date-range queries (partition pruning) and makes archiving old months easy. It slows down the duplicate check, which has no date range (it has to probe every partition), and the per-employee lookup across all time.
- Full plus: actually create declarative partitions on the 50K table and show `EXPLAIN` with pruning (`Partitions removed` / only the matching partitions scanned).

### Task 1.10: Kickoff twist (when announced)
- [ ] Add R14–R16 to `policy/POLICY.md` (append, never renumber).
- [ ] Generate new claims exercising them: some to dev, ≥3 to test, labelled, committed **before** Member 2 tunes on them.
- [ ] **Data-layer change:** write `db/migrations/002_<name>.sql` (e.g. `ALTER TABLE claims ADD COLUMN manager_note text;` + an index only if a query uses it, with a plan). Document in `docs/data_model.md` → "Schema change at kickoff: no rewrite needed because …".

### Task 1.11: DATA.md (by 16:30)
Use `docs/templates/DATA_TEMPLATE.md`: generation method, seed, sizes, every field, the scenario mix, messy cases, **assumed relationships**, known gaps/biases (e.g. "LLM-friendly bill layouts; real bills are messier"), split method + sealed-commit hash.

---

## 2. Definition of done

- [ ] `docker compose up -d && python scripts/generate_claims.py && python scripts/split.py && python scripts/generate_history.py && python scripts/load.py` works on a fresh clone (Member 3 wraps it in one command)
- [ ] Test set sealed in its own early commit, hash recorded in DATA.md
- [ ] Schema has PKs, FKs, CHECKs, unique duplicate index; load never crashes on duplicates
- [ ] Meal cap computed in SQL; decision + audit in one transaction
- [ ] 2–3 indexes, each with before/after plans saved in `db/plans/`
- [ ] `docs/data_model.md` and `DATA.md` written and **match the code**
- [ ] Your section in README ("Schema and index rationale with query plans" + "Member 1 built: …")
- [ ] Your entry in `AI_USAGE.md` (one time the AI was wrong and how you caught it)
- [ ] Packages you used sent to Member 3 for `requirements.txt` (pinned)

## 3. What you will be asked in the face-to-face round
Be ready to explain and live-edit: why the unique index has those 4 columns; what happens on a duplicate insert; why the meal cap is in SQL; read an EXPLAIN plan aloud; why that index and not another; how the split avoids leakage.
