#!/usr/bin/env bash
# Fails when a forbidden term appears anywhere in the repository files.
#
# The terms are NOT stored in this repository (listing them in a public file
# would defeat the purpose). They come from, in order:
#   1. the FORBIDDEN_TERMS environment variable (one extended regex per line;
#      in CI this is the repository variable of the same name), or
#   2. a local file named .forbidden-terms (git-ignored), same format.
# With neither, the check is skipped with a notice and exit code 0, so forks
# and fresh clones are not blocked.
#
# Usage: scripts/check_forbidden_terms.sh [directory]   (default: repository root)
set -euo pipefail

root="${1:-$(cd "$(dirname "$0")/.." && pwd)}"
patterns="$(mktemp)"
trap 'rm -f "$patterns"' EXIT

if [ -n "${FORBIDDEN_TERMS:-}" ]; then
  printf '%s\n' "$FORBIDDEN_TERMS" > "$patterns"
elif [ -f "$root/.forbidden-terms" ]; then
  cp "$root/.forbidden-terms" "$patterns"
else
  echo "forbidden-terms check skipped: set FORBIDDEN_TERMS or create .forbidden-terms"
  exit 0
fi
# Drop blank lines (an empty pattern would match everything).
sed -i.bak '/^[[:space:]]*$/d' "$patterns" && rm -f "$patterns.bak"
if [ ! -s "$patterns" ]; then
  echo "forbidden-terms check skipped: the term list is empty"
  exit 0
fi

# -I skips binary files (the bundled fonts); local-only and generated folders and .gitignore are excluded
if hits="$(grep -rIniE -f "$patterns" "$root" \
    --exclude-dir=.git --exclude-dir=.venv --exclude-dir=venv --exclude-dir=__pycache__ \
    --exclude-dir=.pytest_cache --exclude-dir=.ruff_cache --exclude-dir=dist --exclude-dir=build \
    --exclude-dir='*.egg-info' --exclude-dir=.claude --exclude-dir=.dev-signing-cert \
    --exclude=.forbidden-terms --exclude=.gitignore --exclude=.env --exclude=.envrc)"; then
  echo "Forbidden terms found:" >&2
  echo "$hits" >&2
  exit 1
fi
echo "forbidden-terms check passed"
