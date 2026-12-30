"""Explicit user ratings (up / ok / down) for Active on Server playlists.

Hydrates `--list-playlists` items with ratings from linked Daily Cadence
history, Generation Archive entries, or the `active_playlist_ratings.json`
sidecar, and routes mutations back through all linked stores.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set

import config
from dj import archive_ratings, playlist_archive, playlist_rating_store
from dj.archive_dedupe import collapse_twins
from pulse import history as pulse_history, mix_ratings


def _collect_ids(item: Dict[str, Any]) -> List[str]:
    raw_ids: List[Any] = [
        item.get("rating_key"),
        item.get("plex_rating_key"),
        item.get("navidrome_id"),
        item.get("jellyfin_id"),
        item.get("archive_id"),
        item.get("playlist_id"),
    ]
    for twin in item.get("twin_ids") or []:
        raw_ids.append(twin)
    return playlist_rating_store._clean_ids(raw_ids)


def _index_archives(archive_entries: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
    by_id: Dict[str, Dict[str, Any]] = {}
    for entry in archive_entries:
        if not isinstance(entry, dict):
            continue
        for k in (entry.get("archive_id"), entry.get("playlist_id"), *(entry.get("twin_ids") or [])):
            val = str(k or "").strip()
            if val and val not in by_id:
                by_id[val] = entry
    return by_id


def _index_pulse(
    history_entries: List[Dict[str, Any]],
) -> tuple[Dict[str, Dict[str, Any]], Dict[str, Dict[str, Any]]]:
    by_entry_id: Dict[str, Dict[str, Any]] = {}
    by_pid: Dict[str, Dict[str, Any]] = {}

    def _sort_key(entry: Dict[str, Any]) -> float:
        dt = archive_ratings._parse_iso(entry.get("timestamp"))
        return dt.timestamp() if dt is not None else 0.0

    for entry in sorted(
        (e for e in history_entries if isinstance(e, dict)),
        key=_sort_key,
        reverse=True,
    ):
        eid = str(entry.get("id") or "").strip()
        pid = str(entry.get("playlist_id") or "").strip()
        if eid and eid not in by_entry_id:
            by_entry_id[eid] = entry
        if pid and pid not in by_pid:
            by_pid[pid] = entry
    return by_entry_id, by_pid


def _find_matching_archive(cids: List[str], arch_by_id: Dict[str, Dict[str, Any]]) -> Optional[Dict[str, Any]]:
    for cid in cids:
        if cid in arch_by_id:
            return arch_by_id[cid]
    return None


def _find_matching_pulse(
    cids: List[str],
    arch: Optional[Dict[str, Any]],
    pulse_by_id: Dict[str, Dict[str, Any]],
    pulse_by_pid: Dict[str, Dict[str, Any]],
    history_entries: List[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    if arch:
        peid = str(arch.get("pulse_entry_id") or "").strip()
        if peid and peid in pulse_by_id:
            return pulse_by_id[peid]
    for cid in cids:
        if cid in pulse_by_pid:
            return pulse_by_pid[cid]
    if arch:
        return archive_ratings.find_matching_pulse_entry(arch, history_entries)
    return None


def hydrate_active_playlist_ratings(
    playlists: List[Dict[str, Any]],
    archive_entries: Optional[List[Dict[str, Any]]] = None,
    history_entries: Optional[List[Dict[str, Any]]] = None,
    ratings_file: Optional[Path] = None,
) -> List[Dict[str, Any]]:
    """Attaches `user_rating`, `archive_id`, and `pulse_entry_id` to active playlist dicts."""
    if not playlists:
        return playlists

    archives = (
        archive_entries
        if archive_entries is not None
        else playlist_archive.list_archived_playlists(limit=100)
    )
    pulses = (
        history_entries
        if history_entries is not None
        else pulse_history.load_daily_pulse_entries()
    )
    sidecar = playlist_rating_store.load_ratings_map(ratings_file)

    arch_by_id = _index_archives(archives)
    pulse_by_id, pulse_by_pid = _index_pulse(pulses)

    for item in playlists:
        if not isinstance(item, dict):
            continue
        cids = _collect_ids(item)
        arch = _find_matching_archive(cids, arch_by_id)
        pulse = _find_matching_pulse(cids, arch, pulse_by_id, pulse_by_pid, pulses)

        item["archive_id"] = arch.get("archive_id") if arch else None
        item["pulse_entry_id"] = (
            (str(pulse.get("id") or "").strip() or None)
            if pulse is not None
            else (arch.get("pulse_entry_id") if arch else None)
        )

        if pulse is not None:
            item["user_rating"] = archive_ratings._clean_saved_rating(pulse.get("user_rating"))
        elif arch is not None:
            item["user_rating"] = archive_ratings._clean_saved_rating(arch.get("user_rating"))
        else:
            item["user_rating"] = playlist_rating_store.lookup_rating(cids, sidecar)

    return playlists


def _find_archive_stem_for_ids(arch_dir: Path, id_set: Set[str]) -> Optional[str]:
    if not arch_dir.exists() or not id_set:
        return None
    summaries: List[Dict[str, Any]] = []
    for f in arch_dir.glob("*.json"):
        if f.name.startswith("_title_"):
            continue
        try:
            data = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if not isinstance(data, dict) or not data.get("tracks"):
            continue
        tracks = data.get("tracks") or []
        summaries.append({
            "archive_id": f.stem,
            "playlist_id": str(data.get("playlist_id") or f.stem),
            "title": data.get("title", ""),
            "pushed_at": data.get("pushed_at", ""),
            "track_count": len(tracks),
            "duration_ms": sum(int(t.get("duration_ms") or 0) for t in tracks),
            "model": data.get("model", ""),
            "_mtime": f.stat().st_mtime,
        })

    def _recency(entry: Dict[str, Any]) -> float:
        dt = archive_ratings._parse_iso(entry.get("pushed_at"))
        return dt.timestamp() if dt is not None else float(entry.get("_mtime") or 0.0)

    matches: List[Dict[str, Any]] = []
    for rep in collapse_twins(summaries):
        group_ids = {str(rep.get("archive_id") or ""), str(rep.get("playlist_id") or "")}
        group_ids.update(str(t) for t in (rep.get("twin_ids") or []) if t)
        # Also match raw playlist_ids of twin files
        for s in summaries:
            if s["archive_id"] in group_ids and s["playlist_id"]:
                group_ids.add(s["playlist_id"])
        if group_ids & id_set:
            matches.append(rep)

    if not matches:
        return None
    matches.sort(key=_recency, reverse=True)
    return str(matches[0]["archive_id"])


def rate_active_playlist(
    playlist_id: str,
    rating: Optional[str],
    alt_ids: Optional[Iterable[str]] = None,
    title: str = "",
    archive_dir: Optional[Path] = None,
    history_file: Optional[Path] = None,
    outcomes_file: Optional[Path] = None,
    ratings_file: Optional[Path] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """Sets or clears `user_rating` on an Active on Server playlist across all linked stores."""
    pid = str(playlist_id or "").strip()
    if not pid:
        return {"success": False, "error": "Missing playlist_id"}

    normalized, err = archive_ratings._normalize_rating(rating)
    if err is not None:
        return {"success": False, "error": err}

    all_ids = playlist_rating_store._clean_ids([pid, *(alt_ids or [])])
    id_set = set(all_ids)
    now_ts = float(now if now is not None else datetime.now(timezone.utc).timestamp())
    arch_dir = (
        Path(archive_dir)
        if archive_dir is not None
        else (Path(config.APP_SUPPORT_STATE_DIR) / "playlist_archive")
    )

    matched_arch_id = _find_archive_stem_for_ids(arch_dir, id_set)
    if matched_arch_id:
        res = archive_ratings.rate_archived_playlist(
            matched_arch_id,
            normalized if normalized is not None else "clear",
            archive_dir=arch_dir,
            history_file=history_file,
            outcomes_file=outcomes_file,
            now=now_ts,
        )
        if not res.get("success"):
            return res
        playlist_rating_store.set_sidecar_rating(
            pid,
            normalized,
            all_ids=[*all_ids, matched_arch_id],
            title=title,
            ratings_file=ratings_file,
            now_ts=now_ts,
        )
        return {
            "success": True,
            "playlist_id": pid,
            "archive_id": matched_arch_id,
            "user_rating": normalized,
            "pulse_entry_id": res.get("pulse_entry_id"),
            "synced_to_daily_pulse": bool(res.get("synced_to_daily_pulse")),
        }

    pulse_entries = archive_ratings._load_pulse_entries(history_file)
    pulse_by_id, pulse_by_pid = _index_pulse(pulse_entries)
    pulse = _find_matching_pulse(all_ids, None, pulse_by_id, pulse_by_pid, pulse_entries)
    pulse_id = str(pulse.get("id") or "").strip() if pulse else ""
    synced = False
    if pulse_id:
        pulse_res = mix_ratings.rate_daily_pulse_entry(
            pulse_id,
            normalized if normalized is not None else "clear",
            history_file=history_file,
            outcomes_file=outcomes_file,
            now=now_ts,
        )
        synced = bool(pulse_res.get("success"))

    playlist_rating_store.set_sidecar_rating(
        pid,
        normalized,
        all_ids=all_ids,
        title=title,
        ratings_file=ratings_file,
        now_ts=now_ts,
    )
    return {
        "success": True,
        "playlist_id": pid,
        "archive_id": None,
        "user_rating": normalized,
        "pulse_entry_id": pulse_id or None,
        "synced_to_daily_pulse": synced,
    }
