# Event guide: ValueHealth AI/ML Intern Hiring Hackathon

> **Planning document.** This is one of the team's planning documents, written before and during the build; the repository itself is described in the [README](../../README.md).

Source: *AI/ML Intern – Hackathon* overview document (all tracks). Where it differs from the Track A brief, see [§2](#2-two-versions-of-the-rules-confirm-at-kickoff).

---

## 1. Key facts

| | |
|---|---|
| Format | Teams of 3, one day, one track per team, Amrita campus |
| Building time | About 7 hours |
| Track lock | 10:15; no switching after that |
| Code freeze | **18:00**; only commits on `main` before 18:00 are evaluated |
| Submission | The GitHub repository only (no zips, Drive links or email) |
| Outcome | Top 7–8 teams (about 20–25 students) go to 45-minute interviews; about 10 offers |
| Laptops | Python 3.10+, Git, AI tools, Docker or local PostgreSQL (SQLite is fine except for partitioning) |
| Models | Any public library, open-source model or free-tier LLM API, with your own keys; no cloud credentials provided |

## 2. Two versions of the rules: confirm at kickoff

The overview document and the Track A brief disagree on where the data comes from. **Ask the coordinator first thing at kickoff which version applies.** The plan works for both.

| | **Version O: overview document** | **Version T: Track A brief** |
|---|---|---|
| Claims (~100), bills, claim forms | **Provided** | We generate (seeded script) |
| Reimbursement policy | **Provided** (2 pages, numbered rules) | We write our own |
| Dev set labels | **Provided** | We label |
| Test set | **Unlabelled, released at 17:00**; labels stay with the judges | We seal ≥30 of our own claims before tuning |
| 50,000-row claims history | **Provided** | We generate |
| Starter repo | **Provided**: docker-compose with PostgreSQL, empty schema file, baseline notebook, submission template, docs/ template, `.env.example` | None |
| Test score | **Automated scoring script**, converted to a **rank within the track** | Judged against our own baseline |
| DATA.md | Not listed | Required |

### What changes under Version O
- **Repo:** create it **from the starter template** by 10:15, then copy in our `contracts/`, `docs/team/`, `CONTRIBUTING.md`, `AI_USAGE.md` and `.github/`. Keep the template's files (schema file, docker-compose, docs template, submission template) and merge our content into them.
- **Policy:** use **their** policy and **their rule numbers**. Our `policy/POLICY.md` is replaced, and rule modules and tests are renamed to match their numbering. The engine design (one function per rule, precedence order) stays the same.
- **Workstream 1:** no data generation and no sealing. Write loaders for the provided claims, bills, dev labels and history, and check the provided data for quality (missing fields, duplicates, odd formats); document what you find. The schema, cross-claim SQL, duplicate index, indexes with plans and partitioning work stay the same.
- **Workstream 2:** tune on the provided **dev set only**. At **17:00**, run the full pipeline on the released test set and commit the predictions file **in the template format** before 18:00. There are no test labels, so the dev results are what we report.
- **Test performance is ranked across teams.** Only the **top half of each track by script score** gets a full judge review, so test accuracy decides whether the other 65% of the score is even looked at.
- **A repo with no predictions file, or one that doesn't run, scores 0 on test performance.** The predictions commit is the most important commit of the day.

## 3. Official day schedule

| Time | Activity | Our action |
|---|---|---|
| 08:30–09:00 | Registration, team check-in, Wi-Fi check | Laptops on; Docker running; GitHub logged in |
| 09:00–09:45 | Welcome, walkthrough of tracks, rules, **new requirement announced** | One person notes the new rules + data-layer change word for word; ask about Version O / T |
| 09:45–10:15 | **Full dev data released**; create the repo from the starter template, add all members, submit the link | Owner creates the repo; all clone; branches created; first commits |
| 10:15 | **Track locked** | |
| 10:15–13:00 | Build | Workstreams in parallel |
| 13:00–13:45 | Lunch | Stagger it; commit before leaving the laptop |
| 13:45–17:00 | Build | All PRs merged by about 16:30 |
| **17:00** | **Unlabelled test set released** | Member 2 runs the pipeline → predictions file |
| 17:00–17:45 | | Commit predictions; fresh-clone check; final docs fixes |
| **18:00** | **Code freeze** | Last push to `main` well before 18:00 |

Mentors note how each team works, how members debug, how they direct AI agents, and who is doing what. These notes go to the judges.

## 4. Scoring (out of 100)

| Criterion | Weight | How |
|---|---|---|
| Hidden test-set performance | 35% | Scoring script on the committed predictions file: **decision accuracy**, converted to a rank within Track A |
| Approach, ML and data reasoning | 25% | Method explained in README and visible in code; schema, index and storage choices justified against the queries run |
| Evaluation and error analysis | 20% | Honest measurement; knows where it fails and why; query-plan evidence for every index or partition claimed |
| Code quality, docs, reproducibility | 20% | Runs from README on a fresh clone; tests; no secrets; health and version endpoints; docs/ matches the code; deployed URL is a plus |

### Judging process
1. At 18:00 every repo is cloned at its last pre-freeze commit.
2. The scoring script runs on every predictions file. **No predictions file, or a repo that doesn't run, scores 0 on test performance.**
3. A deployed URL is checked for being live and for `/version` showing the last pre-freeze commit. An unavailable URL is not penalised.
4. **Judges fully review only the top half of each track by script score**, plus any team a mentor flags as strong.
5. Judges score each criterion 1–5. Members whose commit history shows little or no contribution may be left out of the shortlist.

## 5. Submission requirements (overview version)

1. Repo created **from the starter template** by 10:15; link submitted in the team form; public or shared with ValueHealth reviewers.
2. Commits from every member, each from their own account, throughout the day.
3. **Predictions file** for the test set, in the **template format** (Track A: one decision and rule per claim).
4. Database scripts: schema, seed and load, index and partition migrations, runnable with one command.
5. `docs/`: architecture, data model, API reference, evaluation and error analysis, runbook (set up, run, test, deploy, troubleshoot), known limitations, linked from the README.
6. Production basics: pinned dependencies, `.env.example`, no secrets, automated tests, health and version endpoints.
7. Deployed URL (optional), at the top of the README.
8. README: approach, deployed URL, how to run, dev-set results, known limitations, schema and index rationale with query plans, who built which part.
9. `AI_USAGE.md`: tools used and 3 places the agent was wrong and how we caught it.

## 6. Face-to-face interview (45 minutes, panel of 2)

| Part | Time | Covers | How to prepare |
|---|---|---|---|
| Hackathon deep dive | 15 min | Walk through **the part you built** (checked against your commits); trade-offs incl. schema and index choices; how it would run in production; what you'd change with another day | Re-read your own commits the evening after; be able to change or debug your code live |
| Fundamentals | 20 min | **Python**; **ML basics** (train/validation/test, overfitting, metrics); **LLM basics** (prompting, RAG, evaluating outputs); **SQL** (joins, GROUP BY, window functions); **databases** (what an index does and when it hurts, what partitioning is for, SQL vs NoSQL) | See the checklist below |
| Motivation and fit | 10 min | Why AI/ML, how you learn, availability and start date | Have a clear start date and a 1-minute "why AI/ML" answer |

### Fundamentals checklist
- [ ] Python: list/dict comprehensions, generators, exceptions, classes, typing, virtual environments
- [ ] ML: train/validation/test split and why the test set stays untouched; overfitting vs underfitting; accuracy, precision, recall, F1, confusion matrix; MAE vs RMSE; data leakage
- [ ] LLM: prompt structure, few-shot, JSON/structured output; what RAG is (retrieve → augment → generate); embeddings and vector search vs keyword search; how to evaluate LLM outputs (labelled set, exact match, citation accuracy); hallucination and how to guard against it
- [ ] SQL: INNER/LEFT joins, GROUP BY + HAVING, window functions (`SUM() OVER (PARTITION BY … ORDER BY …)`, `ROW_NUMBER`, frames), `INSERT … ON CONFLICT`
- [ ] Databases: B-tree index; composite index column order; covering and partial indexes; when an index hurts (writes, low selectivity, small tables); reading `EXPLAIN ANALYZE`; range vs hash partitioning and partition pruning; transactions and ACID; SQL vs NoSQL trade-offs

## 7. Before the day (allowed: "reading, setting up your environment and small experiments")

- [ ] Get the **evening-before data sample and starter repo**, if released, and read them
- [ ] Python 3.10+, Git, Docker running; Postgres container starts
- [ ] Installed: pandas, a PDF/text parser (pdfplumber or pypdf), an LLM SDK, psycopg, FastAPI, pytest
- [ ] Free-tier LLM key tested, or a local model through Ollama
- [ ] AI coding agent set up and signed in
- [ ] Each member logged in to their own GitHub on their own laptop
- [ ] Experiments in a scratch folder, **not** pushed to the submission repo
