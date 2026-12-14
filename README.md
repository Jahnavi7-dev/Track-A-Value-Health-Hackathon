# Track A · Expense Claim Checker: Team Plan

ValueHealth AI · AI/ML Intern Hiring Hackathon · Amrita Campus

> **What this repo is:** our **planning repo**. It holds the role split, the shared contracts, the policy draft and step-by-step task lists.
> **What it is NOT:** the submission. On the day, the official repo **must be created from the organisers' starter template by 10:15**, and all code is written there, on the day, by each of us from our own GitHub account. We copy `contracts/`, `policy/` and the role guides into it in the first 15 minutes.
>
> Keep this repo **private**. Sharing plans or code with other teams = disqualification.

---

## 1. The task in one paragraph

Employees submit bills (meals, cabs, hotels, train). We **extract** vendor, date, amount, category and GST number from each bill, store each claim in PostgreSQL, **decide** APPROVE / REJECT / NEEDS_INFO against our own numbered policy, and **cite the rule** with a one-line reason, stored with an audit record. Then we **ship**: measure accuracy on a dev set and a sealed test set (≥30 claims) next to a simple baseline, analyse errors, tune indexes on a 50,000-row claims history with query plans, and wrap it in a tested, documented API.

Levels (finish one before the next): **1 Extract → 2 Decide → 3 Ship.**

---

## 2. Who does what

| Member | Role | Owns (folders) | Brief items covered |
|---|---|---|---|
| **Member 1** | Data & Database | `data/`, `scripts/`, `db/`, `docker-compose.yml`, `DATA.md`, `docs/data_model.md` | Policy, ~100 claims + bills, labels, sealed test split, 50K history, schema + constraints, duplicate unique index, cross-claim SQL, indexes + EXPLAIN ANALYZE, partitioning design |
| **Member 2** | Extraction & Decision Engine | `src/extract/`, `src/rules/`, `src/engine/`, `src/eval/`, `tests/test_rules*.py`, `docs/evaluation.md` | LLM/regex extraction → JSON, rule checks citing rule IDs, decision + reason, baseline, dev/test accuracy, error analysis, rule unit tests |
| **Member 3** | API & Production | `src/api/`, `tests/test_api*.py`, `Dockerfile`, `.github/workflows/`, `requirements.txt`, `.env.example`, `README.md` (final), `docs/architecture.md`, `docs/api.md`, `docs/runbook.md`, `docs/limitations.md` | FastAPI endpoints, health + version (commit SHA + model version), validation, logging, config from env, pinned deps, one-command setup, test runner, CI, docs folder, final README |
| **Everyone** | | `AI_USAGE.md` (one entry each) | 3 places the AI agent was wrong, how we caught it |

Detailed guides (read yours fully tonight):
- [Member 1: Data & Database](docs/roles/MEMBER_1_DATA_AND_DATABASE.md)
- [Member 2: Extraction & Decision Engine](docs/roles/MEMBER_2_EXTRACTION_AND_ENGINE.md)
- [Member 3: API & Production](docs/roles/MEMBER_3_API_AND_PRODUCTION.md)

---

## 3. Do we wait for each other? **No. All three work in parallel from the start.**

We can work independently because everything we hand each other is **fixed in advance** in [`contracts/`](contracts/):

| You need from someone else | Until it's ready, you use |
|---|---|
| Member 2 needs claims and bills from Member 1 | `contracts/samples/*.json`: 6 hand-written mock claims in the exact format |
| Member 2 needs the SQL helper functions from Member 1 | The function signatures in `contracts/interfaces.md`; write a tiny in-memory fake with the same names |
| Member 3 needs `decide()` from Member 2 | A stub that returns a fixed `Decision` matching `contracts/decision.schema.json` |
| Member 3 needs the DB from Member 1 | Same: code against the interface, test with the stub |

