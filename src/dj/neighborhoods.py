"""
src/dj/neighborhoods.py
Build the AI's shortlist from sonic neighbourhoods instead of a random tag-filtered sample.

A random shortlist almost never contains a track's real neighbours, so the AI can only stitch unrelated sounds together.
Here: pick best-fit seed tracks (spread apart), expand each through the sonic graph (Plex / AudioMuse / Last.fm), keep
neighbours that fit today's theme (mood, energy, exclusions), and show them as MOVEMENT sections listed from the seed
outward. Every run of neighbouring lines in a section is a run of tracks that really sound alike. A small WILDCARDS section
carries the exploratory share (deliberate surprises).
"""
import collections
import time
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import config
import library_db
from dj import pool_rank, sonic_graph, track_filters
from dj.flow_order import _artist, pair_distance

MIN_CANDIDATES = 120
MIN_HOOD = 10
THEME_MIN_SCORE = 1.0     # about one matching mood tag
SEED_POOL = 90
MAX_PER_ARTIST = 2
CHAIN_SKIP = 3             # skip the closest few neighbours (near-duplicates of the previous seed)
CHAIN_WINDOW = 30
CHAIN_ENERGY_SLACK = 0.05
COOLDOWN_PENALTY = 0.2      # distance added to neighbours whose artist is on cooldown when the strict pass is too thin
_DESCENDING_DAYPARTS = frozenset({"evening", "night"})


def _usable(row: Optional[Dict[str, Any]]) -> bool:
    if not row or row.get("is_live") or row.get("is_holiday") or row.get("is_quarantined"):
        return False
    if not 90_000 <= (row.get("duration_ms") or 0) <= 330_000:
        return False
    return not 0 < float(row.get("user_rating") or 0.0) < 6.0


def _excluded_genres() -> Set[str]:
    raw = str(config.get_config("EXCLUDED_GENRES", "") or "")
    return {g.strip().lower() for g in raw.split(",") if g.strip()} or {str(g).lower() for g in getattr(config, "EXCLUDED_GENRES", [])}


def _is_excluded_genre(row: Dict[str, Any], excluded: Set[str]) -> bool:
    if track_filters.is_instrumental_excluded(row, excluded_genres=excluded):
        return True
    if not excluded:
        return False
    tags = pool_rank._tags(row.get("genres")) | pool_rank._tags(row.get("styles"))
    return any(ex in t or t in ex for ex in excluded for t in tags)


def _on_theme(row: Dict[str, Any], prof: Dict[str, Any]) -> bool:
    """Mood decides the theme (an in-band energy alone is not enough); with no mood target the overall fit score decides."""
    moods = pool_rank._tags(row.get("moods"))
    if moods & prof.get("opposed", set()):
        return False
    target = prof.get("moods", set()) | prof.get("soft_moods", set())
    if target:
        matched = len(moods & target)
        required = 1 if len(moods) < 5 else 2
        return matched >= required
    return pool_rank.score_track(row, prof) >= 0.0


def _is_seed_artist(track: Dict[str, Any], prof: Dict[str, Any]) -> bool:
    seed_set = prof.get("seed_artists") or set()
    if not seed_set:
        return False
    if library_db.normalize_artist_name(track.get("artist")) in seed_set:
        return True
    return any(library_db.normalize_artist_name(st) in seed_set for st in library_db.extract_artist_stems(track.get("artist") or ""))


def _seed_pool(ranked: List[Dict[str, Any]], prof: Dict[str, Any]) -> List[Dict[str, Any]]:
    """Best-fit tracks from different artists, prompt-named artists & favourites preferred as anchors."""
    pool, seen = [], set()
    def taste(c: Dict[str, Any]) -> float:
        bonus = 6.0 if _is_seed_artist(c, prof) else 0.0
        return pool_rank.score_track(c, prof) + bonus + (0.75 if float(c.get("user_rating") or 0.0) >= 8.0 else 0.0)

    for c in sorted(ranked[:400], key=lambda c: -taste(c)):
        a = _artist(c)
        if a in seen:
            continue
        seen.add(a)
        pool.append(c)
        if len(pool) == SEED_POOL:
            break
    return pool


