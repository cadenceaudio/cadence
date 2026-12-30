"""Candidate-pool shaping for Daily Pulse prompts (kept out of engine.py).

The pulse prompt is written for the LLM, but the pool search also parses it. This module
makes sure the search only acts on intent, not on incidental words:
  * the "Strict exclusions" sentence is never parsed as wanted genres (nor negated holidays)
  * energy limits come from the readiness tier, not mood words like "quiet"
  * archetype names are removed from the parsed text
  * season / weather styles become a capped soft boost instead of a hard filter
  * pools under ~200 tracks are relaxed (mood filter first, then energy) and logged
"""
import config
import library_db
import re
from dj.bridge_gap import GENERIC_TAGS
from typing import Any, Callable, Dict, List, Optional, Tuple

PULSE_PREFIX = "Daily Soundtrack"
POOL_FLOOR = 200
TIER_ENERGY = {  # readiness tier -> (energy_min, energy_max)
    "balanced": (0.35, 0.75),
    "high": (0.55, None),
    "restorative": (None, 0.55),
}
_EXCLUSION_RE = re.compile(r"Strict exclusions:[^.]*\.?", re.IGNORECASE)
_FIT_EXCL_RE = re.compile(r"(?:Strictly exclude tracks in genres|Variety Guard active):[^.]*\.?", re.IGNORECASE)
_TIER_RE = re.compile(r"Energy target:\s*(high|restorative|balanced)", re.IGNORECASE)
_ADAPTIVE_RE = re.compile(r"(?:Variety|Handoff|Selection note):[^;.]*(?:;[^.]*)?\.", re.IGNORECASE)
_ARCHETYPE_RE = re.compile(r"Vibe Archetype:[^.]*\.", re.IGNORECASE)
_MOMENTUM_RE = re.compile(r"affinities from ([^.]+)\.", re.IGNORECASE)
_HEADER_RE = re.compile(r"^Daily Soundtrack[^.]*\.?", re.IGNORECASE)
_SIGNALS_RE = re.compile(r"Signals:[^.]*\.?", re.IGNORECASE)
_RECENT_CTX_RE = re.compile(r"Recent listening context\s*\([^)]*\)\.?", re.IGNORECASE)
_SHIFT_CTX_RE = re.compile(r"Shift context updates:[^.]*\.?", re.IGNORECASE)
_HEVY_META_RE = re.compile(r"(?:Target focus|Key exercises):[^.]*\.?", re.IGNORECASE)


_ARCH_NAME_RE = re.compile(r"Vibe Archetype:\s*([^—\n.]+)", re.IGNORECASE)


ENERGETIC_TERMS = frozenset({
    "club/dance", "dance", "alternative dance", "emo", "hardcore", "punk", "metal", "heavy metal", "techno", "house",
    "edm", "drum & bass", "electro", "dance-pop", "industrial", "hard rock", "thrash", "trance", "dubstep", "rap", "hip-hop",
})
CALM_TERMS = frozenset({"ambient", "new age", "lullaby", "easy listening", "meditation", "drone"})

