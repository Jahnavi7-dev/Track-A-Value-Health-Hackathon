# Workstream 1: Data & Database

**Owner:** Member 1 · **Branch:** `data-layer`

Scope: the reimbursement policy, the data (generated under Version T, imported and quality-checked under Version O), the sealed test set (Version T only), and the PostgreSQL layer (schema, constraints, duplicate handling, cross-claim SQL, indexes, partitioning).

**Two data versions.** At kickoff the coordinator confirms which applies ([`event-guide.md`](event-guide.md) §2, [`contracts/interfaces.md`](../../contracts/interfaces.md) §0):
- **Version T:** we generate everything and seal our own test set. Follow the **Version T path** (Tasks T.1–T.3).
- **Version O:** the organisers provide claims, policy, dev labels, history and, at 17:00, an unlabelled test set. Follow the **Version O path** (Tasks O.1–O.3). There is no generation and no sealing.

Everything else (schema, SQL, duplicate handling, indexes, partitioning, kickoff migration) is **the same in both versions**. Times are in [`delivery-plan.md`](delivery-plan.md).

---

## 0. Working agreements

- **You do not wait for anyone.** Start the moment the repo exists.
- **Others wait on you for one thing early:**
  - **T:** the sealed test set. Commit it **by ~11:30**. Member 2 must not tune on real data before that commit exists.
  - **O:** the imported dev claims (`data/claims/`, `data/labels/dev_labels.csv`) and the rule-number mapping in `interfaces.md` §4. Target **~11:00**.
- You may only edit: `data/` (except `data/extracted/` and `data/cache/`, which are Member 2's), `scripts/` (except `extract_all.py`, `decide_all.py` and `predict.py`, which are Member 2's), `db/`, `src/db/`, `docker-compose.yml`, `policy/`, `DATA.md`, `docs/data_model.md`, `tests/test_queries.py`.
- Need a change to `.gitignore`, `requirements.txt`, `conftest.py`, `pytest.ini`, an `__init__.py` or the `Makefile`? Ask Member 3.
- You must follow: `contracts/claim.schema.json`, `contracts/interfaces.md` (table names, function signatures, committed-data rules in §6).
- **T:** everything synthetic. **No real people, companies or bills.** Fake vendor names, fake GSTINs in the valid format.
- **O:** never edit the organisers' files in `data/provided/`. Fix problems in the import code and document them.
- **Parameterised queries only.** Never build SQL with f-strings.

---

## 1. Common start (both versions)

### Task 1.1: Repo setup (09:45–10:15)
- [ ] Clone the repository and create the branch: `git checkout -b data-layer`.
- [ ] `docker-compose.yml` with a `postgres:16` service, credentials from env (`${POSTGRES_PASSWORD}`), a named volume, port 5432, and a healthcheck (`pg_isready`). **O:** start from the template's `docker-compose.yml` and add whatever is missing.
- [ ] `docker compose up -d` works. Commit.

### Task 1.2: Policy (10:15–10:45)
- **T:** review our `policy/POLICY.md`. Keep it about 2 pages, rules numbered R1–R13, R0 = all rules passed. The boundary cases (R3, R4, R6, R7, R8, R11) and the precedence in Section G are already decided; don't change them without telling the team. Do **not** renumber. If you change a number (e.g. cap ₹800 → something else), tell Member 2 immediately. Commit: `docs: finalise reimbursement policy v1`.
- **O:** replace `policy/POLICY.md` with **their** policy, verbatim. Commit: `docs: organisers' reimbursement policy`. With Member 2, fill in the rule-number mapping in `interfaces.md` §4: their ID for each of our design rules, their precedence if they state one, their boundaries, their APPROVE convention (check the dev labels), and any rule of theirs we don't have. Commit the mapping and tell the team.

---

## 2. Version T path: generate and seal

### Task T.1: Generate ~100 claims with bills + labels (10:45–11:30)
Write `scripts/generate_claims.py` (seeded: `random.seed(SEED)`, `SEED` from env, default 42). You run it; `make setup` does **not**. Its output is committed.

**How to make labels automatic and correct:** generate each claim **from a scenario**. Pick a scenario first (e.g. "meal over cap"), then build a claim that triggers exactly that rule. The scenario *is* the label. Then hand-check 15–20 of them against the precedence in POLICY.md Section G.

