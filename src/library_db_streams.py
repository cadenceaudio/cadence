"""
src/library_db_streams.py
Stream telemetry hydration, artist similarity graph upserts, and album metadata batch updates.
"""
from __future__ import annotations

import sys
import time
from datetime import datetime, timezone

import plex_client


def iso_to_epoch(raw) -> int:
    if not raw:
        return 0
    try:
        dt = datetime.fromisoformat(str(raw).strip().replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, int(dt.timestamp()))
    except (TypeError, ValueError):
        return 0


def _ldb():
    return sys.modules["library_db"]


def hydrate_library_streams(db_path=None, batch_size=200, max_workers=8, limit=None, force_all=False, verbose=True):
    """
    Batched hydration of ITU-R BS.1770 stream telemetry and skip/popularity metrics for tracks.
    Runs in 200-key chunks without blocking or timing out.
    """
    ldb = _ldb()
    target_db = ldb.DB_PATH if db_path is None else db_path
    ldb.init_db(target_db)
    conn = ldb.get_connection(target_db)
    try:
        if force_all:
            rows = conn.execute("SELECT rating_key, original_year, year, view_count, user_rating FROM tracks").fetchall()
        else:
            rows = conn.execute("SELECT rating_key, original_year, year, view_count, user_rating FROM tracks WHERE stream_hydrated = 0").fetchall()

        if limit and limit > 0:
            rows = rows[:limit]

        total_to_hydrate = len(rows)
        if total_to_hydrate == 0:
            if verbose:
                print("✓ All tracks already have stream telemetry hydrated.")
            return 0

        track_lookup = {r["rating_key"]: dict(r) for r in rows}
        all_keys = list(track_lookup.keys())
        chunks = [all_keys[i : i + batch_size] for i in range(0, len(all_keys), batch_size)]
        total_hydrated = 0
        t_start = time.time()

        update_sql = """
            UPDATE tracks SET
                loudness_lufs = :loudness_lufs,
                lra_lu = :lra_lu,
                peak_amplitude = :peak_amplitude,
                replay_gain_db = :replay_gain_db,
                has_synced_lyrics = :has_synced_lyrics,
                skip_count = :skip_count,
                last_skipped_at = :last_skipped_at,
                global_rating_count = :global_rating_count,
                acoustic_energy_score = :acoustic_energy_score,
                affinity_score = :affinity_score,
                stream_hydrated = 1,
                updated_at = CURRENT_TIMESTAMP
            WHERE rating_key = :rating_key
        """

        for chunk in chunks:
            telemetry_map = plex_client.fetch_batched_stream_telemetry(chunk, batch_size=batch_size, max_workers=max_workers)
            batch_updates = []
            now_ts = time.time()
            for rk in chunk:
                t_info = track_lookup.get(rk, {})
                orig_yr = t_info.get("original_year") or t_info.get("year")
                tel = telemetry_map.get(rk, {
                    "rating_key": rk,
                    "loudness_lufs": None,
                    "lra_lu": None,
                    "peak_amplitude": None,
                    "replay_gain_db": None,
                    "has_synced_lyrics": 0,
                    "skip_count": 0,
                    "last_skipped_at": 0,
                    "global_rating_count": 0,
                    "view_count": t_info.get("view_count", 0),
                    "user_rating": t_info.get("user_rating", 0.0),
                })
                lufs, lra = tel.get("loudness_lufs"), tel.get("lra_lu")
                sc, lsa = tel.get("skip_count", 0), tel.get("last_skipped_at", 0)
                vc = tel.get("view_count", t_info.get("view_count", 0))
                ur = tel.get("user_rating", t_info.get("user_rating", 0.0))

                batch_updates.append({
                    "rating_key": rk,
                    "loudness_lufs": lufs,
                    "lra_lu": lra,
                    "peak_amplitude": tel.get("peak_amplitude"),
                    "replay_gain_db": tel.get("replay_gain_db"),
                    "has_synced_lyrics": tel.get("has_synced_lyrics", 0),
                    "skip_count": sc,
                    "last_skipped_at": lsa,
                    "global_rating_count": tel.get("global_rating_count", 0),
                    "acoustic_energy_score": ldb.compute_acoustic_energy_score(lufs, lra, orig_yr),
                    "affinity_score": ldb.compute_affinity_score(vc, ur, sc, lsa, now_epoch=now_ts),
                })

            with conn:
                conn.executemany(update_sql, batch_updates)

            total_hydrated += len(batch_updates)
            if verbose:
                pct = round((total_hydrated / total_to_hydrate) * 100, 1)
                print(f"   Hydrated {total_hydrated:,} / {total_to_hydrate:,} stream telemetry ({pct}%)...", end="\r", flush=True)

        if verbose:
            dt = round(time.time() - t_start, 2)
            print(f"\n🎉 Successfully hydrated {total_hydrated:,} tracks in {dt}s.")
        return total_hydrated
    finally:
        conn.close()


