"""
src/dj/m3u_export.py
Pure-metadata Extended M3U8 playlist generator and offline archive manager.
Generates portable M3U8 track lists and preserves complete curation provenance in Cadence's
generation archive. Music.app / iTunes only resolve imported entries to local files or tracks
already in the library; catalogue matching goes through dj/playlisty_bridge.py instead.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

import config
from config import APP_SUPPORT_STATE_DIR, CLOUD_SYNC_DIR, get_config
from core.atomic_io import atomic_write_json, atomic_write_text
from dj.archive_labels import cycle_stage_for
from dj.icloud_playlist_retention import prune_icloud_playlists, should_auto_export_title


def sanitize_filename(name: str) -> str:
    """Sanitizes strings for safe filesystem file and playlist naming."""
    clean = re.sub(r'[\\/*?:"<>|]', "", name or "").strip().strip(".")
    return clean or "Playlist"


def _title_slug(title: str) -> str:
    return re.sub(r"[^\w]+", "_", (title or "").lower()).strip("_")


def generate_m3u8_content(title: str, tracks: List[Dict[str, Any]]) -> str:
    """
    Generates standard Extended M3U8 content carrying pure metadata (#EXTINF Title - Artist).
    Follows Apple Music / iTunes export convention and virtual path layout so importers
    (including Playlisty) match Title and Artist cleanly without double-matching lines.
    """
    lines: List[str] = ["#EXTM3U", "#EXTENC:UTF-8"]
    clean_title = (title or "").strip()
    if clean_title:
        lines.append(f"#PLAYLIST:{clean_title}")

    for idx, t in enumerate(tracks or [], start=1):
        if not isinstance(t, dict):
            continue
        track_title = str(t.get("title") or "Unknown Title").strip()
        track_artist = str(t.get("artist") or "Unknown Artist").strip()

        # Resolve duration in seconds
        dur_ms = int(t.get("duration_ms") or 0)
        if dur_ms <= 0:
            raw_dur = t.get("duration") or 0
            try:
                dur_val = float(raw_dur)
                dur_ms = int(dur_val * 1000) if dur_val < 10000 else int(dur_val)
            except (ValueError, TypeError):
                dur_ms = 0
        dur_sec = max(1, dur_ms // 1000) if dur_ms > 0 else 180

        lines.append(f"#EXTINF:{dur_sec},{track_title} - {track_artist}")
        sanitized_name = sanitize_filename(track_title).replace("-", "_").replace(" ", "_")
        lines.append(f"/Cadence/{idx:03d}_{sanitized_name}.m4a")

    return "\n".join(lines) + "\n"


def generate_csv_tracklist(tracks: List[Dict[str, Any]]) -> str:
    """Returns RFC-4180 CSV text with header 'name','artist','album' for Shortcuts / Playlisty."""
    buf = io.StringIO()
    writer = csv.writer(buf, quoting=csv.QUOTE_ALL)
    writer.writerow(["name", "artist", "album"])
    for t in tracks or []:
        if not isinstance(t, dict):
            continue
        title = " ".join(str(t.get("title") or "").split())
        artist = " ".join(str(t.get("artist") or "").split())
        album = " ".join(str(t.get("album") or "").split())
        if not title or not artist or title == "Unknown Title" or artist == "Unknown Artist":
            continue
        writer.writerow([title, artist, album])
    return buf.getvalue()


def generate_plif_content(
    title: str,
    tracks: List[Dict[str, Any]],
    summary: str = "",
    curator: str = "Cadence AI",
) -> str:
    """
    Generates native .plif (PlayList Interchange Format) JSON adhering to
    Playlisty's com.obdura.playlistimport schema, preserving title, album and summary.
    """
    clean_title = (title or "").strip() or "[Continuum AI] Mix"
    rows: List[Dict[str, Any]] = []
    for t in tracks or []:
        if not isinstance(t, dict):
            continue
        track_title = " ".join(str(t.get("title") or "").split())
        track_artist = " ".join(str(t.get("artist") or "").split())
        track_album = " ".join(str(t.get("album") or "").split())
        if not track_title or not track_artist or track_title == "Unknown Title" or track_artist == "Unknown Artist":
            continue
        rows.append({
            "name": track_title,
            "artist": track_artist,
            "album": track_album,
            "identifiers": {},
        })

    payload = {
        "app_id": "com.obdura.playlistimport",
        "app_version": "3.1",
        "playlists": [
            {
                "caption": clean_title,
                "description": summary or "",
                "curator": curator or "Cadence AI",
                "type": "Tracks",
                "destination": "Playlist",
                "folders": [],
                "identifiers": {},
                "rows": rows,
            }
        ],
    }
    return json.dumps(payload, indent=2, ensure_ascii=False) + "\n"


def export_plif_file(
    title: str,
    tracks: List[Dict[str, Any]],
    output_path: str | Path,
    summary: str = "",
    curator: str = "Cadence AI",
) -> Dict[str, Any]:
    """Writes native .plif JSON content atomically to output_path."""
    out_p = Path(output_path).expanduser().resolve()
    content = generate_plif_content(title, tracks, summary=summary, curator=curator)
    atomic_write_text(out_p, content, mode=0o644)

    return {
        "success": True,
        "output_path": str(out_p),
        "filename": out_p.name,
        "track_count": len(tracks),
    }


def generate_playlisty_shortcut_payload(
    title: str,
    tracks: List[Dict[str, Any]],
    summary: str = "",
    is_rolling_daily: Optional[bool] = None,
) -> Dict[str, Any]:
    """Generates structured dictionary consumed by macOS/iOS Shortcuts."""
    clean_title = (title or "").strip() or "[Continuum AI] Mix"
    if is_rolling_daily is None:
        low = clean_title.lower()
        is_rolling_daily = ("[cadence] - daily" in low) or ("[cadence] - continuous" in low)

    csv_text = generate_csv_tracklist(tracks)
    valid_track_count = max(0, len([ln for ln in csv_text.splitlines() if ln]) - 1)

    return {
        "playlist_name": clean_title,
        "playlist_description": summary or "",
        "is_rolling_daily": bool(is_rolling_daily),
        "track_count": valid_track_count,
        "min_tracks": max(1, int(valid_track_count * 0.5)),
        "min_match_rate": 70,
        "csv_text": csv_text,
    }


def export_to_icloud_inbox(
    title: str,
    tracks: List[Dict[str, Any]],
    summary: str = "",
    is_rolling_daily: Optional[bool] = None,
    inbox_dir: Optional[str] = None,
    write_inbox: bool = True,
) -> Dict[str, Any]:
    """
    Atomically writes clean-named .plif and .m3u8 files to shared iCloud Playlists
    latest/ (and optionally .playlisty.json/.plif/.m3u8 to inbox/), then prunes
    old/excess files according to retention settings.
    """
    base_dir = Path(inbox_dir) if inbox_dir else Path(config.CLOUD_SYNC_DIR) / "Playlists"
    inbox_p = base_dir / "inbox"
    proc_p = base_dir / "processed"
    latest_p = base_dir / "latest"
    latest_p.mkdir(parents=True, exist_ok=True)

    slug = _title_slug(title) or "mix"
    clean_title = sanitize_filename(title or "Cadence Mix")

    shortcut_payload = generate_playlisty_shortcut_payload(
        title, tracks, summary=summary, is_rolling_daily=is_rolling_daily
    )
    plif_content = generate_plif_content(title, tracks, summary=summary)

    json_path_str = ""
    plif_path_str = ""
    m3u8_path_str = ""

    if write_inbox:
        inbox_p.mkdir(parents=True, exist_ok=True)
        proc_p.mkdir(parents=True, exist_ok=True)

        # Clean up any legacy timestamped/slugged inbox files for the same playlist
        for old_f in (
            list(inbox_p.glob(f"*_{slug}.playlisty.json"))
            + list(inbox_p.glob(f"*_{slug}.plif"))
            + list(inbox_p.glob(f"*_{slug}.m3u8"))
        ):
            try:
                old_f.unlink(missing_ok=True)
            except Exception:
                pass

        json_path = inbox_p / f"{clean_title}.playlisty.json"
        atomic_write_json(json_path, shortcut_payload, indent=2, mode=0o644)

        plif_path = inbox_p / f"{clean_title}.plif"
        atomic_write_text(plif_path, plif_content, mode=0o644)

        m3u8_path = inbox_p / f"{clean_title}.m3u8"
        export_m3u8_file(title, tracks, m3u8_path)

        json_path_str = str(json_path)
        plif_path_str = str(plif_path)
        m3u8_path_str = str(m3u8_path)

    # Maintain fixed-path copies in Playlists/latest/ for pinned shortcuts & on-demand import
    latest_plif = latest_p / f"{clean_title}.plif"
    latest_m3u8 = latest_p / f"{clean_title}.m3u8"
    try:
        atomic_write_text(latest_plif, plif_content, mode=0o644)
        export_m3u8_file(title, tracks, latest_m3u8)
    except Exception:
        pass

    pruned_files = 0
    try:
        prune_res = prune_icloud_playlists(base_dir=base_dir)
        pruned_files = int(prune_res.get("removed_files", 0) or 0)
    except Exception:
        pass

    return {
        "success": True,
        "inbox_dir": str(inbox_p),
        "latest_dir": str(latest_p),
        "json_path": json_path_str,
        "plif_path": plif_path_str,
        "m3u8_path": m3u8_path_str,
        "latest_plif_path": str(latest_plif),
        "latest_m3u8_path": str(latest_m3u8),
        "playlist_name": shortcut_payload["playlist_name"],
        "track_count": shortcut_payload["track_count"],
        "pruned_files": pruned_files,
    }


def auto_export_pushed_playlist_if_enabled(
    title: str,
    tracks: List[Dict[str, Any]],
    summary: str = "",
    inbox_dir: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """
    When ENABLE_PLAYLISTY and AUTO_EXPORT_ICLOUD_PLAYLISTS are enabled, automatically
    mirrors eligible server-published playlists to iCloud Drive Playlists/latest/.
    """
    if os.environ.get("CADENCE_ENV") == "test" and not inbox_dir:
        return None
    if config.get_config("ENABLE_PLAYLISTY", "false").lower() not in ("true", "1", "yes"):
        return None
    if config.get_config("AUTO_EXPORT_ICLOUD_PLAYLISTS", "false").lower() not in ("true", "1", "yes"):
        return None
    if not tracks:
        return None
    if not should_auto_export_title(title):
        return None
    try:
        return export_to_icloud_inbox(
            title,
            tracks,
            summary=summary,
            inbox_dir=inbox_dir,
            write_inbox=False,
        )
    except Exception:
        return None


def export_m3u8_file(title: str, tracks: List[Dict[str, Any]], output_path: str | Path) -> Dict[str, Any]:
    """
    Writes Extended M3U8 playlist content atomically to output_path.
    """
    out_p = Path(output_path).expanduser().resolve()
    content = generate_m3u8_content(title, tracks)
    atomic_write_text(out_p, content, mode=0o644)

    return {
        "success": True,
        "output_path": str(out_p),
        "filename": out_p.name,
        "track_count": len(tracks),
    }


def archive_m3u_playlist(
    title: str,
    tracks: List[Dict[str, Any]],
    summary: str = "",
    model: str = "",
    curation_provenance: Optional[Dict[str, Any]] = None,
    cycle_stage: Optional[str] = None,
    destinations: Optional[List[str]] = None,
) -> str:
    """
    Persists an offline M3U export to the playlist generation archive with complete metadata
    and marked as an offline / M3U mix (not pushed to server).
    Returns the newly generated archive_id.
    """
    from dj.playlist_archive import get_archive_dir, prune_playlist_archives, MAX_ARCHIVED_PLAYLISTS

    now = datetime.now(timezone.utc)
    ts_str = now.strftime("%Y%m%d_%H%M%S")
    slug = _title_slug(title) or "mix"
    archive_id = f"m3u_{ts_str}_{slug}"

    payload = {
        "playlist_id": archive_id,
        "title": title or "[Continuum AI] Mix",
        "model": model,
        "summary": summary,
        "pushed_at": now.isoformat(),
        "exported_at": now.isoformat(),
        "destinations": list(destinations or ["m3u"]),
        "pushed_to_server": False,
        "tracks": tracks,
    }

    stage = cycle_stage_for(payload["title"], payload["pushed_at"], explicit=cycle_stage)
    if stage:
        payload["cycle_stage"] = stage

    if curation_provenance:
        payload["curation_provenance"] = curation_provenance

    archive_dir = get_archive_dir()
    id_path = archive_dir / f"{archive_id}.json"
    with open(id_path, "w", encoding="utf-8") as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

    if slug:
        slug_path = archive_dir / f"_title_{slug}.json"
        with open(slug_path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False)

    prune_playlist_archives(MAX_ARCHIVED_PLAYLISTS)
    return archive_id
