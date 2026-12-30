#!/bin/bash
# curation_benchmark_run.sh <label> <model> [minutes]
# One stage-only Daily Pulse generation on a fresh copy of $CB_DIR/snap (an rsync of ~/Library/Application Support/Cadence).
# Results: $CB_DIR/results/<label>.json. Needs the real vault/Keychain and network (LLM calls cost money).
# Pass the model as its own argument (zsh does not word-split a "label model" string).
# CURATION_COHESION=tight|loose and COHESION_CHAIN_CATALOG=1 pass through to the run.
CB_DIR="${CB_DIR:-${TMPDIR:-/tmp}/curation_bench}"
HERE="$(cd "$(dirname "$0")" && pwd)"
mkdir -p "$CB_DIR/runs" "$CB_DIR/results"
[ -d "$CB_DIR/snap" ] || rsync -a --exclude backups --exclude 'web_*' --exclude tls --exclude cache/album_art "$HOME/Library/Application Support/Cadence/" "$CB_DIR/snap/"
rm -rf "$CB_DIR/runs/$1" && rsync -a "$CB_DIR/snap/" "$CB_DIR/runs/$1/" && python3 -I "$HERE/curation_benchmark.py" "$CB_DIR/runs/$1" "$2" "$1" ${3:-180} 2>"$CB_DIR/results/$1.err"
