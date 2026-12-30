"""
src/pulse/vibe_archetypes.py
Taxonomy and acoustic definitions for the 16 balanced Vibe Archetypes in Cadence.
Organized into 4 categories of exactly 4 presets each (4x4 Symmetrical Grid).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional

@dataclass(frozen=True)
class VibeArchetype:
    key: str
    name: str
    category: str  # "Athletic", "Atmospheric", "Cognitive", "Restorative"
    icon: str      # SF Symbol name
    pacing_texture: str
    context_triggers: str
    prompt_modifier: str
    min_energy: float = 0.1
    max_energy: float = 0.95
    max_lra: Optional[float] = None

# Symmetrical 4x4 Taxonomy (Ordered Alphabetically within each Category)
VIBE_ARCHETYPES: List[VibeArchetype] = [
    # 1. Athletic
    VibeArchetype(
        key="cadence_tempo",
        name="Cadence Tempo",
        category="Athletic",
        icon="figure.run",
        pacing_texture="Constant 160-175 SPM groove, synthwave, drum & bass, steady rhythmic pulse",
        context_triggers="Cardio/running routine scheduled, peak autonomic readiness",
        prompt_modifier="Cadence Tempo: strictly maintain an energetic 160-175 SPM driving groove, synthwave and drum & bass, uninterrupted momentum.",
        min_energy=0.70,
        max_energy=0.95,
        max_lra=8.5,
    ),
    VibeArchetype(
        key="heavy_iron",
        name="Heavy Iron",
        category="Athletic",
        icon="dumbbell.fill",
        pacing_texture="Aggressive hard rock, industrial, heavy bass, dense compression floor",
        context_triggers="Strength training scheduled, high physical readiness",
        prompt_modifier="Heavy Iron: aggressive, intense hard rock, industrial, heavy bass, wall-of-sound compression, unrelenting training drive.",
        min_energy=0.75,
        max_energy=1.00,
        max_lra=5.5,
    ),
    VibeArchetype(
        key="kinetic_ignition",
        name="Kinetic Ignition",
        category="Athletic",
        icon="bolt.fill",
        pacing_texture="Driving electronic, energetic indie rock, crisp percussion and forward drive",
        context_triggers="High HRV readiness, sunny morning, pending workout scheduled today",
        prompt_modifier="Kinetic Ignition: driving electronic and energetic indie rock, crisp rhythm and motivating forward momentum.",
        min_energy=0.65,
        max_energy=0.90,
    ),
    VibeArchetype(
        key="steady_stride",
        name="Steady Stride",
        category="Athletic",
        icon="figure.walk",
        pacing_texture="Forward rhythmic drive, crisp groove, steady pulse across rock, funk, dance, and electronic",
        context_triggers="High-readiness afternoons, active momentum, moderate training sessions",
        prompt_modifier="Steady Stride: steady forward rhythmic drive, crisp groove and upbeat pulse spanning rock, funk, dance, and electronic without aggressive overload.",
        min_energy=0.60,
        max_energy=0.85,
    ),

    # 2. Atmospheric
    VibeArchetype(
        key="analog_warmth",
        name="Analog Warmth",
        category="Atmospheric",
        icon="waveform",
        pacing_texture="Vinyl crackle, warm mid-bass, acoustic guitars and analog synth",
        context_triggers="Crisp autumn/winter weather, cozy indoor atmosphere, moderate readiness",
        prompt_modifier="Analog Warmth: rich acoustic resonance, warm vintage mid-bass, vinyl texture and analog synth warmly layered.",
        min_energy=0.35,
        max_energy=0.65,
    ),
    VibeArchetype(
        key="golden_hour",
        name="Golden Hour",
        category="Atmospheric",
        icon="sun.max.fill",
        pacing_texture="Sun-drenched indie, warm synthwave, nostalgic melodies, feel-good rhythm",
        context_triggers="Late afternoon, clear sunny skies, Friday anticipation",
        prompt_modifier="Golden Hour: sun-drenched indie, nostalgic synthwave, warm guitar melodies and golden late-afternoon glow.",
        min_energy=0.50,
        max_energy=0.75,
    ),
    VibeArchetype(
        key="late_night_chill",
        name="Late Night Chill",
        category="Atmospheric",
        icon="moon.stars.fill",
        pacing_texture="Downtempo, trip hop, lo-fi beats, gentle sub-bass and intimate atmosphere",
        context_triggers="Evening hours, post-sunset wind-down, reflective late sessions",
        prompt_modifier="Late Night Chill: atmospheric downtempo, lo-fi beats, mellow trip hop and warm nocturnal sub-bass.",
        min_energy=0.20,
        max_energy=0.50,
    ),
    VibeArchetype(
        key="neon_drift",
        name="Neon Drift",
        category="Atmospheric",
        icon="sparkles.rectangle.stack",
        pacing_texture="Sleek, nocturnal, moody, textured evening groove across synth, R&B, trip-hop, and post-punk",
        context_triggers="Post-sunset evenings, stylish nocturnal atmosphere, crisp nights",
        prompt_modifier="Neon Drift: sleek, nocturnal, moody evening groove with rich bass texture and stylish atmosphere across electronic, R&B, trip-hop, and post-punk.",
        min_energy=0.35,
        max_energy=0.65,
    ),

    # 3. Cognitive
    VibeArchetype(
        key="ambient_horizon",
        name="Ambient Horizon",
        category="Cognitive",
        icon="sparkles",
        pacing_texture="Drone, modern classical, expansive ambient textures, wide stereo field",
        context_triggers="Early dawn, contemplative weather, low cognitive load reading or rest",
        prompt_modifier="Ambient Horizon: expansive ambient drone, neoclassical strings, airy textures, minimal percussion, deep contemplative space.",
        min_energy=0.05,
        max_energy=0.35,
    ),
    VibeArchetype(
        key="daylight_groove",
        name="Daylight Groove",
        category="Cognitive",
        icon="sun.haze.fill",
        pacing_texture="Crisp, buoyant, sophisticated mid-tempo groove across funk, R&B, indie, pop, and electronic",
        context_triggers="Active afternoons, creative momentum, upbeat mid-week focus",
        prompt_modifier="Daylight Groove: crisp, buoyant, sophisticated mid-tempo groove blending funk, soul, indie, pop, and electronic for lively afternoon focus.",
        min_energy=0.45,
        max_energy=0.72,
    ),
    VibeArchetype(
        key="deep_synthesis",
        name="Deep Synthesis",
        category="Cognitive",
        icon="waveform.path.ecg",
        pacing_texture="Hypnotic IDM, ambient electronic, continuous modular synth flow",
        context_triggers="Coding, writing, immersive focus sessions, rainy mornings",
        prompt_modifier="Deep Synthesis: continuous modular synth flow, hypnotic IDM, subtle rhythmic pulse, deep immersive flow-state concentration.",
        min_energy=0.35,
        max_energy=0.65,
    ),
    VibeArchetype(
        key="flow_state_focus",
        name="Flow-State Focus",
        category="Cognitive",
        icon="brain.head.profile",
        pacing_texture="Hypnotic, progressive electronic, post-rock, minimal vocal intrusion",
        context_triggers="Overcast/rainy weather, elevated HRV, mid-week productive deep work",
        prompt_modifier="Flow-State Focus: hypnotic progressive electronic, post-rock, zero sudden tempo shifts, low vocal distraction, uninterrupted flow.",
        min_energy=0.45,
        max_energy=0.70,
    ),

    # 4. Restorative
    VibeArchetype(
        key="dream_drift",
        name="Dream Drift",
        category="Restorative",
        icon="cloud.moon.fill",
        pacing_texture="Warm, wistful, intimate evening decompression across dream-pop, soul, soft rock, and lush vocals",
        context_triggers="Evening wind-down, reflective decompression, gentle post-work transition",
        prompt_modifier="Dream Drift: warm, wistful, intimate evening decompression with lush atmospheric vocals, dream-pop, soulful melodies, and soft resonance.",
        min_energy=0.20,
        max_energy=0.50,
    ),
    VibeArchetype(
        key="low_tide_recovery",
        name="Low-Tide Recovery",
        category="Restorative",
        icon="leaf.fill",
        pacing_texture="Gentle acoustic, soothing downtempo, soft harmonic resonance",
        context_triggers="Low HRV, elevated RHR, short sleep (<6h), post-illness or rest days",
        prompt_modifier="Low-Tide Recovery: gentle acoustic guitar, soft downtempo, parasympathetic nervous system calm, zero harsh distortion.",
        min_energy=0.10,
        max_energy=0.40,
    ),
    VibeArchetype(
        key="morning_momentum",
        name="Morning Momentum",
        category="Restorative",
        icon="sunrise.fill",
        pacing_texture="Uplifting melodies, gentle rising drive, optimistic tone, clean acoustic rhythm",
        context_triggers="Clear morning skies, fresh starts, energizing optimism",
        prompt_modifier="Morning Momentum: uplifting morning melodies, clean rhythm, gentle rising drive, optimistic tone to conquer the day.",
        min_energy=0.45,
        max_energy=0.70,
    ),
    VibeArchetype(
        key="quiet_sanctuary",
        name="Quiet Sanctuary",
        category="Restorative",
        icon="building.columns.fill",
        pacing_texture="Soulful vocals, orchestral textures, comforting acoustic resonance",
        context_triggers="Reflective mornings, quiet weekends, introspective spiritual warmth",
        prompt_modifier="Quiet Sanctuary: soulful vocals, warm orchestral textures, comforting harmonic resonance, serene space.",
        min_energy=0.20,
        max_energy=0.50,
    ),
]

ARCHETYPES_BY_KEY: Dict[str, VibeArchetype] = {a.key: a for a in VIBE_ARCHETYPES}
ARCHETYPES_BY_NAME: Dict[str, VibeArchetype] = {a.name.lower(): a for a in VIBE_ARCHETYPES}

def get_vibe_archetype(key_or_name: str) -> Optional[VibeArchetype]:
    """Retrieves a VibeArchetype by key or display name (case-insensitive)."""
    norm = (key_or_name or "").strip().lower()
    return ARCHETYPES_BY_KEY.get(norm) or ARCHETYPES_BY_NAME.get(norm)

def get_archetypes_by_category() -> Dict[str, List[VibeArchetype]]:
    """Returns archetypes grouped by category (Athletic, Atmospheric, Cognitive, Restorative)."""
    grouped: Dict[str, List[VibeArchetype]] = {
        "Athletic": [],
        "Atmospheric": [],
        "Cognitive": [],
        "Restorative": [],
    }
    for a in VIBE_ARCHETYPES:
        grouped[a.category].append(a)
    return grouped
