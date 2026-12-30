"""
src/commands/cli_cooldown.py
CLI handlers and helpers for inspecting artist cooldown state and updating the bypass list.
"""
from __future__ import annotations

from datetime import datetime
import json
import math
import re
import time
from typing import Any, Dict, List, Optional

from commands.cli_common import emit_json
import config
from dj.cooldown import (
    get_bypass_artists_list,
    get_cooldown_days,
    normalize_bypass_set,
)
from dj.history_store import load_and_migrate_history_data
import library_db


def get_cooldown_artists_payload(
    history_file: Optional[str] = None,
    now: Optional[float] = None,
) -> List[Dict[str, Any]]:
    """
    Returns JSON-serializable list of active cooldown artists:
    `[{artist, last_used, days_remaining, bypassed}]`.
    """
    now_ts = float(now if now is not None else time.time())
    days = get_cooldown_days()
    data = load_and_migrate_history_data(history_file=history_file, days=days, now=now_ts)
    last_used_map = data.get("artist_last_used", {})
    bypass_set = normalize_bypass_set()

    rows: List[Dict[str, Any]] = []
    for a_norm, info in last_used_map.items():
        if not isinstance(info, dict):
            continue
        try:
            ts = float(info.get("ts", now_ts))
        except (TypeError, ValueError):
            ts = now_ts
        elapsed_days = max(0.0, (now_ts - ts) / 86400.0)
        rem_float = days - elapsed_days
        if rem_float <= 0:
            continue
        days_remaining = max(1, min(days, int(math.ceil(rem_float))))
        display = str(info.get("display") or a_norm).strip() or a_norm
        last_used_str = datetime.fromtimestamp(ts).strftime("%Y-%m-%d")
        disp_norm = library_db.normalize_artist_name(display)
        is_bypassed = (
            a_norm in bypass_set
            or display.lower() in bypass_set
            or (bool(disp_norm) and disp_norm in bypass_set)
        )
        rows.append({
            "artist": display,
            "last_used": last_used_str,
            "days_remaining": days_remaining,
            "bypassed": is_bypassed,
        })

    rows.sort(key=lambda r: (-int(r["days_remaining"]), str(r["artist"]).lower()))
    return rows


def set_cooldown_bypass_list(raw_artists: Any) -> List[str]:
    """
    Validates and persists COOLDOWN_BYPASS_ARTISTS from a Python list of artist strings.
    """
    if not isinstance(raw_artists, list):
        raise ValueError("Expected a JSON list of artist names")
    cleaned: List[str] = []
    seen: set = set()
    for entry in raw_artists:
        item = str(entry or "").strip().lower()
        if not item:
            continue
        if len(item) > 80 or re.search(r"[,\n\r=#]", item):
            raise ValueError(f"Invalid artist entry: {item}")
        if item not in seen:
            seen.add(item)
            cleaned.append(item)

    csv_val = ",".join(cleaned)
    config.set_env_variable("COOLDOWN_BYPASS_ARTISTS", csv_val)
    config.COOLDOWN_BYPASS_ARTISTS = list(cleaned)
    return cleaned


def run_get_cooldown_artists(args) -> bool:
    emit_json(get_cooldown_artists_payload())
    return True


def run_set_cooldown_bypass(args) -> bool:
    try:
        parsed = json.loads(args.set_cooldown_bypass)
        updated = set_cooldown_bypass_list(parsed)
        emit_json({
            "success": True,
            "cooldown_bypass_artists": updated,
            "artists": get_cooldown_artists_payload(),
        })
    except Exception as exc:
        emit_json({"success": False, "error": str(exc)})
    return True
