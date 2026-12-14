# Submission checklist

Combines the **overview document's** submission requirements ([`event-guide.md`](event-guide.md) §5) with the **Track A brief's**. The **Applies** column says which data version needs the item ([`contracts/interfaces.md`](../../contracts/interfaces.md) §0): **O** = organisers provide the data, **T** = we generate it, **both** = always.

> ⚠️ **No predictions file, or a repo that doesn't run, scores 0 on test performance (35% of the score).** Judges fully review only the top half of the track by that score. The predictions commit is the most important commit of the day.

## Submission requirements

| # | Requirement | Applies | Owner | Done |
|---|---|---|---|---|
| 1 | Repo created by 10:15, link submitted in the team form, public or shared with ValueHealth reviewers. **O:** created **from the starter template**; template files kept, our content merged in | both | Owner | ☐ |
| 2 | Commits from every member, each from their own GitHub account, throughout the day. Members with little or no visible contribution may be left out of the shortlist | both | All | ☐ |
| 3a | **Predictions file, O:** for the test set released at **17:00**, in the **organisers' submission template format** (one decision and rule per claim, their IDs and rule numbers). First safe file merged on `main` by ~17:15, before 18:00 in any case | O | M2 (M3 reviews at once) | ☐ |
| 3b | **Predictions file, T:** `predictions/test_predictions.csv`, header `claim_id,decision,rule_id`, one row per sealed test claim (our format, documented in README and docs/evaluation.md) | T | M2 | ☐ |
| 4 | Database scripts: schema, seed and load, index and partition migrations, runnable with **one command** (`make setup`). **T:** generation + seeded split committed, outputs committed, setup regenerates history. **O:** loaders for the provided data, setup imports and loads it | both | M1 (+M3 Makefile, M2 extract_all) | ☐ |
| 5 | `docs/`: architecture, data model, API reference, evaluation and error analysis, runbook (**set up, run, test, deploy, troubleshoot**), known limitations, all linked from the README. **O:** filled into the template's `docs/` | both | M3 (M1: data model, M2: evaluation) | ☐ |
| 6 | Production basics: pinned dependencies, `.env.example`, no secrets, automated tests, health + version endpoints | both | M3 | ☐ |
| 7 | Deployed URL (optional) at the top of the README; `/version` shows the last pre-freeze commit | both | M3 | ☐ |
| 8 | README: approach, deployed URL, how to run, results on the dev set, known limitations, schema + index rationale with query plans, who built which part | both | M3 assembles | ☐ |
| 9 | `AI_USAGE.md`: tools used + **3** places the agent was wrong and how we caught it | both | All (one each) | ☐ |
| 10 | `DATA.md`: generation method, size, fields, known gaps, how the sealed test set was split. **Not required under O**: the provided data and its quality findings go in `docs/data_model.md` | **T only** | M1 | ☐ |

## The 17:00 predictions step (Version O)

| Step | Owner | Done |
|---|---|---|
| Before 09:45–10:15 is over: submission template opened, predictions format noted (file name, columns, ID and rule-ID format) | M2 | ☐ |
| By 16:30: `make predict` dry run on the dev set passes (format valid, scored against dev labels, runs with `LLM_PROVIDER=none`, time noted) | M2 | ☐ |
| By ~16:30: all PRs merged, so 17:00 runs on final `main` | All | ☐ |
| 17:00: test set copied into `data/provided/test/` as received | M1 / M2 | ☐ |
| 17:00–17:15: `LLM_PROVIDER=none make predict` → validate (one row per test claim, valid decisions and rule IDs, template format) → commit inputs + predictions → PR #4 reviewed and merged | M2 + M3 | ☐ |
| Optional, by ~17:40: LLM run, replaces the regex file only if it validates | M2 | ☐ |
| No tuning after seeing the test set (crash fixes only, noted in `docs/evaluation.md`) | M2 | ☐ |
| Fresh-clone check after the predictions merge: predictions file is on `main` | M3 | ☐ |

## Also checked by the judges (scoring + "what good looks like")

| Item | Applies | Owner | Done |
|---|---|---|---|
| **Hidden test-set performance (35%)**: decision accuracy from the organisers' scoring script, ranked within Track A. Only the top half gets a full review | O | M2 | ☐ |
| Test set (≥30 claims) labelled and sealed **before** any tuning; split script + seed committed early; split by scenario then decision, linked claims (group_id) in one split | T | M1 | ☐ |
| Provided data checked for quality (missing fields, duplicates, odd formats); findings documented in `docs/data_model.md`; provided files never edited | O | M1 | ☐ |
| Accuracy reported **next to a simple baseline** (regex + single-bill rules), plus "always APPROVE" as a sanity line. **T:** dev + sealed test. **O:** dev only (the test labels stay with the judges) | both | M2 | ☐ |
| Reasons cite the right rule (**T:** our IDs, APPROVE cites R0; **O:** their numbering and their APPROVE convention) | both | M2 | ☐ |
| Messy bills handled: missing fields, unclear totals, duplicate bills | both | M1 data, M2 logic | ☐ |
| Cross-claim rules in SQL (GROUP BY / window function), not Python loops | both | M1 + M2 | ☐ |
| Duplicates caught by the partial unique index, stored with `is_duplicate`/`duplicate_of`, rejected by the duplicate rule, never a crash | both | M1 | ☐ |
| Decision + rule number + one-line reason stored with an audit record (`save_decision` by the API or `decide_all.py`; `decide()` is read-only) | both | M1 + M2 + M3 | ☐ |
| Indexes for the 2–3 main queries with EXPLAIN ANALYZE before/after on the 50K table; no unused indexes; plan evidence for every index or partition claimed | both | M1 | ☐ |
| Kickoff: 2–3 new rules added, new claims written (**T:** dev + test; **O:** dev), re-evaluated | both | All | ☐ |
| Kickoff: one data-layer change, schema adapts without a rewrite | both | M1 | ☐ |
| Parameterised queries only | both | M1, M2, M3 | ☐ |
| Docs describe only what the repo contains | both | All | ☐ |
| Fresh clone → one command → runs + tests pass, on Python 3.10+ without an LLM key | both | M3 | ☐ |
| Every member can explain and change the part they built (45-minute interview checks it against the commits) | both | All | ☐ |

## STRETCH (only if CORE is done)
| Item | Owner |
|---|---|
| Partitioning design for 50M rows (+ declarative partitions with visible pruning) | M1 |
| Decision + audit in one transaction (ACID) | M1 (already in save_decision) |
| Raw extracted bill as JSONB with a GIN index | M1 |
| pgvector / full-text search to retrieve policy rules in a RAG step, and why it beats keyword lookup | M2 (only if time; e.g. retrieve the relevant rule text to include in the one-line reason) |
| Dockerfile + compose app service, GitHub Actions lint + tests | M3 |
| Deployed URL | M3 |
