# Data model

<!-- Owner: Member 1. Every index claimed here must have before/after plans in db/plans/. Table and column names are fixed in contracts/interfaces.md §2. -->

## Store choice
<!-- Why PostgreSQL for this access pattern. -->

## Tables
<!-- claims, bills, decisions, audit_log, claims_history: columns, keys, constraints.
     bills also stores raw_text and source_file (so a full claim can be rebuilt for decide()), is_duplicate and duplicate_of. -->

## Constraints
<!-- CHECK constraints (incl. actor IN ('api','batch'), NOT is_duplicate OR duplicate_of IS NOT NULL), foreign keys, nullability for messy bills. -->

## Duplicate bills
<!-- Partial unique index (vendor, bill_number, bill_date, amount) WHERE is_duplicate = false AND vendor/bill_number not null.
     insert_claim flow: history match or UniqueViolation -> re-insert with is_duplicate = true, duplicate_of = BILL-... / HIST-....
     Claims loaded in (submitted_on, claim_id) order; first copy is the original. R5 fires on is_duplicate. -->

## Cross-claim rules in SQL
<!-- Daily meal cap: this claim + the employee's earlier claims by (submitted_on, claim_id) + claims_history,
     excluding duplicates, counting earlier claims whatever their decision. Query + window-function version. -->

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
<!-- Strategy, queries it speeds up, queries it slows down, archiving. -->

## Schema change
<!-- The data-layer change and why no rewrite was needed. -->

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

