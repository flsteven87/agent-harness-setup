#!/usr/bin/env bash
# Read-only inventory of one repository's agent-facing context for $housekeeping.

set -u
set -o pipefail

TARGET_PROJECT=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --project)
      TARGET_PROJECT="${2:-}"
      shift 2
      ;;
    *)
      shift
      ;;
  esac
done

if [[ -z "$TARGET_PROJECT" ]]; then
  TARGET_PROJECT=$(git rev-parse --show-toplevel 2>/dev/null || pwd)
fi
cd "$TARGET_PROJECT" || exit 1

IS_GIT=0
git rev-parse --is-inside-work-tree >/dev/null 2>&1 && IS_GIT=1

# Claude Code stores project auto-memory under the absolute path with every non-alphanumeric
# character replaced by '-'.
CLAUDE_MEMORY_DIR="$HOME/.claude/projects/$(printf '%s' "$TARGET_PROJECT" | sed 's|[^A-Za-z0-9]|-|g')/memory"

PRUNE=(-name node_modules -o -name .git -o -name .venv -o -name venv -o -name dist -o -name build
  -o -name .next -o -name vendor -o -name __pycache__ -o -name .claude)

line_count() { wc -l < "$1" | tr -d ' '; }

age_days() {
  local mtime
  if [[ "$(uname)" == "Darwin" ]]; then
    mtime=$(stat -f %m "$1" 2>/dev/null || printf '0')
  else
    mtime=$(stat -c %Y "$1" 2>/dev/null || printf '0')
  fi
  printf '%s' "$(( ($(date +%s) - mtime) / 86400 ))"
}

tracking() {
  if (( IS_GIT == 0 )); then
    printf 'no-git'
  elif git ls-files --error-unmatch "$1" >/dev/null 2>&1; then
    printf 'tracked'
  elif git check-ignore -q "$1" 2>/dev/null; then
    printf 'ignored'
  else
    printf 'untracked'
  fi
}

# Tracked files outside $1 that mention its basename: zero means nothing points at it.
inbound_refs() {
  (( IS_GIT == 1 )) || { printf '?'; return; }
  local base
  base=$(basename "$1")
  git grep -l -F -- "$base" 2>/dev/null | grep -v -x -F -- "$1" | wc -l | tr -d ' '
}

describe() {
  printf '  %s  [%s, %s lines, %sd old, %s inbound]\n' \
    "$1" "$(tracking "$1")" "$(line_count "$1")" "$(age_days "$1")" "$(inbound_refs "$1")"
}

printf '== Housekeeping inventory: %s (%s)\n' "$TARGET_PROJECT" "$(date '+%Y-%m-%d %H:%M')"

printf '\n## 1. Instruction files\n'
find . \( "${PRUNE[@]}" \) -prune -o -type f \( -name 'AGENTS.md' -o -name 'AGENTS.override.md' \
  -o -name 'CLAUDE.md' -o -name 'CLAUDE.local.md' -o -name 'GEMINI.md' -o -name '.cursorrules' \
  -o -name 'copilot-instructions.md' \) -print 2>/dev/null | sed 's|^\./||' | sort | while IFS= read -r f; do
  printf '  %s  [%s, %s lines, %sd old]\n' "$f" "$(tracking "$f")" "$(line_count "$f")" "$(age_days "$f")"
  grep -oE '\]\(([^)#]+)' "$f" | sed 's/^](//' | grep -vE '^(https?:|mailto:|~|/)' | sort -u |
    while IFS= read -r link; do
      [[ -e "$(dirname "$f")/$link" ]] || printf '    DEAD LINK: %s\n' "$link"
    done
  grep -oE '`(docs|scripts|src|backend|frontend)/[^` ]+\.[a-z]+`' "$f" | tr -d '`' | sort -u |
    while IFS= read -r ref; do
      [[ -e "$ref" ]] || printf '    MISSING PATH: %s\n' "$ref"
    done
done

