"""src/play_ledger.py
Unified play ledger and push tracking in SQLite.

Provides:
1. `cadence_pushes`: records per-track pushes with active windows.
2. `play_events`: records play history with true origin ('organic' vs 'cadence')
   and dedupes Last.fm scrobbles against Plex plays within +-300s.
3. Ingestion pipelines:
   - Plex history from pulse.outcomes.fetch_plex_history.
   - Last.fm history: paged full-history backfill once, then watermark sync.
   - Non-library scrobbles store artist for Apple Music artist popularity.
"""
from __future__ import annotations

import sqlite3
import time
from typing import Any, Dict, List, Optional, Sequence, Tuple

import config
from config import DB_PATH
import library_db as lb
import listenbrainz_client
import logger as central_logger
import popularity
import scrobble_health

logger = central_logger.get_logger("play_ledger", category="LEDGER")


def init_ledger_tables(conn: sqlite3.Connection) -> None:
    """Creates the play_events and cadence_pushes tables and indexes."""
    with conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS cadence_pushes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id INTEGER NOT NULL,
                pushed_at INTEGER NOT NULL,
                origin TEXT NOT NULL,
                playlist_title TEXT NOT NULL,
                active_until INTEGER NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_cadence_pushes_lookup ON cadence_pushes(track_id, pushed_at, active_until);")
        conn.execute("""
            CREATE TABLE IF NOT EXISTS play_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                track_id INTEGER,
                artist TEXT NOT NULL,
                played_at INTEGER NOT NULL,
                source TEXT NOT NULL,
                origin TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_play_events_track ON play_events(track_id);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_play_events_artist ON play_events(artist);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_play_events_played_at ON play_events(played_at);")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_play_events_source_played ON play_events(source, played_at);")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_play_events_dedupe ON play_events(source, track_id, played_at) WHERE track_id IS NOT NULL;")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_play_events_dedupe_null ON play_events(source, artist, played_at) WHERE track_id IS NULL;")


def record_cadence_push(
    tracks: Sequence[Any],
    origin: str,
    playlist_title: str,
    pushed_at: Optional[int] = None,
    active_until: Optional[int] = None,
    active_duration_s: int = 86400,
    db_path: Optional[str] = None,
) -> int:
    """Records tracks pushed by Cadence with their active window."""
    if not tracks:
        return 0
    import library_db as lb
    target_db = db_path or DB_PATH
    lb.init_db(target_db)
    conn = lb.get_connection(target_db)
    init_ledger_tables(conn)

    now_ts = int(time.time() if pushed_at is None else pushed_at)
    until_ts = int((now_ts + active_duration_s) if active_until is None else active_until)

    rows: List[Tuple[int, int, str, str, int]] = []
    for t in tracks:
        rk: Optional[int] = None
        if isinstance(t, dict):
            rk = t.get("rating_key") or t.get("track_id") or t.get("id")
        elif isinstance(t, (int, str)):
            try:
                rk = int(t)
            except ValueError:
                pass
        if rk is not None:
            rows.append((int(rk), now_ts, str(origin), str(playlist_title), until_ts))

    if not rows:
        return 0
    try:
        with conn:
            conn.executemany(
                "INSERT INTO cadence_pushes (track_id, pushed_at, origin, playlist_title, active_until) VALUES (?, ?, ?, ?, ?);",
                rows,
            )
        return len(rows)
    finally:
        conn.close()


def is_cadence_origin(track_id: Optional[int], played_at: int, conn: sqlite3.Connection) -> bool:
    """Returns True if track was in an active Cadence push when played."""
    if track_id is None:
        return False
    row = conn.execute(
        "SELECT 1 FROM cadence_pushes WHERE track_id = ? AND pushed_at <= ? AND active_until >= ? LIMIT 1;",
        (int(track_id), int(played_at), int(played_at)),
    ).fetchone()
    return bool(row)


def sync_plex_history(
    since_epoch: Optional[int] = None,
    db_path: Optional[str] = None,
    fetch_fn: Optional[Any] = None,
    max_lookback_s: Optional[int] = None,
) -> int:
    """Ingests Plex play history into play_events, determining origin from cadence_pushes."""
    import library_db as lb
    target_db = db_path or DB_PATH
    lb.init_db(target_db)
    conn = lb.get_connection(target_db)
    init_ledger_tables(conn)
    try:
        cur_w = 0
        w_row = conn.execute("SELECT last_sync_epoch FROM sync_state WHERE section_id = 'ledger_plex';").fetchone()
        if w_row:
            cur_w = int(w_row["last_sync_epoch"] or 0)
        fallback_window = max_lookback_s if max_lookback_s is not None else 90 * 86400
        floor_epoch = int(time.time() - fallback_window)
        start_epoch = since_epoch if since_epoch is not None else (max(cur_w, floor_epoch) if (cur_w > 0 and max_lookback_s is not None) else (cur_w if cur_w > 0 else floor_epoch))

        if fetch_fn is not None:
            history = fetch_fn(start_epoch)
        else:
            from pulse import outcomes
            history = outcomes.fetch_plex_history(start_epoch)

        if not history:
            return 0

        rks = [int(p["rating_key"]) for p in history if "rating_key" in p]
        artist_map: Dict[int, str] = {}
        duration_map: Dict[int, int] = {}
        if rks:
            marks = ",".join("?" for _ in rks)
            for r in conn.execute(f"SELECT rating_key, artist, duration_ms FROM tracks WHERE rating_key IN ({marks});", rks).fetchall():
                rk_i = int(r["rating_key"])
                artist_map[rk_i] = r["artist"]
                duration_map[rk_i] = int((r["duration_ms"] or 0) / 1000) if r["duration_ms"] else 0

        inserted = 0
        max_ts = cur_w
        with conn:
            for item in history:
                rk = int(item.get("rating_key") or 0)
                ts = int(item.get("viewed_at") or 0)
                if not rk or not ts:
                    continue
                max_ts = max(max_ts, ts)
                if _is_burst_duplicate(rk, ts, duration_map.get(rk, 0), conn):
                    continue
                art = artist_map.get(rk, "Unknown Artist")
                orig = "cadence" if is_cadence_origin(rk, ts, conn) else "organic"

                cur = conn.execute(
                    "INSERT OR IGNORE INTO play_events (track_id, artist, played_at, source, origin) VALUES (?, ?, ?, 'plex', ?);",
                    (rk, art, ts, orig),
                )
                if cur.rowcount > 0:
                    inserted += 1

            conn.execute(
                """
                INSERT INTO sync_state (section_id, last_sync_epoch, updated_at) VALUES ('ledger_plex', ?, CURRENT_TIMESTAMP)
                ON CONFLICT(section_id) DO UPDATE SET last_sync_epoch = MAX(sync_state.last_sync_epoch, excluded.last_sync_epoch), updated_at = CURRENT_TIMESTAMP;
                """,
                (max_ts,),
            )
        return inserted
    finally:
        conn.close()


def _track_duration_s(track_id: Optional[int], conn: sqlite3.Connection) -> int:
    if track_id is None:
        return 0
    row = conn.execute("SELECT duration_ms FROM tracks WHERE rating_key = ? LIMIT 1;", (int(track_id),)).fetchone()
    return int((row["duration_ms"] or 0) / 1000) if row and row["duration_ms"] else 0


def _is_burst_duplicate(track_id: Optional[int], played_at: int, duration_s: int, conn: sqlite3.Connection) -> bool:
    """Rejects rapid duplicate scrobbles of the same track inside max(60s, track_duration)."""
    if track_id is None or played_at <= 0:
        return False
    window = max(60, int(duration_s or 0))
    row = conn.execute(
        "SELECT 1 FROM play_events WHERE track_id = ? AND ABS(played_at - ?) < ? LIMIT 1;",
        (int(track_id), int(played_at), window),
    ).fetchone()
    return bool(row)


def _is_plex_echo(track_id: int, uts: int, conn: sqlite3.Connection) -> bool:
    """Checks whether a play for track_id occurred on Plex within +-300 seconds."""
    row = conn.execute(
        "SELECT 1 FROM play_events WHERE track_id = ? AND source = 'plex' AND ABS(played_at - ?) <= 300 LIMIT 1;",
        (track_id, uts),
    ).fetchone()
    return bool(row)


def _is_scrobble_echo(track_id: Optional[int], artist: str, uts: int, other_source: str, conn: sqlite3.Connection) -> bool:
    """True when the other scrobble service already logged this play within +-300s.

    Many users scrobble to both Last.fm and ListenBrainz, so one play arrives twice.
    Matched tracks compare on track_id; unmatched ones fall back to the artist name.
    """
    if track_id is not None:
        sql, args = "SELECT 1 FROM play_events WHERE track_id = ? AND source = ? AND ABS(played_at - ?) <= 300 LIMIT 1;", (track_id, other_source, uts)
    else:
        sql = ("SELECT 1 FROM play_events WHERE track_id IS NULL AND LOWER(artist) = LOWER(?) AND source = ? "
               "AND ABS(played_at - ?) <= 300 LIMIT 1;")
        args = (artist, other_source, uts)
    return bool(conn.execute(sql, args).fetchone())


def sync_lastfm_history(
    username: Optional[str] = None,
    api_key: Optional[str] = None,
    max_pages: int = 50,
    db_path: Optional[str] = None,
    client_mod: Optional[Any] = None,
) -> int:
    """Ingests Last.fm scrobbles into play_events, deduping vs Plex plays within +-300s."""
    import library_db as lb
    lfm = client_mod if client_mod is not None else __import__("lastfm_client")
    u = lfm._get_username(username)
    k = lfm._get_api_key(api_key)
    if not u or not k:
        return 0

    target_db = db_path or DB_PATH
    lb.init_db(target_db)
    conn = lb.get_connection(target_db)
    init_ledger_tables(conn)

    try:
        cur_w = 0
        w_row = conn.execute("SELECT last_sync_epoch FROM sync_state WHERE section_id = 'ledger_lastfm';").fetchone()
        if w_row:
            cur_w = int(w_row["last_sync_epoch"] or 0)

        is_incremental = cur_w > 0
        max_ts = cur_w
        inserted = 0
        page = 1
        total_pages = 1

        while page <= min(total_pages, max_pages):
            params: Dict[str, Any] = {"method": "user.getRecentTracks", "user": u, "api_key": k, "limit": 200, "page": page}
            if is_incremental:
                params["from"] = cur_w + 1

            res = lfm._send_lastfm_request(params, cache_ttl=0)
            if not res or not res.get("success"):
                break

            data = res.get("data", {}).get("recenttracks", {})
            try:
                total_pages = int(data.get("@attr", {}).get("totalPages", 1) or 1)
            except (ValueError, TypeError):
                total_pages = 1

            track_nodes = data.get("track", [])
            if isinstance(track_nodes, dict):
                track_nodes = [track_nodes]
            if not track_nodes:
                break

            with conn:
                for node in track_nodes:
                    if str(node.get("@attr", {}).get("nowplaying", "")).lower() == "true":
                        continue
                    title = node.get("name", "").strip()
                    art_node = node.get("artist", {})
                    artist = art_node.get("#text", "").strip() if isinstance(art_node, dict) else str(art_node).strip()
                    try:
                        uts = int(node.get("date", {}).get("uts", 0) or 0)
                    except (ValueError, TypeError):
                        uts = 0
                    if not title or not artist or uts <= 0:
                        continue
                    max_ts = max(max_ts, uts)

                    trk = lb.find_track_by_title_artist(title, artist, db_path=target_db)
                    rk: Optional[int] = int(trk["rating_key"]) if trk else None
                    can_art = trk.get("artist") or artist if trk else artist

                    if rk is not None and _is_plex_echo(rk, uts, conn):
                        continue
                    if _is_scrobble_echo(rk, can_art, uts, "listenbrainz", conn):
                        continue
                    if rk is not None and _is_burst_duplicate(rk, uts, _track_duration_s(rk, conn), conn):
                        continue

                    cur = conn.execute(
                        "INSERT OR IGNORE INTO play_events (track_id, artist, played_at, source, origin) VALUES (?, ?, ?, 'lastfm', 'organic');",
                        (rk, can_art, uts),
                    )
                    if cur.rowcount > 0:
                        inserted += 1
            page += 1

        if max_ts > cur_w:
            with conn:
                conn.execute(
                    """
                    INSERT INTO sync_state (section_id, last_sync_epoch, updated_at) VALUES ('ledger_lastfm', ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(section_id) DO UPDATE SET last_sync_epoch = MAX(sync_state.last_sync_epoch, excluded.last_sync_epoch), updated_at = CURRENT_TIMESTAMP;
                    """,
                    (max_ts,),
                )
        return inserted
    finally:
        conn.close()


def get_recent_organic_plays(since_epoch: float, db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    """Returns organic play events since `since_epoch` for listening cues."""
    import library_db as lb
    target_db = db_path or DB_PATH
    lb.init_db(target_db)
    conn = lb.get_connection(target_db)
    init_ledger_tables(conn)
    try:
        rows = conn.execute(
            "SELECT track_id, artist, played_at, source FROM play_events WHERE origin = 'organic' AND played_at >= ? ORDER BY played_at DESC;",
            (int(since_epoch),),
        ).fetchall()
        return [{"track_id": r["track_id"], "artist": r["artist"], "played_at": int(r["played_at"]), "source": r["source"]} for r in rows]
    finally:
        conn.close()


def sync_listenbrainz_history(
    username: Optional[str] = None,
    user_token: Optional[str] = None,
    max_count: int = 200,
    db_path: Optional[str] = None,
    client_mod: Optional[Any] = None,
) -> int:
    """Ingests ListenBrainz scrobbles into play_events, deduping vs Plex plays within +-300s."""
    lb_client = client_mod or listenbrainz_client
    target_db = db_path or DB_PATH
    lb.init_db(target_db)
    conn = lb.get_connection(target_db)
    init_ledger_tables(conn)
    try:
        w_row = conn.execute("SELECT last_sync_epoch FROM sync_state WHERE section_id = 'ledger_listenbrainz';").fetchone()
        cur_w = int(w_row["last_sync_epoch"] or 0) if w_row else 0

        listens: List[Dict[str, Any]] = []
        cursor_max_ts: Optional[int] = None
        remaining = max(1, int(max_count))
        while remaining > 0:
            batch_limit = min(remaining, 100)
            kwargs: Dict[str, Any] = {"username": username, "count": batch_limit, "user_token": user_token}
            if cursor_max_ts is not None:
                kwargs["max_ts"] = cursor_max_ts
            elif cur_w > 0:
                kwargs["min_ts"] = cur_w
            batch = lb_client.get_user_listens(**kwargs) or []
            if not batch:
                break
            listens.extend(batch)
            remaining -= len(batch)
            if len(batch) < batch_limit:
                break
            oldest_ts = min(int(x.get("uts") or 0) for x in batch if int(x.get("uts") or 0) > 0)
            if oldest_ts <= 0 or (cursor_max_ts is not None and oldest_ts >= cursor_max_ts):
                break
            cursor_max_ts = oldest_ts

        if not listens:
            return 0

        match_cache: Dict[Tuple[str, str], Optional[int]] = {}
        inserted = 0
        max_ts = cur_w
        with conn:
            for item in listens:
                title = str(item.get("title") or "").strip()
                artist = str(item.get("artist") or "").strip()
                uts = int(item.get("uts") or 0)
                if not title or not artist or uts <= 0:
                    continue
                if cur_w > 0 and uts <= cur_w:
                    continue
                max_ts = max(max_ts, uts)

                key = (title.lower(), artist.lower())
                if key not in match_cache:
                    hit = lb.find_track_by_title_artist(title, artist, db_path=target_db)
                    match_cache[key] = int(hit["rating_key"]) if hit and hit.get("rating_key") is not None else None
                tid = match_cache[key]

                if tid is not None and _is_plex_echo(tid, uts, conn):
                    continue
                if _is_scrobble_echo(tid, artist, uts, "lastfm", conn):
                    continue
                if tid is not None and _is_burst_duplicate(tid, uts, _track_duration_s(tid, conn), conn):
                    continue
                orig = "cadence" if is_cadence_origin(tid, uts, conn) else "organic"
                cur = conn.execute(
                    "INSERT OR IGNORE INTO play_events (track_id, artist, played_at, source, origin) VALUES (?, ?, ?, 'listenbrainz', ?);",
                    (tid, artist, uts, orig),
                )
                if cur.rowcount > 0:
                    inserted += 1

            if max_ts > cur_w:
                conn.execute(
                    """
                    INSERT INTO sync_state (section_id, last_sync_epoch, updated_at) VALUES ('ledger_listenbrainz', ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(section_id) DO UPDATE SET last_sync_epoch = MAX(sync_state.last_sync_epoch, excluded.last_sync_epoch), updated_at = CURRENT_TIMESTAMP;
                    """,
                    (max_ts,),
                )
        return inserted
    finally:
        conn.close()


def sync_all_ledgers(db_path: Optional[str] = None, max_plex_lookback_s: Optional[int] = None) -> Dict[str, Any]:
    """Syncs Plex, Last.fm, and ListenBrainz history into the ledger, then materializes popularity."""
    p_count = 0
    l_count = 0
    lb_count = 0
    try:
        p_count = sync_plex_history(db_path=db_path, max_lookback_s=max_plex_lookback_s)
    except Exception as e:
        logger.debug(f"[LEDGER] Plex sync skipped or failed: {e}")
    try:
        l_count = sync_lastfm_history(db_path=db_path)
    except Exception as e:
        logger.debug(f"[LEDGER] Last.fm sync skipped or failed: {e}")
    try:
        if config.listenbrainz_enabled():
            lb_count = sync_listenbrainz_history(db_path=db_path)
    except Exception as e:
        logger.debug(f"[LEDGER] ListenBrainz sync skipped or failed: {e}")
    mat = popularity.materialize_popularity(db_path=db_path)
    if db_path is None:  # live library only: tests and alternate DBs never raise real alerts
        scrobble_health.check_quietly()
    return {
        "plex_plays_synced": p_count,
        "lastfm_plays_synced": l_count,
        "listenbrainz_plays_synced": lb_count,
        "popularity": mat,
    }


def circadian_profile(target_hour: Optional[int] = None, window_hours: int = 2, days: int = 60, db_path: Optional[str] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """Convenience wrapper returning the user's hour-of-day organic listening profile."""
    from dj import signal_mining
    return signal_mining.circadian_profile(target_hour=target_hour, window_hours=window_hours, days=days, db_path=db_path, now=now)