def _pick_seeds(ranked: List[Dict[str, Any]], prof: Dict[str, Any], n: int) -> List[Dict[str, Any]]:
    """Scattered seeds (farthest-first on tag distance); only the fallback when a chain cannot be grown."""
    pool = _seed_pool(ranked, prof)
    if not pool:
        return []
    seeds = [pool[0]]
    while len(seeds) < min(n, len(pool)):
        far = max((c for c in pool if c not in seeds), key=lambda c: min(pair_distance(c, s) for s in seeds))
        seeds.append(far)
    return seeds


def _energy(t: Dict[str, Any]) -> Optional[float]:
    e = t.get("acoustic_energy_score")
    return None if e is None or abs(float(e) - 0.5) < 1e-6 else float(e)


def _chain_seeds(ranked: List[Dict[str, Any]], prof: Dict[str, Any], n: int, descending: bool = False) -> List[Dict[str, Any]]:
    """Seeds that are neighbours of each other: the best-fit track first, then each next seed a themed sonic neighbour of the
    previous one (different artist, energy not moving against the daypart's direction). Adjacent movements then sound related
    instead of ten unrelated lanes played in a row. Falls back to scattered seeds when the sonic map has no answer."""
    pool = _seed_pool(ranked, prof)
    if not pool:
        return []
    by_key = {int(c["rating_key"]): c for c in ranked}
    seeds = [pool[0]]
    artists = {_artist(pool[0])}
    while len(seeds) < n:
        prev = seeds[-1]
        pe = _energy(prev)
        nxt = None
        for k, _d in sonic_graph.neighbors(int(prev["rating_key"]), fetch=True)[CHAIN_SKIP:CHAIN_WINDOW]:
            c = by_key.get(k)
            if not c or _artist(c) in artists or not _usable(c) or not _on_theme(c, prof):
                continue
            ce = _energy(c)
            if pe is not None and ce is not None and (ce < pe - CHAIN_ENERGY_SLACK if not descending else ce > pe + CHAIN_ENERGY_SLACK):
                continue
            nxt = c
            break
        if nxt is None:
            break
        seeds.append(nxt)
        artists.add(_artist(nxt))
    if len(seeds) < min(n, 4):   # the chain died early: top up with scattered seeds
        for c in _pick_seeds(ranked, prof, n):
            if len(seeds) >= n:
                break
            if c not in seeds and _artist(c) not in artists:
                seeds.append(c)
                artists.add(_artist(c))
    return seeds


