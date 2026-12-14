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
