"""Publish one Cadence Pick as a single playlist. It always replaces the previous Picks playlist."""
from datetime import datetime
import re
from typing import Any, Dict, Optional

import config
import genre_picks
from core import playlist_classes, playlist_registry, servers
from dj import flow_order, local_liner_notes
import jellyfin_playlists
import navidrome_client
import plex_client
import wearable_sync
from genre_picks_tracks import build_track_list, recent_publish_penalties, record_published_pick
from push_dispatch import push_to_server

PICKS_PREFIX = "[Continuum] - Picks"  # every Picks playlist starts with this; only one exists per server
SERVERS = ("plex", "navidrome", "jellyfin")


def picks_title(genre: str) -> str:
    return f"{PICKS_PREFIX}{playlist_classes.LEAF_INNER_SEP}{playlist_classes.sanitize_segment(genre)}"


def _listing(server: str, strict: bool = False):
    """(id, title, server_ts) of every playlist on `server`, plus the delete function."""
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


def existing_picks(server: str) -> list:
    """Picks playlists currently on `server`: [{"id", "title", "genre", "pushed_at"?}]."""
    try:
        items, _ = _listing(server)
    except Exception:
        return []
    out = []
    for item in items:
        pid, title = item[0], item[1]
        raw_ts = item[2] if len(item) > 2 else 0
        if pid not in (None, "") and playlist_classes.is_cadence_pick(str(title)):
            parts = re.split(r"[\u00b7\u2022]", str(title), maxsplit=1)
            genre = parts[1].strip() if len(parts) > 1 else ""
            entry: Dict[str, Any] = {"id": str(pid), "title": str(title), "genre": genre}
            ts = playlist_registry.last_pushed_at(server, pid, raw_ts)
            if ts > 0:
                entry["pushed_at"] = ts
            out.append(entry)
    return out


def picks_status() -> Dict[str, Any]:
    """Where a Picks playlist already lives, for each enabled server (at most two are used)."""
    active = [sv for sv in SERVERS if servers.is_enabled(sv)][:2]
    return {"success": True, "servers": {sv: existing_picks(sv) for sv in active}}


def remove_picks(server: str, genre: Optional[str] = None) -> Dict[str, Any]:
    """Delete Picks playlists on `server` (all Picks by default, or only `genre` when given)."""
    if server not in SERVERS:
        return {"success": False, "error": "Unknown server"}
    clean_genre = (genre or "").strip()
    if not clean_genre:
        return {"success": True, "removed": prune_picks(server, None, 0), "server": server}
    try:
        items, delete = _listing(server, strict=True)
    except Exception as exc:
        return {"success": False, "error": str(exc)}
    wanted = {
        clean_genre.lower(),
        playlist_classes.sanitize_segment(clean_genre).strip().lower(),
    }
    removed = 0
    errors = []
    for item in items:
        pid, title = item[0], item[1]
        if pid in (None, "") or not playlist_classes.is_cadence_pick(str(title)):
            continue
        parts = re.split(r"[\u00b7\u2022]", str(title), maxsplit=1)
        entry_genre = parts[1].strip().lower() if len(parts) > 1 else ""
        if entry_genre in wanted:
            try:
                res = delete(pid)
                if isinstance(res, dict) and not res.get("success", True):
                    errors.append(str(res.get("error") or f"Failed to delete playlist on {server}"))
                    continue
                playlist_registry.forget(server, str(pid))
                removed += 1
            except Exception as exc:
                errors.append(str(exc))
    if errors:
        return {"success": False, "error": errors[0], "removed": removed, "server": server, "genre": clean_genre}
    return {"success": True, "removed": removed, "server": server, "genre": clean_genre}


def prune_picks(server: str, keep_id: Any, keep: int) -> int:
    """Delete the oldest Picks playlists so at most `keep` remain, never touching `keep_id` (the one just sent).
    Returns how many were removed."""
    try:
        items, delete = _listing(server)
    except Exception:
        return 0
    others = [(item[0], item[1]) for item in items
              if item[0] not in (None, "") and str(item[0]) != str(keep_id)
              and str(item[1]).strip().lower().startswith(PICKS_PREFIX.lower())]
    # Oldest first, by the registry's creation time; playlists it never saw count as oldest.
    others.sort(key=lambda it: (playlist_registry.lookup(server, it[0]) or {}).get("created_at", 0))
    room = max(0, keep - (1 if keep_id not in (None, "") else 0))
    victims = others[:max(0, len(others) - room)]
    removed = 0
    for pid, _ in victims:
        try:
            delete(pid)
            removed += 1
        except Exception:
            pass
    return removed


