#!/usr/bin/env bash
# Opt-in live tests against your own servers. Never part of the normal gate.
# Settings: a private env file outside the repo (default ~/.config/cadence-dev/live.env,
# template in tests_live/live_env.example). Allowed actions: read-only calls plus temporary '[Test] - Cadence'
# playlists that are always deleted.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

ENV_FILE="${CADENCE_LIVE_ENV:-$HOME/.config/cadence-dev/live.env}"
if [[ ! -f "$ENV_FILE" ]]; then
  echo "No live env file. Copy tests_live/live_env.example to $ENV_FILE and fill it in." >&2
  exit 2
fi
perm="$(stat -f '%Lp' "$ENV_FILE")"
if [[ "$perm" != "600" && "$perm" != "400" ]]; then
  echo "Live env file must be private: chmod 600 \"$ENV_FILE\"" >&2
  exit 2
fi

CADENCE_ENV=test CADENCE_TEST_LIVE=1 CADENCE_LIVE_ENV="$ENV_FILE" PYTHONPATH=src \
  python3 -m unittest discover -s tests_live "$@"