Scenario mix (~100 claims, adjust freely):

| Scenario | Expected | Rule | Count |
|---|---|---|---|
| Clean meal / cab / hotel / train | APPROVE | R0 | ~35 |
| Missing claim form field | NEEDS_INFO | R1 | 6 |
| Bill missing vendor/date/amount, or cab bill missing time | NEEDS_INFO | R2 | 6 |
| Bill outside travel dates (beyond the inclusive ±1-day window) | REJECT | R3 | 4 |
| Submitted 31+ days after the latest bill | REJECT | R4 | 4 |
| **Duplicate bill** (same as an earlier claim, the same claim, or a history row) | REJECT | R5 | 6 |
| Meal day total > ₹800 (**split over 2+ bills or 2 claims**, so a single-bill check misses it) | REJECT | R6 | 8 |
| Alcohol on bill | REJECT | R7 | 3 |
| Cab at 06:00–21:00, not airport/station | REJECT | R8 | 5 |
| Cab > ₹1,500 | REJECT | R9 | 3 |
| Hotel > ₹4,000/night, no approval ID | NEEDS_INFO | R10 | 5 |
| Hotel > ₹1,000 without GSTIN | NEEDS_INFO | R12 | 4 |
| Train above grade entitlement, no approval ID | REJECT | R11 | 4 |
| **Unclear total** (subtotal ≠ total, corrected figure) | NEEDS_INFO | R13 | 5 |

**Linked claims and order.** Claims are processed in `(submitted_on, claim_id)` order:
- **Duplicate pair:** the original gets the earlier `(submitted_on, claim_id)` and its own scenario label; the copy is labelled R5.
- **Meal split across 2 claims:** the earlier claim is labelled by its own content (usually APPROVE R0, because its total only counts itself, earlier claims and history); the later claim is labelled R6.
- Give both claims in a pair the same `group_id`. Unlinked claims have an empty `group_id`.
- When you plant history meals on an employee-day, make sure the labels of current claims on that day include them.

**Messy bills (required by the brief, and they make the error analysis realistic):**
- Vary formats: `03/11/2026`, `3 Nov 2026`, `2026-11-03`; `Rs 540`, `₹540.00`, `INR 540/-`.
- Some bills as **PDF** (use `reportlab`), most as `.txt`. For a PDF, write the text you rendered into the claim's `raw_text` at generation time. Member 2's extractor only reads `raw_text`.
- Typos in vendor names, a missing GSTIN line, a total written twice with different values.
- Some claims with 2–4 bills.

Output (all committed):
- `data/claims/CLM-XXXX.json`: claim form + bills with `source_file`, `raw_text`, and the `extracted` block left **all null** (Member 2 fills it). Use IDs below CLM-9001 (9001–9999 are reserved for the mocks).
- `data/bills/BILL-XXXXX.txt|pdf`
- `data/labels/all_labels.csv`: `claim_id,decision,rule_id,scenario,group_id`

**Append-only:** after this commit, a generator change may only **add** new claim IDs. Re-running it must reproduce every existing file unchanged.

Commit: `feat(data): seeded claim + bill generator with scenario labels`.

### Task T.2: SEAL THE TEST SET (by ~11:30, the most important data commit of the day)
Write `scripts/split.py`:
- [ ] Seeded. **Stratified by scenario first** (each scenario with ≥ 3 claims gets at least 1 test claim), **then by decision**, so the test set has all three classes.
- [ ] At least **30 claims in test**, the rest in dev (e.g. 35 test / 65 dev).
- [ ] **Each `group_id` stays in one split** (duplicate pairs and split-meal pairs), otherwise you leak.
- [ ] Writes `data/labels/dev_labels.csv` and `data/labels/test_labels.csv` (`claim_id,decision,rule_id`), plus `data/split_manifest.json` (seed, claim IDs per split; **no timestamp**, so re-running changes nothing).
- [ ] Never moves a claim already listed in `split_manifest.json`; new claims are only added.
- [ ] Commit **only the split** in its own commit: `data: seal test set (seed=42, n_test=35)`. Copy the commit hash into `DATA.md`.
- [ ] Tell Member 2: "test set sealed at commit abc123. Use dev only."

