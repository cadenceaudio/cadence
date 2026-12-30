"""
src/pulse/retention.py
Rolling playlist retention management and push dispatching for Daily Pulse.
Pushes staged playlists to Plex and Navidrome and enforces rolling keep-window pruning.
"""
from __future__ import annotations

import json
import logging
import os
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)

import config
from core import playlist_classes, playlist_registry
from config import (
    AI_PLAYLIST_RETENTION_LIMIT,
    DAILY_PULSE_WINDOW,
    PENDING_PLAYLIST_JSON,
    get_config,
    reload_config,
)
import plex_client
import push_dispatch
from core import servers
from pulse import retention_jellyfin
from pulse._compat import resolve_hook
from pulse.adoption import record_active_playlist_id

PREFIX_CADENCE_EVERGREEN = "[Continuum]"
TITLE_CADENCE_CONTINUOUS = "[Continuum] - Flow"
PREFIX_CADENCE_DAILY = "[Continuum] - Daily • "
PREFIX_CADENCE_AI = "[Continuum AI]"
PREFIX_CADENCE_FIT = "[Continuum Fit]"

LEGACY_DAILY_PREFIXES = (
    "[Pulse Daily] - ",
    "[Pulse Daily]-",
    "[Pulse Daily]",
    "[Cadence Daily] - ",
    "[Cadence Daily]",
    "[Cadence] - Daily",
    "[Continuum] - Daily",
)
LEGACY_AI_PREFIXES = ("[Pulse AI]", "[Pulse Hevy]", "[Cadence Hevy]", "[Cadence AI]", "[Cadence Fit]")

def is_daily_pulse_title(title: str) -> bool:
    """Continuous or dated Daily playlist (owned by the Daily Cadence scheduler)."""
    return playlist_classes.is_daily_pulse(title)

def is_non_daily_ai_title(title: str) -> bool:
    """Managed playlist subject to the max-limit: Fit, AI, legacy AI and manual [Cadence] - pushes."""
    return playlist_classes.is_managed(title)

def prune_rolling_daily_playlists(
    keep_count: int = DAILY_PULSE_WINDOW,
    base_url: Optional[str] = None,
    token: Optional[str] = None,
) -> List[str]:
    """
    Fetches all [Cadence] / [Pulse Daily] playlists from Plex server, orders them by creation/updatedAt,
    and removes any exceeding the rolling keep_count (default: 5 days, or 1 for evergreen).
    """
    plex_c = resolve_hook("plex_client", plex_client)
    deleted_titles: List[str] = []
    try:
        playlists_res = plex_c.get_ai_playlists(base_url=base_url, token=token)
        if not playlists_res.get("success"):
            return deleted_titles

        pls = playlists_res.get("playlists", [])
        window = int(keep_count)
        to_remove = playlist_classes.rotation_victims(
            pls,
            lambda x: playlist_registry.kind_of("plex", x.get("rating_key"), x.get("title", "")),
            lambda x: (int(x.get("updated_at") or x.get("added_at") or 0), int(x.get("rating_key") or 0)),
            window,
            slot_of=lambda x: playlist_registry.continuous_slot_of("plex", x.get("rating_key"), x.get("title", "")),
        )
        if to_remove:
            for pl in to_remove:
                rk = pl.get("rating_key")
                title = pl.get("title")
                del_res = plex_c.delete_playlist(rk, base_url=base_url, token=token)
                if del_res.get("success"):
                    logger.info("Retention: Daily rotation deleted Plex playlist %s '%s'", rk, title)
                    deleted_titles.append(title)
    except Exception as e:
        print(f"Daily prune notice: {e}")
    return deleted_titles