def populate_artist_similarity(similarity_pairs, db_path=None):
    """Inserts (artist_name, similar_artist_name) pairs, merging 'plex' into source on conflict."""
    if not similarity_pairs:
        return 0
    ldb = _ldb()
    target_db = ldb.DB_PATH if db_path is None else db_path
    ldb.init_db(target_db)
    sql = (
        "INSERT INTO artist_similarity (artist_name, similar_artist_name, match_score, source) VALUES (?, ?, 0.0, 'plex') "
        "ON CONFLICT(artist_name, similar_artist_name) DO UPDATE SET source = CASE WHEN instr(',' || COALESCE(artist_similarity.source, '') || ',', ',plex,') > 0 "
        "THEN artist_similarity.source ELSE COALESCE(artist_similarity.source, '') || ',plex' END;"
    )
    conn = ldb.get_connection(target_db)
    try:
        with conn:
            conn.executemany(sql, similarity_pairs)
        return len(similarity_pairs)
    finally:
        conn.close()


def populate_artist_similarity_with_scores(similarity_tuples, db_path=None):
    """Inserts (artist, similar_artist, match_score, source) tuples, merging source and updating max score."""
    if not similarity_tuples:
        return 0
    ldb = _ldb()
    target_db = ldb.DB_PATH if db_path is None else db_path
    ldb.init_db(target_db)
    sql = (
        "INSERT INTO artist_similarity (artist_name, similar_artist_name, match_score, source) VALUES (?, ?, ?, ?) "
        "ON CONFLICT(artist_name, similar_artist_name) DO UPDATE SET match_score = MAX(COALESCE(artist_similarity.match_score, 0.0), excluded.match_score), "
        "source = CASE WHEN instr(',' || COALESCE(artist_similarity.source, '') || ',', ',' || excluded.source || ',') > 0 "
        "THEN artist_similarity.source ELSE COALESCE(artist_similarity.source, '') || ',' || excluded.source END;"
    )
    conn = ldb.get_connection(target_db)
    try:
        with conn:
            conn.executemany(sql, similarity_tuples)
        return len(similarity_tuples)
    finally:
        conn.close()


def update_album_metadata_batch(album_updates, db_path=None):
    """Batch updates album-level metadata across tracks in SQLite matching (artist, album)."""
    if not album_updates:
        return 0
    ldb = _ldb()
    target_db = ldb.DB_PATH if db_path is None else db_path
    ldb.init_db(target_db)
    conn = ldb.get_connection(target_db)
    try:
        sql = """
            UPDATE tracks
            SET album_critic_rating = COALESCE(:critic_rating, album_critic_rating),
                studio = CASE WHEN :studio != '' THEN :studio ELSE studio END,
                original_year = COALESCE(:original_year, original_year),
                release_format = CASE WHEN :release_format != '' THEN :release_format ELSE release_format END,
                updated_at = CURRENT_TIMESTAMP
            WHERE artist = :artist AND album = :album;
        """
        with conn:
            conn.executemany(sql, album_updates)
        return len(album_updates)
    finally:
        conn.close()


