"""Anchor-artist + 2-neighbor Daily Mix builder (weekly rotation across top 20 deep artists)."""
from __future__ import annotations

from collections import Counter
from datetime import datetime
import sqlite3
from typing import Any, Dict, List, Optional, Set, Tuple

from dj import sonic_graph
from genre_picks_tracks import _norm_artist
from mixes.helpers import MIN_MIX_TRACKS, cap_tracks, load_db_context, polish_flow, space_artists, to_wire_track, track_cap


def _artist_neighbors_cascade(
    anchor_norm: str,
    anchor_display: str,
    by_artist: Dict[str, List[Dict[str, Any]]],
    artist_tags: Dict[str, Counter],
    db_path: str,
) -> Tuple[List[str], str]:
    candidates: List[Tuple[float, str]] = []
    seen: Set[str] = {anchor_norm}
    source = "genre_overlap"

    if db_path:
        try:
            conn = sqlite3.connect(db_path)
            conn.row_factory = sqlite3.Row
            has_tbl = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='artist_similarity';").fetchone()
            if has_tbl:
                sim_rows = conn.execute(
                    "SELECT similar_artist_name, match_score FROM artist_similarity WHERE LOWER(artist_name) = LOWER(?) ORDER BY match_score DESC LIMIT 25;",
                    (anchor_display,),
                ).fetchall()
                for r in sim_rows:
                    nn = _norm_artist(r["similar_artist_name"])
                    if nn in by_artist and nn not in seen and len(by_artist[nn]) >= 3:
                        candidates.append((float(r["match_score"] or 0.5) + 1.0, nn))
                        seen.add(nn)
                        source = "artist_similarity"
            conn.close()
        except sqlite3.Error:
            pass

    if len(candidates) < 2 and sonic_graph.enabled():
        anchor_top = sorted(
            by_artist[anchor_norm],
            key=lambda x: (float(x.get("user_rating") or 0), int(x.get("view_count") or 0)),
            reverse=True,
        )[:3]
        rk_to_artist = {int(t["rating_key"]): _norm_artist(t.get("artist")) for rows in by_artist.values() for t in rows}
        for t in anchor_top:
            for nrk, dist in sonic_graph.neighbors(int(t["rating_key"]), limit=20, fetch=False):
                nn = rk_to_artist.get(int(nrk))
                if nn and nn in by_artist and nn not in seen and len(by_artist[nn]) >= 3:
                    candidates.append((1.2 - min(1.0, float(dist)), nn))
                    seen.add(nn)
                    source = "sonic_graph"

    a_tags = artist_tags.get(anchor_norm) or Counter()
    a_set = set(a_tags.keys())
    if a_set:
        for other, o_tags in artist_tags.items():
            if other in seen or len(by_artist.get(other, ())) < 3:
                continue
            o_set = set(o_tags.keys())
            inter = a_set & o_set
            if not inter:
                continue
            jacc = len(inter) / max(1, len(a_set | o_set))
            weight = sum(min(a_tags[g], o_tags[g]) for g in inter) / max(1, sum(a_tags.values()))
            candidates.append((0.6 * jacc + 0.4 * min(1.0, weight), other))

    candidates.sort(key=lambda x: x[0], reverse=True)
    return [nn for _, nn in candidates[:2]], source


