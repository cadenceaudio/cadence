#!/usr/bin/env bash
# File-size ratchet: fail only if a tracked .py/.swift file exceeds the limit
# AND is not in the baseline, or is in the baseline but has grown past its recorded size.
#   scripts/check_file_sizes.sh              check
#   scripts/check_file_sizes.sh --update     rewrite the baseline (after intentionally shrinking files)
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"
LIMIT=500
SLACK=10   # a baselined file may exceed its recorded size by this many lines (never accumulates)
BASELINE="scripts/file_size.baseline"

current=$(git ls-files '*.py' '*.swift' | while read -r f; do
  [ -f "$f" ] || continue
  n=$(wc -l < "$f" | tr -d ' ')
  if [ "$n" -gt "$LIMIT" ]; then echo "$f $n"; fi
done | sort)

if [ "${1:-}" = "--update" ]; then
  printf '%s\n' "$current" > "$BASELINE"
  echo "Baseline updated: $(printf '%s\n' "$current" | grep -c . ) files over $LIMIT lines."
  exit 0
fi

fail=0
while read -r f n; do
  [ -z "${f:-}" ] && continue
  allowed=$(awk -v f="$f" '$1==f {print $2}' "$BASELINE" 2>/dev/null || true)
  if [ -z "$allowed" ]; then
    echo "FAIL: $f is $n lines (limit $LIMIT). Split it."; fail=1
  elif [ "$n" -gt $((allowed + SLACK)) ]; then
    echo "FAIL: $f grew $allowed -> $n lines (slack $SLACK). Extract the new code into a new file."; fail=1
  elif [ "$n" -lt "$allowed" ]; then
    echo "note: $f shrank $allowed -> $n; run scripts/check_file_sizes.sh --update to lock it in."
  fi
done <<< "$current"
if [ "$fail" -eq 0 ]; then echo "File sizes OK (no new files over $LIMIT; baselined files within +$SLACK)."; fi
exit "$fail"
