"""
src/ratings_sync.py
Bidirectional Fill-Missing Song Ratings Synchronization between Plex and Navidrome.

Design Principles:
1. Native REST APIs only: Uses Subsonic /rest/setRating and /rest/star for Navidrome,
   and /:/rate for Plex. Zero direct SQLite manipulation over network shares.
2. Fill-Missing / No Conflicts:
   - If rated in Plex and missing/unrated in Navidrome -> Push to Navidrome (1-5 stars).
   - If rated in Navidrome and missing/unrated in Plex -> Push to Plex (2.0-10.0 scale).
   - If rated in BOTH -> Leave them untouched. Never clobbers or overwrites existing ratings.
3. Resilience & Guardrails:
   - Setup toggle: ENABLE_RATINGS_SYNC (can be enabled/disabled via CLI or setup wizard).
   - Backend availability checks: If either backend is disabled, unconfigured, or offline,
     exits gracefully with an informative message without raising an unhandled exception.
   - Per-request exception guards: Transient errors on individual tracks are logged and
     do not abort the entire sync process.
"""
from __future__ import annotations

import concurrent.futures
import json
import logging
import os
import threading
import time
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

import config
from core.atomic_io import atomic_write_json
from core import ratings
from config import APP_SUPPORT_CACHE_DIR, get_config, set_env_variable
import logger as central_logger
import navidrome_client
import plex_client
import ratings_merge
import ratings_sync_plan

logger = central_logger.get_logger("ratings_sync", category="SYNC")

RATINGS_SYNC_STATE_FILE = os.path.join(APP_SUPPORT_CACHE_DIR, "ratings_sync_state.json")


def is_ratings_sync_enabled() -> bool:
    """Returns True if the bidirectional ratings sync feature is enabled."""
    return get_config("ENABLE_RATINGS_SYNC", "true").lower() in ("true", "1", "yes")


def set_ratings_sync_enabled(enabled: bool) -> bool:
    """Persists the toggle state for bidirectional ratings sync in credentials.env."""
    val = "true" if enabled else "false"
    set_env_variable("ENABLE_RATINGS_SYNC", val)
    logger.info(f"ENABLE_RATINGS_SYNC set to {val}")
    return enabled


def check_sync_readiness() -> Tuple[bool, str, Dict[str, Any]]:
    """
    Validates configuration and live connectivity for both Plex and Navidrome.
    Guards against backend outages and returns a graceful status tuple:
    (is_ready, reason_message, status_telemetry).
    """
    telemetry: Dict[str, Any] = {
        "sync_enabled": is_ratings_sync_enabled(),
        "plex_enabled": False,
        "plex_configured": False,
        "plex_online": False,
        "navidrome_enabled": False,
        "navidrome_configured": False,
        "navidrome_online": False,
    }

    if not telemetry["sync_enabled"]:
        return False, "Ratings sync is disabled by configuration (ENABLE_RATINGS_SYNC=false).", telemetry

    # 1. Inspect Plex setup
    telemetry["plex_enabled"] = get_config("ENABLE_PLEX", "true").lower() in ("true", "1", "yes")
    telemetry["plex_configured"] = bool(get_config("PLEX_URL") and get_config("PLEX_TOKEN"))
    if not telemetry["plex_enabled"] or not telemetry["plex_configured"]:
        return False, "Plex is disabled or unconfigured.", telemetry

    # Test Plex connectivity
    try:
        p_res = plex_client.test_connection()
        telemetry["plex_online"] = bool(p_res.get("success"))
        if not telemetry["plex_online"]:
            return False, f"Plex server unreachable: {p_res.get('error', 'Unknown error')}", telemetry
    except Exception as pe:
        logger.warning(f"Ratings sync guard: Plex connection check failed: {pe}")
        return False, f"Plex server check failed: {pe}", telemetry

    # 2. Inspect Navidrome setup
    telemetry["navidrome_enabled"] = get_config("ENABLE_NAVIDROME", "false").lower() in ("true", "1", "yes")
    telemetry["navidrome_configured"] = bool(
        get_config("NAVIDROME_URL") and get_config("NAVIDROME_USER") and get_config("NAVIDROME_PASSWORD")
    )
    if not telemetry["navidrome_enabled"] or not telemetry["navidrome_configured"]:
        return False, "Navidrome is disabled or credentials (URL/User/Password) are unconfigured.", telemetry

    # Test Navidrome connectivity
    try:
        n_res = navidrome_client.check_navidrome_health()
        telemetry["navidrome_online"] = bool(n_res.get("success"))
        if not telemetry["navidrome_online"]:
            return False, f"Navidrome server unreachable: {n_res.get('message', 'Auth or connection failure')}", telemetry
    except Exception as ne:
        logger.warning(f"Ratings sync guard: Navidrome connection check failed: {ne}")
        return False, f"Navidrome server check failed: {ne}", telemetry

    return True, "Both Plex and Navidrome backends are online and ready.", telemetry


