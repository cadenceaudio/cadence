"""Turns CLI log lines into a friendly phase + message for the web progress display."""
import json
import os
import re

import config

_PREFIX = re.compile(r"^\[[^\]]*\]\s*\[[A-Z]+\]\s*(?:\[[A-Z_ ]+\]\s*)?")
_PHASES = (
    (("judge", "compar", "dual", "shootout"), "Comparing candidates"),
    (("bridge", "transition", "flow reorder"), "Smoothing transitions"),
    (("publish", "push", "creating playlist", "playlist created", "upsert"), "Publishing"),
    (("gemini", "openai", "chatgpt", "llm", "ai provider", "prompt"), "Asking the AI"),
    (("sonic", "similar", "candidate", "pool", "cooldown", "matched", "library"), "Finding tracks"),
    (("sync", "batch", "hydrat", "ingest"), "Syncing library"),
    (("hevy", "routine"), "Reading your routine"),
    (("weather", "readiness", "health", "oura"), "Reading your day"),
)
MAX_MESSAGE = 140


def parse_line(line, phase=""):
    """Returns (phase, message) for a log line, or None when the line is not worth showing."""
    text = _PREFIX.sub("", (line or "").strip())
    text = re.sub(r"[^\x20-\x7E -ɏ]", "", text).strip()  # drop emoji/control noise
    if len(text) < 6:
        return None
    low = text.lower()
    for words, name in _PHASES:
        if any(w in low for w in words):
            phase = name
            break
    return phase, text[:MAX_MESSAGE]


def sync_percent():
    """Library sync writes its own progress file; returns (pct, detail) or None."""
    try:
        with open(config.SYNC_PROGRESS_FILE, "r", encoding="utf-8") as f:
            d = json.load(f)
        if d.get("active"):
            return float(d.get("progress_pct") or 0), f"{d.get('processed_tracks', 0)} of {d.get('total_tracks', 0)} tracks"
    except (OSError, ValueError, TypeError):
        pass
    return None


def graph_sync_progress():
    """Graph sync writes its own progress file; returns (phase, pct, detail) or None."""
    try:
        path = getattr(config, "GRAPH_SYNC_PROGRESS_FILE", os.path.join(config.APP_SUPPORT_STATE_DIR, "graph_sync_progress.json"))
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        if d.get("active"):
            phase = (d.get("phase") or d.get("provider_label") or "Syncing graph").strip()
            processed = int(d.get("processed") or 0)
            total = int(d.get("total") or 0)
            if total > 0:
                phase = f"{phase} {processed:,}/{total:,}"
            edges = int(d.get("edges_harvested") or 0)
            albums = int(d.get("albums_updated") or 0)
            detail_parts = [f"{edges:,} edges"]
            if albums > 0:
                detail_parts.append(f"{albums:,} albums")
            if d.get("current_item"):
                detail_parts.append(str(d["current_item"]))
            elif total > 0:
                detail_parts.append(f"{processed:,} of {total:,}")
            return phase, float(d.get("progress_pct") or 0), " · ".join(detail_parts)[:MAX_MESSAGE]
    except (OSError, ValueError, TypeError):
        pass
    return None