ARCHETYPE_CLASHING_TERMS: Dict[str, frozenset] = {
    "kinetic_ignition": frozenset({
        "rap", "hip-hop", "hip hop", "gospel", "country", "bluegrass", "easy listening",
        "lullaby", "ambient", "drone", "folk", "doom metal", "sludge metal",
    }),
    "cadence_tempo": frozenset({
        "ambient", "drone", "lullaby", "easy listening", "country", "folk",
        "acoustic", "downtempo", "doom metal", "ballad",
    }),
    "heavy_iron": frozenset({
        "ambient", "lullaby", "easy listening", "chamber pop", "folk", "acoustic",
        "country", "smooth jazz", "doo-wop", "bossa nova",
    }),
    "analog_warmth": frozenset({
        "death metal", "black metal", "thrash", "grindcore", "dubstep", "hardcore punk",
        "hardstyle", "industrial metal", "drill",
    }),
    "golden_hour": frozenset({
        "death metal", "black metal", "grindcore", "sludge metal", "dark ambient",
        "drill", "gangsta rap", "industrial", "harsh noise", "goth rock",
    }),
    "late_night_chill": frozenset({
        "speed metal", "thrash", "power metal", "hard rock", "punk", "hardstyle",
        "edm", "hair metal", "arena rock",
    }),
    "ambient_horizon": frozenset({
        "rap", "hip-hop", "hip hop", "metal", "punk", "hardcore", "dance", "edm",
        "hard rock", "pop-rock", "funk", "techno",
    }),
    "deep_synthesis": frozenset({
        "country", "bluegrass", "folk", "hair metal", "gospel", "acoustic blues",
        "honky tonk", "gangsta rap", "rockabilly",
    }),
    "flow_state_focus": frozenset({
        "rap", "hip-hop", "hip hop", "screamo", "broadway", "showtunes", "standup comedy",
        "hair metal", "arena rock", "trap",
    }),
    "low_tide_recovery": frozenset({
        "metal", "hard rock", "punk", "hardcore", "edm", "techno", "drum & bass",
        "dubstep", "thrash", "industrial", "gangsta rap",
    }),
    "morning_momentum": frozenset({
        "death metal", "black metal", "doom metal", "dark ambient", "funeral doom",
        "harsh noise", "sludge metal", "depressive",
    }),
    "quiet_sanctuary": frozenset({
        "metal", "punk", "hardcore", "edm", "techno", "drum & bass", "thrash",
        "hardstyle", "dubstep", "industrial",
    }),
    "steady_stride": frozenset({
        "ambient", "drone", "lullaby", "ballad", "doom metal", "sludge metal",
        "easy listening", "new age",
    }),
    "neon_drift": frozenset({
        "metal", "hard rock", "punk", "edm", "arena rock", "hair metal",
        "thrash", "hardstyle", "country", "bluegrass",
    }),
    "daylight_groove": frozenset({
        "metal", "hard rock", "punk", "arena rock", "ambient", "drone",
        "doom metal", "lullaby", "sludge metal",
    }),
    "dream_drift": frozenset({
        "metal", "hard rock", "punk", "edm", "techno", "house", "rap",
        "hip-hop", "hip hop", "thrash", "industrial", "hardstyle",
    }),
}


def extract_archetype_key(prompt: str) -> Optional[str]:
    m = _ARCH_NAME_RE.search(prompt or "")
    if m:
        name = m.group(1).strip()
        from pulse.vibe_archetypes import get_vibe_archetype
        arch = get_vibe_archetype(name)
        if arch:
            return arch.key
    from pulse.vibe_archetypes import VIBE_ARCHETYPES
    low = (prompt or "").lower()
    for a in VIBE_ARCHETYPES:
        if a.name.lower() in low or a.key in low:
            return a.key
    return None


def compatible_terms(
    terms: List[str],
    bounds: Tuple[Optional[float], Optional[float]],
    archetype_key: Optional[str] = None,
) -> Tuple[List[str], List[str]]:
    """Splits recent-listening terms into (kept, dropped): a restorative tier drops loud/dance styles, a high tier drops sleepy ones, and clashing archetype styles are dropped."""
    lo, hi = bounds
    drop = set(ENERGETIC_TERMS if (lo is None and hi is not None and hi <= 0.55) else (CALM_TERMS if (lo is not None and lo >= 0.55) else frozenset()))
    arch_clashes = ARCHETYPE_CLASHING_TERMS.get(archetype_key or "", frozenset())

    def is_drop(t: str) -> bool:
        low = str(t).lower().strip()
        if low in drop:
            return True
        return any(c == low or c in low for c in arch_clashes)

    kept = [t for t in terms if not is_drop(t)]
    return kept, [t for t in terms if is_drop(t)]


def is_pulse_prompt(prompt: str) -> bool:
    return (prompt or "").lstrip().startswith(PULSE_PREFIX)


def _archetype_names() -> List[str]:
    from pulse.vibe_archetypes import VIBE_ARCHETYPES
    return sorted((a.name for a in VIBE_ARCHETYPES), key=len, reverse=True)


