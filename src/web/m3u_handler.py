"""
src/web/m3u_handler.py
HTTP endpoint handler for browser-downloadable playlists and Playlisty integrations.
Serves staged reviews, archive records, and latest mixes as .m3u8, .plif, or Shortcuts JSON,
and supports queuing mixes directly to the shared iCloud Playlists inbox.
"""
from __future__ import annotations

import json
import re
import urllib.parse
from typing import Any, Dict, List, Optional

import config
from dj.m3u_export import (
    archive_m3u_playlist,
    export_to_icloud_inbox,
    generate_m3u8_content,
    generate_plif_content,
    generate_playlisty_shortcut_payload,
    sanitize_filename,
)


def _load_tracks_and_title(parts: List[str], query: Dict[str, List[str]], archive_and_clear: bool = False):
    title = "Playlist"
    summary = ""
    model = ""
    provenance = None
    tracks: List[Dict[str, Any]] = []

    target = parts[1] if len(parts) >= 2 else ""

    if target == "staged":
        from state.repository import StateRepository
        repo = StateRepository()
        env = repo.load_staged_playlist()
        if env:
            p_data = env.to_wire_dict()
            title = p_data.get("title", "[Cadence AI] Mix")
            summary = p_data.get("rationale", "")
            model = p_data.get("model", "")
            provenance = p_data.get("curation_provenance")
            tracks = p_data.get("tracks", [])
            if archive_and_clear and tracks:
                archive_m3u_playlist(
                    title, tracks, summary=summary, model=model,
                    curation_provenance=provenance, destinations=["playlisty"],
                )
                repo.clear_staged_playlist()
    elif target == "archive" and len(parts) >= 3:
        archive_id = parts[2]
        from dj.playlist_archive import get_archived_playlist
        arch = get_archived_playlist(archive_id)
        if arch:
            title = arch.get("title", "Archived Playlist")
            summary = arch.get("summary", "")
            tracks = arch.get("tracks", [])
    elif target == "latest":
        from dj.playlist_archive import list_archived_playlists
        kind = query.get("kind", ["any"])[0].lower()
        items = list_archived_playlists()
        if kind == "daily":
            items = [it for it in items if "[cadence] - daily" in it.get("title", "").lower()]
        if items:
            latest_id = items[0]["archive_id"]
            from dj.playlist_archive import get_archived_playlist
            arch = get_archived_playlist(latest_id)
            if arch:
                title = arch.get("title", "Latest Mix")
                summary = arch.get("summary", "")
                tracks = arch.get("tracks", [])

    return title, summary, tracks


def handle_m3u(handler, url, cfg: Dict[str, Any], ip: str, ts_user: str) -> None:
    """
    Handles GET /api/m3u/staged, GET /api/m3u/archive/<id>, GET /api/m3u/latest,
    and POST /api/m3u/icloud-inbox.
    """
    route = url.path[len("/api/"):].strip("/")
    parts = route.split("/")
    query = urllib.parse.parse_qs(url.query or "")
    target = parts[1] if len(parts) >= 2 else ""

    if handler.command == "POST":
        if target == "icloud-inbox":
            try:
                body_len = min(int(handler.headers.get("Content-Length") or 0), 4096)
                body = json.loads(handler.rfile.read(body_len) or b"{}")
            except Exception:
                body = {}

            post_target = body.get("target", "staged")
            simulated_parts = ["m3u", post_target]
            if post_target == "archive" and body.get("archive_id"):
                simulated_parts.append(body["archive_id"])

            archive_and_clear = bool(body.get("archive_and_clear", True))
            title, summary, tracks = _load_tracks_and_title(simulated_parts, query, archive_and_clear=archive_and_clear)
            if not tracks:
                handler._log(ip, route, "not_found", 404, ts_user)
                handler._json(404, {"success": False, "error": "No tracks found to queue to iCloud inbox."})
                return

            res = export_to_icloud_inbox(title, tracks, summary=summary)
            handler._log(ip, route, "ok", 200, ts_user)
            handler._json(200, res)
            return

        handler._log(ip, route, "bad_post", 400, ts_user)
        handler._json(400, {"success": False, "error": "Unknown POST route for m3u handler."})
        return

    # GET requests
    archive_and_clear = query.get("archive_and_clear", ["1"])[0].lower() in ("1", "true", "yes")
    export_format = query.get("format", ["m3u8"])[0].lower()

    title, summary, tracks = _load_tracks_and_title(parts, query, archive_and_clear=archive_and_clear)

    if not tracks:
        handler._log(ip, route, "not_found", 404, ts_user)
        handler._json(404, {"success": False, "error": "No tracks found for this playlist."})
        return

    if export_format == "shortcut":
        payload = generate_playlisty_shortcut_payload(title, tracks, summary=summary)
        handler._log(ip, route, "ok", 200, ts_user)
        handler._json(200, payload)
        return

    if export_format == "plif":
        content = generate_plif_content(title, tracks, summary=summary)
        ext = ".plif"
        ctype = "application/json; charset=utf-8"
    else:
        content = generate_m3u8_content(title, tracks)
        ext = ".m3u8"
        ctype = "audio/x-mpegurl; charset=utf-8"

    safe_fn = sanitize_filename(title) + ext
    ascii_fallback = re.sub(r"[^\x20-\x7E]", "_", safe_fn)
    utf8_encoded = urllib.parse.quote(safe_fn)

    extra = {
        "Content-Disposition": f'attachment; filename="{ascii_fallback}"; filename*=UTF-8\'\'{utf8_encoded}',
        "Cache-Control": "no-store, no-cache, must-revalidate",
    }
    handler._log(ip, route, "ok", 200, ts_user)
    handler._send(200, content.encode("utf-8"), ctype=ctype, extra=extra)