def _execute_daily_pulse_push(
    title: str,
    base_url: Optional[str] = None,
    token: Optional[str] = None,
) -> Tuple[Optional[Dict[str, Any]], Optional[Dict[str, Any]], List[str]]:
    """
    Executes the push of the staged playlist to Plex and/or Navidrome
    and prunes older rolling daily playlists. Returns (push_result, pruned).
    """
    cfg_fn = resolve_hook("get_config", get_config)
    plex_c = resolve_hook("plex_client", plex_client)
    prune_fn = resolve_hook("prune_rolling_daily_playlists", prune_rolling_daily_playlists)

    reload_config()
    # Main + at most one other enabled server; PUSH_TO_* flags choose targets (falls back to main).
    active_source, targets = servers.push_plan(cfg_fn)
    push_to_plex, push_to_navidrome, push_to_jellyfin = (s in targets for s in servers.SERVERS)

    # Dated Dailies rotate by the configured window in every lifecycle model; Continuous is never rotated
    # (the prune functions only tidy extra copies of it), so evergreen no longer forces a window of 1.
    try:
        keep_window = int(cfg_fn("DAILY_PULSE_WINDOW", str(DAILY_PULSE_WINDOW)) or 5)
    except Exception:
        keep_window = DAILY_PULSE_WINDOW

    plex_result = None
    navidrome_result = None
    jellyfin_result = None
    pruned: List[str] = []

    staged_snapshot = None
    if os.path.exists(PENDING_PLAYLIST_JSON):
        try:
            with open(PENDING_PLAYLIST_JSON, "r", encoding="utf-8") as f:
                staged_snapshot = json.load(f)
        except Exception:
            staged_snapshot = None

    # Target 1: Plex Media Server
    if push_to_plex:
        try:
            existing = plex_c.get_ai_playlists(base_url=base_url, token=token)
            if existing.get("success"):
                for pl in existing.get("playlists", []):
                    pl_title = pl.get("title", "")
                    is_match = (pl_title == title)
                    if not is_match and is_daily_pulse_title(pl_title):
                        parts = title.split("•")
                        if len(parts) > 1:
                            target_day = parts[-1].strip()
                            if pl_title.endswith(f"• {target_day}") or pl_title.endswith(f" {target_day}"):
                                is_match = True
                        elif title in (PREFIX_CADENCE_EVERGREEN, TITLE_CADENCE_CONTINUOUS):
                            if pl_title in (PREFIX_CADENCE_EVERGREEN, TITLE_CADENCE_CONTINUOUS):
                                is_match = True
                    if is_match:
                        plex_c.delete_playlist(pl["rating_key"], base_url=base_url, token=token)
                        break
        except Exception:
            pass

        if hasattr(plex_c, "push_staged_playlist"):
            plex_result = plex_c.push_staged_playlist(base_url=base_url, token=token)
        elif staged_snapshot and staged_snapshot.get("tracks"):
            rks = push_dispatch.plex_rating_keys(staged_snapshot.get("tracks", []))
            plex_result = plex_c.create_audio_playlist(
                registry_meta={"source": "daily_pulse"},
                title=staged_snapshot.get("title", title),
                rating_keys=rks,
                summary=staged_snapshot.get("rationale", ""),
                base_url=base_url,
                token=token,
            )
        else:
            plex_result = {"success": False, "error": "No staged playlist available to push"}

        if plex_result and plex_result.get("success"):
            plex_pruned = prune_fn(keep_count=keep_window, base_url=base_url, token=token)
            pruned.extend(plex_pruned)

    # Target 2: Navidrome (Subsonic API)
    if push_to_navidrome:
        try:
            import navidrome_client
            if staged_snapshot and staged_snapshot.get("tracks"):
                navidrome_result = navidrome_client.push_playlist_to_navidrome(
                    registry_meta={"source": "daily_pulse"},
                    title=staged_snapshot.get("title", title),
                    tracks=staged_snapshot.get("tracks", []),
                    comment=staged_snapshot.get("rationale", ""),
                )
            else:
                navidrome_result = navidrome_client.push_staged_playlist_to_navidrome()

            if navidrome_result and navidrome_result.get("success"):
                nav_pruned = navidrome_client.prune_navidrome_daily_playlists(keep_count=keep_window)
                pruned.extend(nav_pruned)
        except Exception as e:
            navidrome_result = {"success": False, "error": f"Navidrome push failed: {str(e)}"}

    # Target 3: Jellyfin
    if push_to_jellyfin:
        jellyfin_result, jf_pruned = retention_jellyfin.push_daily(title, staged_snapshot, keep_window)
        pruned.extend(jf_pruned)

    # Consolidate primary push_result based on active configuration
    if active_source == "navidrome" and navidrome_result:
        push_result = navidrome_result
        if plex_result:
            push_result["plex_target"] = plex_result
    elif plex_result:
        push_result = plex_result
        if navidrome_result:
            push_result["navidrome_target"] = navidrome_result
    elif navidrome_result:
        push_result = navidrome_result
    elif jellyfin_result:
        push_result = jellyfin_result
    else:
        push_result = {"success": False, "error": "No publishing targets succeeded or are enabled."}
    if jellyfin_result and push_result is not jellyfin_result:
        push_result["jellyfin_target"] = jellyfin_result

    dests = []
    if push_to_plex and plex_result and plex_result.get("success"):
        dests.append("Plex")
    if push_to_navidrome and navidrome_result and navidrome_result.get("success"):
        dests.append("Navidrome")
    if push_to_jellyfin and jellyfin_result and jellyfin_result.get("success"):
        dests.append("Jellyfin")
    if not dests and push_result.get("success"):
        dests.append("Plex")

    push_result["destinations"] = dests
    push_result["destination_summary"] = " & ".join(dests)

    if push_result.get("success"):
        try:
            from pulse.history import record_daily_pulse_push
            snap = staged_snapshot or {}
            ctx = (snap.get("daily_context_summary") or {}).get("pulse_context") or snap.get("pulse_context") or {}
            tr = snap.get("tracks", [])
            from dj import archive_index
            from dj.playlist_archive import get_archive_dir
            pub_id = str(push_result.get("rating_key") or push_result.get("playlist_id") or push_result.get("id") or "")
            pub_gen_id = archive_index.resolve_mapped_generation(get_archive_dir(), pub_id) or ""
            record_daily_pulse_push(
                title=title, archetype=ctx.get("archetype") or snap.get("archetype", ""),
                track_count=len(tr), duration_ms=sum(int(t.get("duration_ms") or 0) for t in tr),
                destinations=dests, weather_summary=ctx.get("weather_summary", ""),
                readiness_summary=ctx.get("readiness_summary", ""), workout_summary=ctx.get("workout_summary", ""),
                playlist_id=pub_id, generation_id=pub_gen_id,
                summary=snap.get("rationale", ""), pulse_context=ctx or None, tracks=tr,
            )
            from dj.history import record_used_tracks
            record_used_tracks(tr)
            try:
                import play_ledger; play_ledger.record_cadence_push(tr, "daily_pulse", title)
            except Exception:
                pass
            from pulse.scheduler import load_daily_pulse_state, save_daily_pulse_state
            st = load_daily_pulse_state()
            record_active_playlist_id(st, title, pub_id)
            save_daily_pulse_state(st)
        except Exception:
            pass

        try:
            from dj.playlist_archive import archive_pushed_playlist
            arch_id = str(push_result.get("rating_key") or push_result.get("playlist_id") or push_result.get("id") or "")
            archive_pushed_playlist(
                playlist_id=arch_id,
                title=title,
                tracks=staged_snapshot.get("tracks", []) if staged_snapshot else [],
                summary=staged_snapshot.get("rationale", "") if staged_snapshot else "",
                model=staged_snapshot.get("model", "") if staged_snapshot else "",
                curation_provenance=staged_snapshot.get("curation_provenance") if staged_snapshot else None,
            )
        except Exception:
            pass

    return push_result, pruned


