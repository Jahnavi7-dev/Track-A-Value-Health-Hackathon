# Data model

<!-- Owner: Member 1. Every index claimed here must have before/after plans in db/plans/. Table and column names are fixed in contracts/interfaces.md §2. -->

## Store choice
**PostgreSQL 16**, from `docker-compose.yml` (host port `POSTGRES_PORT`, default 5433).
- **The data is relational.** A claim has bills, a bill can point to the original it duplicates, and a
  decision has an audit row. Foreign keys and `CHECK` constraints keep that consistent, so the rules can
  trust what they read.
- **The cross-claim rules are aggregates.** The daily meal cap sums this claim, the employee's earlier
  claims and the 50K history in one SQL statement. A document store would need application-side joins.
- **Duplicates are enforced by the database.** A partial unique index catches them even when two writers
  race; checking in Python first would not.
- **One store for semi-structured data.** Each bill can keep the extractor's raw JSON in `raw_extracted`
  (`JSONB`), so no second store is needed.
- **Decisions and audit rows are written together** in one transaction (ACID). `save_decision` writes both,
  and the caller commits (see below).

## Tables
All in [`db/schema.sql`](../db/schema.sql). Names are fixed in `contracts/interfaces.md` §2.

| Table | Key | Columns (main) | Rows (Version T) |
|---|---|---|---|
| `claims` | `claim_id` (`CLM-0001`) | employee_id, grade, trip_purpose, travel_start, travel_end, submitted_on, prior_approval_id, manager_note (v1.1) | 114 |
| `bills` | `bill_id` (`BILL-00001`), FK `claim_id` → claims (`ON DELETE CASCADE`) | source_file, raw_text; the extracted fields (vendor, bill_number, bill_date, bill_time, amount, category, gst_number, nights, train_class, cab_route_tag, has_alcohol, amount_ambiguous, currency (v1.1)); is_duplicate, duplicate_of; raw_extracted `JSONB` | 122 |
| `decisions` | `decision_id` (`BIGSERIAL`), FK claim_id, FK bill_id | decision, rule_id, reason, model_version, decided_at | one per decide call |
| `audit_log` | `audit_id`, FK decision_id, FK claim_id | rule_hits `JSONB` (every rule that fired), input_hash (sha256 of the claim), actor, created_at | one per decision |
| `claims_history` | `history_id` (`BIGSERIAL`) | employee_id, claim_date, vendor, bill_number, amount, category | 50,000 |

- **`bills` keeps `raw_text` and `source_file`,** so `get_claim` can rebuild the full
  `claim.schema.json` object for `decide()` without the original files.
- **A decision is never updated.** Each decide call inserts a new row, and `latest_decision` reads
  the newest. The history of decisions is the audit trail.

## Constraints
- **Allowed values.** `grade IN ('G1','G2','G3')`; `decision IN ('APPROVE','REJECT','NEEDS_INFO')`;
  `actor IN ('api','batch')`; `category IN ('meal','cab','hotel','train')`; `train_class` and
  `cab_route_tag` limited to the policy's values; `currency ~ '^[A-Z]{3}$'`.
- **Sane numbers and dates.** `amount >= 0`, `nights >= 1`, `travel_end >= travel_start`.
- **A duplicate always says what it duplicates:** `NOT is_duplicate OR duplicate_of IS NOT NULL`.
- **Messy bills fit.** Every extracted field on `bills` is nullable, so a bill with a missing amount or
  date is stored as it is, and R2 asks for it (NEEDS_INFO) instead of the insert failing. The fields the
  system itself sets are `NOT NULL`: IDs, `raw_text`, `source_file`, `submitted_on`, `is_duplicate`,
  `currency` (default `'INR'`).
- **Foreign keys everywhere,** so no decision or audit row can point to a missing claim or bill.

## Duplicate bills
```sql
CREATE UNIQUE INDEX ux_bills_dup ON bills (vendor, bill_number, bill_date, amount)
WHERE is_duplicate = FALSE AND vendor IS NOT NULL AND bill_number IS NOT NULL;
```
**`insert_claim`** handles each bill inside its own savepoint:
1. **Duplicate of a past claim:** if `find_duplicate_bill` finds the bill in `claims_history`, it is stored
   with `is_duplicate = true` and `duplicate_of = 'HIST-<history_id>'`.
2. **Otherwise it is inserted as an original.** If the unique index rejects it (`UniqueViolation` on
   `ux_bills_dup`), the savepoint is rolled back and the bill is re-inserted with `is_duplicate = true` and
   `duplicate_of` = the original's `BILL-…` ID. A duplicate never crashes an insert.

