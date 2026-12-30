"""
src/dj/bass_curation.py
Audiophile Headphone Bass Showcase curation strategy ("bass_showcase").
Targets 4 low-end pillars — Sub-Bass Extension, Mid-Bass Punch & Speed,
Bass Texture & Dynamics, and Warm 808s/Grooves — weighted by LRA dynamic
headroom, clean LUFS mastering, and optional AudioMuse CLAP audio search.
"""
from __future__ import annotations

import os
import sqlite3
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

import config
from config import DB_PATH
import library_db
from logger import get_logger
from dj import audiomuse_client, track_filters, track_quality

logger = get_logger("bass_curation", category="AI")

SUB_BASS_TAGS: Tuple[str, ...] = (
    "trip-hop", "dub", "ambient dub", "dubstep", "synthwave",
    "dark electronic", "indie electronic", "left-field pop", "electro", "electronic", "bass",
)
MID_BASS_PUNCH_TAGS: Tuple[str, ...] = (
    "uk garage", "garage", "drum'n'bass", "jungle", "french house", "house",
    "big beat", "funky breaks", "synth pop", "dance-rock", "alternative dance", "techno", "club/dance",
)
BASS_TEXTURE_TAGS: Tuple[str, ...] = (
    "deep funk", "funk", "post-punk", "prog-rock", "art rock", "neo-psychedelia",
    "post-bop", "hard bop", "acid jazz", "fusion", "jazz", "bass",
)
GROOVE_808_TAGS: Tuple[str, ...] = (
    "jazz-rap", "g-funk", "alternative r&b", "neo-soul", "r&b", "soul",
    "instrumental hip-hop", "downtempo", "alternative rap", "west coast rap",
    "east coast rap", "southern rap", "rap",
)

_PILLARS: Tuple[Tuple[str, Tuple[str, ...]], ...] = (
    ("sub_bass", SUB_BASS_TAGS),
    ("mid_bass", MID_BASS_PUNCH_TAGS),
    ("texture", BASS_TEXTURE_TAGS),
    ("groove_808", GROOVE_808_TAGS),
)

_COMPILATION_RE: Tuple[str, ...] = ("greatest hits", "best of", "anthology", "essential", "collection")

BASS_CLAP_QUERY = (
    "deep sub-bass extension, punchy mid-bass slam, articulated bassline texture, "
    "wide dynamic headroom, clean low-end studio master"
)

BASS_PROMPT_DIRECTIVE = (
    "METHOD (BASS SHOWCASE — SUB, PUNCH & DYNAMICS): Build an audiophile low-end showcase "
    "structured across 4 phases when duration allows: (1) Sub-Bass Extension & Rumble (20-60 Hz sustained lows), "
    "(2) Mid-Bass Punch & Speed (tight kick/synth transients), (3) Bass Texture & Dynamics "
    "(articulated electric/upright bass with wide dynamic headroom), and (4) Warm 808s & Grooves. "
    "Avoid brickwalled/muddy repeats, preserve dynamic contrast, and briefly note what low-end trait "
    "each track highlights in its rationale."
)


def _is_compilation(track: Dict[str, Any]) -> bool:
    return track_quality.is_compilation(track)


def _track_tags(track: Dict[str, Any]) -> List[str]:
    raw = (
        library_db.parse_tag_list(track.get("genres"))
        + library_db.parse_tag_list(track.get("styles"))
        + library_db.parse_tag_list(track.get("moods"))
    )
    return [t.strip().lower() for t in raw if t and str(t).strip()]