# Curator quality ranking: higher rank always wins over fallback models
MODEL_TIER_RANKS: Dict[str, int] = {
    "gemini-3.5-pro": 100,
    "gemini-2.5-pro": 95,
    "gpt-5": 100,
    "gpt-4o": 90,
    "gemini-3.5-flash": 80,
    "gemini-3.7-flash": 80,
    "gemini-3.8-flash": 80,
    "gemini-2.5-flash": 75,
    "gemini-3.5-flash-lite": 50,
    "gemini-2.5-flash-lite": 45,
    "gpt-4o-mini": 45,
    "local-heuristic": 10,
    "smart_local": 10,
}


def _score_pulse_entry(entry: Dict[str, Any]) -> Tuple[int, int, float]:
    """
    Scores a history entry to deterministically select the superior Daily Pulse.
    Returns (model_tier_rank, track_count, -pushed_epoch).
    For example:
      - Entry 1 (gemini-3.5-flash, 43 tracks, 13:02:07) -> (80, 43, -ts1) [WINNER]
      - Entry 2 (gemini-3.5-flash-lite, 40 tracks, 13:02:47) -> (50, 40, -ts2) [PRUNED]
    """
    curator = str(entry.get("curator") or "").strip().lower()
    summary = str(entry.get("summary") or "")
    if not curator and "• Curator: " in summary:
        try:
            curator = summary.split("• Curator: ")[1].split("\n")[0].strip().lower()
        except Exception:
            pass

    tier_rank = MODEL_TIER_RANKS.get(curator, 30)
    if "flash-lite" in curator and curator not in MODEL_TIER_RANKS:
        tier_rank = 50
    elif "flash" in curator and curator not in MODEL_TIER_RANKS:
        tier_rank = 80

    track_count = int(entry.get("track_count") or len(entry.get("tracks", [])) or 0)

    pushed_epoch = float(entry.get("pushed_epoch") or 0.0)
    if not pushed_epoch:
        for t_key in ("timestamp", "pushed_at"):
            raw_ts = entry.get(t_key)
            if raw_ts:
                try:
                    dt = datetime.fromisoformat(str(raw_ts).replace("Z", "+00:00"))
                    pushed_epoch = dt.timestamp()
                    break
                except Exception:
                    pass

    return (tier_rank, track_count, -pushed_epoch)


