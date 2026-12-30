"""Append-only web publish audit trail (JSONL). Records who published or removed playlists from Remote Web."""
from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Dict, List, Optional

import config

MAX_BYTES = 1_000_000
KEEP_FILES = 5
_lock = threading.Lock()

AUDIT_ACTIONS = frozenset({
    "push",
    "repush_archived",
    "picks_publish",
    "picks_publish_today",
    "picks_refresh_pushed",
    "picks_remove",
    "personal_mix_publish",
    "personal_mix_publish_enabled",
    "personal_mix_refresh_pushed",
    "personal_mix_remove",
    "daily_pulse",
    "delete_playlist",
})


def log_path() -> str:
    return os.path.join(config.APP_SUPPORT_STATE_DIR, "web_publish_audit.jsonl")


def _rotate(path: str) -> None:
    for i in range(KEEP_FILES - 1, 0, -1):
        src = f"{path}.{i}"
        if os.path.exists(src):
            if i + 1 >= KEEP_FILES:
                os.unlink(src)
            else:
                os.replace(src, f"{path}.{i + 1}")
    os.replace(path, f"{path}.1")


def _extract_destinations(params: Dict[str, Any], result: Dict[str, Any]) -> List[str]:
    dests = result.get("destinations")
    if isinstance(dests, list) and dests:
        return [str(d) for d in dests if d]
    if isinstance(dests, str) and dests.strip():
        return [dests.strip()]
    tgt = params.get("target") or result.get("target")
    return [str(tgt)] if tgt else []


def record(
    actor: Optional[Dict[str, Any]],
    action: str,
    params: Optional[Dict[str, Any]],
    result: Optional[Dict[str, Any]],
) -> None:
    """Appends a single publish/delete audit record; stage-only Daily Cadence runs are skipped."""
    if action not in AUDIT_ACTIONS:
        return
    p = params if isinstance(params, dict) else {}
    r = result if isinstance(result, dict) else {}
    if action == "daily_pulse" and p.get("stage_only"):
        return
    act = actor if isinstance(actor, dict) else {}
    title = str(
        r.get("playlist_title")
        or r.get("title")
        or p.get("title")
        or p.get("genre")
        or ""
    )[:160]
    entry = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "device": str(act.get("device") or "Web Client")[:80],
        "device_id": str(act.get("device_id") or "")[:64],
        "ip": str(act.get("ip") or "")[:64],
        "user": str(act.get("user") or "")[:80],
        "action": action,
        "title": title,
        "destinations": _extract_destinations(p, r),
        "success": bool(r.get("success")),
        "error": "" if r.get("success") else str(r.get("error") or "")[:160],
    }
    line = json.dumps(entry, separators=(",", ":")) + "\n"
    path = log_path()
    with _lock:
        try:
            os.makedirs(os.path.dirname(path), exist_ok=True)
            if os.path.exists(path) and os.path.getsize(path) > MAX_BYTES:
                _rotate(path)
            with open(path, "a", encoding="utf-8") as f:
                f.write(line)
        except OSError:
            pass


def _all_lines(path: str):
    files = [f"{path}.{i}" for i in range(KEEP_FILES - 1, 0, -1)] + [path]
    for p in files:
        try:
            with open(p, "r", encoding="utf-8") as f:
                for line in f:
                    yield line
        except OSError:
            continue


def read(limit: int = 100) -> List[Dict[str, Any]]:
    """Returns audit entries newest-first."""
    rows: List[Dict[str, Any]] = []
    with _lock:
        lines = list(_all_lines(log_path()))
    for line in reversed(lines):
        try:
            item = json.loads(line)
            if isinstance(item, dict):
                rows.append(item)
                if len(rows) >= limit:
                    break
        except ValueError:
            continue
    return rows
