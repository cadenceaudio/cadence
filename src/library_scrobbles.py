"""Scrobble events and effective play counts.

Split out of library_db.py; everything is re-exported from library_db (import library_db, not library_scrobbles, to avoid the cycle).
Helpers are called as `lb.<name>` so patches on `library_db.<name>` keep working.
"""
from config import DB_PATH
from typing import Any, Dict, List, Optional

import library_db as lb


def record_scrobble_events(scrobbles: List[Dict[str, Any]], provider: str = "lastfm", db_path=DB_PATH) -> int:
    """
    Ingests external scrobbles into the track_scrobble_telemetry sidecar table.
    Evaluates timestamp collisions vs local plays (within +-300s) to distinguish
    true external listens from local server echoes.
    Increments raw_total_scrobbles for all matched listens, and external_only_scrobbles
    only for confirmed non-echo plays.
    Never mutates or overwrites immutable tracks.view_count.
    """
    if not scrobbles:
        return 0
    lb.init_db(db_path)
    conn = lb.get_connection(db_path)
    updated_count = 0
    try:
        with conn:
            for scrob in scrobbles:
                title = scrob.get("title", "")
                artist = scrob.get("artist", "")
                uts = int(scrob.get("uts") or scrob.get("timestamp") or 0)
                mbid = scrob.get("mbid") or ""
                if not title or not artist:
                    continue

                trk = lb.find_track_by_title_artist(title, artist, db_path=db_path)
                if not trk:
                    continue

                rk = trk["rating_key"]
                last_viewed = int(trk.get("last_viewed_at") or 0)

                # Check timestamp proximity: if scrobble timestamp matches last_viewed_at within 300s, it's a local echo
                is_echo = False
                if uts > 0 and last_viewed > 0:
                    if abs(uts - last_viewed) <= 300:
                        is_echo = True

                conn.execute("""
                    INSERT INTO track_scrobble_telemetry (
                        track_id, recording_mbid, raw_total_scrobbles, external_only_scrobbles,
                        last_scrobbled_at, provider, updated_at
                    ) VALUES (?, ?, 1, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(track_id) DO UPDATE SET
                        raw_total_scrobbles = track_scrobble_telemetry.raw_total_scrobbles + 1,
                        external_only_scrobbles = track_scrobble_telemetry.external_only_scrobbles + excluded.external_only_scrobbles,
                        last_scrobbled_at = MAX(track_scrobble_telemetry.last_scrobbled_at, excluded.last_scrobbled_at),
                        recording_mbid = CASE WHEN excluded.recording_mbid != '' THEN excluded.recording_mbid ELSE track_scrobble_telemetry.recording_mbid END,
                        updated_at = CURRENT_TIMESTAMP;
                """, (rk, mbid, 0 if is_echo else 1, uts, provider))
                updated_count += 1
        return updated_count
    finally:
        conn.close()


def get_effective_plays(rating_key: int, scrobble_mode: str = "hybrid", db_path=DB_PATH) -> int:
    """
    [Deprecated: use play_ledger / tracks.organic_plays]
    Returns effective play count for a track projected based on active scrobble_mode or ledger.
    """
    lb.init_db(db_path)
    conn = lb.get_connection(db_path)
    try:
        row = conn.execute("""
            SELECT 
                t.view_count,
                t.organic_plays,
                COALESCE(s.raw_total_scrobbles, 0) as raw_scrobbles,
                COALESCE(s.external_only_scrobbles, 0) as ext_scrobbles
            FROM tracks t
            LEFT JOIN track_scrobble_telemetry s ON t.rating_key = s.track_id
            WHERE t.rating_key = ?;
        """, (rating_key,)).fetchone()
        if not row:
            return 0
        local_plays = int(row["view_count"] or 0)
        raw_scrobbles = int(row["raw_scrobbles"] or 0)
        ext_scrobbles = int(row["ext_scrobbles"] or 0)

        mode = (scrobble_mode or "hybrid").lower()
        if mode == "hybrid":
            if row["organic_plays"] is not None and int(row["organic_plays"]) > 0:
                return int(row["organic_plays"])
            return local_plays + ext_scrobbles
        elif mode == "external_only":
            return ext_scrobbles
        elif mode == "full":
            return local_plays + raw_scrobbles
        else:
            return local_plays
    finally:
        conn.close()


def clear_scrobble_telemetry(provider: Optional[str] = None, db_path=DB_PATH) -> int:
    """
    Purges external scrobble telemetry from track_scrobble_telemetry without modifying
    immutable local media server playback history (tracks.view_count).
    Also resets the scrobble sync watermark in sync_state and purges client cache.
    """
    lb.init_db(db_path)
    conn = lb.get_connection(db_path)
    deleted = 0
    try:
        with conn:
            if provider:
                cur = conn.execute("DELETE FROM track_scrobble_telemetry WHERE provider = ?;", (provider,))
                conn.execute("DELETE FROM sync_state WHERE section_id = ?;", (f"scrobbles_{provider}",))
            else:
                cur = conn.execute("DELETE FROM track_scrobble_telemetry;")
                conn.execute("DELETE FROM sync_state WHERE section_id LIKE 'scrobbles_%';")
            deleted = cur.rowcount

        # Also clean up client cache if Last.fm
        try:
            import lastfm_client
            lastfm_client.clear_cached_scrobbles()
        except Exception:
            pass

        return deleted
    finally:
        conn.close()
