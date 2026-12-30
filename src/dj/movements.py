"""
src/dj/movements.py
Group the ranked Daily Pulse shortlist into "movements" of sonically close tracks.

Fit-ranking alone picks tracks that share a mood but not a sound, so the AI still stitches together unrelated
sub-genres and eras. Here the shortlist is clustered (farthest-first seeds, nearest-seed assignment on the same
distance the flow score uses) and shown to the AI as sections A-D: it takes about a quarter of the playlist from each
section, in order, so each movement is internally cohesive. Sections are ordered by energy for the time of day.
"""
from typing import Any, Dict, List, Optional, Tuple

from dj.flow_order import pair_distance
from dj.pool_plan import is_pulse_prompt

MIN_CANDIDATES = 40
SEED_POOL = 80  # seeds come from the best-fit tracks (the shortlist is already fit-ranked)
MIN_SECTION = 8
_DESCENDING_DAYPARTS = frozenset({"evening", "night"})


def _energy(track: Dict[str, Any]) -> float:
    e = track.get("acoustic_energy_score")
    return 0.5 if e is None else float(e)


def order_sections_for_smooth_handoff(
    sections: List[List[Dict[str, Any]]], descending: bool = False
) -> List[List[Dict[str, Any]]]:
    """Orders movement sections to minimize boundary transition distance subject to circadian energy trend."""
    if len(sections) <= 2:
        sections.sort(key=lambda s: sum(_energy(t) for t in s) / max(1, len(s)), reverse=descending)
        return sections

    import itertools
    best_perm = None
    best_cost = float("inf")
    energies = [sum(_energy(t) for t in s) / max(1, len(s)) for s in sections]

    for perm in itertools.permutations(range(len(sections))):
        cost = 0.0
        for i in range(len(perm) - 1):
            s1_idx = perm[i]
            s2_idx = perm[i + 1]
            s1 = sections[s1_idx]
            s2 = sections[s2_idx]
            dist = pair_distance(s1[0], s2[0])
            cost += dist

            e1 = energies[s1_idx]
            e2 = energies[s2_idx]
            if descending:
                if e2 > e1 + 0.08:
                    cost += (e2 - e1) * 3.0
            else:
                if e1 > e2 + 0.08:
                    cost += (e1 - e2) * 3.0

        if cost < best_cost:
            best_cost = cost
            best_perm = perm

    return [sections[i] for i in best_perm] if best_perm else sections


def cluster_movements(candidates: List[Dict[str, Any]], k: int = 4, daypart: Optional[str] = None) -> List[List[Dict[str, Any]]]:
    """k lists of candidates; each is close in sound, ordered low->high energy (high->low for evening/night)."""
    if len(candidates) < MIN_CANDIDATES or k < 2:
        return [list(candidates)]
    pool = candidates[:SEED_POOL]
    seeds = [pool[0]]
    while len(seeds) < k:
        far = max(pool, key=lambda t: min(pair_distance(t, s) for s in seeds))
        if far in seeds:
            break
        seeds.append(far)
    sections: List[List[Dict[str, Any]]] = [[] for _ in seeds]
    cap = int(len(candidates) / len(seeds) * 1.5) + 1
    ranked = sorted(candidates, key=lambda t: -(max(pair_distance(t, s) for s in seeds) - min(pair_distance(t, s) for s in seeds)))
    for t in ranked:  # tracks with a clear nearest seed are placed first, so ambiguous ones fill leftover room
        order = sorted(range(len(seeds)), key=lambda i: pair_distance(t, seeds[i]))
        for i in order:
            if len(sections[i]) < cap:
                sections[i].append(t)
                break
    sections = [s for s in sections if s]
    while len(sections) > 1 and min(len(s) for s in sections) < MIN_SECTION:  # fold a tiny section into its closest neighbour
        small = min(sections, key=len)
        sections.remove(small)
        centre = small[0]
        target = min(sections, key=lambda s: pair_distance(centre, s[0]))
        target.extend(small)
    descending = (daypart or "").lower() in _DESCENDING_DAYPARTS
    return order_sections_for_smooth_handoff(sections, descending=descending)


def movement_catalog(
    candidates: List[Dict[str, Any]], prompt: str, summary: Optional[Dict[str, Any]] = None, k: int = 4,
    plan: Optional[Any] = None,
) -> Optional[Tuple[str, Dict[int, Dict[str, Any]]]]:
    """Sectioned catalog text + lookup, or None to use the normal flat catalog. With a cohesion `plan` every curation
    qualifies (keyword prompts do not); without one only Daily Pulse prompts do."""
    if plan is not None:
        if not plan.enabled:
            return None
        k = min(plan.movements, 3) if plan.kind == "workout" else plan.movements
    elif not is_pulse_prompt(prompt):
        return None
    if len(candidates) < MIN_CANDIDATES:
        return None
    from dj.candidates import format_candidate_catalog
    daypart = str(((summary or {}).get("pulse_context") or {}).get("daypart") or "")
    if plan is not None and plan.kind in ("pulse", "manual"):  # sonic neighbourhoods when a sonic map is available
        from dj import neighborhoods
        try:
            hoods = neighborhoods.build(candidates, plan, plan.exclude, daypart)
        except Exception:  # noqa: BLE001 - never block a mix on the sonic map
            hoods = None
        if hoods:
            candidates[:] = hoods["candidates"]  # callers (bridges, top-ups) must see the neighbourhood pool
            return neighborhoods.catalog(hoods)
    sections = cluster_movements(candidates, k=k, daypart=daypart)
    if len(sections) < 2:
        return None
    parts: List[str] = []
    lookup: Dict[int, Dict[str, Any]] = {}
    workout = plan is not None and plan.kind == "workout"
    for n, sec in enumerate(sections):
        text, lk = format_candidate_catalog(sec, shuffle=True)
        lookup.update(lk)
        if workout:
            head = (f"== SECTION {chr(65 + n)}: {len(lk)} candidates that sound alike; sections run from lower to higher energy, so draw "
                    f"each phase of the arc from the matching section(s) and keep tracks from one section together ==")
        else:
            head = (f"== MOVEMENT {chr(65 + n)}: {len(lk)} candidates that share this sonic palette; draw about 1/{len(sections)} of the playlist from "
                    f"this movement, weaving transitions smoothly into the next movement ==")
        parts.append(f"{head}\n{text}")
    return "\n".join(parts), lookup