def upsert_tracks_batch(tracks, db_path=None):
    """Fast batch upsert of tracks into SQLite with full acoustic and telemetry fields."""
    if not tracks:
        return 0
    ldb = _ldb()
    target_db = ldb.DB_PATH if db_path is None else db_path
    ldb.init_db(target_db)
    conn = ldb.get_connection(target_db)

    sanitized = []
    for t in tracks:
        row = dict(t)
        orig_yr = row.get("original_year") or row.get("year")
        row.setdefault("original_year", orig_yr)
        row.setdefault("year", orig_yr)
        row.setdefault("genres", "[]")
        row.setdefault("moods", "[]")
        row.setdefault("styles", "[]")
        row.setdefault("release_format", "Album")
        row.setdefault("studio", "")
        row.setdefault("country", "")
        row.setdefault("user_rating", 0.0)
        row.setdefault("view_count", 0)
        row.setdefault("last_viewed_at", 0)
        row.setdefault("added_at", 0)
        row.setdefault("is_favorite", 0)
        row.setdefault("has_sonic", 0)
        row.setdefault("is_live", 0)
        row.setdefault("is_holiday", 0)
        row.setdefault("album_critic_rating", 0.0)
        row.setdefault("skip_count", 0)
        row.setdefault("last_skipped_at", 0)
        row.setdefault("global_rating_count", 0)
        row.setdefault("artist_max_rating_count", 1)
        row.setdefault("loudness_lufs", None)
        row.setdefault("lra_lu", None)
        row.setdefault("peak_amplitude", None)
        row.setdefault("replay_gain_db", None)
        row.setdefault("has_synced_lyrics", 0)
        row.setdefault("stream_hydrated", 1 if row.get("loudness_lufs") is not None else 0)
        row.setdefault("bpm", None)
        row.setdefault("musical_key", None)
        row.setdefault("musical_scale", None)
        row.setdefault("camelot_key", None)
        row.setdefault("bpm_source", None)
        row.setdefault("audiomuse_fp", None)
        row.setdefault("danceability", None)

        if "acoustic_energy_score" not in row or row["acoustic_energy_score"] is None:
            row["acoustic_energy_score"] = ldb.compute_acoustic_energy_score(
                row.get("loudness_lufs"), row.get("lra_lu"), row.get("original_year")
            )
        if "affinity_score" not in row or row["affinity_score"] is None:
            row["affinity_score"] = ldb.compute_affinity_score(
                row.get("view_count"), row.get("user_rating"), row.get("skip_count"), row.get("last_skipped_at")
            )
        if "deep_cut_score" not in row or row["deep_cut_score"] is None:
            row["deep_cut_score"] = ldb.compute_deep_cut_score(
                row.get("global_rating_count"), row.get("artist_max_rating_count"), row.get("album_critic_rating"), row.get("view_count")
            )
        sanitized.append(row)

    sql = """
        INSERT INTO tracks (
            rating_key, title, artist, album, year, duration_ms,
            genres, moods, styles, user_rating, view_count,
            last_viewed_at, added_at, is_favorite, has_sonic, is_live, is_holiday,
            original_year, release_format, studio, country, album_critic_rating,
            skip_count, last_skipped_at, global_rating_count, artist_max_rating_count,
            loudness_lufs, lra_lu, peak_amplitude, replay_gain_db, has_synced_lyrics,
            affinity_score, deep_cut_score, acoustic_energy_score, stream_hydrated,
            bpm, bpm_source, updated_at
        ) VALUES (
            :rating_key, :title, :artist, :album, :year, :duration_ms,
            :genres, :moods, :styles, :user_rating, :view_count,
            :last_viewed_at, :added_at, :is_favorite, :has_sonic, :is_live, :is_holiday,
            :original_year, :release_format, :studio, :country, :album_critic_rating,
            :skip_count, :last_skipped_at, :global_rating_count, :artist_max_rating_count,
            :loudness_lufs, :lra_lu, :peak_amplitude, :replay_gain_db, :has_synced_lyrics,
            :affinity_score, :deep_cut_score, :acoustic_energy_score, :stream_hydrated,
            :bpm, :bpm_source, CURRENT_TIMESTAMP
        ) ON CONFLICT(rating_key) DO UPDATE SET
            title=excluded.title, artist=excluded.artist, album=excluded.album,
            year=excluded.year, duration_ms=excluded.duration_ms, genres=excluded.genres,
            moods=excluded.moods, styles=excluded.styles, user_rating=excluded.user_rating,
            view_count=excluded.view_count,
            last_viewed_at=CASE WHEN excluded.last_viewed_at > 0 THEN excluded.last_viewed_at ELSE tracks.last_viewed_at END,
            added_at=CASE WHEN excluded.added_at > 0 THEN excluded.added_at ELSE tracks.added_at END,
            is_favorite=excluded.is_favorite,
            has_sonic=excluded.has_sonic, is_live=excluded.is_live, is_holiday=excluded.is_holiday,
            original_year=COALESCE(excluded.original_year, tracks.original_year),
            release_format=COALESCE(excluded.release_format, tracks.release_format),
            studio=COALESCE(excluded.studio, tracks.studio),
            country=COALESCE(excluded.country, tracks.country),
            album_critic_rating=COALESCE(excluded.album_critic_rating, tracks.album_critic_rating),
            skip_count=COALESCE(excluded.skip_count, tracks.skip_count),
            last_skipped_at=COALESCE(excluded.last_skipped_at, tracks.last_skipped_at),
            global_rating_count=COALESCE(excluded.global_rating_count, tracks.global_rating_count),
            artist_max_rating_count=COALESCE(excluded.artist_max_rating_count, tracks.artist_max_rating_count),
            loudness_lufs=COALESCE(excluded.loudness_lufs, tracks.loudness_lufs),
            lra_lu=COALESCE(excluded.lra_lu, tracks.lra_lu),
            peak_amplitude=COALESCE(excluded.peak_amplitude, tracks.peak_amplitude),
            replay_gain_db=COALESCE(excluded.replay_gain_db, tracks.replay_gain_db),
            has_synced_lyrics=COALESCE(excluded.has_synced_lyrics, tracks.has_synced_lyrics),
            affinity_score=COALESCE(excluded.affinity_score, tracks.affinity_score),
            deep_cut_score=COALESCE(excluded.deep_cut_score, tracks.deep_cut_score),
            acoustic_energy_score=COALESCE(excluded.acoustic_energy_score, tracks.acoustic_energy_score),
            stream_hydrated=CASE WHEN excluded.stream_hydrated = 1 THEN 1 ELSE tracks.stream_hydrated END,
            bpm=CASE WHEN tracks.bpm_source IN ('audiomuse', 'audiomuse+navidrome') AND excluded.bpm_source = 'navidrome_tag' THEN tracks.bpm ELSE COALESCE(excluded.bpm, tracks.bpm) END,
            bpm_source=CASE WHEN tracks.bpm_source IN ('audiomuse', 'audiomuse+navidrome') AND excluded.bpm_source = 'navidrome_tag' THEN tracks.bpm_source ELSE COALESCE(excluded.bpm_source, tracks.bpm_source) END,
            updated_at=CURRENT_TIMESTAMP;
    """
    try:
        with conn:
            conn.executemany(sql, sanitized)
        return len(tracks)
    finally:
        conn.close()


upsert_tracks = upsert_tracks_batch
