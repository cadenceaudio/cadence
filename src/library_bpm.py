"""
src/library_bpm.py
Multi-source BPM, Camelot harmonic key, and danceability hydration.
Precedence: AudioMuse-AI -> Navidrome Tags (direct + cross-DB fill) -> Isolated Deezer Fallback.
"""
from __future__ import annotations

import os
import re
import sqlite3
import time
from typing import Any, Dict, List, Optional, Tuple

import bpm_navidrome
import config
from dj import audiomuse_client
import library_db

try:
    import bpm_deezer
except ImportError:  # Allows removing src/bpm_deezer.py cleanly with zero breakage
    bpm_deezer = None

_MAJOR_CAMELOT = {
    "B": "1B", "CB": "1B", "F#": "2B", "GB": "2B", "C#": "3B", "DB": "3B",
    "G#": "4B", "AB": "4B", "D#": "5B", "EB": "5B", "A#": "6B", "BB": "6B",
    "F": "7B", "E#": "7B", "C": "8B", "B#": "8B", "G": "9B", "D": "10B",
    "A": "11B", "E": "12B", "FB": "12B",
}
_MINOR_CAMELOT = {
    "G#": "1A", "AB": "1A", "D#": "2A", "EB": "2A", "A#": "3A", "BB": "3A",
    "F": "4A", "E#": "4A", "C": "5A", "B#": "5A", "G": "6A", "D": "7A",
    "A": "8A", "E": "9A", "FB": "9A", "B": "10A", "CB": "10A",
    "F#": "11A", "GB": "11A", "C#": "12A", "DB": "12A",
}
_RETRY_MISS_TTL_S = 30 * 86400


def sanitize_bpm(val: Any) -> Optional[float]:
    try:
        b = float(val)
    except (TypeError, ValueError):
        return None
    return round(b, 2) if 40.0 <= b <= 240.0 else None


def to_camelot(key: Any, scale: Any) -> Optional[str]:
    if not key or not scale:
        return None
    k = str(key).strip().upper().replace("♯", "#").replace("♭", "B")
    s = str(scale).strip().lower()
    if s.startswith("maj"):
        return _MAJOR_CAMELOT.get(k)
    if s.startswith("min"):
        return _MINOR_CAMELOT.get(k)
    return None


def parse_danceability(other_features: Any) -> Optional[float]:
    if not other_features:
        return None
    for part in str(other_features).split(","):
        if ":" in part:
            k, v = part.split(":", 1)
            if k.strip().lower() in ("danceable", "danceability"):
                try:
                    val = float(v.strip())
                    return max(0.0, min(1.0, val))
                except ValueError:
                    return None
    return None


def _norm_sig(artist: Any, title: Any) -> Tuple[str, str]:
    na = library_db.normalize_artist_name(str(artist or "")).strip().lower()
    nt = re.sub(r"\s*[\(\[].*?[\)\]]", "", str(title or "").strip().lower())
    nt = re.sub(r"[^a-z0-9]+", " ", nt).strip()
    return na, nt