**The only real ordering rules (hard dependencies):**
1. **Member 1 seals the test set first** (split script + seed + labels committed) **before Member 2 tunes anything on real data.** Judges check commit history for this. Target: by ~11:30.
2. **Merges happen in order:** `data-layer` → `engine` → `api`, because the engine imports the DB helpers and the API imports the engine.
3. **Final accuracy numbers** are produced only after all three are merged (Member 2 runs eval on the merged main).

Everything else is parallel.

```
            10:15        11:30            13:30            15:30        16:30        17:30  18:00
Member 1  ──setup──── seal test set ── schema+SQL ── MERGE #1 ── indexes+plans ── new-rule data ── docs ─┐
Member 2  ──setup──── extraction (mocks) ── rules (mocks) ──── switch to real DB ── MERGE #2 ── eval ────┤ freeze
Member 3  ──setup──── API skeleton (stub) ── health/version ── tests+CI ───────── MERGE #3 ── README ────┘
                                            ▲ kickoff twist: 2–3 new rules + 1 data-layer change (all three)
```

---

## 4. Git workflow (each person, from their own account)

Full details: [docs/GIT_WORKFLOW.md](docs/GIT_WORKFLOW.md)

- `main` is protected by convention: **nobody pushes to main directly.**
- Branches: `data-layer` (Member 1), `engine` (Member 2), `api` (Member 3).
- Commit **small and often** (every 30–45 min). Commit history is used to shortlist individuals.
- Open a Pull Request into `main` when your checklist is done; one other member reviews.
- Merge order: **PR #1 data-layer → PR #2 engine → PR #3 api**; later PRs rebase on main before merging.
- **Never** commit `.env`, API keys, or large generated files (the 50K history is recreated by script).

---

## 5. Kickoff twist (announced on the day): who handles it

The brief says two things are announced at kickoff:
- **Track A: 2–3 new policy rules** (e.g. weekend claims need a manager note).
  - Member 1: add rules to `policy/POLICY.md`, write new claims that exercise them (dev + a few in test, labelled **before** tuning), add any new field/column.
  - Member 2: implement each new rule as its own function with its rule ID, re-run eval.
  - Member 3: add API validation for any new input field, add tests, update docs.
- **All tracks: one data-layer change** (new field or new query pattern). Member 1 makes the migration and shows the schema/indexes adapt without a rewrite; documents it in `docs/data_model.md`.

Because rules are one-function-per-rule-ID and the schema is lean, this should take under an hour.

---

## 6. Submission checklist (from the brief, items 1–10)

See [docs/SUBMISSION_CHECKLIST.md](docs/SUBMISSION_CHECKLIST.md). Owner per item is listed there. Final check at **17:30**: fresh clone → one command → tests pass.

## 7. Tonight's prep

See [docs/TONIGHT_PREP.md](docs/TONIGHT_PREP.md). Allowed by the rules: reading, environment setup, data pipeline plan. Building the final solution happens on the day.

## 8. Files in this planning repo

```
README.md                         ← you are here
contracts/
  claim.schema.json               ← extracted claim format (Member 1 produces, Member 2 consumes)
  decision.schema.json            ← decision format (Member 2 produces, Member 3 serves)
  interfaces.md                   ← function signatures + table names everyone codes against
  samples/                        ← 6 mock claims for working before real data exists
policy/POLICY_DRAFT.md            ← 2-page numbered policy draft (Member 1 finalises)
docs/
  roles/MEMBER_1_DATA_AND_DATABASE.md
  roles/MEMBER_2_EXTRACTION_AND_ENGINE.md
  roles/MEMBER_3_API_AND_PRODUCTION.md
  TIMELINE.md                     ← hour-by-hour day plan
  GIT_WORKFLOW.md                 ← branches, PRs, merge order, conflict handling
  SUBMISSION_CHECKLIST.md         ← brief items 1–10 with owners
  TONIGHT_PREP.md                 ← what each of us does tonight
  templates/                      ← skeletons for DATA.md and AI_USAGE.md
.github/pull_request_template.md
```
