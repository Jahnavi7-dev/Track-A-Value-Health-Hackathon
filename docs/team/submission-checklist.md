# Submission checklist

Mapped to the Track A brief, "Submission requirements" 1–10.

| # | Requirement (from the brief) | Owner | Done |
|---|---|---|---|
| 1 | Repo created from the starter template by 10:15, link submitted in the team form, public or shared with reviewers | Owner | ☐ |
| 2 | Commits from every member, each from their own GitHub account, throughout the day | All | ☐ |
| 3 | Predictions file for the sealed test set: `predictions/test_predictions.csv`, header `claim_id,decision,rule_id`, one decision and rule per claim (our format, documented in README and docs/evaluation.md) | M2 | ☐ |
| 4 | Data + DB scripts: generation, split with seed, schema, load, index/partition migrations. Generated claims/bills/labels committed; `make setup` (one command from the README) regenerates history, extracts and loads | M1 (+M3 Makefile, M2 extract_all) | ☐ |
| 5 | docs/: architecture, data model, API reference, evaluation and error analysis, runbook, known limitations, linked from the README | M3 (M1: data model, M2: evaluation) | ☐ |
| 6 | Production basics: pinned deps, .env.example, no secrets, automated tests, health + version endpoints | M3 | ☐ |
| 7 | Deployed URL (optional) at the top of the README | M3 | ☐ |
| 8 | README: approach, deployed URL, how to run, results on the dev set, known limitations, schema + index rationale with query plans, who built which part | M3 assembles | ☐ |
| 9 | AI_USAGE.md: tools used + **3** places the agent was wrong and how we caught it | All (one each) | ☐ |
| 10 | DATA.md: generation method, size, fields, known gaps, how the sealed test set was split | M1 | ☐ |

## Also checked by the judges (from "what good looks like" + scoring)

| Item | Owner | Done |
|---|---|---|
| Test set (≥30 claims) labelled and sealed **before** any tuning; split script + seed committed early; split by scenario then decision, linked claims (group_id) in one split | M1 | ☐ |
| Accuracy reported **next to a simple baseline** (regex + single-bill rules) on dev + test, plus "always APPROVE" as a sanity line | M2 | ☐ |
| Reasons cite the right rule (APPROVE cites R0) | M2 | ☐ |
| Messy bills handled: missing fields, unclear totals, duplicate bills | M1 data, M2 logic | ☐ |
| Cross-claim rules in SQL (GROUP BY / window function), not Python loops | M1 + M2 | ☐ |
| Duplicates caught by the partial unique index, stored with `is_duplicate`/`duplicate_of`, rejected under R5, never a crash | M1 | ☐ |
| Decision + rule number + one-line reason stored with an audit record (`save_decision` by the API or `decide_all.py`; `decide()` is read-only) | M1 + M2 + M3 | ☐ |
| Indexes for the 2–3 main queries with EXPLAIN ANALYZE before/after on the 50K table; no unused indexes | M1 | ☐ |
| Kickoff: 2–3 new rules added, new claims written, re-evaluated | All | ☐ |
| Kickoff: one data-layer change, schema adapts without a rewrite | M1 | ☐ |
| Parameterised queries only | M1, M2, M3 | ☐ |
| Docs describe only what the repo contains | All | ☐ |
| Fresh clone → one command → runs + tests pass | M3 (17:30) | ☐ |

## STRETCH (only if CORE is done)
| Item | Owner |
|---|---|
| Partitioning design for 50M rows (+ declarative partitions with visible pruning) | M1 |
| Decision + audit in one transaction (ACID) | M1 (already in save_decision) |
| Raw extracted bill as JSONB with a GIN index | M1 |
| pgvector / full-text search to retrieve policy rules in a RAG step, and why it beats keyword lookup | M2 (only if time; e.g. retrieve the relevant rule text to include in the one-line reason) |
| Dockerfile + compose app service, GitHub Actions lint + tests | M3 |
| Deployed URL | M3 |
