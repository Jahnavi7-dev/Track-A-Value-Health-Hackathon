# Delivery plan

> **Planning document.** This is one of the team's planning documents, written before and during the build; the repository itself is described in the [README](../../README.md).

Times follow the **official day schedule** ([`event-guide.md`](event-guide.md) §3). All three workstreams run in parallel from 10:15.

**Hard dependencies:**
- PRs merge in the order data-layer → engine → api, all by ~16:30.
- **Version T:** the test set is sealed (~11:30) before any tuning, and the final test evaluation runs once, after all merges.
- **Version O:** the test set is released at 17:00. The predictions file must be on `main` by ~17:15 (first safe file) and in any case before 18:00. **No predictions file = 0 on test performance.**

Where a cell says **T:** / **O:**, do the part for the data version confirmed at kickoff ([`contracts/interfaces.md`](../../contracts/interfaces.md) §0).

| Time (official) | Member 1: Data & DB | Member 2: Engine | Member 3: API & Prod |
|---|---|---|---|
| **08:30–09:00** Registration, check-in | Laptop on, Docker running, GitHub logged in | same | same |
| **09:00–09:45** Welcome, tracks, rules, **new requirement announced** | Note the new rules + data-layer change **word for word**; post them in the team chat | Note anything about the test set, the scoring script and the submission template | **Ask the coordinator: Version O or T?** Post the answer; set `DATA_VERSION` |
| **09:45–10:15** Dev data released; repo created; link submitted | Owner creates the repo (**O:** from the starter template, then copy in our `contracts/`, `docs/team/`, `CONTRIBUTING.md`, `AI_USAGE.md`, `.github/`), adds members, submits the link **by 10:15**. Clone, branch, docker-compose. **O:** look at the provided data | Clone, branch, LLM key check. **O:** read their policy, dev labels and submission template | Accept invite, clone, branch, `.gitignore`, `.env.example` (**O:** merge into the template's) |
| **10:15** Track locked | | | |
| **10:15–13:00** Build | Policy (**T:** finalise ours; **O:** commit theirs + rule mapping with M2). **T:** generator → **🔒 SEAL TEST SET by ~11:30** → history 50K. **O:** import loaders → dev claims committed (~11:00) → data-quality check. Then schema + constraints → load → query functions. **PR #1 data-layer by ~13:00** | Regex extractor (baseline) on mocks → LLM extractor + cache + fallback → rules with `fake_db` + rule tests (**O:** their numbering) | config, logging, FastAPI skeleton (stub engine) → /health, /version, POST /claims → remaining endpoints, error handling, smoke tests → Makefile, pinned requirements |
| **13:00–13:45** Lunch | Stagger it: one person always committing. Commit before leaving the laptop | Review + merge PR #1 (before or after your lunch) | |
| **13:45–17:00** Build | Indexes + EXPLAIN before/after → kickoff migration (+ kickoff claims) → partitioning design → `docs/data_model.md` (**T:** + `DATA.md`; **O:** + data-quality findings). Review PR #3. Send README section by 16:45. AI_USAGE entry | Rebase on main, real DB, rest of rules → **PR #2 engine ~15:15** → kickoff rules, dev eval + iterations → `predict.py` **dry run on dev by 16:30** → **T:** final sealed test eval **once**, after all merges (~16:30) → predictions committed. `docs/evaluation.md` draft | Review PR #2 → swap stub → real engine → **PR #3 api ~16:15** → docs/ folder → Dockerfile + CI (stretch) → assemble README |
| **~16:30** | ← **all PRs merged** → | | |
| **17:00** **Unlabelled test set released** (Version O) | **O:** copy the test set into `data/provided/test/` as received; check the import | **O:** `LLM_PROVIDER=none make predict` → validate → commit inputs + predictions → PR #4 → **merged by ~17:15** | **O:** review PR #4 **immediately** (row count, template format) |
| **17:00–17:45** | Check docs match code; fix only blockers | **O:** LLM run → if it validates, PR #5 by ~17:40, else keep the regex file. Finish `docs/evaluation.md` | **Fresh-clone check** (T: ~17:00; O: right after PR #4 merges): `make setup && make test && make run`, predictions file on `main` |
| **by 17:50** | ← last push to `main` → | | |
| **18:00** | 🧊 **Code freeze** | | |

**If you fall behind:** cut STRETCH items first (partitioning, Docker/CI, deploy, pgvector). Never cut: the predictions file (both versions), the sealed test set (T), the data-quality check (O), rule tests, health/version, README, docs that match the code.
