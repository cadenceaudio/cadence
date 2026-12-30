"""
src/dj/pool_rank.py
Fit-rank the Daily Pulse candidate pool before the AI sees it.

`query_candidate_pool` fills its tiers with ORDER BY RANDOM(), so the pool is a random sample of everything that
passed the filters. This ranks it by how well each track fits the archetype (mood, style, real energy, era) and keeps
the best slice plus a small exploration share, so the AI chooses from a coherent shortlist instead of ~1,500 random
tracks. It is a ranking, not a filter: nothing is removed from consideration unless the pool is larger than `keep`.
"""
import math
import random
import statistics
import time
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

import config
import library_db
from dj import track_quality
from dj.bridge_gap import GENERIC_TAGS, PLACEHOLDER_ENERGY
from dj.cooldown import get_cooldown_days, normalize_bypass_set
from dj.history_store import load_and_migrate_history_data
from dj.pool_plan import ARCHETYPE_CLASHING_TERMS, extract_archetype_key, is_pulse_prompt

KEEP = 250
EXPLORE_SHARE = 0.15

_CALM_OPPOSED = frozenset({
    "aggressive", "boisterous", "brash", "ecstatic", "urgent", "tense/anxious", "fiery", "rousing", "intense",
    "celebratory", "exuberant", "swaggering", "rowdy", "raucous", "bleak", "ominous", "angry", "menacing",
    "anguished/distraught",
})
_ENERGETIC_OPPOSED = frozenset({"calm/peaceful", "soothing", "gentle", "delicate", "sleepy", "laid-back/mellow"})

_COMPILATION_KEYWORDS = frozenset({
    "compilation", "greatest hits", "best of", "collection", "anthology",
    "the very best", "essential", "singles", "the best of",
})

ARCHETYPE_MOODS: Dict[str, Tuple[str, ...]] = {
    "quiet_sanctuary": ("calm/peaceful", "soothing", "gentle", "warm", "intimate", "dreamy", "reflective", "delicate", "ethereal", "lush", "wistful", "sweet"),
    "ambient_horizon": ("atmospheric", "ethereal", "hypnotic", "dreamy", "calm/peaceful", "spacey", "cerebral"),
    "low_tide_recovery": ("gentle", "soothing", "calm/peaceful", "laid-back/mellow", "warm", "delicate", "sweet", "intimate"),
    "morning_momentum": ("bright", "cheerful", "warm", "carefree", "lively", "sweet", "sparkling"),
    "golden_hour": ("warm", "nostalgic", "wistful", "summery", "dreamy", "carefree", "bittersweet", "sweet", "bright"),
    "late_night_chill": ("nocturnal", "laid-back/mellow", "smooth", "hypnotic", "atmospheric", "sensual", "dreamy", "brooding"),
    "analog_warmth": ("warm", "earthy", "intimate", "nostalgic", "laid-back/mellow", "gentle", "lush"),
    "flow_state_focus": ("hypnotic", "cerebral", "atmospheric", "detached", "trippy", "searching"),
    "deep_synthesis": ("hypnotic", "cerebral", "trippy", "atmospheric", "detached", "slick", "spacey"),
    "cadence_tempo": ("energetic", "rousing", "confident", "lively", "exuberant", "urgent", "fiery"),
    "heavy_iron": ("aggressive", "intense", "brash", "fiery", "tense/anxious", "swaggering", "urgent"),
    "kinetic_ignition": ("energetic", "rousing", "confident", "lively", "ambitious", "urgent", "exuberant"),
    "steady_stride": ("energetic", "lively", "confident", "rousing", "freewheeling", "fun", "celebratory"),
    "neon_drift": ("nocturnal", "stylish", "brooding", "sensual", "atmospheric", "dramatic", "hypnotic"),
    "daylight_groove": ("stylish", "playful", "sophisticated", "bright", "lively", "fun", "carefree"),
    "dream_drift": ("dreamy", "wistful", "bittersweet", "intimate", "reflective", "yearning", "warm"),
}
_HIGH_ENERGY_KEYS = frozenset({"cadence_tempo", "heavy_iron", "kinetic_ignition", "steady_stride"})


def _tags(value: Any) -> Set[str]:
    return {t.strip().lower() for t in library_db.parse_tag_list(value) if t and t.strip()}


def _is_compilation(track: Dict[str, Any]) -> bool:
    return track_quality.is_compilation(track)


def _year(track: Dict[str, Any]) -> Optional[int]:
    if _is_compilation(track):
        return None
    try:
        y = int(track.get("original_year") or track.get("year") or 0)
    except (TypeError, ValueError):
        return None
    return y if 1900 < y < 2100 else None