def build_daily_mix(
    db_path: Optional[str] = None,
    track_count: Optional[int] = None,
    now: Optional[datetime] = None,
    offset: int = 0,
    rows: Optional[List[Dict[str, Any]]] = None,
    polish_network: bool = False,
) -> Dict[str, Any]:
    now = now or datetime.now()
    cap = track_cap(track_count)
    if rows is None:
        eligible, _, resolved_db, _ = load_db_context(db_path, now_ts=int(now.timestamp()))
    else:
        eligible, resolved_db = rows, (db_path or "")

    by_artist: Dict[str, List[Dict[str, Any]]] = {}
    display_name: Dict[str, str] = {}
    artist_tags: Dict[str, Counter] = {}
    for t in eligible:
        an = _norm_artist(t.get("artist"))
        if an == "unknown":
            continue
        by_artist.setdefault(an, []).append(t)
        display_name.setdefault(an, str(t.get("artist") or "Unknown Artist"))
        artist_tags.setdefault(an, Counter()).update(t.get("_tags") or ())

    deep_artists: List[Tuple[float, str]] = []
    for an, a_tracks in by_artist.items():
        if len(a_tracks) < 5:
            continue
        score = sum(
            int(t.get("view_count") or 0) + (3 if int(t.get("is_favorite") or 0) else 0) + (1 if float(t.get("user_rating") or 0) >= 8.0 else 0)
            for t in a_tracks
        ) or (len(a_tracks) * 0.1)
        deep_artists.append((score, an))

    deep_artists.sort(key=lambda x: (-x[0], display_name[x[1]]))
    pool_top20 = [an for _, an in deep_artists[:20]]

    if not pool_top20:
        return {
            "id": "daily_mix", "title": "[Continuum] - Daily Mix", "label": "Daily Mix",
            "ready": False, "track_count": 0,
            "subtitle": "Needs artists with 5+ library tracks",
            "description": "Daily Mix: not enough multi-track artists in library yet.",
            "badges": [], "meta": {"featured_artists": [], "neighbor_source": "none"}, "tracks": [],
        }

    iso_week = int(now.strftime("%G%V"))
    anchor = pool_top20[(iso_week + int(offset)) % len(pool_top20)]
    neighbors, nbr_source = _artist_neighbors_cascade(anchor, display_name[anchor], by_artist, artist_tags, resolved_db)
    trio = [anchor] + neighbors

    per_featured = max(4, min(6, cap // 5))
    chosen: List[Dict[str, Any]] = []
    used_keys: Set[int] = set()
    trio_buckets: List[List[Dict[str, Any]]] = []
    for an in trio:
        ranked = sorted(
            by_artist[an],
            key=lambda x: (int(x.get("is_favorite") or 0), float(x.get("user_rating") or 0.0), int(x.get("view_count") or 0)),
            reverse=True,
        )
        slice_tracks = cap_tracks(ranked, per_featured, max_per_artist=per_featured, max_per_album=2)
        trio_buckets.append(slice_tracks)
        for st in slice_tracks:
            used_keys.add(int(st["rating_key"]))

    for i in range(per_featured):
        for b in trio_buckets:
            if i < len(b) and len(chosen) < cap:
                chosen.append(b[i])

    trio_tags: Set[str] = set()
    for an in trio:
        trio_tags.update(artist_tags.get(an, ()))
    support_pool: List[Tuple[float, Dict[str, Any]]] = []
    trio_set = set(trio)
    for t in eligible:
        rk = int(t["rating_key"])
        if rk in used_keys or _norm_artist(t.get("artist")) in trio_set:
            continue
        t_tags = t.get("_tags") or set()
        overlap = len(t_tags & trio_tags) / max(1, len(trio_tags)) if trio_tags else 0.0
        if trio_tags and overlap == 0.0:
            continue
        affinity = (1.5 * overlap) + (0.4 if int(t.get("is_favorite") or 0) else 0.0) + min(1.0, int(t.get("view_count") or 0) / 15.0)
        support_pool.append((affinity, t))
    support_pool.sort(key=lambda x: x[0], reverse=True)
    chosen.extend(cap_tracks([t for _, t in support_pool], max(0, cap - len(chosen)), max_per_artist=2, max_per_album=1))
    chosen = polish_flow(space_artists(chosen[:cap], gap=2), allow_network=polish_network)

    featured_names = [display_name[an] for an in trio]
    subtitle = " + ".join(featured_names)
    return {
        "id": "daily_mix",
        "title": "[Continuum] - Daily Mix",
        "label": "Daily Mix",
        "ready": len(chosen) >= MIN_MIX_TRACKS,
        "track_count": len(chosen),
        "subtitle": f"Built around {subtitle}",
        "description": f"Daily Mix: built around {subtitle} (rotates weekly across your top artists).",
        "badges": [f"Anchor: {featured_names[0]}"] + featured_names[1:],
        "meta": {"featured_artists": featured_names, "neighbor_source": nbr_source},
        "tracks": [to_wire_track(t) for t in chosen],
    }