def coverage(db_path: Optional[str] = None) -> Dict[str, Any]:
    path = db_path or config.get_active_db_path() or library_db.DB_PATH
    library_db.init_db(path)
    conn = library_db.get_connection(path)
    try:
        row = conn.execute(
            "SELECT COUNT(*) AS total, SUM(CASE WHEN bpm IS NOT NULL AND bpm > 0 THEN 1 ELSE 0 END) AS bpm_tracks, "
            "SUM(CASE WHEN camelot_key IS NOT NULL AND camelot_key != '' THEN 1 ELSE 0 END) AS camelot_tracks FROM tracks"
        ).fetchone()
        src_rows = conn.execute(
            "SELECT COALESCE(bpm_source, '') AS src, COUNT(*) AS cnt FROM tracks WHERE bpm IS NOT NULL AND bpm > 0 GROUP BY src"
        ).fetchall()
    finally:
        conn.close()

    total = int(row["total"] or 0)
    bpm_tracks = int(row["bpm_tracks"] or 0)
    camelot_tracks = int(row["camelot_tracks"] or 0)
    by_source = {str(r["src"] or "unknown"): int(r["cnt"] or 0) for r in src_rows}
    deezer_health = bpm_deezer.get_health() if bpm_deezer is not None else {"status": "removed", "needs_attention": False}
    return {
        "total_tracks": total, "bpm_tracks": bpm_tracks,
        "bpm_coverage_pct": round((bpm_tracks / total * 100.0), 1) if total > 0 else 0.0,
        "camelot_tracks": camelot_tracks,
        "camelot_coverage_pct": round((camelot_tracks / total * 100.0), 1) if total > 0 else 0.0,
        "by_source": by_source,
        "deezer_enabled": bool(bpm_deezer is not None and bpm_deezer.is_enabled()),
        "deezer_health": deezer_health,
    }


def _build_track_resolvers(conn: sqlite3.Connection) -> Tuple[Dict[int, Dict[str, Any]], Dict[str, int], Dict[Tuple[str, str], int]]:
    rows = conn.execute(
        "SELECT rating_key, artist, title, bpm, bpm_source, audiomuse_fp, loudness_lufs FROM tracks"
    ).fetchall()
    by_rk: Dict[int, Dict[str, Any]] = {}
    by_sig: Dict[Tuple[str, str], int] = {}
    for r in rows:
        rk = int(r["rating_key"])
        by_rk[rk] = dict(r)
        sig = _norm_sig(r["artist"], r["title"])
        if sig[0] and sig[1] and sig not in by_sig:
            by_sig[sig] = rk
    by_srv: Dict[str, int] = {}
    try:
        for sr in conn.execute("SELECT server_id, rating_key FROM server_ids").fetchall():
            by_srv[str(sr["server_id"])] = int(sr["rating_key"])
    except sqlite3.Error:
        pass
    return by_rk, by_srv, by_sig


def _resolve_rk(item: Dict[str, Any], by_rk: Dict[int, Any], by_srv: Dict[str, int], by_sig: Dict[Tuple[str, str], int]) -> Optional[int]:
    tid = str(item.get("id") or "").strip()
    if tid in by_srv:
        return by_srv[tid]
    if tid.isdigit() and int(tid) in by_rk:
        return int(tid)
    sig = _norm_sig(item.get("artist") or item.get("album_artist"), item.get("title"))
    return by_sig.get(sig)


def _fetch_audiomuse_delta_ids(by_rk: Dict[int, Any], by_srv: Dict[str, int], deadline: float) -> Optional[List[str]]:
    changed_ids: List[str] = []
    page = 1
    while time.monotonic() < deadline:
        res = audiomuse_client._request_json(f"/api/sync?fields=index&page={page}", method="GET", timeout=8.0)
        if not isinstance(res, dict) or not isinstance(res.get("tracks"), list):
            return None
        for item in res["tracks"]:
            tid = str(item.get("id") or "").strip()
            fp = str(item.get("fp") or "").strip()
            if not tid:
                continue
            rk = by_srv.get(tid) or (int(tid) if tid.isdigit() and int(tid) in by_rk else None)
            if rk is None:
                continue
            existing = by_rk.get(rk) or {}
            if not existing.get("bpm") or (fp and existing.get("audiomuse_fp") != fp):
                changed_ids.append(tid)
        if not res.get("has_more"):
            return changed_ids
        nxt = res.get("next_page")
        page = int(nxt) if nxt else (page + 1)
        if page > 600:
            break
    return changed_ids