class CanonicalTrackMatcher:
    """
    High-performance 4-tier deterministic matcher:
    1. Canonical relative path (normalized across /lidarr/music/, /nfs_music/, /music/).
    2. Unique filename across the library.
    3. Filename + Album disambiguation.
    4. Exact normalized metadata (Artist + Album + Title).
    """

    def __init__(self, nav_songs: List[Dict[str, Any]]):
        self.by_relpath: Dict[str, Dict[str, Any]] = {}
        self.by_filename: Dict[str, List[Dict[str, Any]]] = {}
        self.by_meta: Dict[Tuple[str, str, str], Dict[str, Any]] = {}
        self.by_artist_title: Dict[Tuple[str, str], List[Dict[str, Any]]] = {}

        for s in nav_songs:
            raw_p = s.get("path") or ""
            r = self._normalize_relpath(raw_p)
            if r:
                self.by_relpath[r] = s
                fname = os.path.basename(r)
                if fname:
                    self.by_filename.setdefault(fname, []).append(s)

            art = self._nfc(s.get("artist") or "")
            alb = self._nfc(s.get("album") or "")
            tit = self._nfc(s.get("title") or "")
            if art and tit:
                self.by_meta[(art, alb, tit)] = s
                self.by_artist_title.setdefault((art, tit), []).append(s)

    @staticmethod
    def _nfc(s: Any) -> str:
        import unicodedata
        return unicodedata.normalize("NFC", str(s or "")).strip().lower()

    @classmethod
    def _normalize_relpath(cls, p: str) -> str:
        p = cls._nfc(p).replace("\\", "/")
        for root in ["/lidarr/music/", "lidarr/music/", "/nfs_music/", "/music/"]:
            if root in p:
                return p.split(root, 1)[1].lstrip("/")
        if "music/" in p:
            return p.split("music/", 1)[1].lstrip("/")
        return p.lstrip("/")

    def match_plex_track(self, plex_track: Dict[str, Any]) -> Tuple[Optional[Dict[str, Any]], str]:
        p_file = None
        media = plex_track.get("Media", [])
        if media and isinstance(media, list) and len(media) > 0:
            parts = media[0].get("Part", [])
            if parts and isinstance(parts, list) and len(parts) > 0:
                p_file = parts[0].get("file")

        if p_file:
            r = self._normalize_relpath(p_file)
            if r in self.by_relpath:
                return self.by_relpath[r], "canonical_relative_path"

            fname = os.path.basename(r)
            hits = self.by_filename.get(fname, [])
            if len(hits) == 1:
                return hits[0], "unique_filename"
            elif len(hits) > 1:
                p_alb = self._nfc(plex_track.get("parentTitle") or "")
                p_art = self._nfc(plex_track.get("grandparentTitle") or plex_track.get("originalTitle") or "")
                for h in hits:
                    if (p_alb and p_alb == self._nfc(h.get("album"))) or (p_art and p_art == self._nfc(h.get("artist"))):
                        return h, "filename_and_album"
                return hits[0], "unique_filename"

        art = self._nfc(plex_track.get("grandparentTitle") or plex_track.get("originalTitle") or "")
        alb = self._nfc(plex_track.get("parentTitle") or "")
        tit = self._nfc(plex_track.get("title") or "")

        if (art, alb, tit) in self.by_meta:
            return self.by_meta[(art, alb, tit)], "exact_metadata"

        at_hits = self.by_artist_title.get((art, tit), [])
        if len(at_hits) == 1:
            return at_hits[0], "artist_title_metadata"

        return None, "unmatched"