Claims are loaded in `(submitted_on, claim_id)` order (`scripts/load.py`; the API inserts as claims arrive),
so the first copy is the original. **R5** rejects any claim with an `is_duplicate` bill.
- **Index scope:** the index covers only originals (`is_duplicate = FALSE`), so any number of duplicates
  can be stored.
- **Bills without a vendor or bill number** can't be matched, so they are left out of the index.
- **Race-safe:** two requests inserting the same bill at once can't both store it as an original, because
  the index decides.

## Cross-claim rules in SQL
**R6, the daily meal cap,** is one SQL statement in `meal_total_for_day(conn, employee_id, day, claim_id)`. It
returns `SUM(amount)` over a `UNION ALL` of three sets:
1. **This claim's** meal bills dated `day`.
2. **The employee's earlier claims:** meal bills dated `day`, where earlier means
   `(c.submitted_on, c.claim_id) < (current.submitted_on, current.claim_id)`, a row comparison that gives
   the same order the claims are processed in.
3. **`claims_history`** meals for that employee and day, with `DISTINCT ON` the bill identity, so an exact
   copy in the history counts once.

Bills with `is_duplicate = true` are excluded, so a duplicated meal isn't counted twice. R6 compares
the total with the policy's daily meal cap. Earlier claims count **whatever their decision**, which is a documented
limitation. The rule code never loops over claims in Python.

**R5 (duplicates)** is the unique index above plus `find_duplicate_bill` for the history.

## Indexes and query plans

Every index in [`db/indexes.sql`](../db/indexes.sql) was measured on the loaded database: 114 claims, 122 bills
and the 50,000-row `claims_history`.
- **Method** ([`scripts/capture_plans.py`](../scripts/capture_plans.py)): drop the indexes and `ANALYZE`; run
  `EXPLAIN (ANALYZE, BUFFERS)` on the query the index is for and save `<index>_before.txt`; create the index,
  `ANALYZE`, and save `<index>_after.txt`.
- **Timing:** each `EXPLAIN` runs 3 times and the 3rd is kept, so before and after are both warm.
- **Query values come from real rows,** so every query finds data:

  | Query | Values |
  |---|---|
  | `claims_by_employee` | employee EMP-0062, submitted 2026-11-14 to 2026-11-25 |
  | `get_claim` (bills of a claim) | CLM-0064 |
  | `find_duplicate_bill` (history part) | Vendor-001 / HIST-001846 / 2025-09-14 / 291.31, an identity that appears twice in the history |
  | `meal_total_for_day` | employee EMP-0297 on 2023-10-14 (claim CLM-0064), the busiest meal day in the history |

| Query (`src/db/queries.py`) | Index | Before | After | Verdict |
|---|---|---|---|---|
| `find_duplicate_bill`, history lookup on vendor, bill number, date, amount | `idx_history_duplicate` (vendor, bill_number, claim_date, amount) | Seq Scan on `claims_history`, 49,998 rows filtered out, **1.578 ms** | Index Scan using `idx_history_duplicate`, **0.006 ms** | **kept** |
| `meal_total_for_day`, history part (employee and day, meals) | `idx_history_employee_date_category` (employee_id, claim_date, category) | Seq Scan on `claims_history`, **1.685 ms** for the whole query | Index Scan using `idx_history_employee_date_category`, **0.042 ms** | **kept** |
| `get_claim`, bills of a claim (also the current-claim part of `meal_total_for_day`) | `idx_bills_claim` (claim_id) | Seq Scan on `bills`, 0.010 ms | Bitmap Index Scan on `idx_bills_claim`, 0.007 ms | **kept**: the planner uses it. With 122 bills the time difference is noise; it matters as `bills` grows |
| `claims_by_employee` (employee and submission date range) | `idx_claims_employee_submitted` (employee_id, submitted_on) | Seq Scan on `claims`, 0.011 ms | **still Seq Scan**, 0.010 ms: the index wasn't chosen (114 claims fit in one page) | **dropped** from `db/indexes.sql`; re-add with new plans when `claims` is large |

**`meal_total_for_day` as a whole** (`meal_total_for_day_{before,after}.txt`):
- **No indexes:** **1.605 ms**, dominated by a Seq Scan over the 50K history.
- **All kept indexes:** **0.026 ms**. The history part uses `idx_history_employee_date_category` and the
  bills parts use `idx_bills_claim`; the only Seq Scans left are on the 114-row `claims` table.

**Notes:**
- **The unique index `ux_bills_dup`** (in `db/schema.sql`) enforces duplicates rather than speeding up a query,
  so it isn't in this table.
- **The earlier plan files were replaced:** their "before" plans already used the index, and their queries used
  values that don't exist in the data (`EMP-001`, 2025 dates, `category = 'Meals'` on bills).
- **To reproduce:** `make db schema data` (a 5433 `DATABASE_URL`), then
  `python scripts/capture_plans.py`. The script leaves every index in `db/indexes.sql` created.