printf '\n## 2. Repository skills and agent config\n'
for dir in .agents/skills .claude/skills .claude/commands .claude/agents .codex .cursor/rules; do
  [[ -d "$dir" ]] || continue
  printf '  %s:\n' "$dir"
  find "$dir" -maxdepth 3 -type f \( -name '*.md' -o -name '*.toml' -o -name '*.yaml' -o -name '*.json' \) \
    2>/dev/null | sort | while IFS= read -r f; do
    printf '    %s  [%s, %s lines, %sd old]\n' "$f" "$(tracking "$f")" "$(line_count "$f")" "$(age_days "$f")"
  done
done

printf '\n## 3. Memory\n'
for f in MEMORY.md .agents/MEMORY.md; do
  [[ -f "$f" ]] || continue
  describe "$f"
  grep -E '^## ' "$f" | while IFS= read -r section; do
    count=$(awk -v s="$section" '$0==s{on=1;next} /^## /{on=0} on&&/^### /{n++} END{print n+0}' "$f")
    printf '    %s: %s entries\n' "$section" "$count"
  done
  stale=$(grep -c '^- Stale:' "$f" || true)
  printf '    Stale lines: %s\n' "$stale"
done
for dir in .agents/handoffs .codex/handoffs "$CLAUDE_MEMORY_DIR"; do
  [[ -d "$dir" ]] || continue
  printf '  %s:\n' "$dir"
  find "$dir" -maxdepth 1 -type f -name '*.md' 2>/dev/null | sort | while IFS= read -r f; do
    printf '    %s  [%s lines, %sd old]\n' "$(basename "$f")" "$(line_count "$f")" "$(age_days "$f")"
  done
done

printf '\n## 4. Plans, specs, reviews and reports\n'
find . \( "${PRUNE[@]}" \) -prune -o -type f \( -name '*.md' -o -name '*.html' \) -print 2>/dev/null |
  sed 's|^\./||' | grep -E '(^|/)(plans?|specs?|archive|reports?|research|reviews?|audits?|superpowers|handoffs)/|[0-9]{4}-[0-9]{2}-[0-9]{2}|(^|/)(PLAN|TODO)\.md$|\.plan\.md$|(review|audit|analysis)[^/]*\.(md|html)$' |
  grep -vE '(^|/)(CHANGELOG|README)\.md$' | sort | while IFS= read -r f; do
    describe "$f"
    open_marks=$(grep -Eci '^\s*[-*] \[ \]|\bTODO\b|\bPENDING\b|IN PROGRESS' "$f" 2>/dev/null || true)
    status=$(grep -m1 -iE '^(status|狀態)[:：]|\*\*status:?\*\*' "$f" 2>/dev/null | cut -c1-90)
    [[ "$open_marks" != "0" ]] && printf '    open markers: %s\n' "$open_marks"
    [[ -n "$status" ]] && printf '    %s\n' "$status"
  done

printf '\n## 5. Local clutter (untracked or ignored; dependency dirs and secret-like names omitted)\n'
if (( IS_GIT == 1 )); then
  git ls-files --others --exclude-standard --directory --no-empty-directory 2>/dev/null |
    sed 's/^/  untracked: /'
  git ls-files --others --ignored --exclude-standard --directory 2>/dev/null |
    grep -vE '(^|/)(node_modules|\.venv|venv|dist|build|__pycache__|\.pytest_cache|\.ruff_cache|\.mypy_cache|\.next|\.turbo|coverage)/' |
    grep -viE '(^|/)\.env|key|secret|credential|token|\.pem$|settings\.local\.json' |
    sed 's/^/  ignored: /'
fi
find . \( "${PRUNE[@]}" \) -prune -o -type d -empty -print 2>/dev/null | sed 's|^\./|  empty dir: |'

printf '\n## 6. Git snapshot (refs, stashes and worktrees belong to $git-converge-main)\n'
if (( IS_GIT == 1 )); then
  git status -sb | head -1
  printf '  stashes: %s  worktrees: %s\n' "$(git stash list | wc -l | tr -d ' ')" \
    "$(git worktree list | wc -l | tr -d ' ')"
fi

printf '\n== Scan complete; this script made no changes.\n'
