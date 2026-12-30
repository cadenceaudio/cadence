"""
src/dj/playlist_archive.py
Persistent storage and on-demand retrieval of rich AI DJ generation metadata
for pushed/managed playlists (Tracks, AI reasons, Sonic bridges, Energy phases, and Star ratings).
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

from config import APP_SUPPORT_STATE_DIR, get_config
from core.atomic_io import atomic_write_json
import jellyfin_client
import jellyfin_playlists
import library_db
import logger
import plex_client
from dj.archive_dedupe import collapse_twins, expand_with_twins, is_non_ai_auto_archive, prune_non_ai_archive_slugs
from dj import archive_index
from dj.archive_index_cache import cached_archive_entry, prune_unseen
from dj.archive_inference import infer_provenance_from_archive
from dj.archive_labels import cycle_stage_for, display_title
from dj.archive_ratings import hydrate_archive_ratings
from dj.m3u_export import auto_export_pushed_playlist_if_enabled

MAX_ARCHIVED_PLAYLISTS = 50

_KNOWN_TEST_IDS = {"pl123", "999", "12345", "mock_id", "test_id"}
_KNOWN_TEST_TRACKS = {("song a", "band a"), ("song b", "band b"), ("track 1", "artist 1")}

def _is_test_artifact(entry: Any) -> bool:
    """Detect synthetic unit-test payloads so they never pollute or display in production."""
    if not isinstance(entry, dict):
        return False
    pid = str(entry.get("playlist_id") or entry.get("rating_key") or "").strip().lower()
    if pid in _KNOWN_TEST_IDS or pid.startswith("mock_") or pid.startswith("<magicmock"):
        return True

    tracks = entry.get("tracks") or []
    for t in tracks:
        if isinstance(t, dict):
            title = str(t.get("title") or "").strip().lower()
            artist = str(t.get("artist") or "").strip().lower()
            if (title, artist) in _KNOWN_TEST_TRACKS:
                return True

    title = str(entry.get("title") or "")
    if (title.startswith("[Continuum]") or title.startswith("[Cadence]") or title.startswith("[Pulse Daily]")) and tracks:
        all_dummy = all(
            not t.get("rating_key")
            and not t.get("file")
            and not t.get("path")
            and int(t.get("duration") or t.get("duration_ms") or 0) == 0
            for t in tracks
            if isinstance(t, dict)
        )
        if all_dummy and len(tracks) <= 2:
            first_keys = set(tracks[0].keys()) if isinstance(tracks[0], dict) else set()
            if first_keys <= {"title", "artist", "album", "rating_key", "duration", "duration_ms"}:
                return True

    return False

def get_archive_dir() -> Path:
    archive_dir = Path(APP_SUPPORT_STATE_DIR) / "playlist_archive"
    archive_dir.mkdir(parents=True, exist_ok=True)
    return archive_dir

def _title_slug(title: str) -> str:
    return re.sub(r"[^\w]+", "_", (title or "").lower()).strip("_")

def prune_playlist_archives(max_entries: int = MAX_ARCHIVED_PLAYLISTS) -> int:
    """Auto-prunes playlist generation archives down to the last N entries."""
    archive_dir = get_archive_dir()
    if not archive_dir.exists():
        return 0

    entries = []
    for f in archive_dir.glob("*.json"):
        if archive_index.is_internal_archive_file(f.name):
            continue
        try:
            stat = f.stat()
            entries.append((stat.st_mtime, f))
        except Exception:
            pass

    entries.sort(key=lambda x: x[0], reverse=True)

    deleted_count = 0
    if len(entries) > max_entries:
        to_delete = entries[max_entries:]
        for _, f in to_delete:
            try:
                try:
                    with open(f, "r", encoding="utf-8") as jf:
                        d = json.load(jf)
                        t = d.get("title", "")
                        slug = _title_slug(t)
                        if slug:
                            slug_f = archive_dir / f"_title_{slug}.json"
                            if slug_f.exists():
                                slug_f.unlink(missing_ok=True)
                except Exception:
                    pass
                f.unlink(missing_ok=True)
                deleted_count += 1
            except Exception:
                pass
    return deleted_count


def list_archived_playlists(limit: int = 50) -> List[Dict[str, Any]]:
    """Returns list of last N generation archives for UI inspection and re-push."""
    archive_dir = get_archive_dir()
    if not archive_dir.exists():
        return []

    entries = []
    seen_keys = set()
    for f in archive_dir.glob("*.json"):
        if archive_index.is_internal_archive_file(f.name):
            continue
        def _build_entry(path: Path = f) -> Optional[Dict[str, Any]]:
            try:
                with open(path, "r", encoding="utf-8") as jf:
                    data = json.load(jf)
                if not isinstance(data, dict):
                    return None
                if _is_test_artifact(data) or is_non_ai_auto_archive(data) or path.stem.lower() in _KNOWN_TEST_IDS:
                    try:
                        path.unlink(missing_ok=True)
                        slug = _title_slug(data.get("title", ""))
                        if slug:
                            (archive_dir / f"_title_{slug}.json").unlink(missing_ok=True)
                    except Exception:
                        pass
                    return None
                if not data.get("tracks"):
                    return None
                p_id = str(data.get("playlist_id") or path.stem)
                t_count = len(data.get("tracks", []))
                dur_ms = sum(int(t.get("duration_ms") or 0) for t in data.get("tracks", []))
                prov = data.get("curation_provenance")
                needs_healing = False
                if prov and prov.get("volume_matched") is True:
                    has_track_loudness = any(
                        t.get("loudness_delta_db") is not None or t.get("loudness_lufs") is not None
                        for t in data.get("tracks", [])
                    )
                    if not has_track_loudness:
                        needs_healing = True

                if not prov or needs_healing:
                    prov = infer_provenance_from_archive(data)
                    data["curation_provenance"] = prov
                    try:
                        with open(path, "w", encoding="utf-8") as out_f:
                            json.dump(data, out_f, indent=2, ensure_ascii=False)
                    except Exception:
                        pass
                a_title = data.get("title", "Archived Playlist")
                a_stage = cycle_stage_for(a_title, data.get("pushed_at", ""), explicit=data.get("cycle_stage"))
                return {
                    "archive_id": path.stem,
                    "generation_id": str(data.get("generation_id") or path.stem),
                    "playlist_id": p_id,
                    "title": a_title,
                    "cycle_stage": a_stage,
                    "display_title": display_title(a_title, a_stage),
                    "model": data.get("model", ""),
                    "summary": data.get("summary", ""),
                    "pushed_at": data.get("pushed_at", ""),
                    "mtime": path.stat().st_mtime,
                    "track_count": t_count,
                    "duration_ms": dur_ms,
                    "curation_provenance": prov,
                    "destinations": data.get("destinations", ["server"] if data.get("pushed_to_server", True) else ["m3u"]),
                    "pushed_to_server": data.get("pushed_to_server", True),
                    "user_rating": data.get("user_rating"),
                }
            except Exception:
                return None

        entry = cached_archive_entry(f, _build_entry, seen_keys)
        if entry is not None:
            entries.append(entry)

    prune_non_ai_archive_slugs(archive_dir)
    prune_unseen(str(archive_dir), seen_keys)
    entries.sort(key=lambda x: x.get("pushed_at") or str(x.get("mtime")), reverse=True)
    return hydrate_archive_ratings(collapse_twins(entries)[:limit])

def delete_archived_playlists(archive_ids: List[str]) -> Dict[str, Any]:
    """
    Deletes specific archived playlist envelopes and any associated _title_ slug mirrors.
    """
    archive_dir = get_archive_dir()
    if not archive_dir.exists():
        return {"success": True, "deleted_count": 0, "remaining_count": 0}

    deleted_count = 0
    id_set = {str(i).strip() for i in archive_ids if str(i).strip()}
    id_set = expand_with_twins(list_archived_playlists(limit=10_000), id_set)

    for f in list(archive_dir.glob("*.json")):
        if archive_index.is_internal_archive_file(f.name):
            continue
        if f.stem in id_set:
            try:
                try:
                    with open(f, "r", encoding="utf-8") as jf:
                        d = json.load(jf)
                        t = d.get("title", "")
                        slug = _title_slug(t)
                        if slug:
                            slug_f = archive_dir / f"_title_{slug}.json"
                            if slug_f.exists():
                                slug_f.unlink(missing_ok=True)
                except Exception:
                    pass
                f.unlink(missing_ok=True)
                deleted_count += 1
            except Exception:
                pass

    archive_index.remove_from_id_map(archive_dir, id_set)
    remaining = len([f for f in archive_dir.glob("*.json") if not archive_index.is_internal_archive_file(f.name)])
    return {
        "success": True,
        "deleted_count": deleted_count,
        "remaining_count": remaining,
    }

def clear_all_archived_playlists() -> Dict[str, Any]:
    """Cleans up all archived generation playlists."""
    archive_dir = get_archive_dir()
    if not archive_dir.exists():
        return {"success": True, "deleted_count": 0}

    deleted_count = 0
    for f in list(archive_dir.glob("*.json")):
        try:
            f.unlink(missing_ok=True)
            if not archive_index.is_internal_archive_file(f.name):
                deleted_count += 1
        except Exception:
            pass

    return {"success": True, "deleted_count": deleted_count}

def archive_pushed_playlist(
    playlist_id: str,
    title: str,
    tracks: List[Dict[str, Any]],
    summary: str = "",
    model: str = "",
    curation_provenance: Optional[Dict[str, Any]] = None,
    cycle_stage: Optional[str] = None,
) -> Optional[str]:
    """Persists rich curation details (phases, reasons, sonic bridges, ratings, and provenance) for a pushed playlist."""
    if not playlist_id:
        return None

    gen_id = archive_index.new_generation_id()
    payload = {
        "generation_id": gen_id,
        "playlist_id": str(playlist_id),
        "title": title,
        "model": model,
        "summary": summary,
        "pushed_at": datetime.now(timezone.utc).isoformat(),
        "tracks": tracks,
    }
    stage = cycle_stage_for(title, payload["pushed_at"], explicit=cycle_stage)
    if stage:
        payload["cycle_stage"] = stage
    if _is_test_artifact(payload) or is_non_ai_auto_archive(payload):
        return None

    try:
        archive_dir = get_archive_dir()
        if curation_provenance:
            payload["curation_provenance"] = curation_provenance
        atomic_write_json(archive_dir / f"{gen_id}.json", payload)
        archive_index.update_id_map(archive_dir, str(playlist_id), gen_id)

        slug = _title_slug(title)
        if slug:
            atomic_write_json(archive_dir / f"_title_{slug}.json", payload)

        prune_playlist_archives(MAX_ARCHIVED_PLAYLISTS)
        auto_export_pushed_playlist_if_enabled(title, tracks, summary=summary)
        return gen_id
    except Exception:
        return None

def get_archived_playlist(playlist_id: str, title: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Retrieves generation archive by playlist ID or title slug."""
    if str(playlist_id).strip().lower() in _KNOWN_TEST_IDS:
        return None
    archive_dir = get_archive_dir()
    data = None
    id_path = archive_dir / f"{playlist_id}.json"
    if not id_path.exists():
        mapped = archive_index.resolve_mapped_generation(archive_dir, str(playlist_id))
        if mapped:
            id_path = archive_dir / f"{mapped}.json"
    if id_path.exists():
        try:
            with open(id_path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            pass

    if not data and title:
        slug = _title_slug(title)
        slug_path = archive_dir / f"_title_{slug}.json"
        if slug_path.exists():
            try:
                with open(slug_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
            except Exception:
                pass

    if data and isinstance(data, dict):
        prov = data.get("curation_provenance")
        needs_healing = False
        if prov and prov.get("volume_matched") is True:
            has_track_loudness = any(
                t.get("loudness_delta_db") is not None or t.get("loudness_lufs") is not None
                for t in data.get("tracks", [])
            )
            if not has_track_loudness:
                needs_healing = True

        if (not prov or needs_healing) and data.get("tracks"):
            prov = infer_provenance_from_archive(data)
            data["curation_provenance"] = prov
            try:
                save_path = id_path if (id_path and id_path.exists()) else (slug_path if ('slug_path' in locals() and slug_path and slug_path.exists()) else None)
                if save_path:
                    with open(save_path, "w", encoding="utf-8") as out_f:
                        json.dump(data, out_f, indent=2, ensure_ascii=False)
            except Exception:
                pass
        return data

    return None

def get_playlist_tracks(playlist_id: str, title: Optional[str] = None) -> Dict[str, Any]:
    """
    On-demand tracklist resolver for managed playlists.
    Merges generation metadata (phase, reason, sonic bridges) with live SQLite star ratings.
    """
    pid = str(playlist_id).strip()
    active_source = (get_config("LIBRARY_SOURCE", "plex") or "plex").strip().lower()

    archived = get_archived_playlist(pid, title=title)
    if archived and archived.get("tracks"):
        arch_tracks = archived["tracks"]
        all_rks = [int(t.get("rating_key") or 0) for t in arch_tracks if t.get("rating_key")]
        local_lookup = library_db.get_tracks_by_rating_keys(all_rks) if all_rks else {}

        hydrated_tracks = []
        for t in arch_tracks:
            rk = int(t.get("rating_key") or 0)
            local_info = (local_lookup.get(rk) if local_lookup else None) or (library_db.get_track_by_rating_key(rk) if rk else None)
            user_rating = float((local_info.get("user_rating") if local_info and local_info.get("user_rating") is not None else t.get("user_rating")) or 0.0)
            loudness_lufs = t.get("loudness_lufs") if t.get("loudness_lufs") is not None else (local_info.get("loudness_lufs") if local_info else None)
            hydrated_tracks.append({
                "rating_key": rk,
                "title": t.get("title") or (local_info.get("title") if local_info else "Unknown Title"),
                "artist": t.get("artist") or (local_info.get("artist") if local_info else "Unknown Artist"),
                "album": t.get("album") or (local_info.get("album") if local_info else ""),
                "duration_ms": int(t.get("duration_ms") or (local_info.get("duration_ms") if local_info else 0)),
                "phase": str(t.get("phase") or "flow"),
                "reason": str(t.get("reason") or ""),
                "is_sonic_bridge": bool(t.get("is_sonic_bridge", False)),
                "user_rating": user_rating,
                "loudness_lufs": float(loudness_lufs) if loudness_lufs is not None else None,
                "loudness_delta_db": float(t["loudness_delta_db"]) if t.get("loudness_delta_db") is not None else None,
            })
        return {
            "success": True,
            "source": "archive",
            "playlist_id": pid,
            "title": archived.get("title", title or "Playlist"),
            "model": archived.get("model", ""),
            "summary": archived.get("summary", ""),
            "curation_provenance": archived.get("curation_provenance"),
            "tracks": hydrated_tracks,
        }

    # Fallback: Query live Navidrome or Plex
    raw_items = []
    source_name = active_source

    if not pid.isdigit():
        # Jellyfin ids are 32 hex chars; Subsonic/Navidrome IDs are other alphanumeric strings
        try:
            if jellyfin_client.is_jellyfin_id(pid):
                raw_items = jellyfin_playlists.get_jellyfin_playlist_tracks(pid).get("tracks", [])
                source_name = "jellyfin"
            else:
                import navidrome_client
                raw_items = navidrome_client.get_navidrome_playlist_tracks(pid).get("tracks", [])
                source_name = "navidrome"
        except Exception:
            pass

    if not raw_items:
        pl_res = plex_client.get_playlist_items(pid)
        raw_items = pl_res.get("items", [])
        if raw_items:
            source_name = "plex"

    all_rks = [int(it.get("rating_key") or 0) for it in raw_items if it.get("rating_key")]
    local_lookup = library_db.get_tracks_by_rating_keys(all_rks) if all_rks else {}

    hydrated_tracks = []
    for it in raw_items:
        rk = int(it.get("rating_key") or 0)
        local_info = (local_lookup.get(rk) if local_lookup else None) or (library_db.get_track_by_rating_key(rk) if rk else None)
        user_rating = float((local_info.get("user_rating") if local_info and local_info.get("user_rating") is not None else it.get("user_rating")) or 0.0)
        hydrated_tracks.append({
            "rating_key": rk,
            "title": it.get("title") or (local_info.get("title") if local_info else "Unknown Title"),
            "artist": it.get("artist") or (local_info.get("artist") if local_info else "Unknown Artist"),
            "album": it.get("album") or (local_info.get("album") if local_info else ""),
            "duration_ms": int(it.get("duration_ms") or (local_info.get("duration_ms") if local_info else 0)),
            "phase": "flow",
            "reason": "",
            "is_sonic_bridge": False,
            "user_rating": user_rating,
        })

    return {
        "success": True,
        "source": source_name,
        "playlist_id": pid,
        "title": title or f"Playlist {pid}",
        "tracks": hydrated_tracks,
    }

def prune_app_support_caches(max_age_days: int = 30) -> Dict[str, Any]:
    """
    Rolls and prunes aged playlist generation envelopes, temporary cache files,
    and orphaned scratch files in ~/Library/Application Support/Cadence.
    Default retention: 30 days.
    """
    import time
    now = time.time()
    cutoff = now - (max_age_days * 86400)
    pruned_archives = []
    freed_bytes = 0

    # 1. Prune aged playlist_archive envelopes
    archive_dir = get_archive_dir()
    if archive_dir.exists():
        for item in archive_dir.glob("*.json"):
            try:
                mtime = item.stat().st_mtime
                if mtime < cutoff:
                    size = item.stat().st_size
                    item.unlink(missing_ok=True)
                    pruned_archives.append(item.name)
                    freed_bytes += size
            except Exception:
                pass

    # 2. Prune transient/scratch files in cache dir older than 24h
    pruned_transient = []
    from config import APP_SUPPORT_CACHE_DIR
    cache_path = Path(APP_SUPPORT_CACHE_DIR)
    if cache_path.exists():
        transient_cutoff = now - 86400  # 24h
        for pat in ["*.tmp", "*.temp", "*_scratch*"]:
            for f in cache_path.glob(pat):
                try:
                    if f.stat().st_mtime < transient_cutoff:
                        s = f.stat().st_size
                        f.unlink(missing_ok=True)
                        pruned_transient.append(f.name)
                        freed_bytes += s
                except Exception:
                    pass

    return {
        "success": True,
        "max_age_days": max_age_days,
        "pruned_archives_count": len(pruned_archives),
        "pruned_transient_count": len(pruned_transient),
        "bytes_freed": freed_bytes,
        "bytes_freed_kb": round(freed_bytes / 1024.0, 1),
    }