def score_bass_track(track: Dict[str, Any]) -> Tuple[float, str]:
    """Scores a track for headphone bass testing and returns `(boost_score, primary_pillar)`."""
    tags = _track_tags(track)
    pillar_hits: List[Tuple[str, int]] = []
    for name, keywords in _PILLARS:
        hits = sum(1 for kw in keywords if any(kw in tg for tg in tags))
        pillar_hits.append((name, hits))

    best_name, best_hits = max(pillar_hits, key=lambda p: p[1])
    total_hits = sum(h for _, h in pillar_hits)
    score = 0.0
    if best_hits > 0:
        score += 0.9 + 0.3 * min(3, total_hits - 1)
    else:
        best_name = "texture"

    lra = track.get("lra_lu")
    if lra is not None:
        try:
            lra_val = float(lra)
            if lra_val >= 9.0:
                score += 0.80
            elif lra_val >= 5.5:
                score += 0.45
            elif lra_val < 2.5:
                score -= 0.25
        except (TypeError, ValueError):
            pass

    lufs = track.get("loudness_lufs")
    if lufs is not None:
        try:
            lufs_val = float(lufs)
            if -16.5 <= lufs_val <= -8.0:
                score += 0.35
            elif lufs_val > -6.5:
                score -= 0.15
        except (TypeError, ValueError):
            pass

    if _is_compilation(track):
        score -= 0.15

    if float(track.get("user_rating") or 0.0) >= 8.0:
        score += 0.25
    if float(track.get("organic_plays") or track.get("view_count") or 0.0) >= 5.0:
        score += 0.25

    return round(score, 3), best_name


def _is_eligible(
    row: Dict[str, Any],
    exclude_keys: Set[int],
    ex_sigs: Set[str],
    ex_arts: Set[str],
    ex_genres: List[str],
) -> bool:
    rk = row.get("rating_key")
    if rk is None or int(rk) in exclude_keys:
        return False
    if row.get("is_live") or row.get("is_holiday") or row.get("is_quarantined"):
        return False
    ur = float(row.get("user_rating") or 0.0)
    if 0 < ur < 6.0:
        return False
    sig = library_db.canonical_track_signature(row.get("artist"), row.get("title")).strip().lower()
    if sig and sig in ex_sigs:
        return False
    art = library_db.normalize_artist_name(row.get("artist"))
    if art and art in ex_arts:
        return False
    if ex_genres:
        tags = _track_tags(row)
        if any(any(eg in tg for eg in ex_genres) for tg in tags):
            return False
    if track_filters.is_instrumental_excluded(row, excluded_genres=ex_genres):
        return False
    return True


def query_bass_candidates(
    db_path: Optional[str] = None,
    exclude_keys: Optional[Set[int]] = None,
    exclude_signatures: Optional[Set[str]] = None,
    exclude_artists: Optional[Set[str]] = None,
    excluded_genres: Optional[List[str]] = None,
    limit: int = 40,
) -> List[Dict[str, Any]]:
    """Queries and pillar-balances bass-showcase candidates from SQLite."""
    path = db_path or config.get_active_db_path() or DB_PATH
    if not path or not os.path.exists(path):
        return []
    ex_keys = set(exclude_keys or ())
    ex_sigs = {str(s).strip().lower() for s in (exclude_signatures or ()) if s}
    ex_arts = {str(a).strip().lower() for a in (exclude_artists or ()) if a}
    ex_genres = [str(g).strip().lower() for g in (excluded_genres or ()) if g and str(g).strip()]

    tag_terms = ("trip-hop", "dub", "electronic", "synth", "house", "garage", "drum", "funk", "jazz", "r&b", "soul", "rap", "post-punk", "bass")
    like_clauses = " OR ".join("LOWER(COALESCE(genres,'') || ' ' || COALESCE(styles,'')) LIKE ?" for _ in tag_terms)
    params = [f"%{t}%" for t in tag_terms]
    sql = (
        "SELECT * FROM tracks WHERE COALESCE(is_live,0) = 0 AND COALESCE(is_holiday,0) = 0 "
        "AND (user_rating IS NULL OR user_rating = 0 OR user_rating >= 6.0) "
        f"AND (COALESCE(lra_lu, 0) >= 6.0 OR {like_clauses}) "
        "ORDER BY COALESCE(user_rating, 0) DESC, COALESCE(lra_lu, 0) DESC, COALESCE(organic_plays, view_count, 0) DESC "
        "LIMIT 450"
    )
    conn = None
    try:
        conn = library_db.get_connection(path)
        rows = [dict(r) for r in conn.execute(sql, params).fetchall()]
    except sqlite3.Error as exc:
        logger.debug(f"[BASS] Query skipped: {exc}")
        return []
    finally:
        if conn is not None:
            conn.close()

    buckets: Dict[str, List[Tuple[float, Dict[str, Any]]]] = {p: [] for p, _ in _PILLARS}
    for row in rows:
        if not _is_eligible(row, ex_keys, ex_sigs, ex_arts, ex_genres):
            continue
        b_score, pillar = score_bass_track(row)
        if b_score <= 0.4:
            continue
        row["bass_pillar"] = pillar
        buckets[pillar].append((b_score, row))

    for p in buckets:
        buckets[p].sort(key=lambda item: item[0], reverse=True)

    selected: List[Dict[str, Any]] = []
    seen_keys: Set[int] = set()
    artist_counts: Dict[str, int] = {}
    idxs: Dict[str, int] = {p: 0 for p in buckets}
    while len(selected) < limit:
        progressed = False
        for p, _ in _PILLARS:
            lst = buckets[p]
            while idxs[p] < len(lst):
                _, cand = lst[idxs[p]]
                idxs[p] += 1
                rk = int(cand["rating_key"])
                art = library_db.normalize_artist_name(cand.get("artist")) or str(cand.get("artist") or "").lower()
                if rk in seen_keys or artist_counts.get(art, 0) >= 2:
                    continue
                seen_keys.add(rk)
                artist_counts[art] = artist_counts.get(art, 0) + 1
                selected.append(cand)
                progressed = True
                break
            if len(selected) >= limit:
                break
        if not progressed:
            break
    return selected


