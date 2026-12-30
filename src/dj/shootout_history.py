"""
src/dj/shootout_history.py
Tracks historical AI shootout decisions (Candidate A, Candidate B, or Push Both),
calculates win-rates, consensus shared picks telemetry, and provides an audit feed.
Zero external dependencies.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import APP_SUPPORT_STATE_DIR

SHOOTOUT_HISTORY_FILE = Path(APP_SUPPORT_STATE_DIR) / "shootout_history.json"
MAX_HISTORY_ENTRIES = 200

def _get_history_path() -> Path:
    SHOOTOUT_HISTORY_FILE.parent.mkdir(parents=True, exist_ok=True)
    return SHOOTOUT_HISTORY_FILE

def load_shootout_entries() -> List[Dict[str, Any]]:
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

def save_shootout_entries(entries: List[Dict[str, Any]]) -> None:
    path = _get_history_path()
    trimmed = entries[-MAX_HISTORY_ENTRIES:]
    try:
        tmp_path = path.with_suffix(".tmp")
        with open(tmp_path, "w", encoding="utf-8") as f:
            json.dump(trimmed, f, indent=2, ensure_ascii=False)
        os.replace(tmp_path, path)
    except Exception:
        pass

def clear_shootout_history() -> bool:
    """Purges all historical shootout entries and resets the ledger."""
    path = _get_history_path()
    try:
        if path.exists():
            path.unlink()
        return True
    except Exception:
        return False

def record_shootout_decision(
    decision: str,  # "A", "B", or "BOTH"
    winner_model: str,
    candidate_a_model: str,
    candidate_b_model: str,
    prompt: str = "",
    routine_title: Optional[str] = None,
    shared_picks_count: int = 0,
    track_count: int = 0,
    comparison_summary: Optional[str] = None,
    destinations: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """Records a single shootout decision and persists to shootout_history.json."""
    # Defensive guardrail: ignore dummy unit test fixtures or degenerate zero/two-track mock executions
    clean_p = (prompt or "").strip().lower()
    if track_count < 3 and (clean_p in ("daily vibe", "test", "dummy", "") or os.environ.get("CADENCE_TEST_MODE")):
        return {}

    resolved_dests = destinations if destinations else ["Plex"]
    entry = {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "prompt": prompt or "Curated Session",
        "routine_title": routine_title,
        "decision": decision.upper(),
        "winner_model": winner_model,
        "candidate_a_model": candidate_a_model,
        "candidate_b_model": candidate_b_model,
        "shared_picks_count": shared_picks_count,
        "track_count": track_count,
        "comparison_summary": comparison_summary,
        "destinations": resolved_dests,
    }
    entries = load_shootout_entries()
    entries.append(entry)
    save_shootout_entries(entries)
    return entry

def get_shootout_telemetry(limit: int = 50) -> Dict[str, Any]:
    """
    Computes win-rate telemetry across all recorded shootout sessions.
    Returns percentages for Gemini, ChatGPT, and Both, plus recent shootout cards.
    """
    entries = load_shootout_entries()
    total = len(entries)
    if total == 0:
        return {
            "total_shootouts": 0,
            "gemini_wins": 0,
            "gemini_win_rate_pct": 0.0,
            "chatgpt_wins": 0,
            "chatgpt_win_rate_pct": 0.0,
            "claude_wins": 0,
            "claude_win_rate_pct": 0.0,
            "local_wins": 0,
            "local_win_rate_pct": 0.0,
            "both_pushed": 0,
            "both_pushed_pct": 0.0,
            "average_shared_picks": 0.0,
            "total_tracks_curated": 0,
            "recent_shootouts": [],
        }

    gemini_wins = 0
    chatgpt_wins = 0
    claude_wins = 0
    local_wins = 0
    both_pushed = 0
    total_shared_picks = 0
    total_tracks = 0

    for item in entries:
        dec = str(item.get("decision", "")).upper()
        winner = str(item.get("winner_model", "")).lower()
        if dec == "BOTH":
            both_pushed += 1
        elif "claude" in winner:
            claude_wins += 1
        elif "gemini" in winner:
            gemini_wins += 1
        elif "gpt" in winner or "openai" in winner or "chatgpt" in winner:
            chatgpt_wins += 1
        elif "local" in winner or "/" in winner:
            local_wins += 1
        elif dec in ("A", "B"):
            # Fallback if the winner model string doesn't include the provider name
            slot_model = str(item.get("candidate_a_model" if dec == "A" else "candidate_b_model", "")).lower()
            if "claude" in slot_model:
                claude_wins += 1
            elif "gpt" in slot_model or slot_model.startswith(("o1", "o3")):
                chatgpt_wins += 1
            elif "local" in slot_model or "/" in slot_model:
                local_wins += 1
            else:
                gemini_wins += 1

        total_shared_picks += int(item.get("shared_picks_count") or 0)
        total_tracks += int(item.get("track_count") or 0)

    gemini_pct = round((gemini_wins / total) * 100.0, 1)
    chatgpt_pct = round((chatgpt_wins / total) * 100.0, 1)
    claude_pct = round((claude_wins / total) * 100.0, 1)
    local_pct = round((local_wins / total) * 100.0, 1)
    both_pct = round((both_pushed / total) * 100.0, 1)
    avg_shared = round(total_shared_picks / total, 1)

    recent = []
    for e in list(reversed(entries))[:limit]:
        item_copy = dict(e)
        if not item_copy.get("destinations"):
            item_copy["destinations"] = ["Plex"]
        recent.append(item_copy)

    return {
        "total_shootouts": total,
        "gemini_wins": gemini_wins,
        "gemini_win_rate_pct": gemini_pct,
        "chatgpt_wins": chatgpt_wins,
        "chatgpt_win_rate_pct": chatgpt_pct,
        "claude_wins": claude_wins,
        "claude_win_rate_pct": claude_pct,
        "local_wins": local_wins,
        "local_win_rate_pct": local_pct,
        "both_pushed": both_pushed,
        "both_pushed_pct": both_pct,
        "average_shared_picks": avg_shared,
        "total_tracks_curated": total_tracks,
        "recent_shootouts": recent,
    }