def _prepare_am_updates(
    items: List[Dict[str, Any]],
    by_rk: Dict[int, Any],
    by_srv: Dict[str, int],
    by_sig: Dict[Tuple[str, str], int],
    now: int,
) -> List[Dict[str, Any]]:
    updates: List[Dict[str, Any]] = []
    for item in items:
        rk = _resolve_rk(item, by_rk, by_srv, by_sig)
        if rk is None:
            continue
        tempo = sanitize_bpm(item.get("tempo"))
        key = str(item.get("key") or "").strip() or None
        scale = str(item.get("scale") or "").strip().lower() or None
        cam = to_camelot(key, scale)
        if tempo is None and cam is None:
            continue
        existing = by_rk.get(rk) or {}
        final_bpm = tempo
        final_src = "audiomuse"
        ex_bpm = existing.get("bpm")
        ex_src = str(existing.get("bpm_source") or "")
        if tempo is not None and ex_bpm and ex_src in ("navidrome_tag", "audiomuse+navidrome"):
            if bpm_navidrome.agrees_with_tag(tempo, float(ex_bpm)):
                final_bpm = round(float(ex_bpm), 2)
                final_src = "audiomuse+navidrome"
        dance = parse_danceability(item.get("other_features"))
        am_energy = item.get("energy")
        try:
            energy_val = float(am_energy) if am_energy is not None and existing.get("loudness_lufs") is None else None
        except (TypeError, ValueError):
            energy_val = None
        updates.append({
            "rating_key": rk, "bpm": final_bpm if final_bpm is not None else ex_bpm,
            "musical_key": key, "musical_scale": scale, "camelot_key": cam,
            "bpm_source": final_src if final_bpm is not None else ex_src,
            "audiomuse_fp": str(item.get("fp") or "") or None,
            "danceability": dance, "energy_val": energy_val, "bpm_checked_at": now,
        })
    return updates


def sync_audiomuse_bpm(db_path: Optional[str] = None, force_full: bool = False, budget_s: float = 45.0) -> Dict[str, Any]:
    url, _tok, enabled = audiomuse_client._get_settings()
    if not url or not enabled:
        return {"updated": 0, "skipped": "audiomuse_disabled"}
    path = db_path or config.get_active_db_path() or library_db.DB_PATH
    library_db.init_db(path)
    conn = library_db.get_connection(path)
    try:
        by_rk, by_srv, by_sig = _build_track_resolvers(conn)
        fp_count = sum(1 for r in by_rk.values() if r.get("audiomuse_fp"))
        deadline = time.monotonic() + max(2.0, budget_s)
        all_items: List[Dict[str, Any]] = []
        mode = "full"

        delta_ids: Optional[List[str]] = None
        if not force_full and fp_count > 100:
            delta_ids = _fetch_audiomuse_delta_ids(by_rk, by_srv, deadline)
        if delta_ids is not None:
            mode = "delta"
            for i in range(0, len(delta_ids), 400):
                if time.monotonic() >= deadline:
                    break
                chunk = ",".join(delta_ids[i : i + 400])
                res = audiomuse_client._request_json(f"/api/sync?include_embeddings=false&ids={chunk}", method="GET", timeout=10.0)
                if isinstance(res, dict) and isinstance(res.get("tracks"), list):
                    all_items.extend(res["tracks"])
        else:
            page = 1
            while time.monotonic() < deadline:
                res = audiomuse_client._request_json(f"/api/sync?include_embeddings=false&page={page}", method="GET", timeout=10.0)
                if not isinstance(res, dict) or not isinstance(res.get("tracks"), list):
                    break
                all_items.extend(res["tracks"])
                if not res.get("has_more"):
                    break
                nxt = res.get("next_page")
                page = int(nxt) if nxt else (page + 1)
                if page > 600:
                    break

        updates = _prepare_am_updates(all_items, by_rk, by_srv, by_sig, int(time.time()))
        if updates:
            with conn:
                conn.executemany(
                    "UPDATE tracks SET bpm = COALESCE(:bpm, bpm), musical_key = COALESCE(:musical_key, musical_key), "
                    "musical_scale = COALESCE(:musical_scale, musical_scale), camelot_key = COALESCE(:camelot_key, camelot_key), "
                    "bpm_source = COALESCE(:bpm_source, bpm_source), audiomuse_fp = COALESCE(:audiomuse_fp, audiomuse_fp), "
                    "danceability = COALESCE(:danceability, danceability), acoustic_energy_score = COALESCE(:energy_val, acoustic_energy_score), "
                    "bpm_checked_at = :bpm_checked_at, updated_at = CURRENT_TIMESTAMP WHERE rating_key = :rating_key",
                    updates,
                )
        return {"updated": len(updates), "mode": mode, "fetched": len(all_items)}
    except Exception as exc:
        return {"updated": 0, "error": str(exc)}
    finally:
        conn.close()


