#!/usr/bin/env bash
# Shared helper for build_app.sh and git_finish_branch.sh:
# waits briefly for an in-flight curation / Daily Cadence run before stopping Cadence.app.

wait_for_inflight_cadence() {
  if [ "${FORCE_KILL:-0}" = "1" ]; then
    return 0
  fi
  local timeout="${CADENCE_WAIT_TIMEOUT:-120}"
  local progress_file="$HOME/Library/Application Support/Cadence/state/generation_progress.json"
  local waited=0

  while [ "$waited" -lt "$timeout" ]; do
    local busy=0
    if [ -f "$progress_file" ]; then
      if python3 - "$progress_file" <<'PY' 2>/dev/null
import json, sys, time
try:
    with open(sys.argv[1], "r", encoding="utf-8") as f:
        d = json.load(f)
    active = bool(d.get("active"))
    updated = float(d.get("updated_at") or 0)
    sys.exit(0 if (active and (time.time() - updated) < 300) else 1)
except Exception:
    sys.exit(1)
PY
      then
        busy=1
      fi
    fi

    if [ "$busy" -eq 0 ] && pgrep -f "cli_actions\.py.*(--daily-pulse|--daily-pulse-check|--generate-playlist|--curate-hevy-routine)" >/dev/null 2>&1; then
      busy=1
    fi

    if [ "$busy" -eq 0 ]; then
      return 0
    fi
    if [ "$waited" -eq 0 ]; then
      echo "⏳ Waiting up to ${timeout}s for in-flight Cadence curation to finish (set FORCE_KILL=1 to skip)..."
    fi
    sleep 3
    waited=$((waited + 3))
  done
  echo "⚠️  Timed out waiting for in-flight curation after ${timeout}s; proceeding with shutdown."
}

graceful_stop_cadence() {
  local app_name="${1:-Continuum}"
  wait_for_inflight_cadence
  local names=("$app_name")
  if [ "$app_name" != "Cadence" ]; then
    names+=("Cadence")
  fi
  for name in "${names[@]}"; do
    killall -TERM "$name" 2>/dev/null || true
    pkill -TERM -f "Contents/MacOS/$name" 2>/dev/null || true
  done
  local waited=0
  while [ "$waited" -lt 4 ]; do
    local alive=0
    for name in "${names[@]}"; do
      if pgrep -f "Contents/MacOS/$name" >/dev/null 2>&1; then
        alive=1
        break
      fi
    done
    [ "$alive" -eq 0 ] && break
    sleep 0.5
    waited=$((waited + 1))
  done
  for name in "${names[@]}"; do
    killall -9 "$name" 2>/dev/null || true
    pkill -9 -f "Contents/MacOS/$name" 2>/dev/null || true
    pkill -9 -f "$name.app/Contents/Resources/python/bin/python3" 2>/dev/null || true
  done
}