def _extract_entry_date_bucket(entry: Dict[str, Any]) -> Optional[str]:
    """Extracts a canonical YYYY-MM-DD date key for grouping same-day automated pulses."""
    for key in ("date", "completed_date"):
        if entry.get(key):
            return str(entry[key])[:10]
    for key in ("timestamp", "pushed_at"):
        val = str(entry.get(key) or "")
        if val and len(val) >= 10 and val[:4].isdigit():
            return playlist_classes.local_date(val) or val[:10]
    entry_id = str(entry.get("id") or "")
    match = re.match(r"^pulse_(\d{4})(\d{2})(\d{2})_", entry_id)
    if match:
        return f"{match.group(1)}-{match.group(2)}-{match.group(3)}"
    return None


def reconcile_duplicate_daily_pulses(
    history_file_path: Optional[str] = None,
    state_file_path: Optional[str] = None,
    plex_delete_fn: Optional[Callable[[Any], bool]] = None,
    navidrome_delete_fn: Optional[Callable[[Dict[str, Any]], bool]] = None,
    jellyfin_delete_fn: Optional[Callable[[Dict[str, Any]], bool]] = None,
) -> Dict[str, Any]:
    """
    Scans daily_pulse_history.json for duplicate [Pulse Daily] pushes on the same date,
    retains the highest-scoring entry (e.g. gemini-3.5-flash with 43 tracks),
    deletes the inferior duplicate(s) from Plex and Navidrome (e.g. playlist_id 64233),
    and updates daily_pulse_history.json and daily_pulse_state.json atomically.
    """
    from pulse.history import DAILY_PULSE_HISTORY_FILE
    from pulse.scheduler import atomic_write_json, read_state_safe
    from config import DAILY_PULSE_STATE_JSON

    hist_file = Path(history_file_path) if history_file_path else DAILY_PULSE_HISTORY_FILE
    if not hist_file.exists():
        return {"reconciled": 0, "pruned_ids": [], "pruned_playlist_ids": []}

    try:
        with open(hist_file, "r", encoding="utf-8") as f:
            history: List[Dict[str, Any]] = json.load(f)
    except Exception as exc:
        logger.error("Failed reading daily pulse history for reconciliation: %s", exc)
        return {"reconciled": 0, "pruned_ids": [], "pruned_playlist_ids": []}

    if not isinstance(history, list) or len(history) < 2:
        return {"reconciled": 0, "pruned_ids": [], "pruned_playlist_ids": []}

    # Group entries by date
    grouped_by_date: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
    for entry in history:
        title = str(entry.get("title") or "")
        if not playlist_classes.is_dated_daily(title):  # Continuous is replaced in place, never "a duplicate"
            continue
        if entry.get("pruned"):
            continue
        date_bucket = _extract_entry_date_bucket(entry)
        if date_bucket:
            grouped_by_date[date_bucket].append(entry)

    pruned_entry_ids: List[str] = []
    pruned_playlist_ids: List[Any] = []
    winners_by_date: Dict[str, Dict[str, Any]] = {}

    for date_bucket, candidates in grouped_by_date.items():
        if len(candidates) <= 1:
            continue

        # Sort descending by score: highest tier model, highest track count, earliest timestamp
        ranked = sorted(candidates, key=_score_pulse_entry, reverse=True)
        winner = ranked[0]
        losers = ranked[1:]
        winners_by_date[date_bucket] = winner

        logger.info(
            "Duplicate Daily Pulse detected for %s: keeping %s (score=%s, playlist_id=%s)",
            date_bucket,
            winner.get("id"),
            _score_pulse_entry(winner),
            winner.get("playlist_id"),
        )

        for loser in losers:
            loser_id = loser.get("id")
            plex_pid = loser.get("playlist_id")
            logger.warning(
                "Pruning duplicate Daily Pulse %s (score=%s, playlist_id=%s)",
                loser_id,
                _score_pulse_entry(loser),
                plex_pid,
            )

            # 1. Remove from Plex
            loser_dests = [str(d).lower() for d in (loser.get("destinations") or [])]
            if plex_pid is not None and (plex_delete_fn is not None or (servers.is_enabled("plex") and (not loser_dests or "plex" in loser_dests))):
                if plex_delete_fn is not None:
                    try:
                        plex_delete_fn(plex_pid)
                    except Exception as exc:
                        logger.error("Failed deleting duplicate Plex playlist %s: %s", plex_pid, exc)
                else:
                    try:
                        plex_client.delete_playlist(str(plex_pid))
                    except Exception as exc:
                        logger.error("Failed deleting duplicate Plex playlist %s: %s", plex_pid, exc)

            # 2. Remove from Navidrome (never delete the winner's shared-title playlist)
            winner_title_low = str(winner.get("title") or "").strip().lower()
            if navidrome_delete_fn is not None:
                try:
                    navidrome_delete_fn(loser)
                except Exception as exc:
                    logger.error("Failed deleting duplicate Navidrome playlist for %s: %s", loser_id, exc)
            else:
                try:
                    import navidrome_client
                    loser_title = str(loser.get("title") or "").strip().lower()
                    if loser_title and loser_title != winner_title_low:
                        nd_res = navidrome_client.get_navidrome_playlists()
                        for pl in (nd_res.get("playlists", []) if nd_res.get("success") else []):
                            if pl.get("name", "").strip().lower() == loser_title:
                                if int(pl.get("songCount", 0) or 0) == int(loser.get("track_count", 0) or 0):
                                    navidrome_client.delete_navidrome_playlist(pl.get("id"))
                                    break
                except Exception as exc:
                    logger.error("Failed deleting Navidrome duplicate: %s", exc)

            # 3. Remove from Jellyfin (never delete the winner's shared-title playlist)
            if jellyfin_delete_fn is not None:
                try:
                    jellyfin_delete_fn(loser)
                except Exception as exc:
                    logger.error("Failed deleting duplicate Jellyfin playlist for %s: %s", loser_id, exc)
            elif servers.is_enabled("jellyfin") and str(loser.get("title") or "").strip().lower() != winner_title_low:
                retention_jellyfin.delete_duplicate_daily(loser.get("title", ""), loser.get("track_count", 0), False)

            pruned_entry_ids.append(str(loser_id))
            if plex_pid:
                pruned_playlist_ids.append(str(plex_pid))

    if not pruned_entry_ids:
        return {"reconciled": 0, "pruned_ids": [], "pruned_playlist_ids": []}

    # Filter out pruned entries and write audit log + cleaned history atomically
    pruned_set = set(pruned_entry_ids)
    cleaned_history = [e for e in history if str(e.get("id")) not in pruned_set]
    pruned_records = [e for e in history if str(e.get("id")) in pruned_set]

    audit_path = hist_file.parent / "daily_pulse_pruned_audit.json"
    existing_audit: List[Dict[str, Any]] = []
    if audit_path.exists():
        try:
            with open(audit_path, "r", encoding="utf-8") as f:
                existing_audit = json.load(f)
        except Exception:
            existing_audit = []
    existing_audit.extend(pruned_records)
    atomic_write_json(audit_path, existing_audit)
    atomic_write_json(hist_file, cleaned_history)

    # Align daily_pulse_state.json if it pointed to the pruned entry
    st_file = Path(state_file_path) if state_file_path else Path(DAILY_PULSE_STATE_JSON)
    if st_file.exists():
        st = read_state_safe(st_file)
        if winners_by_date:
            latest_winner = max(winners_by_date.values(), key=lambda w: str(w.get("timestamp") or w.get("pushed_at") or ""))
            st["last_completed_title"] = latest_winner.get("title", st.get("last_completed_title"))
            raw_ts = str(latest_winner.get("timestamp") or latest_winner.get("pushed_at") or "")
            try:
                parsed_ts = datetime.fromisoformat(raw_ts.replace("Z", "+00:00"))
                if parsed_ts.tzinfo is not None:
                    parsed_ts = parsed_ts.astimezone().replace(tzinfo=None)
                st["last_completed_at"] = parsed_ts.isoformat(timespec="seconds")
            except Exception:
                st["last_completed_at"] = raw_ts or st.get("last_completed_at")
            atomic_write_json(st_file, st)

    return {
        "reconciled": len(pruned_entry_ids),
        "pruned_ids": pruned_entry_ids,
        "pruned_playlist_ids": pruned_playlist_ids,
    }


