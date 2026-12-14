# Git workflow

## Setup on the day (repo owner: whoever creates the repo, call them the "owner")

1. **By 10:15:** go to the organisers' starter template on GitHub → **Use this template → Create a new repository**. Make it Public, or Private and shared with the ValueHealth reviewers, as the brief says. Submit the link in the team form.
2. Add the other two as collaborators: repo → **Settings → Collaborators → Add people** → enter their GitHub username → they **accept the email invite** (or via github.com/notifications). Do this at 10:15, not later.
3. Each member clones it on their own laptop, logged in to **their own GitHub account** (`git config user.name` / `user.email` must be yours, or your commits won't count as yours).

```bash
git clone https://github.com/<owner>/<repo>.git
cd <repo>
git config user.name "Your Name"
git config user.email "the-email-on-your-github-account"
git checkout -b <your-branch>      # data-layer | engine | api
```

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
| #1 | `data-layer` → `main` | ~13:30 | Member 2 |
| #2 | `engine` → `main` | ~15:00 | Member 3 |
| #3 | `api` → `main` | ~16:00 | Member 1 |

On GitHub: **Pull requests → New pull request → base: main, compare: your-branch → Create**. Fill in the template. The reviewer reads it, runs it if they can, approves, and the author clicks **Merge** ("Create a merge commit", which keeps everyone's commits in history; **do not squash**, because squashing hides who wrote what).

After a PR is merged, everyone else updates:
```bash
git fetch origin
git rebase origin/main      # or: git merge origin/main
# fix conflicts if any, then:
git push --force-with-lease  # only needed after rebase
```

Small fixes after merge: keep working on the same branch and open another PR (e.g. "#4 data-layer: kickoff rules").

## Conflicts
They should be rare because each person owns different folders. Typical shared files:
- `requirements.txt` → only Member 3 edits it; the others send their packages.
- `README.md` → only Member 3 assembles; the others write their section in `docs/sections/member_X.md` and Member 3 pastes it in.
- `docker-compose.yml` → Member 1; Member 3 adds the app service after PR #1 is merged.
- `AI_USAGE.md` → each person adds their entry under their own heading; if it conflicts, keep both.

## Freeze
**The last commit on `main` before 18:00 is what's judged.** Aim for all merges done by 17:00; 17:00–17:45 is only the fresh-clone check + docs fixes.
