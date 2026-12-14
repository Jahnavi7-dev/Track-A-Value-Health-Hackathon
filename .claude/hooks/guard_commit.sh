#!/usr/bin/env bash
# PreToolUse hook (Bash): before any `git commit`, deny it if
#   1. the commit message carries AI attribution (Co-Authored-By: Claude / "Generated with Claude"), or
#   2. the staged changes add a likely secret (a real-looking key, a filled-in *_KEY / PASSWORD /
#      SECRET / TOKEN value, or a .env file).
# Commits from the team's own shell are not affected; this guards Claude's commits only.
set -uo pipefail

cmd=$(jq -r '.tool_input.command // empty')
# Any git invocation with a `commit` word before the next ; & | (covers `git -C dir commit`, `git -c k=v commit`).
grep -qE '(^|[;&|[:space:]])git[[:space:]][^;&|]*\bcommit\b' <<<"$cmd" || exit 0

deny() {
    jq -n --arg r "$1" '{hookSpecificOutput: {hookEventName: "PreToolUse",
        permissionDecision: "deny", permissionDecisionReason: $r}}'
    exit 0
}

if grep -qiE 'co-authored-by:.*(claude|anthropic)|generated with[^a-z]*claude' <<<"$cmd"; then
    deny "Commit message contains AI attribution. This repo's rule (CLAUDE.md): no Co-Authored-By trailer and no 'Generated with' line."
fi

root="${CLAUDE_PROJECT_DIR:-.}"
staged_files=$(git -C "$root" diff --cached --name-only)
if grep -E '(^|/)\.env(\.[^/]+)?$' <<<"$staged_files" | grep -qvE '(^|/)\.env\.example$'; then
    deny "A .env file is staged. Unstage it (git restore --staged <file>); only .env.example is committed."
fi

added=$(git -C "$root" diff --cached -U0 --no-color -- . ':(exclude).env.example' | grep -E '^\+[^+]' || true)
patterns=(
    'AIza[0-9A-Za-z_-]{35}'                                   # Google API key
    'sk-[A-Za-z0-9_-]{20,}'                                   # OpenAI-style / generic secret key
    'gsk_[A-Za-z0-9]{20,}'                                    # Groq key
    'gh[pousr]_[A-Za-z0-9]{36}'                               # GitHub token
    'AKIA[0-9A-Z]{16}'                                        # AWS access key
    '-----BEGIN [A-Z ]*PRIVATE KEY-----'
    '(API_KEY|SECRET|TOKEN|PASSWORD)[A-Z_]*[[:space:]]*[=:][[:space:]]*["'"'"']?[A-Za-z0-9/+_-]{16,}'
)
for p in "${patterns[@]}"; do
    if hit=$(grep -oE -- "$p" <<<"$added" | head -1) && [[ -n "$hit" ]]; then
        deny "Staged changes look like they contain a secret (matched: ${hit:0:12}...). Remove it, keep secrets in .env only."
    fi
done
exit 0