> After this commit, **never edit test claims or test labels.** Kickoff rules: add **new** claims (new IDs) to both splits, labelled before anyone tunes on them, in a separate commit `data: add kickoff-rule claims (dev+test)`.

### Task T.3: Generate 50,000-row claims history (11:30–12:00)
`scripts/generate_history.py` (seeded; `make setup` runs it under Version T):
- Columns: `employee_id, claim_date, vendor, bill_number, amount, category` (exactly as the brief).
- ~500 employees, ~300 vendors, dates across 2 years, realistic amounts per category, **skewed** (some employees claim far more often; this makes indexes matter).
- Plant **a few rows that duplicate bills in your current claims** (for R5 scenarios) and a few meals on the same employee-day as current claims (for R6 across history). Seeded, so the planted rows are identical on every run and the committed labels stay correct.
- Do **not** commit the CSV (it is gitignored); the script recreates it.

---

## 3. Version O path: import and check the provided data

### Task O.1: Loaders for the provided data (10:15–11:00)
- [ ] Commit the organisers' files **exactly as received** under `data/provided/` (`dev/`, history), or leave them where the starter template puts them and note the path in `interfaces.md` §1. Never edit them.
- [ ] `scripts/import_provided.py` (deterministic, no timestamps):
  - Provided claims and bills → `data/claims/<their claim ID>.json` in `claim.schema.json` format, with `extracted` all null and `raw_text` filled. For PDF bills, use Member 2's `pdf_to_text()`.
  - Provided dev labels → `data/labels/dev_labels.csv` (`claim_id,decision,rule_id`, their rule IDs).
  - By default it imports every split present in `data/provided/`: dev, and test once it exists, so a fresh clone after 17:00 loads both. `--split test` imports only the released test set (no labels).
  - Keep their claim and bill IDs. If they don't match the patterns in `claim.schema.json`, relax the patterns in the same commit and tell the team (interfaces.md §0).
- [ ] `load.py` loads the **provided history** into `claims_history` with `COPY`, mapping their columns onto ours. Extra columns go in a migration; never rename the fixed columns.
- [ ] Commit the outputs and tell Member 2: "dev claims imported at commit abc123."

### Task O.2: Data-quality check (11:00–11:45)
`scripts/check_data.py` prints a report on the provided data:
- missing values per field (claim form and bills);
- duplicate bills within claims, across claims and against history;
- date, time, amount and currency formats seen, and unparseable values;
- claim/bill ID formats, and bills without a claim;
- label distribution in the dev set (decision × rule);
- dev labels that look inconsistent with the policy. **Flag them; never change them.**

Write the findings in `docs/data_model.md` → "Provided data and quality (Version O)": what was found, counts, how the import handles each problem. Send the limitations to Member 3 for `docs/limitations.md`.

### Task O.3: Be ready for 17:00
- [ ] `import_provided.py --split test` works on a dev-shaped folder (dry run with Member 2 before 16:30).
- [ ] At 17:00, help Member 2: copy the released test set into `data/provided/test/` as received and check the import runs. Test claims are loaded together with dev claims in `(submitted_on, claim_id)` order, so duplicates and the meal cap work across both.

---

## 4. Common database work (both versions)

