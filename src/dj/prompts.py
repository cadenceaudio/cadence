"""
src/dj/prompts.py
Pure prompt templates, workout detection heuristics, and LLM JSON schema definitions.
"""
from __future__ import annotations

import json
import os
import re
from typing import Any, Dict, List, Optional, Tuple

from core import edition
from config import (
    ENABLE_EQUILIBRIUM_SYNC,
    EQUILIBRIUM_ICLOUD,
    EQUILIBRIUM_APP_SUPPORT,
    is_equilibrium_available,
    EXCLUDED_GENRES,
    get_config,
)

WORKOUT_KEYWORDS: Tuple[str, ...] = (
    r"\bworkout\b", r"\bexercise\b", r"\blifting\b", r"\bheavy lift\b",
    r"\bstrength\b", r"\bgym\b", r"\bcardio\b", r"\btempo run\b",
    r"\brunning\b", r"\bdeload\b", r"\bsuperset\b", r"\bpeloton\b",
    r"\bhevy\b", r"\bhiit\b", r"\bcore workout\b", r"\bbodyweight\b",
    r"\bdumbbell\b", r"\bbarbell\b", r"\bcrossfit\b", r"\bintervals\b",
    r"\bcircuit\b", r"\bupbeat exercise\b", r"\btraining drive\b",
    r"\bheavy iron\b", r"\bcadence tempo\b", r"\bkinetic ignition\b",
)

def is_workout_prompt(prompt: str, routine_title: Optional[str] = None) -> bool:
    """
    Determines whether a playlist prompt is for athletic training vs. ambient/lifestyle listening.
    Daily soundtracks and ambient lifestyle prompts are non-workout (intro/flow/discovery/outro).
    Athletic training routines are workout (warmup/peak).
    """
    if routine_title and routine_title.strip():
        return True
    p = (prompt or "").strip().lower()
    # Explicit Daily Pulse markers are strictly lifestyle soundtracks
    if p.startswith("daily soundtrack for") or "[pulse daily]" in p:
        return False

    return any(re.search(pat, p) for pat in WORKOUT_KEYWORDS)

