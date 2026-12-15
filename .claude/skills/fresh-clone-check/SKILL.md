---
name: fresh-clone-check
description: Clone this repo into a clean temporary folder and run it exactly as a judge would (make setup, make test, make run, curl /health and /version, predictions file present). Use before opening a PR, after merging to main, and as the final check before the 18:00 freeze. Pass a branch name (default: the current branch) or "main" to check origin/main.
---

# Fresh-clone check

Judges clone the last commit on `main` and follow the README. A repo that does not run, or
has no predictions file, scores 0 on test performance. This skill reproduces that run on
**committed** code only, so uncommitted local files cannot hide a problem.

## Steps

1. **Pick the target.** Branch = the argument, else `git branch --show-current`. If the
   argument is `main`, run `git fetch origin` and clone `origin/main` from the remote URL
   (`git remote get-url origin`); otherwise clone the local repo at that branch. Warn if
   `git status --porcelain` shows uncommitted changes: they will not be in the check.
2. **Clone into a new folder** in the session scratchpad (or `mktemp -d`):
   `git clone --branch <branch> --single-branch <source> <dir>/check`. Never reuse the
   working tree or its `.venv`.
3. **Python.** Use the lowest supported version when available (`uv venv -p 3.10` or
   `python3.10 -m venv`); note which version ran.
4. **Run, in order, stopping at the first failure:**
   - `make setup` (it copies `.env.example` to `.env`; never copy the developer's `.env`,
     since judges have none and `LLM_PROVIDER=none` must work)
   - `make test`
   - `make run` in the background, then poll `curl -fsS localhost:8000/health` for up to
     30 s; then `curl -fsS localhost:8000/version` and check `commit_sha` equals
     `git -C <dir>/check rev-parse --short HEAD`.
   - `ls predictions/`: under the data version in `.env.example`, the predictions file must
     exist (`predictions/test_predictions.csv` for T; the template's file for O).
   If the Makefile or a target does not exist yet, report it as "not built yet" and
   continue with what can run (for example `pip install -r requirements.txt && pytest -q`).
5. **Clean up what you started:** stop the server itself, not just `make`: `make run` starts
   uvicorn as a child that outlives a killed `make`. Find the PID listening on port 8000
   (`ss -ltnp`), confirm with `readlink /proc/<pid>/cwd` that it runs in the clone, and kill
   that PID (in zsh, kill PIDs one at a time; an unquoted list is not split). Then run
   `docker compose down` inside the clone only if `make setup` started containers there.
   If port 5432 or 8000 was already taken before you started, say so; do not kill
   processes you did not start.
6. **Report** a table: step | result (pass / FAIL / not built yet) | time | first error
   line. Then the commit checked (`short sha` + subject) and the Python version. For any
   FAIL, give the exact command to reproduce and the most likely fix. Remove the clone
   folder only if everything passed.