def active_servers() -> list:
    """Enabled servers (at most two), same rule `picks_status` uses."""
    return [sv for sv in SERVERS if servers.is_enabled(sv)][:2]


def today_top_genre(count: int = 7, now: Optional[datetime] = None) -> Optional[str]:
    """Genre of today's #1 rotating Cadence Pick (prefers the top unpinned pick so pinned favorites
    don't freeze daily rotation; falls back to picks[0] if every returned pick is pinned)."""
    picks = genre_picks.build_picks(count=count, now=now or datetime.now()).get("picks") or []
    if not picks:
        return None
    unpinned = next(
        (p["genre"] for p in picks if str(p.get("reason") or "").strip().lower() != "pinned"),
        None,
    )
    return unpinned or picks[0]["genre"]


def publish_today(targets: Optional[list] = None, now: Optional[datetime] = None) -> Dict[str, Any]:
    """Publishes today's #1 Cadence Pick to every target server (every active server, by default)."""
    now = now or datetime.now()
    targets = targets if targets is not None else active_servers()
    genre = today_top_genre(now=now)
    if not genre:
        return {"success": False, "error": "No Cadence Picks available"}
    if not targets:
        return {"success": False, "error": "No active music server configured", "genre": genre}
    results = {t: publish_pick(genre, t, now=now) for t in targets}
    sent_to = [t for t, r in results.items() if r.get("success")]
    return {"success": bool(sent_to), "genre": genre, "sent_to": sent_to, "results": results}


AUTOPUBLISH_STATE_KEY = "last_auto_published_date"
AUTOPUBLISH_GENRE_KEY = "last_auto_published_genre"
REFRESH_PUSHED_STATE_KEY = "last_pushed_refresh_key"


def _before_morning_schedule(now: datetime) -> bool:
    return playlist_classes.is_before_schedule_time(now, config.get_config("DAILY_PULSE_TIME", "07:00"))


def check_and_run_auto_publish(now: Optional[datetime] = None) -> Dict[str, Any]:
    """Once a day (at or after DAILY_PULSE_TIME), only when `ENABLE_PICKS_AUTOPUBLISH` is on:
    publish today's #1 pick to every active server."""
    if config.get_config("ENABLE_PICKS_AUTOPUBLISH", "false").lower() not in ("true", "1", "yes"):
        return {"success": True, "action": "disabled"}
    now = now or datetime.now()
    if _before_morning_schedule(now):
        return {"success": True, "action": "before_schedule_time"}
    today_key = now.strftime("%Y-%m-%d")
    state = genre_picks.load_state()
    if state.get(AUTOPUBLISH_STATE_KEY) == today_key:
        return {"success": True, "action": "already_published_today"}
    try:
        wearable_sync.ensure_fresh_wearables(force=True, include_hevy=True)
    except Exception:
        pass
    out = publish_today(now=now)
    if out.get("success"):
        state = genre_picks.load_state()
        state[AUTOPUBLISH_STATE_KEY] = today_key
        if out.get("genre"):
            state[AUTOPUBLISH_GENRE_KEY] = out["genre"]
        genre_picks.save_state(state)
    return {**out, "action": "published" if out.get("success") else "failed"}


def _genre_matches(candidate: str, wanted_genre: str) -> bool:
    clean = (wanted_genre or "").strip()
    if not clean:
        return True
    norm = (candidate or "").replace("\u2011", "-").strip().lower()
    targets = {
        clean.replace("\u2011", "-").lower(),
        playlist_classes.sanitize_segment(clean).replace("\u2011", "-").strip().lower(),
    }
    return norm in targets


