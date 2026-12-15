# Expense Claim Checker: guide for Claude

This file is the project guide for **this repository only**. If a `CLAUDE.md` in a parent
folder describes another project (such as a Go "Placement Prep Tracker"), ignore it here.

## What this is
ValueHealth AI/ML intern hackathon, Track A. A team of three builds a system that reads
expense bills, checks each claim against a numbered policy, and returns APPROVE, REJECT or
NEEDS_INFO with a rule ID and a one-line reason. **The LLM extracts; the code decides.**
Start with `README.md`, `contracts/interfaces.md` and `docs/team/`.

## Contracts come first
- `contracts/*.schema.json` and the function signatures in `contracts/interfaces.md` §3
  are fixed. Code against them and never change them on your own. A change needs all three
  members to agree and goes into `interfaces.md` in the same commit.
- Environment variables are listed in `interfaces.md` §5. Read them only through
  `src/config.py`.
- Two data versions, O and T (`interfaces.md` §0). The API is the same in both. The
  Makefile branches on `DATA_VERSION`.

## Ownership: edit only your own files
Branches: `data-layer` (M1), `engine` (M2), `api` (M3). The full map is in
`contracts/interfaces.md` §1 and `CONTRIBUTING.md`.

Member 3 (API & Production) may edit: `src/api/`, `src/config.py`, every `__init__.py`,
`tests/test_api*.py`, `tests/conftest.py`, `pytest.ini`, `Makefile`, `Dockerfile`,
`.github/`, `requirements.txt`, `.env.example`, `.gitignore`, `README.md`,
`docs/architecture.md`, `docs/api.md`, `docs/runbook.md`, `docs/limitations.md`,
`CLAUDE.md`, `.claude/`.
Do **not** edit `src/db/`, `src/extract/`, `src/rules/`, `src/engine/`, `src/eval/`,
`scripts/`, `data/`, `db/`, `policy/` or `docker-compose.yml`. Call their functions; to
code ahead of them, use stubs inside `src/api/`.

## Code rules
- **Python 3.10**: no `tomllib`, no `ExceptionGroup`/`except*`, no `typing.Self`.
- SQL is parameterised only (`%s` / `%(name)s`). The API writes no raw SQL; it calls the
  `src/db/queries.py` functions.
- `decide()` is read-only. Only `POST /claims/{id}/decide` stores a decision, through
  `save_decision(..., actor="api")`.
- No stack traces reach the client. Errors come back as JSON `{"error", "detail"}`.
- Everything works with **no LLM key** (`LLM_PROVIDER=none` is the default).
- Dependencies are pinned with `==` in `requirements.txt`.
- `ruff check .` and `pytest -q` pass before every commit.
- Docs describe only what exists in the repo. Update `docs/api.md` and `docs/runbook.md`
  in the same change as the code.

## Git
- Work on the `api` branch. Never commit to `main` directly; it changes only through
  reviewed PRs, merged with a merge commit (no squash).
- Small conventional commits: `feat:`, `fix:`, `test:`, `docs:`, `chore:`.
- **No AI attribution**: no `Co-Authored-By` trailer and no "Generated with" line in
  commits or PRs.
- Never commit `.env` or any secret. Check with
  `git log -p | grep -i -E "api_key|password|secret"`.

## Commands
`make setup` · `make run` · `make test` · `make decide` · `make eval` · `make predict`
(the Makefile is the only setup entry point; there is no `scripts/setup.sh`).
