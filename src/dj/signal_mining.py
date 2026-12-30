"""
src/dj/signal_mining.py
Mines under-utilized local and external telemetry signals for Cadence curation methods:
  1. Circadian hour-of-day organic listening profiles from `play_events`
  2. External Radar overlap from ListenBrainz (loved feedback, CF recommendations, top artists)
     and multi-source SQLite `artist_similarity` consensus edges
  3. Library method readiness inspection (loudness/LRA, synced lyrics, deep-cut scores)
All network calls degrade gracefully to local/empty results when offline or unconfigured.
"""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import sqlite3
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import config
from config import DB_PATH, get_config
import library_db
from logger import get_logger

logger = get_logger("signal_mining", category="AI")


def circadian_profile(
    target_hour: Optional[int] = None,
    window_hours: int = 2,
    days: int = 60,
    db_path: Optional[str] = None,
    now: Optional[float] = None,
) -> Dict[str, Any]:
    """
    Aggregates the user's organic listening habits around `target_hour` (+/- `window_hours`)
    over the last `days` days from `play_events` joined with `tracks`.
    """
    ref_hour = datetime.now().hour if target_hour is None else int(target_hour) % 24
    now_ts = float(now if now is not None else time.time())
    since_ts = int(now_ts - max(1, days) * 86400)
    path = db_path or config.get_active_db_path() or DB_PATH

    empty: Dict[str, Any] = {
        "target_hour": ref_hour,
        "window_hours": int(window_hours),
        "play_count": 0,
        "top_artists": [],
        "top_genres": [],
        "top_styles": [],
        "top_moods": [],
        "seed_rating_keys": [],
    }
    if not path:
        return empty

    library_db.init_db(path)
    conn = library_db.get_connection(path)
    try:
        has_pe = conn.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name='play_events';"
        ).fetchone()
        if not has_pe:
            return empty

        rows = conn.execute(
            """
            SELECT pe.track_id, pe.artist, pe.played_at,
                   t.genres, t.styles, t.moods, t.user_rating
            FROM play_events pe
            LEFT JOIN tracks t ON t.rating_key = pe.track_id
            WHERE pe.origin = 'organic' AND pe.played_at >= ? AND pe.played_at <= ?
            ORDER BY pe.played_at DESC
            LIMIT 2500;
            """,
            (since_ts, int(now_ts)),
        ).fetchall()
    except sqlite3.Error as exc:
        logger.debug(f"[SIGNALS] Circadian profile query failed: {exc}")
        return empty
    finally:
        conn.close()

    artist_counts: Counter[str] = Counter()
    genre_counts: Counter[str] = Counter()
    style_counts: Counter[str] = Counter()
    mood_counts: Counter[str] = Counter()
    track_counts: Counter[int] = Counter()
    matched = 0

    for row in rows:
        played_at = int(row["played_at"] or 0)
        if played_at <= 0:
            continue
        local_hour = datetime.fromtimestamp(played_at).hour
        diff = abs(local_hour - ref_hour)
        circ_dist = min(diff, 24 - diff)
        if circ_dist > int(window_hours):
            continue
        matched += 1
        art = str(row["artist"] or "").strip()
        if art:
            artist_counts[art] += 1
        rk = row["track_id"]
        if rk is not None and str(rk).isdigit():
            rating = float(row["user_rating"] or 0.0)
            if rating == 0.0 or rating >= 6.0:
                track_counts[int(rk)] += 1
        for col, bucket in (("genres", genre_counts), ("styles", style_counts), ("moods", mood_counts)):
            for tag in library_db.parse_tag_list(row[col]):
                clean = str(tag or "").strip()
                if clean:
                    bucket[clean] += 1

    if matched < 3:
        return {**empty, "play_count": matched}

    return {
        "target_hour": ref_hour,
        "window_hours": int(window_hours),
        "play_count": matched,
        "top_artists": [a for a, _ in artist_counts.most_common(12)],
        "top_genres": [g for g, _ in genre_counts.most_common(6)],
        "top_styles": [s for s, _ in style_counts.most_common(8)],
        "top_moods": [m for m, _ in mood_counts.most_common(8)],
        "seed_rating_keys": [k for k, _ in track_counts.most_common(15)],
    }


def _match_track_key_by_meta(
    conn: sqlite3.Connection, artist: str, title: str, mbid: Optional[str] = None
) -> Optional[int]:
    if mbid:
        row = conn.execute(
            "SELECT track_id FROM track_scrobble_telemetry WHERE recording_mbid = ? LIMIT 1;",
            (mbid,),
        ).fetchone()
        if row and row["track_id"] is not None:
            return int(row["track_id"])
    clean_art = (artist or "").strip().lower()
    clean_tit = (title or "").strip().lower()
    if not clean_art or not clean_tit:
        return None
    row = conn.execute(
        """
        SELECT rating_key FROM tracks
        WHERE LOWER(artist) = ? AND LOWER(title) = ?
          AND (user_rating = 0 OR user_rating >= 6.0)
        LIMIT 1;
        """,
        (clean_art, clean_tit),
    ).fetchone()
    return int(row["rating_key"]) if row and row["rating_key"] is not None else None


