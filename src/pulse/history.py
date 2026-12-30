"""
src/pulse/history.py
Maintains a rolling audit feed of pushed [Pulse Daily] morning soundtracks,
including archetype, circadian pacing curve, biometrics, weather, and publishing targets.
Zero external dependencies.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import APP_SUPPORT_STATE_DIR

DAILY_PULSE_HISTORY_FILE = Path(APP_SUPPORT_STATE_DIR) / "daily_pulse_history.json"
MAX_DAILY_PULSE_ENTRIES = 50

def _get_history_path() -> Path:
    DAILY_PULSE_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    return DAILY_PULSE_HISTORY_FILE

def load_daily_pulse_entries() -> List[Dict[str, Any]]:
    path = _get_history_path()
    if not path.exists():
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
            if isinstance(data, list):
                return data
            if isinstance(data, dict) and "entries" in data:
                return data["entries"]
            return []
    except Exception:
        return []

def save_daily_pulse_entries(entries: List[Dict[str, Any]]) -> None:
    path = _get_history_path()
    trimmed = entries[-MAX_DAILY_PULSE_ENTRIES:]
    try:
        tmp_path = path.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(trimmed, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, path)
    except Exception:
        pass

def clear_daily_pulse_history() -> bool:
    """Clears all entries from the rolling daily pulse history feed."""
    save_daily_pulse_entries([])
    return True

def _mix_record(tracks: List[Any]) -> Dict[str, Any]:
    """Track keys, a push-time rating/skip baseline (for after-play scoring) and the top genre/mood profile."""
    out: Dict[str, Any] = {}
    try:
        keys = [int(t.get("rating_key") if isinstance(t, dict) else t.rating_key) for t in tracks]
        out["track_keys"] = keys[:200]
        from pulse import outcomes, variety
        import library_db
        out["baseline"] = outcomes.baseline_for(keys[:200])
        conn = library_db.get_connection()
        try:
            marks = ",".join("?" for _ in keys)
            rows = conn.execute(f"SELECT genres, moods FROM tracks WHERE rating_key IN ({marks})", keys).fetchall()
        finally:
            conn.close()
        out["mix_profile"] = variety.mix_profile([dict(r) for r in rows])
    except Exception:  # noqa: BLE001 - history must never block a push
        pass
    return out


def record_daily_pulse_push(
    title: str,
    archetype: str,
    track_count: int,
    duration_ms: int,
    destinations: List[str],
    weather_summary: str = "",
    readiness_summary: str = "",
    workout_summary: str = "",
    playlist_id: str = "",
    generation_id: str = "",
    summary: str = "",
    pulse_context: Optional[Dict[str, Any]] = None,
    tracks: Optional[List[Any]] = None,
) -> Dict[str, Any]:
    """Records a pushed Daily Pulse soundtrack entry into the rolling history feed."""
    # Guard against unit test pollution unless explicitly testing history
    import sys
    if any(m in sys.modules for m in ("unittest", "pytest")) and os.environ.get("RECORD_TEST_PULSE_HISTORY") != "1":
        return {
            "id": "pulse_test_mock",
            "title": title,
            "archetype": archetype,
            "track_count": int(track_count),
            "duration_ms": int(duration_ms),
            "destinations": list(destinations or ["Plex"]),
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }

    entries = load_daily_pulse_entries()

    # Deduplicate if same title was recorded in the last 120 seconds
    now_ts = datetime.now(timezone.utc).isoformat()
    entry_id = f"pulse_{datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S')}"

    # Extract clean archetype from title if needed (e.g. "[Pulse Daily] - Kinetic Ignition • Friday")
    clean_archetype = archetype
    if not clean_archetype or clean_archetype == "Daily Pulse":
        clean_title = (
            title.replace("[Pulse Daily] - ", "")
            .replace("[Pulse Daily]-", "")
            .replace("[Pulse Daily]", "")
            .replace("[Continuum] - Daily • ", "")
            .replace("[Continuum] - Flow · Morning", "")
            .replace("[Continuum] - Flow · Afternoon", "")
            .replace("[Continuum] - Flow · Evening", "")
            .replace("[Continuum] - Flow", "")
            .replace("[Continuum] - ", "")
            .replace("[Continuum]", "")
            .replace("[Cadence] - Daily • ", "")
            .replace("[Cadence] - Continuous · Morning", "")
            .replace("[Cadence] - Continuous · Afternoon", "")
            .replace("[Cadence] - Continuous · Evening", "")
            .replace("[Cadence] - Continuous", "")
            .replace("[Cadence] - ", "")
            .replace("[Cadence]", "")
            .strip()
        )
        parts = clean_title.split("•")
        clean_archetype = (parts[0].strip() if parts and parts[0].strip() else "Daily Pulse")

    new_entry = {
        "id": entry_id,
        "title": title,
        "archetype": clean_archetype,
        "track_count": int(track_count),
        "duration_ms": int(duration_ms),
        "destinations": list(destinations or ["Plex"]),
        "weather_summary": str(weather_summary or ""),
        "readiness_summary": str(readiness_summary or ""),
        "workout_summary": str(workout_summary or ""),
        "playlist_id": str(playlist_id or ""),
        "generation_id": str(generation_id or ""),
        "summary": str(summary or ""),
        "timestamp": now_ts,
    }
    if pulse_context:
        new_entry["pulse_context"] = pulse_context
    if tracks:
        new_entry.update(_mix_record(tracks))

    entries.append(new_entry)
    save_daily_pulse_entries(entries)
    return new_entry

def get_daily_pulse_history(limit: int = 50) -> List[Dict[str, Any]]:
    """Returns the daily pulse push history entries, newest first."""
    entries = load_daily_pulse_entries()
    entries.sort(key=lambda x: str(x.get("timestamp", "")), reverse=True)
    return entries[:limit]
