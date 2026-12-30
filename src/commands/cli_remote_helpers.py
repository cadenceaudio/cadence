"""CLI helpers for remote-client parity (host log tailing, readiness scanning, in-memory exports)."""
from __future__ import annotations

from datetime import date, timedelta
import os
import re
from typing import Any, Dict, List

import logger as cadence_logger
import readiness

_SECRET_RE = re.compile(r"(?i)(X-Plex-Token|api_key|api-key|key|token)=[^&\s\"']+")
_GEMINI_RE = re.compile(r"(?i)(?:AQ\.|AIza)[0-9A-Za-z\-_]{20,}")


def _scrub(line: str) -> str:
    line = _SECRET_RE.sub(r"\1=[REDACTED]", line)
    return _GEMINI_RE.sub("[REDACTED_GEMINI_KEY]", line)


def host_logs_payload(max_lines: int = 400) -> Dict[str, Any]:
    """Returns the last `max_lines` scrubbed lines from the Host's cadence.log."""
    limit = max(1, min(int(max_lines or 400), 2000))
    log_path = os.path.join(cadence_logger.LOG_DIR, "cadence.log")
    if not os.path.isfile(log_path):
        return {"success": True, "log_path": log_path, "lines": [], "size_kb": 0.0}
    try:
        size_kb = round(os.path.getsize(log_path) / 1024.0, 1)
        with open(log_path, "r", encoding="utf-8", errors="replace") as fh:
            all_lines = [ln.rstrip("\r\n") for ln in fh if ln.strip()]
        tail = [_scrub(ln) for ln in all_lines[-limit:]]
        return {"success": True, "log_path": log_path, "lines": tail, "size_kb": size_kb}
    except OSError as exc:
        return {"success": False, "error": f"Could not read host log: {exc}"}


def scan_readiness_payload() -> Dict[str, Any]:
    """Scans the Host's readiness folder (`readiness.<source>.csv`) with freshness labels."""
    folder = readiness.readiness_folder()
    sources = readiness.discover_sources(folder)
    ordered = readiness.ordered_sources(sources.keys())
    today = date.today()
    yesterday = today - timedelta(days=1)

    rows: List[Dict[str, Any]] = []
    for name in ordered:
        path = sources[name]
        parsed = readiness._load_rows(path, today)
        if not parsed:
            # Distinguish completely unreadable vs valid CSV with stale/no rows
            try:
                with open(path, "r", encoding="utf-8-sig") as fh:
                    first = fh.readline().lower()
                freshness = "stale" if ("date" in first and "readiness" in first) else "unreadable"
            except OSError:
                freshness = "unreadable"
        else:
            newest_date = max(r[0] for r in parsed)
            if newest_date == today:
                freshness = "today"
            elif newest_date == yesterday:
                freshness = "yesterday"
            else:
                freshness = "stale"
        rows.append({
            "name": name,
            "freshness": freshness,
            "is_fresh": freshness in ("today", "yesterday"),
        })

    return {"success": True, "folder": folder, "sources": rows}


def export_playlist_payload(
    title: str,
    tracks: List[Dict[str, Any]],
    out_path: str = "",
    fmt: str = "m3u8",
    summary: str = "",
) -> Dict[str, Any]:
    """Exports M3U8 or PLIF either to `out_path` on disk or as in-memory text for remote clients."""
    from dj.m3u_export import export_m3u8_file, export_plif_file, generate_m3u8_content, generate_plif_content

    clean_fmt = (fmt or "m3u8").strip().lower()
    if out_path:
        if clean_fmt == "plif" or str(out_path).lower().endswith(".plif"):
            return export_plif_file(title, tracks, out_path, summary=summary)
        return export_m3u8_file(title, tracks, out_path)

    if clean_fmt == "plif":
        return {
            "success": True,
            "format": "plif",
            "plif": generate_plif_content(title, tracks, summary=summary),
            "title": title,
            "track_count": len(tracks),
        }
    return {
        "success": True,
        "format": "m3u8",
        "m3u8": generate_m3u8_content(title, tracks),
        "title": title,
        "track_count": len(tracks),
    }
