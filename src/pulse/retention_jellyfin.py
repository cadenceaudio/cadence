"""Jellyfin counterparts of the Daily Pulse push and retention routines (split out of retention.py)."""
from typing import Any, Callable, Dict, List, Optional, Tuple

import jellyfin_playlists as jp
import logger as central_logger
from core import playlist_registry

logger = central_logger.get_logger("retention_jellyfin", category="JELLYFIN")


def push_daily(title: str, staged: Optional[Dict[str, Any]], keep_window: int) -> Tuple[Dict[str, Any], List[str]]:
    """Pushes the staged Daily Pulse to Jellyfin and rotates old dailies. Returns (result, pruned_titles)."""
    try:
        if staged and staged.get("tracks"):
            result = jp.push_playlist_to_jellyfin(
                registry_meta={"source": "daily_pulse"}, title=staged.get("title", title),
                tracks=staged["tracks"], comment=staged.get("rationale", ""),
            )
        else:
            result = jp.push_staged_playlist_to_jellyfin()
        pruned = jp.prune_jellyfin_daily_playlists(keep_count=keep_window) if result.get("success") else []
        return result, pruned
    except Exception as exc:
        return {"success": False, "error": f"Jellyfin push failed: {exc}"}, []


def prune_non_daily(retention_cap: int) -> List[Dict[str, str]]:
    """Keeps the newest ``retention_cap`` managed playlists, deleting older ones."""
    deleted: List[Dict[str, str]] = []
    try:
        res = jp.get_jellyfin_playlists()
        if not res.get("success"):
            return deleted
        managed = [p for p in res["playlists"] if playlist_registry.kind_of("jellyfin", p.get("Id"), p.get("Name", "")) == "managed"]
        managed.sort(key=lambda x: str(x.get("DateLastSaved") or x.get("DateCreated") or ""))
        for pl in managed[: max(0, len(managed) - retention_cap)]:
            if jp.delete_jellyfin_playlist(pl["Id"]).get("success"):
                deleted.append({"title": pl.get("Name", ""), "server": "jellyfin", "id": str(pl["Id"])})
    except Exception as exc:
        logger.warning(f"Failed to prune Jellyfin non-daily AI playlists: {exc}")
    return deleted


def adopt_if_done(st, now, scheduled_dt, today_str, cfg_fn, save_state_fn, get_status_fn):
    """If today's Daily Pulse already exists on Jellyfin, record it in ``st`` and return the
    "already_completed" result; otherwise None. Mirrors the Plex/Navidrome checks in the scheduler."""
    from core import playlist_classes, servers
    from pulse.adoption import adopted_phases, jellyfin_adoptable, jellyfin_changed_at, record_active_playlist_id
    from pulse.retention import is_daily_pulse_title
    try:
        if not servers.is_enabled("jellyfin", cfg_fn):
            return None
        day = now.strftime("%A").lower()
        res = jp.get_jellyfin_playlists()
        matches = []
        for pl in (res.get("playlists", []) if res.get("success") else []):
            name = pl.get("Name", "")
            if not (is_daily_pulse_title(name) and (playlist_classes.is_continuous(name) or day in name.lower())):
                continue
            if jellyfin_adoptable(pl, today_str, now, scheduled_dt):
                matches.append((jellyfin_changed_at(pl) or now, pl, name))
        if matches:
            matches.sort(key=lambda item: item[0])
            phases = []
            for at, pl, name in matches:
                for p in adopted_phases(at):
                    if p not in phases:
                        phases.append(p)
                slot = playlist_classes.continuous_slot(name)
                if slot in ("morning", "afternoon", "evening") and slot not in phases:
                    phases.append(slot)
                record_active_playlist_id(st, name, pl.get("Id"), phase=slot)
            latest_at, _, latest_name = matches[-1]
            st.update(last_completed_date=today_str, last_completed_title=latest_name,
                      last_completed_at=latest_at.isoformat(timespec="seconds"), last_status="pushed",
                      phases_completed=phases)
            save_state_fn(st)
            return {"success": True, "action": "already_completed", "status": get_status_fn(now=now)}
    except Exception as exc:
        logger.warning(f"Jellyfin daily adoption check failed: {exc}")
    return None


def delete_duplicate_daily(loser_title: str, loser_tracks: int, multiple_candidates: bool) -> bool:
    """Deletes the Jellyfin copy of a duplicate Daily Pulse (same title; track-count guard like Navidrome)."""
    try:
        res = jp.get_jellyfin_playlists()
        for pl in (res.get("playlists", []) if res.get("success") else []):
            if (pl.get("Name") or "").strip().lower() == (loser_title or "").strip().lower():
                if int(pl.get("ChildCount") or 0) == int(loser_tracks or 0) or multiple_candidates:
                    return bool(jp.delete_jellyfin_playlist(pl["Id"]).get("success"))
    except Exception as exc:
        logger.error(f"Failed deleting Jellyfin duplicate: {exc}")
    return False


def clean_daily(should_delete: Callable[[str], bool]) -> List[Dict[str, str]]:
    deleted: List[Dict[str, str]] = []
    try:
        res = jp.get_jellyfin_playlists()
        for pl in (res.get("playlists", []) if res.get("success") else []):
            name = pl.get("Name", "")
            if should_delete(name) and jp.delete_jellyfin_playlist(pl["Id"]).get("success"):
                deleted.append({"title": name, "server": "jellyfin", "id": str(pl["Id"])})
    except Exception as exc:
        logger.warning(f"Failed cleaning Jellyfin daily playlists: {exc}")
    return deleted