def sync_bidirectional_ratings(
    dry_run: bool = False,
    max_workers: int = 8,
    verbose: bool = True,
) -> Dict[str, Any]:
    """
    Executes bidirectional fill-missing ratings sync between Plex and Navidrome.
    Never clobbers existing ratings; only populates missing ones or resolves drift.
    """
    start_time = time.time()
    ready, reason, telemetry = check_sync_readiness()

    if not ready:
        logger.info(f"Ratings sync skipped: {reason}")
        return {
            "success": False,
            "status": "skipped",
            "reason": reason,
            "dry_run": dry_run,
            "telemetry": telemetry,
            "plex_to_navidrome_updated": 0,
            "navidrome_to_plex_updated": 0,
            "already_rated_skipped": 0,
            "unmatched_skipped": 0,
            "errors": 0,
            "duration_seconds": round(time.time() - start_time, 2),
        }

    stats = {
        "plex_to_navidrome_updated": 0,
        "navidrome_to_plex_updated": 0,
        "already_rated_skipped": 0,
        "unmatched_skipped": 0,
        "matched_by_file_path": 0,
        "in_sync_approx": 0,
        "matched_by_metadata": 0,
        "errors": 0,
    }

    # Ingest entire Navidrome catalog once for instantaneous local matching
    nav_songs = navidrome_client.get_all_navidrome_songs()
    if not nav_songs:
        nav_songs = navidrome_client.get_navidrome_rated_tracks()
    matcher = CanonicalTrackMatcher(nav_songs)

    # Ingest rated tracks from Plex
    plex_rated_tracks = plex_client.get_rated_tracks()
    logger.info(f"Ratings sync starting: cross-referencing {len(plex_rated_tracks):,} Plex rated tracks across {len(nav_songs):,} Navidrome tracks...")

    try:
        nav_rated = navidrome_client.get_navidrome_rated_tracks()
    except Exception as nr_err:
        logger.warning(f"Failed to query Navidrome rated tracks: {nr_err}")
        nav_rated = []
    try:
        nav_starred = navidrome_client.get_navidrome_starred_tracks()
    except Exception as n_err:
        logger.warning(f"Failed to query Navidrome starred tracks: {n_err}")
        nav_starred = []

    pairs_path = os.path.join(APP_SUPPORT_CACHE_DIR, "ratings_sync_pairs.json")
    pairs = ratings_merge.load_pairs(pairs_path)
    plan = ratings_sync_plan.build_plan(
        plex_rated_tracks, matcher, nav_songs, nav_rated, nav_starred, pairs,
        lambda t, a: plex_client.search_track(title=t, artist=a),
    )
    to_update_nav, to_update_plex = plan["to_nav"], plan["to_plex"]
    for key in ("matched_by_file_path", "matched_by_metadata", "errors"):
        stats[key] += plan[key]
    stats["already_rated_skipped"], stats["in_sync_approx"] = plan["in_sync"], plan["in_sync_approx"]
    stats["unmatched_skipped"] = plan["unmatched"]
    lock = threading.Lock()

    def _done(key, rk, sid, r10):
        with lock:
            stats[key] += 1
            plan["agreed"][rk] = {"nav_id": sid, "r10": r10}

    def _fail():
        with lock:
            stats["errors"] += 1

    def _apply_nav_update(item):
        sid, r10, tit, art, rk = item
        if not dry_run and sid:
            if not navidrome_client.set_navidrome_track_rating(song_id=sid, rating_10=r10).get("success"):
                return _fail()
            if r10 >= 10.0:
                try:
                    navidrome_client.star_navidrome_track(sid)
                except Exception:
                    pass
        _done("plex_to_navidrome_updated", rk, sid, r10)

    def _apply_plex_update(item):
        rk, r10, tit, sid = item
        if not dry_run and rk and not plex_client.rate_track(rating_key=rk, rating=r10, is_ten_point=True).get("success"):
            return _fail()
        _done("navidrome_to_plex_updated", rk, sid, r10)

    for fn, items in ((_apply_nav_update, to_update_nav), (_apply_plex_update, to_update_plex)):
        if items:
            with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
                list(executor.map(fn, items))

    if not dry_run:
        pairs.update(plan["agreed"])
        ratings_merge.save_pairs(pairs_path, {k: v for k, v in pairs.items() if float(v.get("r10") or 0) > 0})

    unique_in_sync = len(plan["synced_nav_ids"]) + len(to_update_plex)

    if not dry_run:
        try:
            plex_c = len(plex_rated_tracks)
            nav_stats = navidrome_client.get_navidrome_library_stats()
            summary, changes = ratings_sync_plan.describe(plan, stats, time.time() - start_time)
            state_payload = {
                "last_sync_timestamp": datetime.now().isoformat(),
                "last_sync_summary": summary,
                "last_changes": changes,
                "last_conflicts": plan["conflicts"][:25],
                "last_ambiguous": plan.get("ambiguous_items", [])[:25],
                "last_counts": {"in_sync": plan["in_sync"], "in_sync_approx": plan["in_sync_approx"], "conflicts": len(plan["conflicts"]),
                                "ambiguous": plan["ambiguous"], "unmatched": plan["unmatched"], "clears_blocked": plan["clears_blocked"],
                                "errors": stats["errors"]},
                "sync_enabled": is_ratings_sync_enabled(),
                "plex_rated_count": plex_c,
                "navidrome_rated_count": nav_stats.get("rated_tracks", unique_in_sync),
                "navidrome_starred_count": nav_stats.get("starred_tracks"),
                "status": "in_sync" if stats["errors"] == 0 else "completed_with_errors",
            }
            atomic_write_json(RATINGS_SYNC_STATE_FILE, state_payload)
        except Exception as se:
            logger.debug(f"Failed to persist ratings sync state: {se}")

    elapsed = round(time.time() - start_time, 2)
    result = {
        "success": True,
        "status": "completed",
        "dry_run": dry_run,
        "plex_to_navidrome_updated": stats["plex_to_navidrome_updated"],
        "navidrome_to_plex_updated": stats["navidrome_to_plex_updated"],
        "already_rated_skipped": stats["already_rated_skipped"],
        "unmatched_skipped": stats["unmatched_skipped"],
        "matched_by_file_path": stats["matched_by_file_path"],
        "matched_by_metadata": stats["matched_by_metadata"],
        "unique_in_sync": unique_in_sync,
        "summary": ratings_sync_plan.describe(plan, stats, time.time() - start_time, dry_run)[0],
        "changes": ratings_sync_plan.describe(plan, stats, 0, dry_run)[1],
        "in_sync_approx": stats["in_sync_approx"],
        "conflicts": plan["conflicts"][:50],
        "conflict_count": len(plan["conflicts"]),
        "ambiguous_skipped": plan["ambiguous"],
        "ambiguous_items": plan.get("ambiguous_items", [])[:50],
        "clears_blocked": plan["clears_blocked"],
        "errors": stats["errors"],
        "duration_seconds": elapsed,
        "telemetry": telemetry,
    }
    logger.info(
        f"Ratings sync {'preview (dry run)' if dry_run else 'complete'} in {elapsed}s: "
        f"Plex->Navidrome: {stats['plex_to_navidrome_updated']:,}, "
        f"Navidrome->Plex: {stats['navidrome_to_plex_updated']:,}, "
        f"In Sync: {unique_in_sync:,}, "
        f"Unmatched: {stats['unmatched_skipped']:,}, "
        f"Errors: {stats['errors']:,}"
    )
    return result


