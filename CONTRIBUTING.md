# Contributing

## Branches and ownership

| Branch | Owner | Workstream |
|---|---|---|
| `data-layer` | Member 1 | [Data & Database](docs/team/workstream-1-data-and-database.md) |
| `engine` | Member 2 | [Extraction & Decision Engine](docs/team/workstream-2-extraction-and-engine.md) |
| `api` | Member 3 | [API & Production](docs/team/workstream-3-api-and-production.md) |

`main` only changes through reviewed pull requests. Each member commits from their own GitHub account.

**Data version.** At kickoff the coordinator confirms Version O (organisers provide the data and the starter repo) or Version T (we generate the data). See [`contracts/interfaces.md`](contracts/interfaces.md) §0. Under Version O the repo is created from the starter template, and this file is copied into it.

## Setup

```bash
git clone <repo-url>               # Version T: this repo; Version O: the repo created from the starter template
cd <repo-folder>
git config user.name "Your Name"
git config user.email "the-email-on-your-github-account"
git checkout -b <your-branch>      # data-layer | engine | api
```
Python 3.10+. Code must run on 3.10.

## Working

```bash
git add <your files>               # only files in YOUR folders
git commit -m "feat(rules): add R6 meal cap via SQL"
git push -u origin <your-branch>   # first time; then just git push
```
Commit every 30–45 minutes. Small, clear messages: `feat:`, `fix:`, `test:`, `docs:`, `data:`, `chore:`.

## Pull requests and merge order

| PR | Branch | Target time | Reviewer |
|---|---|---|---|
| #1 | `data-layer` → `main` | ~13:00 (before lunch) | Member 2 |
| #2 | `engine` → `main` | ~15:15 | Member 3 |
| #3 | `api` → `main` | ~16:15 | Member 1 |
| #4 | `engine` → `main`: test predictions. **T:** ~16:30, after all merges. **O:** 17:00–17:15, first safe (regex) file | ~16:30 (T) / ~17:15 (O) | Member 3 (or Member 1), **reviewed immediately**: row count + format |
| #5 | `engine` → `main`: LLM predictions (O, optional) | by ~17:40 | Member 3 (or Member 1) |

All of #1–#3 are merged by ~16:30 (official schedule: [`docs/team/delivery-plan.md`](docs/team/delivery-plan.md)).

On GitHub: **Pull requests → New pull request → base: main, compare: your-branch → Create**. Fill in the template. The reviewer reads it, runs it if they can, approves, and the author clicks **Merge** ("Create a merge commit", which keeps everyone's commits in history; **do not squash**, because squashing hides who wrote what).

After a PR is merged, everyone else updates:
```bash
git fetch origin
git rebase origin/main      # or: git merge origin/main
# fix conflicts if any, then:
git push --force-with-lease  # only needed after rebase
```

Small fixes after merge: keep working on the same branch and open another PR (e.g. "data-layer: kickoff rules"). Under Version O nothing else merges between 17:00 and the predictions PR.

## Conflicts
They should be rare because each person owns different folders (full list: [`contracts/interfaces.md`](contracts/interfaces.md) §1). Shared files:
- `requirements.txt`, `.gitignore`, `Makefile`, `pytest.ini`, `tests/conftest.py`, every `__init__.py`, `src/config.py` (the one config file) → only Member 3 edits them; the others request changes.
- `README.md` → only Member 3 assembles; each member sends their section to Member 3, who pastes it in.
- `docker-compose.yml` → Member 1; Member 3 adds the app service after PR #1 is merged.
- `scripts/` → Member 1 (incl. `import_provided.py`, `check_data.py` under Version O), except `scripts/extract_all.py`, `scripts/decide_all.py` and `scripts/predict.py` (Member 2).
- `data/` → Member 1 (incl. `data/provided/` under Version O), except `data/extracted/` and `data/cache/` (Member 2, gitignored).
- `policy/POLICY.md` → Member 1. **O:** the organisers' policy verbatim; the rule-number mapping lives in `contracts/interfaces.md` §4.
- Version O starter-template files (schema file, `docker-compose.yml`, `docs/`, `.env.example`, submission template): keep their paths and merge our content in. Each file goes to the owner of the matching file here.
- `AI_USAGE.md` → each person adds their entry under their own heading; if it conflicts, keep both.

## Committed data
See [`contracts/interfaces.md`](contracts/interfaces.md) §6.
- **Version T:** generated claims, bills and labels in `data/` are committed; `make setup` loads them and only regenerates the 50K history. Changes to the generator or split may only **add** new claim IDs. Never edit or move an existing claim, and never touch the sealed test set.
- **Version O:** the organisers' files are committed exactly as received in `data/provided/` and never edited; `import_provided.py` converts them. The released test set is committed at 17:00 together with the predictions.

## Code freeze
**The last commit on `main` before 18:00 is what's judged.**
- All feature merges are done by ~16:30.
- 17:00–17:45 is for the predictions commit (Version O: test set released at 17:00), the fresh-clone check and docs fixes.
- Last push by ~17:50.

**No predictions file on `main`, or a repo that doesn't run, scores 0 on test performance.**
