#!/usr/bin/env python3
"""
Local SQLite + FTS5 Catalog Engine for Cadence.
Provides lightning-fast full-text search, mood/genre indexing,
guardrail pre-filtering, and compact candidate extraction for LLMs.
Uses Python built-in sqlite3 with zero external dependencies.
"""
import contextlib
import json
import math
import os
import random
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Set, Tuple

import library_server_ids
from library_db_scores import (  # noqa: F401
    compute_acoustic_energy_score,
    compute_affinity_score,
    compute_deep_cut_score,
)
from library_db_streams import (  # noqa: F401
    hydrate_library_streams,
    populate_artist_similarity,
    populate_artist_similarity_with_scores,
    update_album_metadata_batch,
    upsert_tracks,
    upsert_tracks_batch,
)
from config import (
    DB_PATH,
    EXCLUDE_LIVE,
    EXCLUDE_HOLIDAY,
    EXCLUDE_SKITS,
    EXCLUDED_GENRES,
    MIN_RATING,
    get_config,
    get_active_db_path,
)

def get_connection(db_path=DB_PATH):
    """Returns an optimized SQLite connection with WAL mode and high-concurrency busy timeout enabled."""
    target_path = get_active_db_path() if db_path == DB_PATH else db_path
    os.makedirs(os.path.dirname(target_path), exist_ok=True)
    conn = sqlite3.connect(target_path, timeout=15.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode = WAL;")
    conn.execute("PRAGMA synchronous = NORMAL;")
    conn.execute("PRAGMA busy_timeout = 10000;")
    conn.execute("PRAGMA cache_size = -64000;") # 64MB memory cache for fast reading
    return conn

def init_db(db_path=DB_PATH):
    """Initializes tables and full-text search (FTS5) indexes."""
    conn = get_connection(db_path)
    with conn:
        library_server_ids.init_server_ids_table(conn)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS sync_state (
                section_id TEXT PRIMARY KEY,
                last_sync_epoch INTEGER DEFAULT 0,
                last_full_sync_epoch INTEGER DEFAULT 0,
                total_tracks INTEGER DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE TABLE IF NOT EXISTS tracks (
                rating_key INTEGER PRIMARY KEY,
                title TEXT NOT NULL,
                artist TEXT NOT NULL,
                album TEXT NOT NULL,
                year INTEGER,
                duration_ms INTEGER,
                genres TEXT,
                moods TEXT,
                styles TEXT,
                user_rating REAL DEFAULT 0,
                view_count INTEGER DEFAULT 0,
                last_viewed_at INTEGER DEFAULT 0,
                has_sonic INTEGER DEFAULT 0,
                is_live INTEGER DEFAULT 0,
                is_holiday INTEGER DEFAULT 0,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)

        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_tracks_artist ON tracks(artist);
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_tracks_has_sonic ON tracks(has_sonic);
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_tracks_view_count ON tracks(view_count);
        """)

        # Migration check: dynamically add new acoustic, behavioral, and catalog columns
        existing_cols = {row["name"] for row in conn.execute("PRAGMA table_info(tracks)").fetchall()}
        new_cols = {
            "original_year": "INTEGER",
            "release_format": "TEXT DEFAULT 'Album'",
            "studio": "TEXT DEFAULT ''",
            "country": "TEXT DEFAULT ''",
            "album_critic_rating": "REAL DEFAULT 0.0",
            "skip_count": "INTEGER DEFAULT 0",
            "last_skipped_at": "INTEGER DEFAULT 0",
            "global_rating_count": "INTEGER DEFAULT 0",
            "artist_max_rating_count": "INTEGER DEFAULT 1",
            "loudness_lufs": "REAL",
            "lra_lu": "REAL",
            "peak_amplitude": "REAL",
            "replay_gain_db": "REAL",
            "has_synced_lyrics": "INTEGER DEFAULT 0",
            "affinity_score": "REAL DEFAULT 0.0",
            "deep_cut_score": "REAL DEFAULT 0.0",
            "acoustic_energy_score": "REAL DEFAULT 0.5",
            "stream_hydrated": "INTEGER DEFAULT 0",
            "organic_plays": "INTEGER DEFAULT 0",
            "artist_popularity": "REAL DEFAULT 0.0",
            "added_at": "INTEGER DEFAULT 0", "is_favorite": "INTEGER DEFAULT 0",
            "bpm": "REAL", "musical_key": "TEXT", "musical_scale": "TEXT",
            "camelot_key": "TEXT", "bpm_source": "TEXT", "audiomuse_fp": "TEXT",
            "danceability": "REAL", "bpm_checked_at": "INTEGER DEFAULT 0",
        }
        for col_name, col_def in new_cols.items():
            if col_name not in existing_cols:
                conn.execute(f"ALTER TABLE tracks ADD COLUMN {col_name} {col_def};")

        conn.execute("CREATE INDEX IF NOT EXISTS idx_tracks_energy ON tracks(acoustic_energy_score, loudness_lufs, lra_lu);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tracks_affinity ON tracks(affinity_score, view_count, skip_count);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tracks_organic ON tracks(organic_plays);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tracks_deep_cut ON tracks(deep_cut_score, global_rating_count);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tracks_original_year ON tracks(original_year);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_tracks_bpm ON tracks(bpm);")
        try:
            import play_ledger
            play_ledger.init_ledger_tables(conn)
        except Exception:
            pass
        conn.execute("""
            CREATE TABLE IF NOT EXISTS artist_similarity (
                artist_name TEXT NOT NULL,
                similar_artist_name TEXT NOT NULL,
                match_score REAL DEFAULT 0.0,
                source TEXT DEFAULT 'plex',
                PRIMARY KEY (artist_name, similar_artist_name)
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_similar_artist ON artist_similarity(artist_name);")

        # Dynamic schema migration for existing databases
        try:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(artist_similarity);").fetchall()}
            if "match_score" not in cols:
                conn.execute("ALTER TABLE artist_similarity ADD COLUMN match_score REAL DEFAULT 0.0;")
            if "source" not in cols:
                conn.execute("ALTER TABLE artist_similarity ADD COLUMN source TEXT DEFAULT 'plex';")
        except Exception:
            pass

        # Sidecar table for external scrobble telemetry (Last.fm, ListenBrainz)
        # Keeps local server counts immutable and allows zero-cost query-time mode projection
        conn.execute("""
            CREATE TABLE IF NOT EXISTS track_scrobble_telemetry (
                track_id INTEGER PRIMARY KEY,
                recording_mbid TEXT,
                raw_total_scrobbles INTEGER DEFAULT 0,
                external_only_scrobbles INTEGER DEFAULT 0,
                last_scrobbled_at INTEGER DEFAULT 0,
                provider TEXT DEFAULT 'lastfm',
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (track_id) REFERENCES tracks(rating_key) ON DELETE CASCADE
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_scrobble_telemetry_provider ON track_scrobble_telemetry(provider);")

        # FTS5 Virtual Table for fuzzy search across title, artist, album, genre, mood
        conn.execute("""
            CREATE VIRTUAL TABLE IF NOT EXISTS tracks_fts USING fts5(
                rating_key UNINDEXED,
                title,
                artist,
                album,
                genres,
                moods,
                styles,
                content='tracks',
                content_rowid='rating_key'
            );
        """)

        # Triggers to keep FTS in sync with tracks table
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS trg_tracks_insert AFTER INSERT ON tracks BEGIN
                INSERT INTO tracks_fts(rowid, rating_key, title, artist, album, genres, moods, styles)
                VALUES (new.rating_key, new.rating_key, new.title, new.artist, new.album, new.genres, new.moods, new.styles);
            END;
        """)
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS trg_tracks_delete AFTER DELETE ON tracks BEGIN
                INSERT INTO tracks_fts(tracks_fts, rowid, rating_key, title, artist, album, genres, moods, styles)
                VALUES('delete', old.rating_key, old.rating_key, old.title, old.artist, old.album, old.genres, old.moods, old.styles);
            END;
        """)
        conn.execute("""
            CREATE TRIGGER IF NOT EXISTS trg_tracks_update AFTER UPDATE ON tracks BEGIN
                INSERT INTO tracks_fts(tracks_fts, rowid, rating_key, title, artist, album, genres, moods, styles)
                VALUES('delete', old.rating_key, old.rating_key, old.title, old.artist, old.album, old.genres, old.moods, old.styles);
                INSERT INTO tracks_fts(rowid, rating_key, title, artist, album, genres, moods, styles)
                VALUES (new.rating_key, new.rating_key, new.title, new.artist, new.album, new.genres, new.moods, new.styles);
            END;
        """)
    conn.close()

def parse_tag_list(raw_val):
    """Safely parses a tag column whether stored as a JSON list or comma-separated string."""
    if not raw_val:
        return []
    if isinstance(raw_val, list):
        return [str(x).strip() for x in raw_val if str(x).strip()]
    s = str(raw_val).strip()
    if not s or s == "[]":
        return []
    if s.startswith("["):
        try:
            parsed = json.loads(s)
            if isinstance(parsed, list):
                return [str(x).strip() for x in parsed if str(x).strip()]
        except Exception:
            pass
    # Fallback for legacy comma-separated strings (legacy caches)
    return [part.strip() for part in s.split(",") if part.strip()]

def rebuild_fts_index(db_path=DB_PATH):
    """Rebuilds the FTS5 virtual table index to guarantee sync after bulk updates."""
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        with conn:
            conn.execute("INSERT INTO tracks_fts(tracks_fts) VALUES('rebuild');")
    finally:
        conn.close()

def get_library_stats(db_path=DB_PATH):
    """Returns library counts, unique artists, top moods/genres, and sonic/metadata coverage."""
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        row = conn.execute("""
            SELECT 
                COUNT(*) as total_tracks,
                COUNT(DISTINCT artist) as total_artists,
                COUNT(DISTINCT album) as total_albums,
                SUM(CASE WHEN has_sonic = 1 THEN 1 ELSE 0 END) as sonic_tracks,
                SUM(CASE WHEN genres IS NOT NULL AND genres != '' AND genres != '[]' THEN 1 ELSE 0 END) as genre_tracks,
                COUNT(DISTINCT CASE WHEN genres IS NOT NULL AND genres != '' AND genres != '[]' THEN album END) as genre_albums,
                SUM(CASE WHEN moods IS NOT NULL AND moods != '' AND moods != '[]' THEN 1 ELSE 0 END) as mood_tracks,
                COUNT(DISTINCT CASE WHEN moods IS NOT NULL AND moods != '' AND moods != '[]' THEN album END) as mood_albums,
                SUM(CASE WHEN loudness_lufs IS NOT NULL THEN 1 ELSE 0 END) as loudness_tracks,
                SUM(CASE WHEN bpm IS NOT NULL AND bpm > 0 THEN 1 ELSE 0 END) as bpm_tracks,
                SUM(CASE WHEN camelot_key IS NOT NULL AND camelot_key != '' THEN 1 ELSE 0 END) as camelot_tracks,
                SUM(CASE WHEN skip_count > 0 THEN 1 ELSE 0 END) as skipped_tracks,
                SUM(CASE WHEN user_rating > 0 THEN 1 ELSE 0 END) as rated_tracks,
                SUM(CASE WHEN has_synced_lyrics = 1 THEN 1 ELSE 0 END) as lyric_tracks,
                SUM(duration_ms) as total_duration_ms
            FROM tracks;
        """).fetchone()

        total = row["total_tracks"] or 0
        total_albums = row["total_albums"] or 0
        sonic = row["sonic_tracks"] or 0
        sonic_pct = round((sonic / total * 100), 1) if total > 0 else 0.0
        genre_tracks = row["genre_tracks"] or 0
        genre_pct = round((genre_tracks / total * 100), 1) if total > 0 else 0.0
        genre_albums = row["genre_albums"] or 0
        album_genre_pct = round((genre_albums / total_albums * 100), 1) if total_albums > 0 else 0.0
        mood_tracks = row["mood_tracks"] or 0
        mood_pct = round((mood_tracks / total * 100), 1) if total > 0 else 0.0
        mood_albums = row["mood_albums"] or 0
        album_mood_pct = round((mood_albums / total_albums * 100), 1) if total_albums > 0 else 0.0

        loudness_tracks = row["loudness_tracks"] or 0
        loudness_pct = round((loudness_tracks / total * 100), 1) if total > 0 else 0.0
        bpm_tracks = row["bpm_tracks"] or 0
        bpm_pct = round((bpm_tracks / total * 100), 1) if total > 0 else 0.0
        camelot_tracks = row["camelot_tracks"] or 0
        skipped_tracks = row["skipped_tracks"] or 0
        lyric_tracks = row["lyric_tracks"] or 0

        # Sample top genres and moods
        mood_sample = conn.execute("""
            SELECT moods FROM tracks WHERE moods != '[]' AND moods != '' LIMIT 2000;
        """).fetchall()
        all_moods = set()
        for m in mood_sample:
            for item in parse_tag_list(m["moods"]):
                all_moods.add(item)

        return {
            "total_tracks": total,
            "total_artists": row["total_artists"] or 0,
            "total_albums": total_albums,
            "sonic_tracks": sonic,
            "sonic_coverage_pct": sonic_pct,
            "genre_tracks": genre_tracks,
            "genre_coverage_pct": genre_pct,
            "track_genre_coverage_pct": genre_pct,
            "genre_albums": genre_albums,
            "album_genre_coverage_pct": album_genre_pct,
            "mood_tracks": mood_tracks,
            "mood_coverage_pct": mood_pct,
            "track_mood_coverage_pct": mood_pct,
            "mood_albums": mood_albums,
            "album_mood_coverage_pct": album_mood_pct,
            "loudness_tracks": loudness_tracks, "loudness_coverage_pct": loudness_pct,
            "bpm_tracks": bpm_tracks, "bpm_coverage_pct": bpm_pct, "camelot_tracks": camelot_tracks,
            "skipped_tracks": skipped_tracks,
            "rated_tracks": row["rated_tracks"] or 0,
            "lyric_tracks": lyric_tracks,
            "total_hours": round((row["total_duration_ms"] or 0) / 3600000, 1),
            "unique_moods_count": len(all_moods),
            "sample_moods": sorted(list(all_moods))[:20],
        }
    finally:
        conn.close()


def get_sync_watermark(section_id, db_path=DB_PATH):
    """Retrieves the last sync epoch for a section."""
    init_db(db_path)
    with contextlib.closing(get_connection(db_path)) as conn:
        row = conn.execute("SELECT * FROM sync_state WHERE section_id = ?", (str(section_id),)).fetchone()
    return dict(row) if row else {"section_id": str(section_id), "last_sync_epoch": 0, "last_full_sync_epoch": 0, "total_tracks": 0}

def update_sync_watermark(section_id, last_sync_epoch, is_full=False, total_tracks=0, db_path=DB_PATH):
    """Updates sync state epoch."""
    init_db(db_path)
    with contextlib.closing(get_connection(db_path)) as conn:
        with conn:
            if is_full:
                conn.execute("""
                    INSERT INTO sync_state (section_id, last_sync_epoch, last_full_sync_epoch, total_tracks, updated_at)
                    VALUES (?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(section_id) DO UPDATE SET
                        last_sync_epoch = excluded.last_sync_epoch,
                        last_full_sync_epoch = excluded.last_full_sync_epoch,
                        total_tracks = excluded.total_tracks,
                        updated_at = CURRENT_TIMESTAMP
                """, (str(section_id), int(last_sync_epoch), int(last_sync_epoch), int(total_tracks)))
            else:
                conn.execute("""
                    INSERT INTO sync_state (section_id, last_sync_epoch, total_tracks, updated_at)
                    VALUES (?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(section_id) DO UPDATE SET
                        last_sync_epoch = excluded.last_sync_epoch,
                        total_tracks = CASE WHEN excluded.total_tracks > 0 THEN excluded.total_tracks ELSE sync_state.total_tracks END,
                        updated_at = CURRENT_TIMESTAMP
                """, (str(section_id), int(last_sync_epoch), int(total_tracks)))

def get_track_by_rating_key(rating_key, db_path=DB_PATH):
    """Retrieves full track info for a single rating_key."""
    init_db(db_path)
    with contextlib.closing(get_connection(db_path)) as conn:
        row = conn.execute("SELECT * FROM tracks WHERE rating_key = ?", (rating_key,)).fetchone()
    return dict(row) if row else None

def get_tracks_by_rating_keys(rating_keys: List[Any], db_path=DB_PATH) -> Dict[int, Dict[str, Any]]:
    """Retrieves full track info for a list of rating_keys in a single batch query."""
    if not rating_keys:
        return {}
    clean_keys = [int(k) for k in rating_keys if str(k).isdigit()]
    if not clean_keys:
        return {}
    init_db(db_path)
    placeholders = ",".join("?" for _ in clean_keys)
    with contextlib.closing(get_connection(db_path)) as conn:
        rows = conn.execute(f"SELECT * FROM tracks WHERE rating_key IN ({placeholders})", clean_keys).fetchall()
    return {int(r["rating_key"]): dict(r) for r in rows}

def find_track_by_title_artist(title: str, artist: str, db_path=DB_PATH) -> Optional[Dict[str, Any]]:
    """Resolves a track by title and artist using exact match or normalized signature."""
    if not title or not artist:
        return None
    init_db(db_path)
    with contextlib.closing(get_connection(db_path)) as conn:
        row = conn.execute(
            "SELECT * FROM tracks WHERE LOWER(TRIM(title)) = LOWER(TRIM(?)) AND LOWER(TRIM(artist)) = LOWER(TRIM(?)) LIMIT 1",
            (title, artist)
        ).fetchone()
        if row:
            return dict(row)
        clean_t = title.split("(")[0].split("-")[0].strip().lower()
        clean_a = normalize_artist_name(artist).lower()
        row = conn.execute(
            "SELECT * FROM tracks WHERE LOWER(TRIM(title)) LIKE ? AND LOWER(TRIM(artist)) LIKE ? LIMIT 1",
            (f"%{clean_t}%", f"%{clean_a}%")
        ).fetchone()
    return dict(row) if row else None

def update_track_user_rating(rating_key, user_rating, db_path=DB_PATH, is_ten_point: bool = False) -> bool:
    """
    Updates user_rating for a single track in SQLite and recomputes its affinity_score.
    user_rating is stored on Plex's 0.0-10.0 scale (or 0.0 for unrated).
    """
    try:
        rk = int(rating_key)
        ur = float(user_rating or 0.0)
    except (ValueError, TypeError):
        return False
    init_db(db_path)
    if ur <= 0.0:
        clean_rating = 0.0
    elif is_ten_point or ur > 5.0:
        clean_rating = min(10.0, round(ur, 1))
    else:
        clean_rating = round(ur * 2.0, 1)

    with contextlib.closing(get_connection(db_path)) as conn:
        row = conn.execute("SELECT view_count, skip_count, last_skipped_at FROM tracks WHERE rating_key = ?", (rk,)).fetchone()
        if not row:
            return False
        new_affinity = compute_affinity_score(
            row["view_count"], clean_rating, row["skip_count"], row["last_skipped_at"]
        )
        with conn:
            conn.execute("""
                UPDATE tracks
                SET user_rating = ?, affinity_score = ?, updated_at = CURRENT_TIMESTAMP
                WHERE rating_key = ?
            """, (clean_rating, new_affinity, rk))
    return True


def get_quarantined_tracks_count(db_path=DB_PATH) -> int:
    """Count of tracks quarantined from curation due to heavy recent skips."""
    init_db(db_path)
    conn = get_connection(db_path)
    try:
        row = conn.execute("""
            SELECT COUNT(*) as cnt FROM tracks 
            WHERE (skip_count >= 3 AND skip_count > (view_count * 1.5) AND (strftime('%s','now') - last_skipped_at) < 7776000)
        """).fetchone()
        return int(row["cnt"]) if row and row["cnt"] is not None else 0
    except Exception:
        return 0
    finally:
        conn.close()


# Re-exported from library_candidates.py so `library_db.<name>` keeps working (bottom import on purpose: library_candidates imports this module).
from library_candidates import (  # noqa: E402
    query_candidate_pool,
)

# Re-exported from library_taxonomy.py so `library_db.<name>` keeps working (bottom import on purpose: library_taxonomy imports this module).
from library_taxonomy import (  # noqa: E402
    canonical_track_signature,
    FITNESS_EXCLUSION_WORDS,
    CURATION_TIER_WEIGHTS,
    normalize_artist_name,
    extract_artist_stems,
    parse_era_from_keywords,
    CANONICAL_BASELINE_TAXONOMY,
    _TAXONOMY_CACHE,
    _TAXONOMY_CACHE_TIME,
    get_library_taxonomy,
)

# Re-exported from library_scrobbles.py so `library_db.<name>` keeps working (bottom import on purpose: library_scrobbles imports this module).
from library_scrobbles import (  # noqa: E402
    record_scrobble_events,
    get_effective_plays,
    clear_scrobble_telemetry,
)