### Task 1.6: Schema + constraints (12:00–12:45)
`db/schema.sql` (**O:** the template's schema file), using the table names in `contracts/interfaces.md` §2:
- [ ] PKs, FKs (`bills.claim_id → claims`, `decisions.claim_id → claims`, `audit_log.decision_id → decisions`).
- [ ] CHECK constraints: `amount >= 0`, `category IN (...)`, `decision IN ('APPROVE','REJECT','NEEDS_INFO')`, `grade IN ('G1','G2','G3')` (**O:** their grades), `travel_end >= travel_start`, `actor IN ('api','batch')`, `NOT is_duplicate OR duplicate_of IS NOT NULL`.
- [ ] Nullable columns where messy bills can have missing values (vendor/date/amount/time can be NULL; the rules decide NEEDS_INFO, the DB must not crash).
- [ ] `bills.raw_text`, `bills.source_file` (so `get_claim` can rebuild the full claim), `bills.is_duplicate boolean NOT NULL DEFAULT false`, `bills.duplicate_of text NULL` (a bill ID or `HIST-<history_id>`, so no FK).
- [ ] **Duplicate guard (CORE):**
  ```sql
  CREATE UNIQUE INDEX ux_bills_dup ON bills (vendor, bill_number, bill_date, amount)
    WHERE is_duplicate = false AND vendor IS NOT NULL AND bill_number IS NOT NULL;
  ```
  plus the duplicate lookup across `claims_history`.
- [ ] Sequences for new claim and bill IDs (used by `new_ids` for API claims).
- [ ] **Why relational (README section):** claims → bills → decisions is relational with FKs; cross-claim rules are aggregates (SQL is the natural fit); the unique index enforces duplicates in the DB itself. Raw extraction is kept as JSONB in `bills.raw_extracted` (gives document-style flexibility without a second database).

`scripts/load.py`:
- Reads the extracted claims from `data/extracted/` (written by Member 2's `scripts/extract_all.py`), sorts them by `(submitted_on, claim_id)`, and inserts each with `insert_claim`. This uses the same duplicate path as the API: a duplicate is stored with `is_duplicate = true`, never crashes, never skipped. Log each duplicate.
- Loads history with `COPY` (T: the generated CSV; O: the provided file).
- Moves the ID sequences past the highest loaded claim/bill ID.
- Mocks in `contracts/samples/` are not loaded.

### Task 1.7: Query functions for Members 2 and 3 (12:45–13:00, PR #1 before lunch)
`src/db/queries.py`: exactly the signatures in `contracts/interfaces.md` §3 (`get_connection`, `new_ids`, `insert_claim`, `find_duplicate_bill`, `meal_total_for_day`, `get_claim`, `latest_decision`, `list_claim_ids`, `claims_by_employee`, `save_decision`).

**`insert_claim` duplicate flow (CORE):** per bill, in a savepoint:
1. `find_duplicate_bill` matches `claims_history` → insert with `is_duplicate = true`, `duplicate_of = 'HIST-<id>'`.
2. Else insert normally. On `UniqueViolation`: roll back to the savepoint, find the original, insert again with `is_duplicate = true`, `duplicate_of = <bill_id>`. This also covers two copies inside one claim.

**Daily meal cap in SQL, not a Python loop (CORE):**
```sql
-- meal_total_for_day(employee_id, day, claim_id)
SELECT COALESCE(SUM(amount), 0) FROM (
    SELECT b.amount
    FROM bills b
    JOIN claims c   ON c.claim_id = b.claim_id
    JOIN claims cur ON cur.claim_id = %(claim_id)s
    WHERE c.employee_id = %(employee_id)s
      AND b.bill_date = %(day)s
      AND b.category = 'meal'
      AND NOT b.is_duplicate
      AND (c.submitted_on, c.claim_id) <= (cur.submitted_on, cur.claim_id)   -- this claim + earlier ones
    UNION ALL
    SELECT h.amount
    FROM claims_history h
    WHERE h.employee_id = %(employee_id)s AND h.claim_date = %(day)s AND h.category = 'meal'
) t;
```
Earlier claims count whatever their decision was; write this in `docs/data_model.md` (it's listed in `docs/limitations.md`). **O:** if their policy defines the meal cap differently, adapt the query and document it.

Also provide the window-function version for the report (shows each bill with its running day total in processing order):
```sql
SELECT b.bill_id, c.employee_id, b.bill_date, b.amount,
       SUM(b.amount) OVER (PARTITION BY c.employee_id, b.bill_date
                           ORDER BY c.submitted_on, c.claim_id) AS running_day_meal_total
FROM bills b JOIN claims c USING (claim_id)
WHERE b.category = 'meal' AND NOT b.is_duplicate;
```

`save_decision()`: insert into `decisions` and `audit_log` **inside one transaction** (`with conn.transaction():`). `actor` is `'api'` or `'batch'`. This covers the stretch ACID item for free.

- [ ] `tests/test_queries.py` (optional but good): meal total sums across two claims and only counts earlier ones; duplicate found in history; duplicate inside one claim gets `is_duplicate = true`.
- [ ] **Open PR #1 `data-layer → main` (target ~13:00, before lunch).** Use the PR template. Ask Member 2 to review.

### Task 1.8: Indexes with EVIDENCE (13:45–15:00)
The brief: *"Every index … backed by query plans before and after … Indexes added by habit and not used by any query count against you."*

Pick the 2–3 queries the system **actually runs**:
1. `claims_by_employee`: history by employee + date range → composite `(employee_id, claim_date)`, or covering with `INCLUDE (amount, category)`.
2. `find_duplicate_bill` on history → composite `(vendor, bill_number, claim_date, amount)`.
3. `meal_total_for_day`: e.g. history `(employee_id, claim_date) WHERE category = 'meal'`, or on bills `(bill_date) WHERE category = 'meal'`, **only if** the plan shows it's used.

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

### Task 1.10: Kickoff twist (announced at 09:00–09:45)
- [ ] New rules: **T:** add R14–R16 to `policy/POLICY.md` Section H (append, never renumber). **O:** add them after the organisers' last rule number, in an appendix, without changing their text. Either way, place each in the precedence and in the `interfaces.md` §4 mapping.
- [ ] Claims for the new rules:
  - **T:** generate new claims (new IDs only): some to dev, ≥3 to test, labelled, committed **before** Member 2 tunes on them.
  - **O:** hand-write a few new labelled **dev** claims (IDs that can't clash with theirs). The test set is theirs, so add nothing to it.
- [ ] **Data-layer change:** write `db/migrations/002_<name>.sql` (e.g. `ALTER TABLE claims ADD COLUMN manager_note text;` + an index only if a query uses it, with a plan). Document in `docs/data_model.md` → "Schema change at kickoff: no rewrite needed because …".

### Task 1.11: Data documentation (by 16:30)
- **T: `DATA.md`** (Version T only). Cover:
  - generation method, seed, sizes, every field, the scenario mix, messy cases;
  - linked claims and `group_id`, and the **assumed relationships**;
  - known gaps and biases, e.g. "LLM-friendly bill layouts; real bills are messier" and "PDF raw_text is the generator's text, not extracted from the PDF";
  - split method (scenario then decision, groups kept together) and the sealed-commit hash.
- **O: no DATA.md.** Describe the provided data in `docs/data_model.md`: source, sizes, fields, how it was imported, and the quality findings from Task O.2.

---

## 5. Definition of done

**Both versions**
- [ ] Schema has PKs, FKs, CHECKs, partial unique duplicate index, `is_duplicate`/`duplicate_of`, `raw_text`/`source_file`; load never crashes on duplicates
- [ ] Meal cap computed in SQL with the processing order; decision + audit in one transaction
- [ ] 2–3 indexes, each with before/after plans saved in `db/plans/`
- [ ] Kickoff migration + kickoff-rule claims
- [ ] `docs/data_model.md` written and **matches the code**
- [ ] Your README section ("Schema and index rationale with query plans" + "Member 1 built: …") sent to Member 3
- [ ] Your entry in `AI_USAGE.md` (one time the AI was wrong and how you caught it)
- [ ] Packages you used sent to Member 3 for `requirements.txt` (pinned)

**Version T**
- [ ] The committed `data/claims/`, `data/bills/`, `data/labels/` and `data/split_manifest.json` load with `make setup` on a fresh clone. Setup runs: schema → migrations → indexes → `generate_history.py` → `extract_all.py` (M2) → `load.py`. `generate_claims.py` and `split.py` are not part of setup.
- [ ] Test set sealed in its own early commit, hash recorded in `DATA.md`; `DATA.md` complete

**Version O**
- [ ] `data/provided/` committed as received; `make setup` runs: schema → migrations → indexes → `import_provided.py` → `extract_all.py` (M2) → `load.py` (provided history)
- [ ] `check_data.py` report written up in `docs/data_model.md`; no provided file edited
- [ ] `import_provided.py --split test` ready before 17:00

## 6. Review topics
Be able to explain and modify: why the unique index has those 4 columns and why it is partial; what happens on a duplicate insert; why the meal cap is in SQL and why it counts only earlier claims; read an EXPLAIN plan aloud; why that index and not another. **T:** how the split avoids leakage (groups). **O:** what the quality check found in the provided data and how the import handles it.