def refresh_pushed_picks(
    targets: Optional[list] = None,
    genre: Optional[str] = None,
    now: Optional[datetime] = None,
    skip_genres: Optional[list] = None,
) -> Dict[str, Any]:
    """Re-generates and updates in place pushed `[Cadence] - Picks · <Genre>` playlists (optionally filtered to one genre)."""
    now = now or datetime.now()
    targets = targets if targets is not None else active_servers()
    if not targets:
        return {"success": False, "error": "No active music server configured", "refreshed": 0}
    skip_list = [str(g).strip() for g in (skip_genres or ()) if str(g).strip()]
    refreshed = 0
    results: Dict[str, Any] = {}
    for sv in targets:
        entries = existing_picks(sv)
        sv_out = []
        for entry in entries:
            entry_genre = (entry.get("genre") or "").strip()
            if not entry_genre or (genre and not _genre_matches(entry_genre, genre)):
                continue
            if any(_genre_matches(entry_genre, sg) for sg in skip_list):
                continue
            r = publish_pick(entry_genre, sv, now=now, prune=False)
            sv_out.append({"genre": entry_genre, "success": bool(r.get("success")), "error": r.get("error")})
            if r.get("success"):
                refreshed += 1
        results[sv] = sv_out
    return {"success": True, "refreshed": refreshed, "results": results}


def check_and_run_auto_refresh_pushed(
    now: Optional[datetime] = None,
    skip_genres: Optional[list] = None,
) -> Dict[str, Any]:
    """Refreshes existing pushed Picks playlists on a `weekly` or `daily` cadence when `PICKS_REFRESH_PUSHED` is enabled."""
    mode = str(config.get_config("PICKS_REFRESH_PUSHED", "off") or "off").strip().lower()
    if mode not in ("weekly", "daily"):
        return {"success": True, "action": "disabled"}
    now = now or datetime.now()
    if _before_morning_schedule(now):
        return {"success": True, "action": "before_schedule_time", "mode": mode}
    period_key = now.strftime("%G-W%V") if mode == "weekly" else now.strftime("%Y-%m-%d")
    today_key = now.strftime("%Y-%m-%d")
    state = genre_picks.load_state()
    if state.get(REFRESH_PUSHED_STATE_KEY) == period_key:
        return {"success": True, "action": "already_refreshed", "mode": mode}
    effective_skip = [str(g).strip() for g in (skip_genres or ()) if str(g).strip()]
    if state.get(AUTOPUBLISH_STATE_KEY) == today_key and state.get(AUTOPUBLISH_GENRE_KEY):
        effective_skip.append(str(state[AUTOPUBLISH_GENRE_KEY]))
    out = refresh_pushed_picks(now=now, skip_genres=effective_skip or None)
    if out.get("success"):
        state = genre_picks.load_state()
        state[REFRESH_PUSHED_STATE_KEY] = period_key
        genre_picks.save_state(state)
    return {**out, "action": "refreshed" if out.get("success") else "failed", "mode": mode}


def publish_pick(genre: str, server: str, db_path: Optional[str] = None,
                 now: Optional[datetime] = None, prune: bool = True) -> Dict[str, Any]:
    if server not in SERVERS:
        return {"success": False, "error": "Unknown server"}
    now = now or datetime.now()
    rows = genre_picks.load_rows(db_path) if db_path else genre_picks.load_rows()
    groups = genre_picks.group_by_genre(rows)
    tracks = groups.get(genre)
    if not tracks or not genre_picks._eligible(genre, tracks, genre_picks.track_cap()):
        return {"success": False, "error": f"'{genre}' is not an available pick"}
    state = genre_picks.load_state()
    recent_artists, recent_keys = recent_publish_penalties(state, now.timestamp())
    chosen = build_track_list(
        tracks, now.strftime("%G-%V"), cap=genre_picks.track_cap(), genre=genre,
        penalized_artists=recent_artists or None, recent_track_keys=recent_keys or None,
    )
    if not chosen:
        return {"success": False, "error": "No tracks to send"}
    try:
        chosen = flow_order.reorder_for_flow(list(chosen))
    except Exception:
        pass
    base_rationale = f"Cadence Picks: {genre}. {len(chosen)} tracks chosen from your library on {now:%b %d}."
    payload = {
        "title": picks_title(genre),
        "tracks": chosen,
        "rationale": local_liner_notes.enrich_rationale(base_rationale, chosen, context_label=f"Cadence Picks: {genre}"),
    }
    out = push_to_server(server, payload, source="cadence_picks")
    out.setdefault("genre", genre)
    if out.get("success"):
        record_published_pick(state, genre, chosen, now.timestamp())
        genre_picks.save_state(state)
    if out.get("success") and prune:  # only after the new one exists, so a failed send never leaves you with none
        out["replaced"] = prune_picks(server, out.get("rating_key") or out.get("playlist_id") or out.get("id"),
                                      genre_picks.keep_count())
    return out
