"""Zero-LLM Bass & Beats Personal Mix builder powered by Bass Showcase scoring."""
from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

import config
from dj import audiomuse_client, bass_curation
from genre_picks_tracks import _jitter, _norm_album, _norm_artist
from mixes.helpers import (
    MIN_MIX_TRACKS,
    load_db_context,
    polish_flow,
    space_artists,
    to_wire_track,
    track_cap,
)

PILLAR_ORDER: Tuple[str, ...] = ("sub_bass", "mid_bass", "texture", "groove_808")
MIN_BASS_SCORE = 0.9


def _clap_match_keys(polish_network: bool) -> Set[int]:
    """Optional zero-LLM AudioMuse CLAP lookup used only when publishing."""
    if not polish_network or not getattr(config, "AUDIOMUSE_ENABLED", False):
        return set()
    try:
        hits = audiomuse_client.search_clap_semantic(bass_curation.BASS_CLAP_QUERY, limit=30) or []
        return {
            int(h["item_id"])
            for h in hits
            if h.get("item_id") and str(h.get("item_id")).isdigit()
        }
    except Exception:
        return set()


def build_bass_beats(
    db_path: Optional[str] = None,
    track_count: Optional[int] = None,
    now: Optional[datetime] = None,
    rows: Optional[List[Dict[str, Any]]] = None,
    polish_network: bool = False,
) -> Dict[str, Any]:
    """Builds `[Cadence] - Bass & Beats` across the 4 low-end pillars without any LLM call."""
    now = now or datetime.now()
    cap = track_cap(track_count)
    eligible = rows if rows is not None else load_db_context(db_path, now_ts=int(now.timestamp()))[0]
    clap_keys = _clap_match_keys(polish_network)

    iso_year, iso_week, _ = now.isocalendar()
    seed = f"bass_beats:{iso_year}:{iso_week}"

    buckets: Dict[str, List[Tuple[float, str, bool, Dict[str, Any]]]] = {p: [] for p in PILLAR_ORDER}
    for t in eligible:
        rk = int(t["rating_key"])
        b_score, pillar = bass_curation.score_bass_track(t)
        in_clap = rk in clap_keys
        if in_clap:
            b_score += 1.8
        if b_score < MIN_BASS_SCORE:
            continue
        if int(t.get("is_favorite") or 0) == 1:
            b_score += 0.35
        total_score = b_score + 0.35 * _jitter(seed, rk)
        buckets.setdefault(pillar, []).append((total_score, pillar, in_clap, t))

    for p in buckets:
        buckets[p].sort(key=lambda item: item[0], reverse=True)

    selected: List[Dict[str, Any]] = []
    seen_keys: Set[int] = set()
    per_art: Dict[str, int] = {}
    per_alb: Dict[str, int] = {}
    idxs: Dict[str, int] = {p: 0 for p in PILLAR_ORDER}
    pillar_counts: Dict[str, int] = {p: 0 for p in PILLAR_ORDER}
    clap_hits = 0

    def _try_pick(item: Tuple[float, str, bool, Dict[str, Any]], max_art: int, max_alb: int) -> bool:
        nonlocal clap_hits
        _, pillar, in_clap, cand = item
        rk = int(cand["rating_key"])
        art = _norm_artist(cand.get("artist"))
        alb = _norm_album(cand.get("album"), cand.get("artist"))
        if rk in seen_keys or per_art.get(art, 0) >= max_art or per_alb.get(alb, 0) >= max_alb:
            return False
        seen_keys.add(rk)
        per_art[art] = per_art.get(art, 0) + 1
        per_alb[alb] = per_alb.get(alb, 0) + 1
        pillar_counts[pillar] = pillar_counts.get(pillar, 0) + 1
        if in_clap:
            clap_hits += 1
        selected.append(cand)
        return True

    while len(selected) < cap:
        progressed = False
        for p in PILLAR_ORDER:
            lst = buckets[p]
            while idxs[p] < len(lst):
                item = lst[idxs[p]]
                idxs[p] += 1
                if _try_pick(item, max_art=2, max_alb=2):
                    progressed = True
                    break
            if len(selected) >= cap:
                break
        if not progressed:
            break

    if len(selected) < cap:
        remainder = sorted(
            (item for lst in buckets.values() for item in lst if int(item[3]["rating_key"]) not in seen_keys),
            key=lambda item: item[0],
            reverse=True,
        )
        for item in remainder:
            if len(selected) >= cap:
                break
            _try_pick(item, max_art=3, max_alb=2)

    ordered = polish_flow(space_artists(selected, gap=2), allow_network=polish_network)
    headroom_count = sum(1 for t in ordered if t.get("lra_lu") is not None)
    active_pillars = sum(1 for c in pillar_counts.values() if c > 0)

    badges = ["4 low-end pillars" if active_pillars == 4 else f"{active_pillars} low-end pillars"]
    if headroom_count > 0:
        badges.append("LRA headroom")
    if clap_hits > 0:
        badges.append(f"{clap_hits} CLAP matches")

    subtitle = (
        "Sub-bass, mid-bass punch, bass texture & warm 808s"
        if len(ordered) >= MIN_MIX_TRACKS
        else f"Needs at least {MIN_MIX_TRACKS} qualifying bass tracks ({len(ordered)} found)"
    )

    return {
        "id": "bass_beats",
        "title": "[Continuum] - Bass & Beats",
        "label": "Bass & Beats",
        "ready": len(ordered) >= MIN_MIX_TRACKS,
        "track_count": len(ordered),
        "subtitle": subtitle,
        "description": f"Bass & Beats: {subtitle} (zero-LLM, LRA & genre-pillar scored).",
        "badges": badges,
        "meta": {
            "pillars": pillar_counts,
            "clap_hits": clap_hits,
            "headroom_tracks": headroom_count,
        },
        "tracks": [to_wire_track(t) for t in ordered],
    }