def cross_fill_from_navidrome_cache(db_path: Optional[str] = None, budget_s: float = 15.0) -> int:
    return bpm_navidrome.sync_navidrome_bpm_into_db(db_path=db_path, budget_s=budget_s)


def lazy_hydrate_candidates_deezer(
    candidates: List[Dict[str, Any]],
    db_path: Optional[str] = None,
    max_items: int = 20,
    budget_s: float = 3.0,
) -> int:
    if bpm_deezer is None or not bpm_deezer.is_enabled() or not candidates:
        return 0
    have_bpm = sum(1 for c in candidates if c.get("bpm"))
    if len(candidates) > 0 and (have_bpm / len(candidates)) >= 0.65:
        return 0

    now = int(time.time())
    missing = [c for c in candidates if not c.get("bpm") and (now - int(c.get("bpm_checked_at") or 0)) > _RETRY_MISS_TTL_S]
    if not missing:
        return 0

    results = bpm_deezer.lookup_tracks_lazy(missing, max_items=max_items, budget_s=budget_s)
    if not results:
        return 0

    path = db_path or config.get_active_db_path() or library_db.DB_PATH
    conn = library_db.get_connection(path)
    hit_count = 0
    try:
        db_updates: List[Tuple[Optional[float], Optional[str], int, int]] = []
        for c in missing:
            rk = int(c["rating_key"])
            if rk not in results:
                continue
            bpm_val = results[rk]
            c["bpm_checked_at"] = now
            if bpm_val is not None:
                c["bpm"] = bpm_val
                c["bpm_source"] = "deezer"
                hit_count += 1
                db_updates.append((bpm_val, "deezer", now, rk))
            else:
                db_updates.append((None, None, now, rk))
        if db_updates:
            with conn:
                conn.executemany(
                    "UPDATE tracks SET bpm = COALESCE(?, bpm), bpm_source = COALESCE(?, bpm_source), "
                    "bpm_checked_at = ?, updated_at = CURRENT_TIMESTAMP WHERE rating_key = ?",
                    db_updates,
                )
    finally:
        conn.close()
    return hit_count


def hydrate_all(
    db_path: Optional[str] = None,
    force_full: bool = False,
    budget_s: float = 45.0,
    deezer_budget_s: float = 0.0,
) -> Dict[str, Any]:
    path = db_path or config.get_active_db_path() or library_db.DB_PATH
    am_res = sync_audiomuse_bpm(db_path=path, force_full=force_full, budget_s=budget_s)
    nav_filled = cross_fill_from_navidrome_cache(db_path=path)
    dz_hits = 0
    if deezer_budget_s > 0 and bpm_deezer is not None and bpm_deezer.is_enabled():
        conn = library_db.get_connection(path)
        try:
            rows = conn.execute(
                "SELECT rating_key, artist, title, duration_ms, bpm, bpm_checked_at FROM tracks WHERE bpm IS NULL LIMIT 40"
            ).fetchall()
            dz_hits = lazy_hydrate_candidates_deezer([dict(r) for r in rows], db_path=path, max_items=30, budget_s=deezer_budget_s)
        finally:
            conn.close()
    return {
        "success": True, "audiomuse": am_res, "navidrome_cross_filled": nav_filled,
        "deezer_hits": dz_hits, **coverage(db_path=path),
    }
