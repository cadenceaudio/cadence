"""
src/mixes/publish.py
Multi-server (Plex, Navidrome, Jellyfin) publisher and scheduled auto-publish for Personal Mixes.
"""
from __future__ import annotations

from datetime import datetime
import json
import os
from typing import Any, Dict, Iterable, List, Optional, Set

import config
from core import playlist_classes, playlist_registry, servers
from core.atomic_io import atomic_write_json
from dj import local_liner_notes
import jellyfin_playlists
from mixes import builders
import navidrome_client
import plex_client
from push_dispatch import push_to_server

SERVERS = ("plex", "navidrome", "jellyfin")
STATE_FILE = os.path.join(config.APP_SUPPORT_STATE_DIR, "personal_mixes_state.json")

MIX_AUTO_KEYS: Dict[str, str] = {
    "rediscover": "PERSONAL_MIX_AUTO_REDISCOVER",
    "daily_mix": "PERSONAL_MIX_AUTO_DAILY_MIX",
    "on_repeat": "PERSONAL_MIX_AUTO_ON_REPEAT",
    "fresh_arrivals": "PERSONAL_MIX_AUTO_FRESH_ARRIVALS",
    "bass_beats": "PERSONAL_MIX_AUTO_BASS_BEATS",
}

MIX_TITLES: Dict[str, str] = {s["id"]: s["title"] for s in builders.MIX_SPECS}


def active_servers() -> List[str]:
    return [sv for sv in SERVERS if servers.is_enabled(sv)][:2]


def _listing(server: str, strict: bool = False):
    if server == "plex":
        res = plex_client.list_ai_playlists()
        if strict and not res.get("success", True):
            raise RuntimeError(res.get("error") or "Failed to list Plex playlists")
        return [(p.get("rating_key"), p.get("title", ""), int(p.get("updated_at") or p.get("added_at") or 0))
                for p in res.get("playlists", [])], plex_client.delete_playlist
    if server == "navidrome":
        res = navidrome_client.get_navidrome_playlists()
        if strict and not res.get("success", True):
            raise RuntimeError(res.get("error") or "Failed to list Navidrome playlists")
        return [
            (
                p.get("id"),
                p.get("name", ""),
                int(navidrome_client._parse_subsonic_iso_timestamp(p.get("changed"))
                    or navidrome_client._parse_subsonic_iso_timestamp(p.get("created")) or 0),
            )
            for p in res.get("playlists", [])
        ], navidrome_client.delete_navidrome_playlist
    res = jellyfin_playlists.get_jellyfin_playlists()
    if strict and not res.get("success", True):
        raise RuntimeError(res.get("error") or "Failed to list Jellyfin playlists")
    return [
        (
            p.get("Id"),
            p.get("Name", ""),
            int(jellyfin_playlists._to_epoch(p.get("DateLastSaved"))
                or jellyfin_playlists._to_epoch(p.get("DateCreated")) or 0),
        )
        for p in res.get("playlists", [])
    ], jellyfin_playlists.delete_jellyfin_playlist


def existing_mixes(server: str) -> List[Dict[str, Any]]:
    try:
        items, _ = _listing(server)
    except Exception:
        return []
    by_title_lower = {title.lower(): mid for mid, title in MIX_TITLES.items()}
    by_title_canon = {playlist_classes.canonical_match_key(title): mid for mid, title in MIX_TITLES.items()}
    out: List[Dict[str, Any]] = []
    for item in items:
        pid, title = item[0], item[1]
        raw_ts = item[2] if len(item) > 2 else 0
        if pid in (None, ""):
            continue
        clean = str(title).strip()
        mid = by_title_lower.get(clean.lower()) or by_title_canon.get(playlist_classes.canonical_match_key(clean))
        if mid:
            entry: Dict[str, Any] = {"id": str(pid), "mix_id": mid, "title": clean}
            ts = playlist_registry.last_pushed_at(server, pid, raw_ts)
            if ts > 0:
                entry["pushed_at"] = ts
            out.append(entry)
    return out


def mixes_status() -> Dict[str, Any]:
    active = active_servers()
    return {"success": True, "servers": {sv: existing_mixes(sv) for sv in active}}