def steer_bass_showcase(
    pool: List[Dict[str, Any]],
    by_key: Dict[int, Dict[str, Any]],
    exclude: Set[int],
    db_path: Optional[str],
    exclude_signatures: Optional[Set[str]],
    exclude_artists: Optional[Set[str]],
    excluded_genres: Optional[List[str]],
    fetch_fn: Optional[Callable[..., List[Dict[str, Any]]]] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Injects SQLite + optional CLAP bass candidates and adds `method_boost` across `pool`."""
    injected_sql = 0
    for row in query_bass_candidates(
        db_path=db_path,
        exclude_keys=exclude,
        exclude_signatures=exclude_signatures,
        exclude_artists=exclude_artists,
        excluded_genres=excluded_genres,
        limit=40,
    ):
        rk = int(row["rating_key"])
        if rk not in by_key:
            pool.append(row)
            by_key[rk] = row
            injected_sql += 1

    clap_hits = 0
    if getattr(config, "AUDIOMUSE_ENABLED", False):
        try:
            hits = audiomuse_client.search_clap_semantic(BASS_CLAP_QUERY, limit=25) or []
            missing: List[int] = []
            for h in hits:
                raw_id = h.get("item_id")
                if not raw_id or not str(raw_id).isdigit():
                    continue
                rk = int(raw_id)
                if rk in exclude:
                    continue
                if rk in by_key:
                    by_key[rk]["method_boost"] = round(float(by_key[rk].get("method_boost") or 0.0) + 1.8, 3)
                    clap_hits += 1
                elif len(missing) < 15:
                    missing.append(rk)
            if missing and fetch_fn is not None:
                for row in fetch_fn(missing, exclude, db_path, exclude_signatures, exclude_artists, excluded_genres):
                    row["method_boost"] = round(float(row.get("method_boost") or 0.0) + 1.8, 3)
                    pool.append(row)
                    by_key[int(row["rating_key"])] = row
                    clap_hits += 1
        except Exception as exc:
            logger.debug(f"[BASS] CLAP fallback to deterministic scoring: {exc}")

    for track in pool:
        b_score, pillar = score_bass_track(track)
        track["bass_pillar"] = track.get("bass_pillar") or pillar
        track["method_boost"] = round(float(track.get("method_boost") or 0.0) + max(-0.5, b_score), 3)

    note = f"Bass Showcase: +{injected_sql} SQLite low-end picks"
    if clap_hits:
        note += f", {clap_hits} CLAP acoustic matches"
    return pool, [note]