def search_text(prompt: str) -> str:
    """The text the pool search is allowed to parse (strips negative exclusion/guardrail clauses)."""
    cleaned = _FIT_EXCL_RE.sub(" ", prompt or "")
    if not is_pulse_prompt(cleaned):
        if cleaned.lstrip().lower().startswith("hevy workout routine:"):
            cleaned = _HEVY_META_RE.sub(" ", cleaned)
        return re.sub(r"\s+", " ", cleaned).strip()
    text = _SHIFT_CTX_RE.sub(" ", _RECENT_CTX_RE.sub(" ", _SIGNALS_RE.sub(" ", _HEADER_RE.sub(" ", _ADAPTIVE_RE.sub(" ", _ARCHETYPE_RE.sub(" ", _EXCLUSION_RE.sub(" ", cleaned)))))))
    for name in _archetype_names():
        text = re.sub(re.escape(name), " ", text, flags=re.IGNORECASE)
    return re.sub(r"\s+", " ", text).strip()


def tier_energy_bounds(prompt: str) -> Tuple[Optional[float], Optional[float]]:
    m = _TIER_RE.search(prompt or "")
    return TIER_ENERGY[m.group(1).lower()] if m else (None, None)


def momentum_artists(prompt: str) -> List[str]:
    m = _MOMENTUM_RE.search(prompt or "")
    return [a.strip() for a in m.group(1).split(",") if a.strip()] if m else []


def _soft_context_styles(text: str) -> set:
    """Styles that only came from the season / weather maps for words present in `text`."""
    from dj.candidates import SEASONAL_TAXONOMY_MAP, WEATHER_TAXONOMY_MAP
    low = (text or "").lower()
    out = set()
    for table in (SEASONAL_TAXONOMY_MAP, WEATHER_TAXONOMY_MAP):
        for key, data in table.items():
            if re.search(r"\b" + re.escape(key) + r"\b", low):
                out.update(data.get("styles", []))
    return out


def shape_taxonomy(
    prompt: str,
    taxonomy: Dict[str, Any],
    excluded_genres: Optional[List[str]] = None,
    momentum_terms: Optional[List[str]] = None,
) -> Tuple[Dict[str, Any], List[str]]:
    """Returns (taxonomy, notes). Notes are plain-English filter decisions for provenance."""
    tax = dict(taxonomy)
    notes: List[str] = []
    excluded = [g.strip().lower() for g in (excluded_genres or []) if g and g.strip()]

    def keep(term: str) -> bool:
        t = str(term).lower()
        return not any(ex in t or t in ex for ex in excluded)

    for key in ("genres", "styles"):
        before = list(tax.get(key) or [])
        tax[key] = [t for t in before if keep(t)]
        if len(tax[key]) != len(before):
            notes.append(f"Removed excluded {key}: {', '.join(sorted(set(before) - set(tax[key])))}")

    boost: List[str] = []
    if is_pulse_prompt(prompt):
        lo, hi = tier_energy_bounds(prompt)
        tax["energy_min"], tax["energy_max"] = lo, hi
        notes.append("Energy limits from readiness tier: " + (f"{lo}-{hi}" if (lo or hi) else "none"))
        soft = _soft_context_styles(prompt)
        moved = [s for s in tax.get("styles", []) if s in soft]
        if moved:
            tax["styles"] = [s for s in tax["styles"] if s not in soft]
            boost.extend(moved)
            notes.append("Season/weather styles used as a soft boost: " + ", ".join(moved))
        incidental = [t for t in (tax.get("genres", []) + tax.get("styles", [])) if keep(t)]
        if incidental:
            for t in incidental:
                if t not in boost:
                    boost.append(t)
            notes.append("Pulse incidental genres/styles used as soft boost: " + ", ".join(incidental))
        tax["genres"] = []
        tax["styles"] = []
        tax["is_explicit_genre_bounded"] = False
    momentum_terms = list(dict.fromkeys(momentum_terms or []))
    momentum_terms = [t for t in momentum_terms if str(t).lower() not in GENERIC_TAGS]  # "Pop/Rock" boosts the whole library
    if is_pulse_prompt(prompt):
        arch_key = extract_archetype_key(prompt)
        momentum_terms, clashing = compatible_terms(momentum_terms, tier_energy_bounds(prompt), archetype_key=arch_key)
        if clashing:
            notes.append("Skipped recent-listening terms that clash with today's vibe or energy: " + ", ".join(clashing))
    for term in momentum_terms:
        if keep(term) and term not in boost:
            boost.append(term)
    if momentum_terms:
        notes.append("Recent-listening terms: " + ", ".join(t for t in momentum_terms if keep(t)))
    if tax.get("seed_artists"):
        notes.append("Prompt-named artists seeded: " + ", ".join(tax["seed_artists"]))
    tax["boost_terms"] = boost
    return tax, notes