def prune_non_daily_ai_playlists(
    limit: Optional[int] = None,
    base_url: Optional[str] = None,
    token: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Rolling retention for non-daily AI-curated playlists ([Pulse AI] and [Pulse Hevy]).
    Keeps the newest `limit` playlists (default: 20) and prunes older ones across
    active destinations (Plex, Navidrome). Daily Pulse playlists ([Pulse Daily])
    are strictly isolated and never pruned by this routine.
    """
    cfg_fn = resolve_hook("get_config", get_config)
    retention_cap = limit if limit is not None else int(cfg_fn("AI_PLAYLIST_RETENTION_LIMIT", str(AI_PLAYLIST_RETENTION_LIMIT)) or 20)
    if retention_cap <= 0:
        return {"success": True, "enabled": False, "message": "Non-daily AI playlist retention is disabled (unlimited).", "deleted_count": 0}

    deleted_items: List[Dict[str, str]] = []

    enabled = servers.enabled_servers(cfg_fn)
    enable_plex, enable_nav = "plex" in enabled, "navidrome" in enabled

    # 1. Prune on Plex
    if enable_plex:
        try:
            plex_c = resolve_hook("plex_client", plex_client)
            res = plex_c.get_ai_playlists(base_url=base_url, token=token)
            if res.get("success"):
                ai_pls = []
                for pl in res.get("playlists", []):
                    if playlist_registry.kind_of("plex", pl.get("rating_key"), pl.get("title", "")) == "managed":
                        ai_pls.append(pl)

                if len(ai_pls) > retention_cap:
                    # Sort by updated_at (then rating_key) ascending -> oldest untouched first
                    ai_pls.sort(key=lambda x: (int(x.get("updated_at") or x.get("added_at") or 0), int(x.get("rating_key") or 0)))
                    to_remove = ai_pls[: len(ai_pls) - retention_cap]
                    for pl in to_remove:
                        rk = pl.get("rating_key")
                        t_name = pl.get("title")
                        del_res = plex_c.delete_playlist(rk, base_url=base_url, token=token)
                        if del_res.get("success"):
                            logger.info("Retention: max-limit deleted Plex playlist %s \'%s\'", rk, t_name)
                            deleted_items.append({"title": t_name, "server": "plex", "id": str(rk)})
        except Exception as e:
            logger.warning(f"Failed to prune Plex non-daily AI playlists: {e}")

    # 2. Prune on Navidrome
    if enable_nav:
        try:
            import navidrome_client
            nav_res = navidrome_client.get_navidrome_playlists()
            if nav_res.get("success"):
                ai_nav = []
                for pl in nav_res.get("playlists", []):
                    if playlist_registry.kind_of("navidrome", pl.get("id"), pl.get("name", "")) == "managed":
                        ai_nav.append(pl)

                if len(ai_nav) > retention_cap:
                    # Sort by changed timestamp (then created) ascending
                    ai_nav.sort(key=lambda x: str(x.get("changed") or x.get("created") or ""))
                    to_remove = ai_nav[: len(ai_nav) - retention_cap]
                    for pl in to_remove:
                        pid = pl.get("id")
                        t_name = pl.get("name")
                        del_res = navidrome_client.delete_navidrome_playlist(pid)
                        if del_res.get("success"):
                            deleted_items.append({"title": t_name, "server": "navidrome", "id": str(pid)})
        except Exception as e:
            logger.warning(f"Failed to prune Navidrome non-daily AI playlists: {e}")

    if "jellyfin" in enabled:
        deleted_items.extend(retention_jellyfin.prune_non_daily(retention_cap))

    return {
        "success": True,
        "enabled": True,
        "limit": retention_cap,
        "deleted_count": len(deleted_items),
        "deleted_playlists": deleted_items,
    }


def clean_all_daily_playlists(
    keep_current: bool = False,
    base_url: Optional[str] = None,
    token: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Cleans up old or legacy daily/continuous playlists across Plex and Navidrome.
    Never touches non-daily AI ([Cadence AI]) or workout ([Cadence Fit]) playlists.
    If keep_current is True, preserves the active playlist matching the current CADENCE_LIFECYCLE_MODEL
    (either '[Cadence] - Continuous' or today's '[Cadence] - Daily • <Day>').
    """
    cfg_fn = resolve_hook("get_config", get_config)
    reload_config()

    lifecycle_model = (cfg_fn("CADENCE_LIFECYCLE_MODEL", "evergreen") or "evergreen").strip().lower()
    today_day = datetime.now().strftime("%A")
    active_targets = playlist_classes.active_daily_titles(lifecycle_model, today_day)
    active_lower = {t.lower() for t in active_targets}

    def _should_delete(title: str) -> bool:
        t = (title or "").strip()
        if not is_daily_pulse_title(t) or is_non_daily_ai_title(t):
            return False
        if keep_current and t.lower() in active_lower:
            return False
        return True

    deleted_items: List[Dict[str, str]] = []
    enabled = servers.enabled_servers(cfg_fn)
    enable_plex, enable_nav = "plex" in enabled, "navidrome" in enabled

    # 1. Clean on Plex
    if enable_plex:
        try:
            plex_c = resolve_hook("plex_client", plex_client)
            res = plex_c.get_ai_playlists(base_url=base_url, token=token)
            if res.get("success"):
                for pl in res.get("playlists", []):
                    t_name = pl.get("title", "")
                    if _should_delete(t_name):
                        rk = pl.get("rating_key")
                        del_res = plex_c.delete_playlist(rk, base_url=base_url, token=token)
                        if del_res.get("success"):
                            deleted_items.append({"title": t_name, "server": "plex", "id": str(rk)})
        except Exception as e:
            logger.warning(f"Failed cleaning Plex daily playlists: {e}")

    # 2. Clean on Navidrome
    if enable_nav:
        try:
            import navidrome_client
            nav_res = navidrome_client.get_navidrome_playlists()
            if nav_res.get("success"):
                for pl in nav_res.get("playlists", []):
                    t_name = pl.get("name", "")
                    if _should_delete(t_name):
                        pid = pl.get("id")
                        del_res = navidrome_client.delete_navidrome_playlist(pid)
                        if del_res.get("success"):
                            deleted_items.append({"title": t_name, "server": "navidrome", "id": str(pid)})
        except Exception as e:
            logger.warning(f"Failed cleaning Navidrome daily playlists: {e}")

    if "jellyfin" in enabled:
        deleted_items.extend(retention_jellyfin.clean_daily(_should_delete))

    return {
        "ok": True,
        "success": True,
        "keep_current": keep_current,
        "preserved_title": ", ".join(active_targets) if keep_current else None,
        "deleted_count": len(deleted_items),
        "deleted_playlists": deleted_items,
    }