def build(candidates: List[Dict[str, Any]], plan: Any, exclude: Optional[Tuple[Set[int], Set[str], Set[str]]] = None,
          daypart: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Sections + flattened candidates, or None when the sonic map cannot support a good shortlist (caller falls back)."""
    if not sonic_graph.enabled() or len(candidates) < 40:
        return None
    t0 = time.time()
    ex_keys, ex_sigs, ex_artists = exclude or (set(), set(), set())
    prof = pool_rank.target_profile(plan.summary, plan.taxonomy)
    expected = max(8, int(getattr(plan, "expected", 0) or 40))
    n_seeds = max(4, min(6, round(expected / 9)))
    descending = (daypart or "").lower() in _DESCENDING_DAYPARTS
    seeds = _chain_seeds(candidates, prof, n_seeds, descending)
    if len(seeds) < 4:
        return None
    per_hood = max(MIN_HOOD + 6, int(plan.keep * (1 - plan.explore) / len(seeds) * 1.25))
    excluded_genres = _excluded_genres()
    cand_by_key = {int(c["rating_key"]): c for c in candidates}
    seed_keys = [int(s["rating_key"]) for s in seeds]
    avail = [p for p in sonic_graph.available_providers() if p != "artists"]
    sonic_graph.prefetch(seed_keys, providers=[p for p in avail if p in ("plex", "audiomuse")] or avail, workers=10, budget_s=20.0)

    last_used = prof.get("artist_last_used", {})
    bypass_artists = prof.get("bypass_artists", set())
    cooldown_days = float(prof.get("cooldown_days") or 21)
    window_s = cooldown_days * 86400.0
    now_ts = float(prof.get("now") or time.time())
    elo, ehi = prof.get("energy", (None, None))

    def energy_tier(row: Dict[str, Any]) -> int:
        e = _energy(row)
        if e is None:
            return 1  # unknown energy (including 0.5 placeholder): fills after known in-band
        if (elo is None or e >= elo) and (ehi is None or e <= ehi):
            return 0  # real energy within plan band: preferred
        return 2      # real energy outside band: lower priority

    def assemble(strict: bool) -> Tuple[List[List[Dict[str, Any]]], Dict[str, int]]:
        """One pass over the seeds' neighbours. `strict` drops artists on cooldown; otherwise they stay but rank behind fresh ones."""
        assigned: Dict[int, Tuple[int, float]] = {}      # track -> (seed index, distance to that seed)
        rows: Dict[int, Dict[str, Any]] = {}
        drop: Dict[str, int] = collections.Counter()
        seen_sigs: Set[str] = {
            library_db.canonical_track_signature(s.get("artist"), s.get("title")) for s in seeds
        } | set(ex_sigs or ())
        try:
            from dj.guardrails import resolve_artist_guardrails
            dur_est = max(45, round(expected * 3.7))
            eff_cap = min(MAX_PER_ARTIST, int(resolve_artist_guardrails(duration_minutes=dur_est, curation_mode=getattr(plan, "curation_mode", "balanced"))["max_per_artist"]))
        except Exception:
            eff_cap = MAX_PER_ARTIST
        for si, sk in enumerate(seed_keys):
            for k, d in sonic_graph.neighbors(sk, fetch=True):
                if k in ex_keys or k in seed_keys:
                    drop["recent"] += 1
                    continue
                row = cand_by_key.get(k) or library_db.get_track_by_rating_key(k)
                if not _usable(row) or _is_excluded_genre(row, excluded_genres):
                    drop["unusable or excluded genre"] += 1
                    continue
                sig = library_db.canonical_track_signature(row.get("artist"), row.get("title"))
                if sig in seen_sigs and k not in assigned:
                    drop["duplicate title"] += 1
                    continue
                art_norm = library_db.normalize_artist_name(row.get("artist", ""))
                seed_match = _is_seed_artist(row, prof)
                if ex_artists and art_norm in ex_artists and not seed_match:
                    if strict:
                        drop["artist cooldown"] += 1
                        continue
                    d += COOLDOWN_PENALTY
                elif not seed_match and art_norm and art_norm not in bypass_artists and art_norm in last_used:
                    info = last_used[art_norm]
                    ts = float(info.get("ts", 0)) if isinstance(info, dict) else float(info or 0)
                    elapsed = now_ts - ts
                    if 0 <= elapsed < window_s:
                        d += COOLDOWN_PENALTY * (1.0 - elapsed / window_s)
                if not _on_theme(row, prof):
                    drop["off theme"] += 1
                    continue
                if k in assigned and assigned[k][1] <= d:
                    continue
                seen_sigs.add(sig)
                assigned[k] = (si, d)
                rows[k] = row
        hoods: List[List[Dict[str, Any]]] = [[seeds[i]] for i in range(len(seeds))]
        artist_count: Dict[str, int] = {_artist(s): 1 for s in seeds}
        for k, (si, d) in sorted(assigned.items(), key=lambda kv: (energy_tier(rows[kv[0]]), kv[1][1])):
            if len(hoods[si]) >= per_hood:
                continue
            a = _artist(rows[k])
            cap = max(eff_cap, 6) if _is_seed_artist(rows[k], prof) else eff_cap
            if artist_count.get(a, 0) >= cap:
                drop["artist cap"] += 1
                continue
            artist_count[a] = artist_count.get(a, 0) + 1
            hoods[si].append(rows[k])
        return [h for h in hoods if len(h) >= MIN_HOOD], dict(drop)

    def viable(hs: List[List[Dict[str, Any]]]) -> bool:
        return len(hs) >= 3 and sum(len(h) for h in hs) >= MIN_CANDIDATES

    kept, drop = assemble(True)
    relaxed: List[str] = []
    if not viable(kept) and ex_artists:   # a saturated cooldown history must not collapse the map: relax it, visibly
        kept2, drop2 = assemble(False)
        if len(kept2) > len(kept) or sum(map(len, kept2)) > sum(map(len, kept)):
            kept, drop, relaxed = kept2, drop2, ["artist cooldown (cooled artists rank behind fresh ones)"]
    total = sum(len(h) for h in kept)
    if not viable(kept):
        sonic_graph.LAST_BUILD.update(used=False, reason=f"only {total} themed neighbours across {len(kept)} neighbourhoods; dropped {drop}")
        return None

    # kept stays in chain order: each movement is a sonic neighbour of the one before it (energy direction is part of the chain)
    used_keys = {int(t["rating_key"]) for h in kept for t in h}
    wild_n = int(plan.keep * plan.explore)
    wild = [c for c in candidates[-max(wild_n * 2, 1):] if int(c["rating_key"]) not in used_keys and int(c["rating_key"]) not in ex_keys][:wild_n]
    flat = [t for h in kept for t in h] + wild
    info = {
        "used": True, "tier": sonic_graph.tier_name(), "providers": sonic_graph.available_providers(), "seeds": len(kept),
        "sizes": [len(h) for h in kept], "wildcards": len(wild), "total": len(flat), "seconds": round(time.time() - t0, 1),
        "cache_hits": sonic_graph._stats["hits"], "lookups": sonic_graph._stats["fetches"],
        "seed_names": [f"{h[0].get('artist')} - {h[0].get('title')}" for h in kept],
        "relaxed": relaxed, "dropped": drop,
    }
    sonic_graph.LAST_BUILD.clear()
    sonic_graph.LAST_BUILD.update(info)
    return {"sections": kept, "wildcards": wild, "candidates": flat, "info": info, "run": max(3, round(expected / len(kept)))}


def catalog(result: Dict[str, Any]) -> Tuple[str, Dict[int, Dict[str, Any]]]:
    """Sectioned catalog text (neighbourhoods listed seed-outward) and the rating_key lookup."""
    from dj.candidates import format_candidate_catalog
    parts: List[str] = []
    lookup: Dict[int, Dict[str, Any]] = {}
    n = len(result["sections"])
    for i, hood in enumerate(result["sections"]):
        text, lk = format_candidate_catalog(hood, shuffle=False)
        lookup.update(lk)
        seed = hood[0]
        parts.append(f"== MOVEMENT {chr(65 + i) if i < 26 else i + 1}: neighbourhood of \"{seed.get('title')}\" by {seed.get('artist')}: "
                     f"{len(lk)} tracks that really sound alike, listed from the seed outward. Draw about {result.get('run', 5)} tracks "
                     f"(about 1/{n} of the playlist) to weave smoothly and organically into the continuous mix without rigid section seams ==\n{text}")
    if result["wildcards"]:
        text, lk = format_candidate_catalog(result["wildcards"], shuffle=True)
        lookup.update(lk)
        parts.append(f"== WILDCARDS: {len(lk)} tracks that fit the mood but sound different; optional deliberate surprises, "
                     f"use at most 2 or 3 in the whole playlist ==\n{text}")
    return "\n".join(parts), lookup
