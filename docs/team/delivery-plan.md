# Delivery plan

All three workstreams run in parallel from the start. Hard dependencies: the test set is sealed before any tuning; pull requests merge in the order data-layer → engine → api; the final test evaluation runs once, after all merges.

| Time | Member 1: Data & DB | Member 2: Engine | Member 3: API & Prod |
|---|---|---|---|
| Kickoff | Hear the new rules + data-layer change. Note them in the team chat. | same | same |
| **by 10:15** | Repository link submitted, collaborators added | Track A confirmed | Invite accepted |
| 10:15–10:30 | Clone, branch, docker-compose | Clone, branch, LLM key check | Clone, branch, .gitignore, .env.example |
| 10:30–11:30 | Finalise policy (incl. kickoff rules) → claim generator with scenario labels + group_id | Regex extractor (baseline) on mocks | config, logging, FastAPI skeleton |
| **11:30** | **🔒 SEAL TEST SET commit**, tell the team the hash | LLM extractor + cache + fallback | /health, /version, POST /claims (stub engine) |
| 11:30–13:30 | History 50K → schema + constraints → load → query functions | Rules R1–R13 (+ R0 approve) with fake_db + rule tests | Remaining endpoints, error handling, smoke tests |
| **13:30** | **PR #1 data-layer** | Review PR #1 | Makefile (one-command setup), pinned requirements |
| 13:30–15:00 | Indexes + EXPLAIN before/after | Rebase on main, switch to the real DB, dev eval | Dockerfile + CI (stretch), docs as you go |
| **15:00** | Review PR #3 later | **PR #2 engine** | Review PR #2 |
| 15:00–16:00 | Kickoff data-layer migration, partitioning design | Kickoff rules R14–R16, dev iterations | Rebase, swap stub → real engine |
| **16:00** | DATA.md, data_model.md | Dev eval final | **PR #3 api** |
| **16:30** | Send README section | **Final sealed TEST eval, once** → predictions file | docs/ folder |
| 16:30–17:15 | AI_USAGE entry, check docs match code | evaluation.md + error analysis | Assemble README, deploy (optional) |
| **17:30** | ← all: **fresh-clone check** → | | Run it, fix only blockers |
| **17:55** | Last push to `main` | | |
| **18:00** | 🧊 Code freeze | | |

**Lunch:** stagger it so at least one person is always committing. Commit before you leave your laptop.

**If you fall behind:** cut STRETCH items first (partitioning, Docker/CI, deploy, pgvector). Never cut: sealed test set, rule tests, health/version, README, docs that match the code.