def get_ratings_sync_status() -> Dict[str, Any]:
    """
    Returns the current bidirectional ratings synchronization telemetry,
    persisted state, and count summaries for IPC/UI presentation.
    """
    enabled = is_ratings_sync_enabled()
    default_state: Dict[str, Any] = {
        "sync_enabled": enabled,
        "status": "in_sync",
        "last_sync_timestamp": "",
        "last_sync_summary": "Ready to sync",
        "plex_rated_count": 0,
        "navidrome_rated_count": 0,
        "navidrome_starred_count": 0,
        "last_changes": [],
        "last_conflicts": [],
        "last_ambiguous": [],
        "last_counts": {},
    }

    if os.path.exists(RATINGS_SYNC_STATE_FILE):
        try:
            with open(RATINGS_SYNC_STATE_FILE, "r", encoding="utf-8") as sf:
                saved = json.load(sf)
                default_state.update(saved)
                default_state["sync_enabled"] = enabled
                return default_state
        except Exception:
            pass

    # If state file does not exist yet, infer initial counts
    try:
        import library_db
        lib_stats = library_db.get_library_stats(db_path=config.DB_PATH)
        default_state["plex_rated_count"] = lib_stats.get("rated_tracks", 0)
    except Exception:
        pass

    try:
        import library_db
        nav_db_stats = library_db.get_library_stats(db_path=config.NAVIDROME_DB_PATH)
        default_state["navidrome_rated_count"] = nav_db_stats.get("rated_tracks", 0)
        default_state["navidrome_starred_count"] = nav_db_stats.get("starred_tracks", 0)
    except Exception:
        pass

    return default_state