def read_equilibrium_context() -> str:
    """
    Safely reads today's training context and readiness from Equilibrium if available.
    Returns a concise 2-sentence summary or empty string.
    """
    if not edition.is_equilibrium_enabled() or not ENABLE_EQUILIBRIUM_SYNC or not is_equilibrium_available():
        return ""

    candidates = [
        os.path.join(EQUILIBRIUM_ICLOUD, "CURRENT_TRAINING_CONTEXT.md"),
        os.path.join(EQUILIBRIUM_APP_SUPPORT, "CURRENT_TRAINING_CONTEXT.md"),
    ]
    for p in candidates:
        if os.path.exists(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    content = f.read(4000)
                    summary = []
                    for line in content.splitlines():
                        if (
                            "Autonomic & Wearable Vitals" in line
                            or "Muscle Recovery Status" in line
                            or "Athlete Profile:" in line
                        ):
                            summary.append(line)
                        if len(summary) >= 3:
                            break
                    if summary:
                        return "Athlete's Equilibrium Training Context:\n" + "\n".join(summary)
            except Exception:
                pass
    return ""

def build_daypart_arc_rule(clean_prompt: str) -> str:
    """Daypart energy curve (morning ramps, afternoon steady, evening winds down, night flat) for pulse prompts."""
    from pulse import daypart_arc
    m = re.search(r"Time of day:\s*(Morning|Afternoon|Evening|Late-night)", clean_prompt or "", re.IGNORECASE)
    if not m:
        return ""
    t = re.search(r"Energy target:\s*(high|restorative|balanced)", clean_prompt, re.IGNORECASE)
    tier = {"high": "high", "restorative": "recovery"}.get((t.group(1) if t else "").lower(), "normal")
    return "\n" + daypart_arc.daypart_arc_rule("night" if m.group(1).lower().startswith("late") else m.group(1), tier)


def build_energy_arc_rule(
    is_workout: bool,
    include_warmup: bool,
    clean_prompt: str,
    include_cooldown: bool = False,
    readiness_tier: Optional[str] = None,
) -> str:
    """Base arc rule plus, for Daily Pulse prompts, the daypart energy curve."""
    return _base_energy_arc_rule(
        is_workout,
        include_warmup,
        clean_prompt,
        include_cooldown=include_cooldown,
        readiness_tier=readiness_tier,
    ) + ("" if is_workout else build_daypart_arc_rule(clean_prompt))


def _base_energy_arc_rule(
    is_workout: bool,
    include_warmup: bool,
    clean_prompt: str,
    include_cooldown: bool = False,
    readiness_tier: Optional[str] = None,
) -> str:
    """Builds the energy arc instructions tailored to workout intensity or lifestyle focus."""
    if is_workout:
        routine_vibe_note = ""
        clean_p_low = clean_prompt.lower()
        if "superset" in clean_p_low:
            routine_vibe_note = (
                "   - PACING & DENSITY: Superset-based routine. Prioritize continuous rhythmic drive "
                "and steady BPM momentum without long, slow ambient intros or sudden energy drops.\n"
            )
        elif "deload" in clean_p_low:
            routine_vibe_note = (
                "   - PACING & DENSITY: Controlled deload / longevity focus. Prioritize smooth, energizing "
                "flow and uplifting groove without extreme, harsh dissonance.\n"
            )

        tier_norm = ""
        if edition.allow_biometrics_in_llm_prompt():
            tier_norm = str(readiness_tier or "").strip().lower()
            if not tier_norm:
                m = re.search(r"Readiness tier:\s*(\w+)", clean_prompt, re.IGNORECASE)
                if m:
                    tier_norm = m.group(1).lower()

        if tier_norm in ("recovery", "low"):
            energy_guidance = (
                "   - ACOUSTIC ENERGY: Low readiness / recovery day. Lower the peak energy target to acoustic energy "
                "0.55-0.75 (moderate drive, smooth flow, avoiding abrasive dissonance).\n"
            )
        else:
            energy_guidance = (
                "   - ACOUSTIC ENERGY: When tracks include '|E:<score>,LUFS:<val>', prefer higher energy (E >= 0.70) for peak sets.\n"
            )

        if include_cooldown:
            if include_warmup:
                return (
                    "2. WORKOUT & ENERGY ARC (IGNITION + SUSTAINED WORKING DRIVE + COOLDOWN TAPER):\n"
                    "   - 'warmup' (first 1-2 tracks, ~10%): Upbeat ignition groove to warm up and build momentum.\n"
                    "   - 'peak' (core 75-80%): Working drive through the main workout.\n"
                    "   - 'cooldown' (final 1-2 tracks, ~10-15%): Calming, lower-intensity breathing taper for heart-rate recovery.\n"
                    f"{routine_vibe_note}"
                    f"{energy_guidance}"
                )
            else:
                return (
                    "2. WORKOUT & ENERGY ARC (IMMEDIATE SUSTAINED WORKING DRIVE + COOLDOWN TAPER):\n"
                    "   - Track 1 starts IMMEDIATELY at workout intensity (Phase 'peak').\n"
                    "   - 'peak' (core 85-90%): Working drive held steady until the cooldown.\n"
                    "   - 'cooldown' (final 1-2 tracks, ~10-15%): Calming, lower-intensity breathing taper for heart-rate recovery.\n"
                    f"{routine_vibe_note}"
                    f"{energy_guidance}"
                )

        if include_warmup:
            return (
                "2. WORKOUT & ENERGY ARC (IGNITION + SUSTAINED WORKING DRIVE):\n"
                "   - 'warmup' (first 1-2 tracks, ~10%): Upbeat ignition groove to warm up and build momentum.\n"
                "   - 'peak' (remaining 85-90% of tracks to the very end): High-drive working energy sustained through the final song.\n"
                f"{routine_vibe_note}"
                f"{energy_guidance}"
                "   - ZERO PREMATURE COOLDOWN: Do NOT drop energy or place down-tempo tracks at the end of the playlist. Maintain full working drive through the last track."
            )
        else:
            return (
                "2. WORKOUT & ENERGY ARC (IMMEDIATE SUSTAINED WORKING DRIVE):\n"
                "   - Track 1 starts IMMEDIATELY at high workout intensity (Phase 'peak').\n"
                "   - 100% of tracks in 'peak' working drive held steady until the final song.\n"
                f"{routine_vibe_note}"
                f"{energy_guidance}"
                "   - ZERO COOLDOWN: Athlete is already warmed up; maintain peak momentum through the last track."
            )

    # Lifestyle, Ambient, Focus, or Travel listening
    p_low = clean_prompt.lower()
    if any(k in p_low for k in ["focus", "code", "coding", "study", "instrumental", "deep focus"]):
        return (
            "2. LISTENING ARC (CONTINUOUS FLOW-STATE & IMMERSION):\n"
            "   - Maintain a flat, hypnotic flow-state and immersive sonic continuity (all tracks in 'flow' focus).\n"
            "   - Avoid jarring tempo leaps or abrasive spikes. Ideal for deep work, coding, and concentration."
        )
    elif any(k in p_low for k in ["chill", "mellow", "late night", "relax", "unwind", "downtempo", "sleep"]):
        return (
            "2. LISTENING ARC (WARM DOWNTEMPO & ATMOSPHERIC CONTINUITY):\n"
            "   - Sequence tracks for a cohesive, relaxing, late-night atmosphere with smooth transitions.\n"
            "   - Keep energy mellow and comforting throughout the session."
        )
    return (
        "2. LISTENING ARC (NATURAL THEMATIC MUSICAL JOURNEY):\n"
        "   - Sequence tracks with a natural thematic arc, smooth tempo transitions, and engaging genre momentum.\n"
        "   - Initial tracks set the mood, middle tracks deliver the core anthems, and closing tracks conclude with satisfying resolution."
    )

def get_response_schema(is_workout: bool, include_warmup: bool = True, include_cooldown: bool = False) -> Dict[str, Any]:
    """Generates the strict JSON schema for Gemini structured output."""
    if is_workout:
        if include_cooldown:
            phase_enum = ["warmup", "peak", "cooldown"] if include_warmup else ["peak", "cooldown"]
        else:
            phase_enum = ["warmup", "peak"] if include_warmup else ["peak"]
    else:
        phase_enum = ["intro", "flow", "discovery", "outro"]
    return {
        "type": "OBJECT",
        "required": ["playlist_title", "dj_rationale", "target_phases"],
        "properties": {
            "playlist_title": {
                "type": "STRING",
                "description": "Descriptive, engaging playlist title with [AI] prefix, e.g. '[AI] High-Octane Surge' or '[AI] Late-Night Flow'",
            },
            "dj_rationale": {
                "type": "STRING",
                "description": "2-3 sentences explaining the vibe, tempo progression, and track curation rationale.",
            },
            "target_phases": {
                "type": "ARRAY",
                "items": {
                    "type": "OBJECT",
                    "required": ["phase_name", "rating_key", "reason"],
                    "properties": {
                        "phase_name": {
                            "type": "STRING",
                            "enum": phase_enum,
                        },
                        "rating_key": {
                            "type": "INTEGER",
                            "description": "Exact ratingKey integer from the provided candidate list. Never invent or hallucinate track numbers.",
                        },
                        "reason": {
                            "type": "STRING",
                            "description": "Short 1-clause musical rationale (e.g. 'Driving bassline', 'Hypnotic synth lead', 'Nostalgic favorite')",
                        },
                    },
                },
            },
        },
    }
