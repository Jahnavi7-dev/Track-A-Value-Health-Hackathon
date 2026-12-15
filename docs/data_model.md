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
| Query | Index | Before | After | Plan files |
|---|---|---|---|---|
| | | | | |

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