def target_profile(
    summary: Optional[Dict[str, Any]],
    taxonomy: Dict[str, Any],
    artist_last_used: Optional[Dict[str, Any]] = None,
    cooldown_days: Optional[int] = None,
    now: Optional[float] = None,
    prompt: Optional[str] = None,
) -> Dict[str, Any]:
    summary = summary or {}
    key = str(summary.get("archetype_key") or (summary.get("pulse_context") or {}).get("archetype_key") or "")
    if not key and prompt:
        key = extract_archetype_key(prompt) or ""
    moods = set(ARCHETYPE_MOODS.get(key, ()))
    taxonomy_moods = {m.lower() for m in (taxonomy.get("moods") or [])}
    if not key:  # a typed prompt: the moods and genres it names are the target, at full weight
        moods = set(taxonomy_moods)
        taxonomy_moods = set()
    soft_moods = taxonomy_moods - moods  # e.g. season moods: counted at half weight
    opposed = _ENERGETIC_OPPOSED if key in _HIGH_ENERGY_KEYS else (_CALM_OPPOSED if key else frozenset())
    boost = {str(t).lower() for t in (taxonomy.get("boost_terms") or [])}
    if not key:
        boost |= {str(t).lower() for t in (taxonomy.get("genres") or []) + (taxonomy.get("styles") or [])}

    if artist_last_used is None:
        try:
            if str(config.get_config("ENABLE_COOLDOWN_HISTORY", "true")).strip().lower() in ("true", "1", "yes"):
                c_days = get_cooldown_days() if cooldown_days is None else cooldown_days
                data = load_and_migrate_history_data(days=c_days, now=now)
                artist_last_used = data.get("artist_last_used", {})
                bypass = normalize_bypass_set()
            else:
                artist_last_used = {}
                bypass = set()
        except Exception:
            artist_last_used = {}
            bypass = set()
    else:
        try:
            bypass = normalize_bypass_set()
        except Exception:
            bypass = set()

    c_days = cooldown_days if cooldown_days is not None else get_cooldown_days()
    now_ts = float(now if now is not None else time.time())
    mode = str(summary.get("curation_mode") or (summary.get("pulse_context") or {}).get("curation_mode") or "balanced")

    track_nudges, artist_nudges = {}, {}
    try:
        from pulse import outcomes
        track_nudges, artist_nudges = outcomes.get_outcome_nudges(now=now_ts)
    except Exception:
        pass

    return {
        "key": key, "moods": moods, "soft_moods": soft_moods, "opposed": set(opposed) - moods,
        "boost_specific": {t for t in boost if t not in GENERIC_TAGS},
        "boost_generic": {t for t in boost if t in GENERIC_TAGS},
        "energy": (taxonomy.get("energy_min"), taxonomy.get("energy_max")),
        "artist_last_used": artist_last_used or {},
        "cooldown_days": c_days,
        "bypass_artists": bypass,
        "now": now_ts,
        "curation_mode": mode,
        "familiarity_mode": mode,
        "track_nudges": track_nudges,
        "artist_nudges": artist_nudges,
        "seed_artists": {library_db.normalize_artist_name(a) for a in (taxonomy.get("seed_artists") or []) if a},
    }


def _energy_fit(track: Dict[str, Any], lo: Optional[float], hi: Optional[float]) -> float:
    e = track.get("acoustic_energy_score")
    if e is None or abs(float(e) - PLACEHOLDER_ENERGY) < 1e-6 or (lo is None and hi is None):
        return 0.0  # unknown energy neither helps nor hurts
    e = float(e)
    dist = max(0.0 if lo is None else lo - e, 0.0 if hi is None else e - hi, 0.0)
    return 1.0 if dist == 0 else max(-1.0, 1.0 - dist / 0.15)


