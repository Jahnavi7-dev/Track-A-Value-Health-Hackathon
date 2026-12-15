#!/usr/bin/env bash
# PostToolUse hook (Edit|Write): format the edited Python file with ruff and report lint issues.
# Lint findings go back to Claude as context so it fixes them in the same turn. Never blocks.
set -uo pipefail

file=$(jq -r '.tool_response.filePath // .tool_input.file_path // empty')
[[ "$file" == *.py && -f "$file" ]] || exit 0

root="${CLAUDE_PROJECT_DIR:-$(git -C "$(dirname "$file")" rev-parse --show-toplevel 2>/dev/null)}"
ruff="$root/.venv/bin/ruff"
[[ -x "$ruff" ]] || ruff=$(command -v ruff) || exit 0

cd "$root" || exit 0
"$ruff" format --quiet "$file"
if ! issues=$("$ruff" check --quiet --output-format concise "$file" 2>&1); then
    jq -n --arg ctx "ruff found issues in $file, fix them:
$issues" '{hookSpecificOutput: {hookEventName: "PostToolUse", additionalContext: $ctx}}'
fi
exit 0