## Partitioning design (50M rows)
At 50,000 rows `claims_history` needs no partitioning: the indexes above make every lookup under 0.1 ms.
At **50M rows** (1,000× more) we would partition it like this:

**Strategy: `RANGE (claim_date)`, one partition per month.**
- **Every history query in the system filters on one date.** `meal_total_for_day` filters on
  `claim_date = day`, and `find_duplicate_bill` on `claim_date = bill date`, so the planner prunes to a
  single partition.
- **Archiving is cheap.** Old months can be detached (`ALTER TABLE … DETACH PARTITION`) and dropped or moved
  to cheaper storage, with no `DELETE` and no table-wide vacuum.
- **Indexes stay small.** Each month's B-trees hold about 1/36 of today's rows (about 1.4M rows per month at
  50M), so they stay cached.
- **Hash on `employee_id` was rejected.** It would prune the meal query too, but not the duplicate lookup
  (no employee in that query), and it can't archive by age.

**Demonstrated on the loaded data:** [`db/partitioning/claims_history_partitioned.sql`](../db/partitioning/claims_history_partitioned.sql)
builds `claims_history_part`, a copy of the 50K rows in 36 monthly partitions (2023-01 to 2025-12) plus a
default partition. The two history indexes are declared once on the parent. It is a demonstration, not part
of `make schema`, and leaves `claims_history` untouched.

| Query | Plan on the partitioned copy | File |
|---|---|---|
| `meal_total_for_day`, history part (EMP-0297, 2023-10-14) | **Only `claims_history_part_2023_10` scanned** (Index Scan), 5 buffers, 0.081 ms | [`partition_meal_total_pruned.txt`](../db/plans/partition_meal_total_pruned.txt) |
| `find_duplicate_bill`, history part (2024-04-06) | **Only `claims_history_part_2024_04` scanned** (Index Scan), 6 buffers, 0.051 ms | [`partition_duplicate_pruned.txt`](../db/plans/partition_duplicate_pruned.txt) |
| An employee's whole history (no date filter) | **All 37 partitions visited**, 2,945 buffers, 1.061 ms, plus 3.4 ms planning | [`partition_no_date_all_partitions.txt`](../db/plans/partition_no_date_all_partitions.txt) |

**What it costs:**
- **Queries without a date get slower.** The last row above visits every partition and plans longer.
  The API's `claims_by_employee` always takes a date range, so it prunes to the months in range.
- **A unique key must include `claim_date`,** so the primary key is `(history_id, claim_date)`.
- **Partitions must exist before rows arrive.** A monthly job (or `pg_partman`) creates next month's
  partition, and the `DEFAULT` partition catches anything early or late.

**How to adopt it:** load into `claims_history_part`, then swap names in one transaction. The queries don't
change, because pruning is automatic.

## Schema change
The kickoff's data-layer change is v1.1 below. Two columns were added by a migration, and no table, query
or index had to be rewritten.

### v1.1 (kickoff): `claims.manager_note`, `bills.currency`

Policy v1.1 adds R14 (weekend manager note) and R15 (claims in INR only). The data layer needs two
columns, added by [`db/migrations/002_v11.sql`](../db/migrations/002_v11.sql) and also present in
[`db/schema.sql`](../db/schema.sql) so a fresh setup has them:

| Column | Type | Existing rows |
|---|---|---|
| `claims.manager_note` | `TEXT NULL` | `NULL` (no note) |
| `bills.currency` | `TEXT NOT NULL DEFAULT 'INR' CHECK (currency ~ '^[A-Z]{3}$')` | `'INR'`, the documented default (a missing currency means INR in `contracts/claim.schema.json`) |

**No rewrite needed:**
- **Existing tables:** both columns are nullable or have a default, so existing rows stay valid with no
  hand-written data change. (On PostgreSQL 11+ a constant `DEFAULT` doesn't rewrite the table; the
  `CHECK` is validated against the existing rows, which all hold `'INR'`.)
- **Existing queries:** every query names its columns, so they keep working unchanged. `insert_claim`
  now also writes `manager_note` and `currency` (`NULL`/blank currency → `'INR'`), and `get_claim`
  returns them in the `claim.schema.json` shape: `manager_note` on the claim, `currency` in each bill's
  `extracted` block.
- **Existing indexes:** untouched, and still used by the same queries.
- **No new index:** R14 and R15 are checked per claim in Python on the claim `get_claim` returns; no SQL
  query filters, joins or sorts on either column.
- **Order-safe:** `make schema` applies `schema.sql` and then every migration, so the migration uses
  `ADD COLUMN IF NOT EXISTS` and is a no-op on a fresh database. `scripts/load.py` checks both columns
  exist before loading and says to apply the migration if not.