def query_with_floor(query_fn: Callable[..., List[dict]], kwargs: Dict[str, Any], floor: int = POOL_FLOOR) -> Tuple[List[dict], List[str]]:
    """Runs the pool query; under `floor` tracks, drops the mood filter, then energy limits."""
    kw = dict(kwargs)
    pool = query_fn(**kw)
    relaxations: List[str] = []
    for label, drops in (
        ("mood filter", {"moods": None}),
        ("energy limits", {"energy_min": None, "energy_max": None}),
    ):
        if len(pool) >= floor:
            break
        if not any(kw.get(k) is not None and kw.get(k) != [] for k in drops):
            continue
        kw.update(drops)
        retry = query_fn(**kw)
        relaxations.append(f"Pool had {len(pool)} tracks (< {floor}); dropped {label} -> {len(retry)}")
        pool = retry
    return pool, relaxations


def plan_taxonomy(clean_prompt: str, extract_fn: Callable[..., Dict[str, Any]]) -> Tuple[Dict[str, Any], List[str]]:
    """Parse intent from `search_text(prompt)`, add recent-listening terms, apply exclusions/tier energy."""
    taxonomy = extract_fn(search_text(clean_prompt))
    terms: List[str] = []
    arch = _ARCHETYPE_RE.search(clean_prompt) if is_pulse_prompt(clean_prompt) else None
    if arch:  # archetype genres ("soulful folk") steer softly, never as a hard filter
        a_tax = extract_fn(arch.group(0))
        terms.extend(a_tax.get("genres", []) + a_tax.get("styles", []))
    artists = momentum_artists(clean_prompt)
    if artists:
        try:
            from pulse.listening_tags import momentum_terms
            lib = library_db.get_library_taxonomy()
            terms += momentum_terms(artists, set(lib.get("genres", set())) | set(lib.get("styles", set())),
                                    audiomuse=bool(getattr(config, "AUDIOMUSE_ENABLED", False)))
        except Exception:  # noqa: BLE001 - listening hints are best effort
            pass
    excluded = [g.strip() for g in str(config.get_config("EXCLUDED_GENRES", "") or "").split(",") if g.strip()] or list(config.EXCLUDED_GENRES)
    fit_excl_m = re.search(r"Strictly exclude tracks in genres:\s*([^.]+)", clean_prompt, re.IGNORECASE)
    if fit_excl_m:
        excluded.extend(g.strip() for g in fit_excl_m.group(1).split(",") if g.strip())
    return shape_taxonomy(clean_prompt, taxonomy, excluded or list(config.EXCLUDED_GENRES), terms)


def sonic_query(prompt: str, max_chars: int = 220) -> str:
    """Short sonic description for AudioMuse CLAP search (never the whole pulse prompt)."""
    if not is_pulse_prompt(prompt):
        return (prompt or "")[:max_chars]
    parts: List[str] = []
    for label in ("Atmosphere:", "Vibe Archetype:", "Day Mood:"):
        m = re.search(re.escape(label) + r"\s*([^.]*?)\.(?:\s|$)", prompt)
        if m:
            seg = m.group(1)
            for name in _archetype_names():
                seg = re.sub(re.escape(name) + r"\s*[—:-]*\s*", "", seg, flags=re.IGNORECASE)
            parts.append(seg.strip())
    tier = _TIER_RE.search(prompt)
    if tier:
        parts.append({"high": "uplifting high energy", "restorative": "restorative, gentle"}.get(tier.group(1).lower(), "balanced energy"))
    return ", ".join(p for p in parts if p)[:max_chars] or prompt[:max_chars]


