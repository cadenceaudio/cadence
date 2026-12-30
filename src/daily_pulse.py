#!/usr/bin/env python3
"""
src/daily_pulse.py
Backward-compatible facade for Cadence's modular `pulse` package.
Preserves all legacy public symbols, constants, and monkeypatch hooks while delegating
context composition, scheduling, retention, and orchestration to `src/pulse/`.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import ai_dj
import config
from config import (
    DAILY_PULSE_DURATION,
    DAILY_PULSE_STATE_JSON,
    DAILY_PULSE_TIME,
    DAILY_PULSE_WINDOW,
    PENDING_PLAYLIST_JSON,
    get_config,
    reload_config,
)
import oura_telemetry
import plex_client
import readiness
from pulse.context import (
    compose_daily_pulse_prompt,
    get_day_of_week_label,
)
from pulse.orchestrator import generate_daily_pulse
from pulse.retention import (
    PREFIX_CADENCE_DAILY,
    PREFIX_CADENCE_EVERGREEN,
    TITLE_CADENCE_CONTINUOUS,
    _execute_daily_pulse_push,
    clean_all_daily_playlists,
    is_daily_pulse_title,
    prune_rolling_daily_playlists,
)
from pulse.scheduler import (
    check_and_run_auto_daily_pulse,
    get_daily_pulse_status,
    load_daily_pulse_state,
    parse_schedule_time,
    save_daily_pulse_state,
)
from state.staging_queue import isolated_staging
import weather_context

# Automatic runs never touch items waiting in Staged (they are parked, then restored).
check_and_run_auto_daily_pulse = isolated_staging(check_and_run_auto_daily_pulse)

__all__ = [
    "get_day_of_week_label",
    "compose_daily_pulse_prompt",
    "prune_rolling_daily_playlists",
    "_execute_daily_pulse_push",
    "load_daily_pulse_state",
    "save_daily_pulse_state",
    "parse_schedule_time",
    "get_daily_pulse_status",
    "check_and_run_auto_daily_pulse",
    "generate_daily_pulse",
    "DAILY_PULSE_STATE_JSON",
    "DAILY_PULSE_WINDOW",
    "DAILY_PULSE_TIME",
    "DAILY_PULSE_DURATION",
    "PENDING_PLAYLIST_JSON",
    "get_config",
    "reload_config",
    "plex_client",
    "readiness",
    "oura_telemetry",
    "weather_context",
    "ai_dj",
    "config",
]

# Snapshot initial exports so pulse._compat.resolve_hook detects any runtime test patches
_INITIAL_EXPORTS = dict(globals())

if __name__ == "__main__":
    c = compose_daily_pulse_prompt()
    print("Daily Pulse Prompt:", json.dumps(c, indent=2))