def remove_mix(mix_id: str, server: str) -> Dict[str, Any]:
    if server not in SERVERS:
        return {"success": False, "error": "Unknown server"}
    target_title = MIX_TITLES.get(str(mix_id or "").strip().lower())
    if not target_title:
        return {"success": False, "error": f"Unknown mix '{mix_id}'"}
    try:
        items, delete = _listing(server, strict=True)
    except Exception as exc:
        return {"success": False, "error": str(exc)}
    target_lower = target_title.lower()
    target_canon = playlist_classes.canonical_match_key(target_title)
    removed = 0
    errors: List[str] = []
    for item in items:
        pid, title = item[0], item[1]
        if pid in (None, ""):
            continue
        clean = str(title).strip()
        if clean.lower() == target_lower or playlist_classes.canonical_match_key(clean) == target_canon:
            try:
                res = delete(pid)
            except Exception as exc:
                errors.append(str(exc))
                continue
            if isinstance(res, dict) and not res.get("success", True):
                errors.append(str(res.get("error") or f"Failed to delete playlist on {server}"))
                continue
            playlist_registry.forget(server, str(pid))
            removed += 1
    if errors:
        return {"success": False, "error": errors[0], "mix_id": mix_id, "server": server, "removed": removed}
    return {"success": True, "mix_id": mix_id, "server": server, "removed": removed}


def _build_one(mix_id: str, db_path: Optional[str] = None, now: Optional[datetime] = None) -> Optional[Dict[str, Any]]:
    mid = str(mix_id or "").strip().lower()
    fn = {
        "rediscover": builders.build_rediscover,
        "daily_mix": builders.build_daily_mix,
        "on_repeat": builders.build_on_repeat,
        "fresh_arrivals": builders.build_fresh_arrivals,
        "bass_beats": builders.build_bass_beats,
    }.get(mid)
    return fn(db_path=db_path, now=now, polish_network=True) if fn else None