def record_pool_provenance(ledger: Any, notes: List[str]) -> None:
    """Adds the pool filter decisions (exclusions, tier energy, relaxations) to the provenance ledger."""
    if not notes:
        return
    ledger.record_module(
        module_id="pool_filters",
        display_name="Candidate Pool Filters",
        category="context",
        status="active",
        input_summary="Search filters applied before the AI curates.",
        output_summary=f"{len(notes)} filter decision(s)",
        data_returned="\n".join(notes),
    )


def pool_overrides(daily_context_summary: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """Adaptive-mix inputs for query_candidate_pool (tier weights, soft genre down-weights)."""
    s = daily_context_summary or {}
    out: Dict[str, Any] = {}
    if s.get("tier_weights"):
        out["tier_weights"] = tuple(s["tier_weights"])
    if s.get("downweight_genres"):
        out["downweight_genres"] = list(s["downweight_genres"])
    return out


def inject_pick_seed_tracks(
    candidates: List[Dict[str, Any]],
    seed_keys: Optional[List[Any]],
    seed_genre: Optional[str] = None,
    *,
    exclude_keys: Optional[Any] = None,
    exclude_signatures: Optional[Any] = None,
    exclude_artists: Optional[Any] = None,
    excluded_genres: Optional[List[str]] = None,
    db_path: Optional[str] = None,
) -> Tuple[List[Dict[str, Any]], List[str]]:
    """Merges queued Cadence Pick tracks into candidates, respecting exclusions/ratings, tagged `is_pick_seed`."""
    if not seed_keys:
        return candidates, []
    keys_str = {str(k).strip() for k in seed_keys if str(k).strip()}
    if not keys_str:
        return candidates, []
    excl_keys = {str(k).strip() for k in (exclude_keys or ()) if str(k).strip()}
    excl_sigs = {str(s).strip().lower() for s in (exclude_signatures or ()) if str(s).strip()}
    excl_arts = {library_db.normalize_artist_name(a) for a in (exclude_artists or ()) if a}
    excl_genres_raw = excluded_genres if excluded_genres is not None else (
        [g.strip() for g in str(config.get_config("EXCLUDED_GENRES", "") or "").split(",") if g.strip()]
        or list(config.EXCLUDED_GENRES)
    )
    excl_genres_set = {g.lower() for g in excl_genres_raw if g}

    present = set()
    seeded_count = 0
    for c in candidates:
        rk = str(c.get("rating_key") or "").strip()
        if rk:
            present.add(rk)
            if rk in keys_str:
                c["is_pick_seed"] = True
                seeded_count += 1

    missing = [k for k in seed_keys if str(k).strip() and str(k).strip() not in present and str(k).strip() not in excl_keys]
    added: List[Dict[str, Any]] = []
    if missing:
        fetched = (
            library_db.get_tracks_by_rating_keys(missing, db_path=db_path)
            if db_path else library_db.get_tracks_by_rating_keys(missing)
        )
        for rk_val in missing:
            rk_int = int(rk_val) if str(rk_val).isdigit() else None
            t = fetched.get(rk_int) if rk_int is not None else None
            if not t:
                continue
            rk = str(t.get("rating_key") or "").strip()
            if not rk or rk in present or rk in excl_keys or t.get("is_quarantined"):
                continue
            ur = t.get("user_rating")
            if ur is not None and 0 < float(ur) < 6.0:
                continue
            sig = library_db.canonical_track_signature(t.get("artist"), t.get("title")).strip().lower()
            if sig and sig in excl_sigs:
                continue
            art = library_db.normalize_artist_name(t.get("artist"))
            if art and art in excl_arts:
                continue
            if excl_genres_set:
                tags = {x.strip().lower() for x in (library_db.parse_tag_list(t.get("genres")) + library_db.parse_tag_list(t.get("styles"))) if x}
                if tags & excl_genres_set:
                    continue
            t["is_pick_seed"] = True
            present.add(rk)
            added.append(t)
            seeded_count += 1

    if not seeded_count:
        return candidates, []
    note = f"Seeded {seeded_count} Cadence Pick track(s) ({seed_genre or 'Pick'}) into candidate pool (+{len(added)} added)"
    return candidates + added, [note]