def score_track(track: Dict[str, Any], prof: Dict[str, Any], median_year: Optional[float] = None) -> float:
    moods = _tags(track.get("moods"))
    styles = _tags(track.get("genres")) | _tags(track.get("styles"))
    score = 0.0
    if prof.get("moods"):
        score += 3.0 * len(moods & prof["moods"]) / max(1, min(3, len(moods)))
    score += 1.0 * len(moods & prof.get("soft_moods", set())) / max(1, min(3, len(moods)))
    score -= 3.0 * min(2, len(moods & prof.get("opposed", set())))
    arch_key = prof.get("key")
    if arch_key and arch_key in ARCHETYPE_CLASHING_TERMS:
        clash_set = ARCHETYPE_CLASHING_TERMS[arch_key]
        clashing = {s for s in styles if any(c == s or c in s for c in clash_set)}
        if clashing:
            score -= 3.0 * min(2, len(clashing))
    score += 1.0 * min(2, len(styles & prof.get("boost_specific", set()))) + 0.2 * min(1, len(styles & prof.get("boost_generic", set())))
    score += 2.0 * _energy_fit(track, *prof.get("energy", (None, None)))
    clap = track.get("clap_similarity")
    if clap is not None:
        score += 2.0 * float(clap)
    m_boost = track.get("method_boost")
    if m_boost is not None:
        score += float(m_boost)
    y = _year(track)
    if median_year and y:
        score += max(0.0, 1.0 - abs(y - median_year) / 20.0)

    art_norm = library_db.normalize_artist_name(track.get("artist"))
    seed_set = prof.get("seed_artists") or set()
    is_seed_artist = bool(seed_set) and (
        art_norm in seed_set
        or any(library_db.normalize_artist_name(st) in seed_set for st in library_db.extract_artist_stems(track.get("artist") or ""))
    )
    if is_seed_artist:
        score += 6.0
    if track.get("is_pick_seed"):
        score += 4.0

    # Soft recency decay penalty: decaying rank penalty over the cooldown window (default 21 days)
    last_used = prof.get("artist_last_used", {})
    if last_used and not is_seed_artist:
        bypass = prof.get("bypass_artists", set())
        if art_norm and art_norm not in bypass and art_norm in last_used:
            info = last_used[art_norm]
            ts = float(info.get("ts", 0)) if isinstance(info, dict) else float(info or 0)
            c_days = float(prof.get("cooldown_days") or 21)
            window_s = c_days * 86400.0
            now_ts = float(prof.get("now") or time.time())
            elapsed = now_ts - ts
            if 0 <= elapsed < window_s:
                score -= max(0.0, 2.0 * (1.0 - elapsed / window_s))

    # Affinity term (+/- 1.0) following familiarity mode (favourites vs discovery)
    aff = float(track.get("affinity_score") or 0.0)
    norm_aff = math.tanh(aff / 3.0)
    mode = str(prof.get("familiarity_mode") or prof.get("curation_mode") or "").strip().lower()
    if mode in ("discovery", "deep_cuts"):
        score -= 1.0 * norm_aff
    elif mode in ("favourites", "favorites", "crowd_pleasers"):
        score += 1.0 * norm_aff
    elif norm_aff != 0.0:
        score += 0.5 * norm_aff

    # Shared mastering, dynamic headroom, explicit rating, and skip-friction quality tie-breaker
    score += track_quality.quality_score(
        track,
        curation_mode=mode,
        high_energy=(arch_key in _HIGH_ENERGY_KEYS),
    )

    # Outcome feedback nudges
    tn = prof.get("track_nudges")
    if tn:
        tk = track.get("rating_key")
        if tk in tn:
            score += tn[tk]
    an = prof.get("artist_nudges")
    if an:
        art_norm = library_db.normalize_artist_name(track.get("artist"))
        if art_norm in an:
            score += an[art_norm]

    return score


def rank_pool(
    candidates: List[Dict[str, Any]],
    summary: Optional[Dict[str, Any]],
    taxonomy: Dict[str, Any],
    prompt: str,
    keep: int = KEEP,
    explore_share: float = EXPLORE_SHARE,
    rng: Optional[random.Random] = None,
    plan: Optional[Any] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Returns (shortlist, provenance notes). With a cohesion `plan` every curation is ranked (keyword prompts pass through);
    without one only Daily Pulse prompts are."""
    if plan is not None:
        keep, explore_share = plan.keep, plan.explore
        if not plan.enabled:
            return candidates, []
    elif not is_pulse_prompt(prompt):
        return candidates, []
    if len(candidates) <= keep:
        return candidates, []
    prof = target_profile(summary, taxonomy, prompt=prompt)
    first = [score_track(c, prof) for c in candidates]
    top_years = [y for _, c in sorted(zip(first, candidates), key=lambda p: -p[0])[:100] if (y := _year(c))]
    median_year = statistics.median(top_years) if top_years else None
    scored = sorted(((score_track(c, prof, median_year), i, c) for i, c in enumerate(candidates)), key=lambda p: (-p[0], p[1]))
    n_explore = int(keep * explore_share)
    head = [c for _, _, c in scored[: keep - n_explore]]
    rest = [c for _, _, c in scored[keep - n_explore:]]
    rng = rng or random.Random()
    shortlist = head + rng.sample(rest, min(n_explore, len(rest)))
    note = (f"Ranked {len(candidates)} candidates by fit to {prof['key'] or 'the prompt'} "
            f"(mood, style, energy, era); kept {len(shortlist)} ({len(head)} best + {len(shortlist) - len(head)} exploratory)")
    return shortlist, [note]
