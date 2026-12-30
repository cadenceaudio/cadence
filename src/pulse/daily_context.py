"""The Daily Pulse "context record": what drove today's mix, saved with the staged playlist.

Built once in the orchestrator, travels in the envelope's `daily_context_summary`
(readiness fields stay at the top level for the engine; everything new lives under
`pulse_context`), is stored in the push history, and feeds the "Why This Mix" view.
"""
from dataclasses import replace
from datetime import datetime
from typing import Any, Dict, List, Optional

import library_db
from dj import flow_order
from pulse import daypart_arc, familiarity, outcomes, variety
from state.models import StagedTrack


def prepare(ctx: Dict[str, Any], base_mode: str, now: Optional[datetime] = None,
            handoff_seed: Optional[List[int]] = None,
            downweight_genres: Optional[List[str]] = None) -> Dict[str, Any]:
    """Resolves tier weights, variety and learned feedback. Appends the variety/handoff prompt lines
    to ctx["prompt"] and returns the daily_context_summary dict for the envelope."""
    now = now or datetime.now()
    daypart = str(ctx.get("daypart") or "morning")
    tier = str(ctx.get("readiness_tier") or "NORMAL").lower()
    archetype = str(ctx.get("archetype") or "")
    try:
        feedback = outcomes.load_feedback(daypart, now, archetype)
    except Exception:  # noqa: BLE001 - learning is optional
        feedback = {"genres": {}, "unplayed_bias": 0.0, "downweight_genres": [], "notes": []}
    weights, weight_reasons = familiarity.resolve_tier_weights(base_mode, tier, daypart, feedback)
    try:
        var = variety.resolve_variety(archetype)
    except Exception:  # noqa: BLE001
        var = {"downweight_genres": [], "archetype_repeat": False, "notes": [], "prompt_line": None}
    extra_dw = [str(g).lower() for g in (downweight_genres or []) if g]
    heavy = list(dict.fromkeys(list(var["downweight_genres"]) + list(feedback.get("downweight_genres", [])) + extra_dw))
    extra = [l for l in (var.get("prompt_line"),) if l]
    if extra_dw:
        extra.append(
            f"Shift contrast: earlier shifts today leaned on {', '.join(extra_dw[:4])}; "
            "pivot toward a distinct mood and sonic lane for this session."
        )
    if handoff_seed:
        extra.append("Handoff: continue smoothly from where the previous shift ended; open with a gentle transition.")
    if extra:
        ctx["prompt"] = " ".join([ctx["prompt"]] + extra)

    bio = dict(ctx.get("readiness") or {})
    w = ctx.get("weather") or {}
    pulse_context = {
        "archetype": archetype,
        "archetype_key": ctx.get("archetype_key", ""),
        "archetype_reason": ctx.get("archetype_reason", ""),
        "daypart": daypart,
        "readiness_tier": tier,
        "weather": {"temp_f": w.get("temp_f"), "condition": w.get("condition"), "season": w.get("season")},
        "tier_weights": list(weights),
        "tier_reasons": weight_reasons,
        "energy_curve": {"bands": daypart_arc.bands_for(daypart, tier)},
        "variety_notes": list(var["notes"]),
        "learned_notes": list(feedback.get("notes", [])),
        "downweight_genres": heavy,
        "filters": {},
    }
    bio.update({
        "archetype": archetype,
        "weather_summary": f"{w.get('temp_f', '')}°F {w.get('condition', '')}".strip(),
        "readiness_summary": ctx.get("readiness_summary", ""),
        "workout_summary": str((ctx.get("workout_alignment") or {}).get("routine_title") or ""),
        "tier_weights": list(weights),
        "downweight_genres": heavy,
        "handoff_seed": list(handoff_seed or []),
        "pulse_context": pulse_context,
    })
    return bio


def finalize(summary: Dict[str, Any], envelope_provenance: Optional[Dict[str, Any]], energy_report: Optional[Dict[str, Any]],
             arc_notes: List[str]) -> Dict[str, Any]:
    """Adds post-generation facts (pool filters, planned vs actual energy) to the summary."""
    pc = dict(summary.get("pulse_context") or {})
    pool_notes: List[str] = []
    for m in (envelope_provenance or {}).get("modules", []) or []:
        if isinstance(m, dict) and m.get("module_id") == "pool_filters":
            pool_notes = str(m.get("data_returned") or "").split("\n")
    pc["filters"] = {"notes": [n for n in pool_notes if n]}
    if energy_report:
        pc["energy_curve"] = {**pc.get("energy_curve", {}), **energy_report, "reorders": arc_notes}
    return {**summary, "pulse_context": pc}


def why_reasons(pc: Dict[str, Any]) -> List[str]:
    """3-4 plain-English reasons, most important first (for the Why This Mix row)."""
    out: List[str] = []
    if pc.get("pulse_method_reason") and pc.get("pulse_method") not in (None, "", "context_archetype"):
        out.append(str(pc["pulse_method_reason"]))
    if pc.get("archetype"):
        reason = pc.get("archetype_reason") or "matched today's context"
        out.append(f"{pc['archetype']}: {reason}")
    out.extend(pc.get("tier_reasons", [])[:1])
    flow_line = flow_order.flow_lines((pc.get("energy_curve") or {}).get("flow"))[0]
    if flow_line:
        out.append(flow_line)
    out.extend((pc.get("learned_notes") or [])[:1])
    out.extend((pc.get("variety_notes") or [])[:1])
    notes = (pc.get("filters") or {}).get("notes") or []
    relax = [n for n in notes if "dropped" in n]
    out.extend(relax[:1])
    return out[:4]