def publish_mix(
    mix_id: str,
    server: Optional[str] = None,
    db_path: Optional[str] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    now = now or datetime.now()
    mix = _build_one(mix_id, db_path=db_path, now=now)
    if not mix:
        return {"success": False, "error": f"Unknown personal mix '{mix_id}'"}
    if not mix.get("ready") or not mix.get("tracks"):
        return {"success": False, "error": mix.get("subtitle") or "Not enough qualifying tracks"}

    targets = [server] if server else active_servers()
    if server and server not in SERVERS:
        return {"success": False, "error": "Unknown server"}
    if not targets:
        return {"success": False, "error": "No active music server configured"}

    base_rationale = f"{mix['description']} Updated {now:%b %d}."
    payload = {
        "title": mix["title"],
        "tracks": mix["tracks"],
        "rationale": local_liner_notes.enrich_rationale(base_rationale, mix["tracks"], context_label=mix["title"]),
    }
    results: Dict[str, Any] = {}
    for sv in targets:
        results[sv] = push_to_server(sv, payload, source="personal_mixes")
    sent_to = [sv for sv, r in results.items() if r.get("success")]
    out: Dict[str, Any] = {
        "success": bool(sent_to),
        "mix_id": mix["id"],
        "title": mix["title"],
        "track_count": mix["track_count"],
        "sent_to": sent_to,
        "results": results,
    }
    if not sent_to:
        first_err = next((r.get("error") for r in results.values() if r.get("error")), "Publish failed")
        out["error"] = first_err
    return out


def publish_enabled(targets: Optional[List[str]] = None, now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or datetime.now()
    targets = targets if targets is not None else active_servers()
    if not targets:
        return {"success": False, "error": "No active music server configured"}
    enabled_ids = [
        mid for mid, key in MIX_AUTO_KEYS.items()
        if str(config.get_config(key, "false") or "false").strip().lower() in ("true", "1", "yes")
    ]
    if not enabled_ids:
        return {"success": True, "published": [], "message": "No auto-publish Personal Mixes enabled"}
    published = []
    results: Dict[str, Any] = {}
    for mid in enabled_ids:
        res = {sv: publish_mix(mid, server=sv, now=now) for sv in targets}
        results[mid] = res
        if any(r.get("success") for r in res.values()):
            published.append(mid)
    return {"success": bool(published), "published": published, "results": results}


def _auto_publish_cadence() -> str:
    """Effective cadence for per-mix auto-publish: follows `PERSONAL_MIX_REFRESH_PUSHED` (`daily` or `weekly`),
    defaulting to `weekly` when `off` so enabled mixes don't churn every day."""
    mode = str(config.get_config("PERSONAL_MIX_REFRESH_PUSHED", "off") or "off").strip().lower()
    return "daily" if mode == "daily" else "weekly"


def _period_key_for_mix(mix_id: str, now: datetime, cadence: Optional[str] = None) -> str:
    """Period dedupe key for a mix. `daily_mix` rotates weekly; other mixes follow `cadence` (`weekly` default)."""
    eff = cadence or _auto_publish_cadence()
    if mix_id == "daily_mix" or eff != "daily":
        return now.strftime("%G-W%V")
    return now.strftime("%Y-%m-%d")


def _before_morning_schedule(now: datetime) -> bool:
    return playlist_classes.is_before_schedule_time(now, config.get_config("DAILY_PULSE_TIME", "07:00"))


def check_and_run_auto_publish(
    now: Optional[datetime] = None,
    state_path: str = STATE_FILE,
) -> Dict[str, Any]:
    """Refreshes enabled Personal Mixes on active servers using the configured cadence (weekly default, or daily)."""
    now = now or datetime.now()
    enabled_ids = [
        mid for mid, key in MIX_AUTO_KEYS.items()
        if str(config.get_config(key, "false") or "false").strip().lower() in ("true", "1", "yes")
    ]
    if not enabled_ids:
        return {"success": True, "action": "disabled"}

    if _before_morning_schedule(now):
        return {"success": True, "action": "before_schedule_time"}

    targets = active_servers()
    if not targets:
        return {"success": True, "action": "no_active_server"}

    cadence = _auto_publish_cadence()
    state = {}
    if state_path and os.path.exists(state_path):
        try:
            with open(state_path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                state = loaded
        except (OSError, ValueError):
            state = {}
    last_sent = state.get("last_published") if isinstance(state.get("last_published"), dict) else {}

    published: List[str] = []
    skipped: List[str] = []
    for mid in enabled_ids:
        period_key = _period_key_for_mix(mid, now, cadence=cadence)
        if last_sent.get(mid) == period_key:
            skipped.append(mid)
            continue
        res = {sv: publish_mix(mid, server=sv, now=now) for sv in targets}
        if any(r.get("success") for r in res.values()):
            last_sent[mid] = period_key
            published.append(mid)

    if published:
        state["last_published"] = last_sent
        atomic_write_json(state_path, state)
    return {
        "success": True,
        "action": "published" if published else "up_to_date",
        "cadence": cadence,
        "published": published,
        "skipped": skipped,
    }


def refresh_pushed_mixes(
    targets: Optional[List[str]] = None,
    now: Optional[datetime] = None,
    skip_mix_ids: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Re-generates and updates in place every Personal Mix already on active servers."""
    now = now or datetime.now()
    targets = targets if targets is not None else active_servers()
    if not targets:
        return {"success": False, "error": "No active music server configured", "refreshed": 0}
    skip = {str(m).strip().lower() for m in (skip_mix_ids or ()) if str(m).strip()}
    refreshed = 0
    refreshed_ids: Set[str] = set()
    results: Dict[str, Any] = {}
    for sv in targets:
        entries = existing_mixes(sv)
        sv_out = []
        for entry in entries:
            mid = str(entry.get("mix_id") or "").strip().lower()
            if not mid or mid in skip:
                continue
            r = publish_mix(mid, server=sv, now=now)
            sv_out.append({"mix_id": mid, "success": bool(r.get("success")), "error": r.get("error")})
            if r.get("success"):
                refreshed += 1
                refreshed_ids.add(mid)
        results[sv] = sv_out
    return {"success": True, "refreshed": refreshed, "refreshed_ids": sorted(refreshed_ids), "results": results}


def check_and_run_auto_refresh_pushed(
    now: Optional[datetime] = None,
    state_path: str = STATE_FILE,
    skip_mix_ids: Optional[Iterable[str]] = None,
) -> Dict[str, Any]:
    """Refreshes already-pushed Personal Mixes on a `weekly` or `daily` cadence when `PERSONAL_MIX_REFRESH_PUSHED` is enabled."""
    mode = str(config.get_config("PERSONAL_MIX_REFRESH_PUSHED", "off") or "off").strip().lower()
    if mode not in ("weekly", "daily"):
        return {"success": True, "action": "disabled"}
    now = now or datetime.now()
    if _before_morning_schedule(now):
        return {"success": True, "action": "before_schedule_time", "mode": mode}
    period_key = now.strftime("%G-W%V") if mode == "weekly" else now.strftime("%Y-%m-%d")

    state: Dict[str, Any] = {}
    if state_path and os.path.exists(state_path):
        try:
            with open(state_path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                state = loaded
        except (OSError, ValueError):
            state = {}

    if state.get("last_pushed_refresh_key") == period_key:
        return {"success": True, "action": "already_refreshed", "mode": mode}

    last_sent = state.get("last_published") if isinstance(state.get("last_published"), dict) else {}
    already_published = {
        str(mid).strip().lower()
        for mid, pk in last_sent.items()
        if pk == _period_key_for_mix(str(mid).strip().lower(), now, cadence=mode)
    }
    effective_skip = already_published | {str(m).strip().lower() for m in (skip_mix_ids or ()) if str(m).strip()}
    out = refresh_pushed_mixes(now=now, skip_mix_ids=effective_skip)
    if out.get("success"):
        state["last_pushed_refresh_key"] = period_key
        for mid in out.get("refreshed_ids") or ():
            last_sent[mid] = _period_key_for_mix(mid, now, cadence=mode)
        if last_sent:
            state["last_published"] = last_sent
        atomic_write_json(state_path, state)
    return {**out, "action": "refreshed" if out.get("success") else "failed", "mode": mode}
