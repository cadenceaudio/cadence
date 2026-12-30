"""
src/dj/cohesion.py
One cohesion plan for every AI curation (manual prompts, Quick Vibes, workouts, Daily Pulse).

`plan()` decides how the pool is shortlisted, how many sound-alike sections the AI sees, how hard the local flow
reorder and outlier swaps work, and what kind of request this is. The strength comes from the CURATION_COHESION
setting (loose / balanced / tight); Deep Cuts and Discovery widen the exploratory share.
"""
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Sequence

from config import get_config
from dj.pool_plan import is_pulse_prompt

DEFAULT_LEVEL = "balanced"
MIN_SHORTLIST = 200
MAX_SHORTLIST = 900
DISCOVERY_EXPLORE_BONUS = 0.10
# multiple of the tracks wanted, exploratory share, movements, outlier swap share, outlier distance threshold
LEVELS: Dict[str, Dict[str, float]] = {
    "loose": {"multiple": 14, "explore": 0.30, "movements": 3, "swap_share": 0.10, "outlier": 0.70},
    "balanced": {"multiple": 9, "explore": 0.15, "movements": 4, "swap_share": 0.25, "outlier": 0.60},
    "tight": {"multiple": 6, "explore": 0.08, "movements": 4, "swap_share": 0.35, "outlier": 0.55},
}
PROMPT_RULE = (
    "\n   - COHESION: the catalog is split into sections of tracks that sound alike. Build the playlist as a few cohesive "
    "movements: keep adjacent tracks close in mood and sonic character, at most two sub-genre families per movement, eras "
    "within about 15 years, and never place a track next to one with an opposite mood. Occasional deliberate surprises are fine."
)


def level_name() -> str:
    value = str(get_config("CURATION_COHESION", DEFAULT_LEVEL) or DEFAULT_LEVEL).strip().lower()
    return value if value in LEVELS else DEFAULT_LEVEL


@dataclass(frozen=True)
class CohesionPlan:
    level: str
    kind: str  # "pulse" | "manual" | "workout" | "keyword"
    keep: int
    explore: float
    movements: int
    swap_share: float
    outlier: float
    summary: Dict[str, Any] = field(default_factory=dict)
    taxonomy: Dict[str, Any] = field(default_factory=dict)
    curation_mode: str = "balanced"
    expected: int = 0                      # tracks wanted for this duration
    exclude: Any = None                    # (keys, signatures, artists) already used recently (cooldown), for sonic expansion
    tempo_weight: float = 0.0

    @property
    def enabled(self) -> bool:
        """Keyword / gimmick prompts (word chains, 'songs about rain') are left exactly as the AI and the pool query produce them."""
        return self.kind != "keyword"

    @property
    def flow_plan(self) -> Optional["CohesionPlan"]:
        return self if self.enabled else None

    @property
    def prompt_rule(self) -> str:
        return PROMPT_RULE if self.enabled and self.kind != "pulse" else ""


def _has_vibe(taxonomy: Dict[str, Any]) -> bool:
    return any(taxonomy.get(k) for k in ("moods", "genres", "styles", "energy_min", "energy_max", "era_range", "seed_artists"))


def plan(
    prompt: str,
    summary: Optional[Dict[str, Any]],
    taxonomy: Dict[str, Any],
    origin: Optional[str] = None,
    curation_mode: str = "balanced",
    duration_minutes: int = 45,
    routine_title: Optional[str] = None,
    exclude: Any = None,
) -> CohesionPlan:
    from dj.prompts import is_workout_prompt
    level = level_name()
    p = LEVELS[level]
    expected = max(3, min(145, round(duration_minutes / 3.7)))
    explore = p["explore"] + (DISCOVERY_EXPLORE_BONUS if str(curation_mode).lower() in ("discovery", "deep_cuts") else 0.0)
    if is_pulse_prompt(prompt):
        kind = "pulse"
    elif is_workout_prompt(prompt, routine_title=routine_title):
        kind = "workout"
    else:
        kind = "manual" if _has_vibe(taxonomy) else "keyword"
    return CohesionPlan(
        level=level, kind=kind, keep=int(min(MAX_SHORTLIST, max(MIN_SHORTLIST, round(expected * p["multiple"])))),
        explore=min(0.6, explore), movements=int(p["movements"]), swap_share=p["swap_share"], outlier=p["outlier"],
        summary=summary or {}, taxonomy=taxonomy or {}, curation_mode=str(curation_mode or "balanced"),
        expected=expected, exclude=exclude,
        tempo_weight=0.25 if kind in ("pulse", "manual", "workout") else 0.0,
    )


def local_plan(prompt: str, duration_minutes: int, routine_title: Optional[str] = None, curation_mode: str = "balanced") -> CohesionPlan:
    """Plan for the offline smart_dj generators (no taxonomy parse): always a manual or workout request, never keyword."""
    from dataclasses import replace
    p = plan(prompt or "", None, {"genres": ["any"]}, None, curation_mode, duration_minutes, routine_title)
    return replace(p, kind="manual") if p.kind == "keyword" else p


def record_sonic(ledger: Any) -> None:
    """Sonic Map provenance: which sources shaped the shortlist, or why the tag fallback was used."""
    from dj import sonic_graph
    b = dict(sonic_graph.LAST_BUILD)
    tier = sonic_graph.tier_name()
    if b.get("used"):
        out = (f"{b['seeds']} sound-alike neighbourhoods ({b['total']} tracks, {b['wildcards']} wildcards) built from {tier} "
               f"in {b['seconds']}s")
        data = "\n".join([f"Sources: {', '.join(p for p in b['providers'] if p != 'artists')} (artist graph as extra)",
                          f"Neighbourhood sizes: {', '.join(str(n) for n in b['sizes'])}",
                          f"Lookups: {b['lookups']} new, {b['cache_hits']} cached",
                          f"Dropped neighbours: {b.get('dropped') or 'none'}",
                          f"Relaxed: {', '.join(b['relaxed'])}" if b.get("relaxed") else "Relaxed: nothing",
                          "Seeds: " + "; ".join(b["seed_names"])])
    else:
        out = f"Tag clusters used ({b.get('reason') or ('sonic map off' if not sonic_graph.enabled() else 'no sonic data')}); tier: {tier}"
        data = out
    ledger.record_module(module_id="sonic_map", display_name="Sonic Map", category="context", status="active",
                         input_summary=f"Sonic sources available: {tier}", output_summary=out, data_returned=data)


def record_flow(ledger: Any, tracks: Sequence[Any], coh: Optional[CohesionPlan] = None) -> None:
    """Flow provenance for any curation (Daily Pulse also shows it in Why This Mix)."""
    from dj.flow_order import flow_lines, flow_report
    record_sonic(ledger)
    real = [t for t in tracks if not (t.get("is_sonic_bridge") if isinstance(t, dict) else getattr(t, "is_sonic_bridge", False))]
    summary, details = flow_lines(flow_report(real))
    if not summary:
        return
    ledger.record_module(
        module_id="flow", display_name="Flow", category="context", status="active",
        input_summary=f"Cohesion: {coh.level if coh else level_name()}" + (f" ({coh.kind})" if coh else ""),
        output_summary=summary, data_returned="\n".join([summary] + details),
    )