def collect_external_radar_signals(
    db_path: Optional[str] = None,
    max_per_source: int = 40,
) -> Dict[str, Any]:
    """
    Collects owned rating_keys and artists validated by ListenBrainz (loved feedback,
    collaborative filtering recommendations, top artists) and SQLite multi-source
    `artist_similarity` consensus edges.
    """
    loved_keys: Set[int] = set()
    cf_keys: Set[int] = set()
    radar_artists: Set[str] = set()
    sources_used: List[str] = []

    path = db_path or config.get_active_db_path() or DB_PATH
    lb_enabled = config.listenbrainz_enabled()
    lb_user = (get_config("LISTENBRAINZ_USERNAME", "") or "").strip()

    library_db.init_db(path)
    conn = library_db.get_connection(path)
    try:
        # 1. Multi-source consensus in SQLite artist_similarity (offline-safe & fast)
        try:
            rows = conn.execute(
                """
                SELECT similar_artist_name, source, match_score
                FROM artist_similarity
                WHERE source LIKE '%,%' OR match_score >= 0.45
                ORDER BY (CASE WHEN source LIKE '%,%' THEN 1 ELSE 0 END) DESC, match_score DESC
                LIMIT 120;
                """
            ).fetchall()
            for r in rows:
                norm = library_db.normalize_artist_name(r["similar_artist_name"])
                if norm:
                    radar_artists.add(norm)
            if rows:
                sources_used.append("similarity_graph")
        except sqlite3.Error:
            pass

        # 2. ListenBrainz Loved Feedback + CF Recommendations + Monthly Top Artists
        if lb_enabled and lb_user:
            try:
                import listenbrainz_client

                feedback_rows = listenbrainz_client.get_user_feedback(
                    username=lb_user, score=1, count=max_per_source
                ) or []
                for fb in feedback_rows:
                    meta = fb.get("track_metadata") if isinstance(fb, dict) else {}
                    meta = meta if isinstance(meta, dict) else {}
                    art = fb.get("artist_name") or meta.get("artist_name") or ""
                    tit = fb.get("track_name") or meta.get("track_name") or ""
                    mbid = fb.get("recording_mbid") or meta.get("recording_mbid")
                    rk = _match_track_key_by_meta(conn, str(art), str(tit), mbid=mbid)
                    if rk is not None:
                        loved_keys.add(rk)
                if feedback_rows:
                    sources_used.append("listenbrainz_loved")

                cf_rows = listenbrainz_client.get_cf_recording_recommendations(
                    username=lb_user, count=max_per_source
                ) or []
                for rec in cf_rows:
                    if not isinstance(rec, dict):
                        continue
                    rk = _match_track_key_by_meta(
                        conn,
                        str(rec.get("artist_name") or ""),
                        str(rec.get("track_name") or rec.get("recording_name") or ""),
                        mbid=rec.get("recording_mbid"),
                    )
                    if rk is not None:
                        cf_keys.add(rk)
                    norm_art = library_db.normalize_artist_name(rec.get("artist_name"))
                    if norm_art:
                        radar_artists.add(norm_art)
                if cf_rows:
                    sources_used.append("listenbrainz_cf")

                top_rows = listenbrainz_client.get_user_top_artists(
                    username=lb_user, time_range="this_month", count=20
                ) or []
                for item in top_rows:
                    name = (item.get("artist") or item.get("artist_name")) if isinstance(item, dict) else str(item)
                    norm = library_db.normalize_artist_name(name)
                    if norm:
                        radar_artists.add(norm)
            except Exception as exc:
                logger.debug(f"[SIGNALS] ListenBrainz radar lookup skipped: {exc}")
    finally:
        conn.close()

    return {
        "loved_keys": loved_keys,
        "cf_keys": cf_keys,
        "radar_artists": radar_artists,
        "sources_used": sources_used,
    }


def inspect_library_method_readiness(db_path: Optional[str] = None) -> Dict[str, Any]:
    """Lightweight diagnostic summary of track metadata coverage for curation methods."""
    path = db_path or config.get_active_db_path() or DB_PATH
    out = {
        "total_tracks": 0,
        "loudness_tracks": 0,
        "synced_lyrics_tracks": 0,
        "deep_cut_tracks": 0,
        "sonic_tracks": 0,
        "circadian_plays": 0,
        "audiomuse_enabled": bool(getattr(config, "AUDIOMUSE_ENABLED", False)),
        "listenbrainz_enabled": config.listenbrainz_enabled(),
    }
    if not path:
        return out
    library_db.init_db(path)
    conn = library_db.get_connection(path)
    try:
        row = conn.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN loudness_lufs IS NOT NULL THEN 1 ELSE 0 END) AS loudness_tracks,
                   SUM(CASE WHEN has_synced_lyrics = 1 THEN 1 ELSE 0 END) AS synced_lyrics,
                   SUM(CASE WHEN COALESCE(deep_cut_score, 0) >= 0.5 THEN 1 ELSE 0 END) AS deep_cuts,
                   SUM(CASE WHEN COALESCE(has_sonic, 0) = 1 THEN 1 ELSE 0 END) AS sonic_tracks
            FROM tracks;
            """
        ).fetchone()
        if row:
            out["total_tracks"] = int(row["total"] or 0)
            out["loudness_tracks"] = int(row["loudness_tracks"] or 0)
            out["synced_lyrics_tracks"] = int(row["synced_lyrics"] or 0)
            out["deep_cut_tracks"] = int(row["deep_cuts"] or 0)
            out["sonic_tracks"] = int(row["sonic_tracks"] or 0)
        pe_row = conn.execute(
            "SELECT COUNT(*) FROM play_events WHERE origin = 'organic';"
        ).fetchone()
        if pe_row:
            out["circadian_plays"] = int(pe_row[0] or 0)
    except sqlite3.Error:
        pass
    finally:
        conn.close()
    return out