def genre_vs_library(keys: List[int], top: int = 4, sample: int = 20000) -> List[str]:
    """How the mix's top genres compare with their share of the library, e.g. 'folk 18% (library 9%)'."""
    keys = [int(k) for k in keys if k]
    if not keys:
        return []
    conn = library_db.get_connection()
    try:
        marks = ",".join("?" for _ in keys)
        mix = [dict(r) for r in conn.execute(f"SELECT genres, moods FROM tracks WHERE rating_key IN ({marks})", keys).fetchall()]
        lib = [dict(r) for r in conn.execute("SELECT genres, moods FROM tracks ORDER BY RANDOM() LIMIT ?", (sample,)).fetchall()]
    finally:
        conn.close()
    mix_g = variety.mix_profile(mix, top=top)["genres"]
    lib_g = variety.mix_profile(lib, top=500)["genres"]
    return [f"{g} {round(s * 100)}% (library {round(lib_g.get(g, 0.0) * 100)}%)" for g, s in mix_g.items()]


def _energies(keys: List[int]) -> Dict[int, Optional[float]]:
    keys = [int(k) for k in keys if k]
    if not keys:
        return {}
    conn = library_db.get_connection()
    try:
        marks = ",".join("?" for _ in keys)
        rows = conn.execute(f"SELECT rating_key, acoustic_energy_score FROM tracks WHERE rating_key IN ({marks})", keys).fetchall()
    finally:
        conn.close()
    return {int(r["rating_key"]): (float(r["acoustic_energy_score"]) if r["acoustic_energy_score"] is not None else None) for r in rows}


def apply_arc(envelope: Any, summary: Dict[str, Any]):
    """Reorders off-curve tracks, adds the shift handoff bridge, and measures planned vs actual energy.
    Returns (envelope, energy_report, notes). Never raises: a failure leaves the mix untouched."""
    pc = summary.get("pulse_context") or {}
    daypart, tier = pc.get("daypart"), pc.get("readiness_tier")
    notes: List[str] = []
    report: Optional[Dict[str, Any]] = None
    try:
        cand = envelope.candidate_a
        tracks = list(cand.tracks)
        energies = _energies([t.rating_key for t in tracks])
        feats = {t.rating_key: flow_order._features(t) for t in tracks}
        step = lambda a, b: flow_order.pair_distance(feats.get(a.rating_key, {}), feats.get(b.rating_key, {}))  # noqa: E731
        tracks, notes = daypart_arc.enforce_arc(tracks, energies, daypart, tier, step_cost=step)
        seed = summary.get("handoff_seed") or []
        if seed and tracks:
            first = {"rating_key": tracks[0].rating_key, "title": tracks[0].title, "phase": tracks[0].phase}
            bridge = daypart_arc.handoff_bridge(seed, first, {t.rating_key for t in tracks}, set())
            if bridge:
                tracks = [StagedTrack.from_dict(b) for b in bridge] + tracks
                notes.append(f"Added {len(bridge)} AudioMuse bridge track(s) from the previous shift")
        report = daypart_arc.planned_vs_actual(tracks, energies, daypart, tier)
        report["genres"] = genre_vs_library([t.rating_key for t in tracks])
        report["flow"] = flow_order.flow_report(tracks)
        total_ms = sum(t.duration_ms for t in tracks)
        envelope = replace(envelope, candidate_a=replace(cand, tracks=tracks, track_count=len(tracks), duration_minutes=round(total_ms / 60000.0, 1)))
    except Exception:  # noqa: BLE001 - arc polishing must never block a push
        pass
    return envelope, report, notes


def with_why(provenance: Optional[Dict[str, Any]], summary: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """Adds a "Why This Mix" module to the curation provenance (card shows the short reasons,
    Details opens the inspector with the full record)."""
    from dj.provenance import CurationModuleProvenance
    pc = summary.get("pulse_context") or {}
    reasons = why_reasons(pc)
    if not pc or not reasons:
        return provenance
    curve = pc.get("energy_curve") or {}
    details = [f"Archetype: {pc.get('archetype')} ({pc.get('archetype_reason')})",
               "Tier weights (favorites, mid, gems, unplayed): " + ", ".join(f"{w:.2f}" for w in pc.get("tier_weights", []))]
    details += [f"  - {r}" for r in pc.get("tier_reasons", [])]
    if curve.get("planned"):
        details.append(f"Energy planned {curve['planned']} vs actual {curve.get('actual')}")
    details += [f"  - {n}" for n in curve.get("reorders", [])]
    flow_summary, flow_details = flow_order.flow_lines(curve.get("flow"))
    if flow_summary:
        details += [flow_summary] + flow_details
    details += [f"Variety: {n}" for n in pc.get("variety_notes", [])]
    details += list(pc.get("learned_notes", []))
    details += [f"Pool: {n}" for n in (pc.get("filters") or {}).get("notes", [])]
    if curve.get("genres"):
        details.append("Mix genres vs library: " + "; ".join(curve["genres"]))
    module = CurationModuleProvenance(
        module_id="daily_context", display_name="Why This Mix", category="context", status="active",
        input_summary="Context that shaped today's mix.", output_summary="\n".join(reasons),
        data_returned="\n".join(details), metrics=[], sample_items=[],
    ).to_dict()
    prov = dict(provenance or {})
    prov["modules"] = [m for m in prov.get("modules", []) if m.get("module_id") != "daily_context"] + [module]
    return prov
