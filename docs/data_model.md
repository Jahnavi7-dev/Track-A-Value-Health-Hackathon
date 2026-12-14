# Data model

<!-- Owner: Member 1. Every index claimed here must have before/after plans in db/plans/. -->

## Store choice
<!-- Why PostgreSQL for this access pattern. -->

## Tables
<!-- claims, bills, decisions, audit_log, claims_history: columns, keys, constraints. -->

## Constraints
<!-- CHECK constraints, foreign keys, nullability for messy bills. -->

## Duplicate bills
<!-- Unique index columns, conflict handling (REJECT under R5). -->

## Cross-claim rules in SQL
<!-- Daily meal cap query (GROUP BY / window function). -->

## Indexes and query plans
| Query | Index | Before | After | Plan files |
|---|---|---|---|---|
| | | | | |

## Partitioning design (50M rows)
<!-- Strategy, queries it speeds up, queries it slows down, archiving. -->

## Schema change
<!-- The data-layer change and why no rewrite was needed. -->
