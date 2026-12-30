"""
src/dj/tempo_flow.py
Composable BPM & Camelot harmonic alignment math, 6 human-readable BPM corridor presets,
coverage gating, and bridge midpoint scoring.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Sequence, Tuple

import config

BPM_PRESETS: Dict[str, Dict[str, Any]] = {
    "auto": {"lo": None, "hi": None, "label": "Auto Corridor", "min_dance": 0.0, "min_energy": 0.0, "ramp": False},
    "velvet_90_105": {"lo": 90.0, "hi": 105.5, "label": "Velvet & Head-Nod (90-105 BPM)", "min_dance": 0.42, "min_energy": 0.20, "ramp": False},
    "boogie_108_118": {"lo": 108.0, "hi": 118.5, "label": "Mid-Tempo Boogie (108-118 BPM)", "min_dance": 0.54, "min_energy": 0.35, "ramp": False},
    "club_120_128": {"lo": 120.0, "hi": 128.5, "label": "Club & Synth Pocket (120-128 BPM)", "min_dance": 0.55, "min_energy": 0.40, "ramp": False},
    "high_voltage_132_145": {"lo": 131.5, "hi": 146.0, "label": "High-Voltage Drive (132-145 BPM)", "min_dance": 0.56, "min_energy": 0.60, "ramp": False},
    "sprint_155_175": {"lo": 154.0, "hi": 175.5, "label": "Sprint & Cadence (155-175 BPM)", "min_dance": 0.56, "min_energy": 0.62, "ramp": False},
    "progressive_ramp": {"lo": 108.0, "hi": 140.0, "label": "Progressive Ramp (108-138 BPM)", "min_dance": 0.48, "min_energy": 0.40, "ramp": True},
}

_BEAT_DRIVEN_TERMS = (
    "electronic", "house", "techno", "dance", "disco", "nu-disco", "synthpop", "synth-pop",
    "synthwave", "electro", "funk", "pop", "hip-hop", "hip hop", "drum and bass", "drum & bass",
    "jungle", "breakbeat", "trance", "club", "workout", "cardio", "run", "running", "gym",
    "hiit", "cycling", "interval", "tempo", "beatmatch", "indie dance", "electropop",
)
_FREE_TEMPO_TERMS = ("ambient", "classical", "solo piano", "meditation", "sleep", "drone", "new age")
_SLOW_TRAP_TERMS = ("ballad", "melancholy", "gentle", "lullaby", "ambient", "boom bap", "acoustic folk", "slowcore")
_DRIVING_TERMS = ("electronic", "house", "techno", "dance", "drum and bass", "jungle", "electro", "synthwave", "ebm", "trance", "punk", "industrial", "breakbeat", "driving", "energetic", "upbeat", "party")


def align_mode() -> str:
    raw = str(config.get_config("TEMPO_ALIGN_MODE", "auto") or "auto").strip().lower()
    return raw if raw in ("off", "auto", "strict") else "auto"


def target_preset() -> str:
    raw = str(config.get_config("BPM_TARGET_PRESET", "auto") or "auto").strip().lower()
    return raw if raw in BPM_PRESETS else "auto"


def _parse_camelot(code: Optional[str]) -> Optional[Tuple[int, str]]:
    if not code or len(str(code)) < 2:
        return None
    s = str(code).strip().upper()
    letter = s[-1]
    if letter not in ("A", "B"):
        return None
    try:
        num = int(s[:-1])
        return (num, letter) if 1 <= num <= 12 else None
    except ValueError:
        return None


def camelot_distance(c1: Optional[str], c2: Optional[str]) -> Optional[float]:
    p1, p2 = _parse_camelot(c1), _parse_camelot(c2)
    if p1 is None or p2 is None:
        return None
    n1, l1 = p1
    n2, l2 = p2
    diff = min((n1 - n2) % 12, (n2 - n1) % 12)
    if l1 == l2:
        return 0.0 if diff <= 1 else (0.25 if diff == 2 else (0.60 if diff in (3, 4) else 1.0))
    return 0.0 if diff == 0 else (0.25 if diff == 1 else (0.60 if diff in (2, 3) else 1.0))


def effective_bpm_delta(b1: Optional[float], b2: Optional[float]) -> Optional[Tuple[float, float]]:
    try:
        f1, f2 = float(b1 or 0), float(b2 or 0)
    except (TypeError, ValueError):
        return None
    if f1 <= 0 or f2 <= 0:
        return None
    best = min((f2, f2 * 2.0, f2 * 0.5), key=lambda c: abs(f1 - c))
    diff = abs(f1 - best)
    return diff, diff / max(f1, best, 1e-6)


def bpm_distance(b1: Optional[float], b2: Optional[float]) -> Optional[float]:
    pair = effective_bpm_delta(b1, b2)
    if pair is None:
        return None
    return min(1.0, pair[1] / 0.20)


def is_beat_driven_context(
    prompt: str = "",
    taxonomy: Optional[Dict[str, Any]] = None,
    origin: str = "",
    curation_method: str = "",
) -> bool:
    if curation_method in ("beatmatch_local", "beatmatch_relay") or origin == "cadence_fit":
        return True
    if target_preset() != "auto":
        return True
    tax = taxonomy or {}
    bag = " ".join([
        str(prompt or "").lower(),
        " ".join(str(x).lower() for x in (tax.get("genres") or [])),
        " ".join(str(x).lower() for x in (tax.get("styles") or [])),
    ])
    if any(ft in bag for ft in _FREE_TEMPO_TERMS) and not any(bt in bag for bt in _BEAT_DRIVEN_TERMS):
        return False
    return any(bt in bag for bt in _BEAT_DRIVEN_TERMS)


def passes_high_bpm_guard(track: Dict[str, Any], bpm_lo: float) -> bool:
    """Blocks doubled ~75-85 BPM ballads/boom-bap tracks from high-BPM drive/sprint mixes."""
    if bpm_lo < 130.0:
        return True
    dance = track.get("danceability")
    if dance is not None:
        try:
            if float(dance) < 0.50:
                return False
        except (TypeError, ValueError):
            pass
    text = " ".join(str(track.get(k) or "").lower() for k in ("genres", "styles", "moods"))
    if any(st in text for st in _SLOW_TRAP_TERMS) and not any(dt in text for dt in _DRIVING_TERMS):
        return False
    return True


def evaluate_pool_coverage(candidates: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    if not candidates:
        return {"coverage": 0.0, "tier": "fallback", "notice": "Empty candidate pool."}
    with_bpm = sum(1 for c in candidates if c.get("bpm") and float(c.get("bpm") or 0) > 0)
    cov = with_bpm / len(candidates)
    if cov >= 0.60:
        return {"coverage": round(cov, 3), "tier": "full", "notice": ""}
    if cov >= 0.30:
        return {
            "coverage": round(cov, 3), "tier": "partial",
            "notice": f"Partial BPM flow ({round(cov * 100)}% track coverage; no strict corridor lock).",
        }
    return {
        "coverage": round(cov, 3), "tier": "fallback",
        "notice": f"Too few tracks with BPM ({round(cov * 100)}% < 30%) — fell back to Sonic & Energy flow.",
    }


def resolve_tempo_weight(
    prompt: str = "",
    taxonomy: Optional[Dict[str, Any]] = None,
    origin: str = "",
    curation_method: str = "",
    coverage_tier: str = "full",
) -> float:
    if coverage_tier == "fallback":
        return 0.0
    mode = align_mode()
    if curation_method in ("beatmatch_local", "beatmatch_relay"):
        return 0.50 if coverage_tier == "full" else 0.25
    if mode == "off":
        return 0.0
    if mode == "strict":
        return 0.50 if coverage_tier == "full" else 0.25
    if is_beat_driven_context(prompt=prompt, taxonomy=taxonomy, origin=origin, curation_method=curation_method):
        return 0.25
    return 0.0


def infer_corridor(prompt: str, fit_method: str, preset: str, candidates: Sequence[Dict[str, Any]]) -> Tuple[float, float, Dict[str, Any]]:
    if preset != "auto" and preset in BPM_PRESETS:
        spec = BPM_PRESETS[preset]
        return float(spec["lo"]), float(spec["hi"]), spec
    p_low = str(prompt or "").lower()
    if fit_method == "deload_flow" or any(w in p_low for w in ("deload", "mobility", "chill", "lofi", "lo-fi", "trip-hop", "downtempo", "neo-soul")):
        spec = BPM_PRESETS["velvet_90_105"]
        return float(spec["lo"]), float(spec["hi"]), spec
    if fit_method in ("pyramid_ramp",):
        spec = BPM_PRESETS["progressive_ramp"]
        return float(spec["lo"]), float(spec["hi"]), spec
    if any(w in p_low for w in ("sprint", "running", "run ", "drum & bass", "drum and bass", "dnb", "jungle", "160", "170")):
        spec = BPM_PRESETS["sprint_155_175"]
        return float(spec["lo"]), float(spec["hi"]), spec
    if fit_method == "interval_wave" or any(w in p_low for w in ("hiit", "interval", "techno", "synthwave", "ebm", "high voltage", "intense")):
        spec = BPM_PRESETS["high_voltage_132_145"]
        return float(spec["lo"]), float(spec["hi"]), spec
    if any(w in p_low for w in ("disco", "nu-disco", "funk", "boogie", "sunset", "groove")):
        spec = BPM_PRESETS["boogie_108_118"]
        return float(spec["lo"]), float(spec["hi"]), spec
    bpms = [float(c["bpm"]) for c in candidates if c.get("bpm")]
    if bpms:
        # Pick densest 10-BPM pocket around common club/workout tempos
        best_lo = max((92.0, 108.0, 120.0, 130.0), key=lambda lo: sum(1 for b in bpms if lo <= b <= lo + 10.0))
        return best_lo, best_lo + 10.0, {"min_dance": 0.40, "min_energy": 0.30, "ramp": False, "label": f"Auto ({int(best_lo)}-{int(best_lo + 10)} BPM)"}
    spec = BPM_PRESETS["club_120_128"]
    return float(spec["lo"]), float(spec["hi"]), spec


def apply_corridor_bias(
    candidates: List[Dict[str, Any]],
    mode: Optional[str] = None,
    preset: Optional[str] = None,
    prompt: str = "",
    fit_method: str = "",
    origin: str = "",
    curation_method: str = "",
) -> Tuple[List[Dict[str, Any]], Optional[str]]:
    eff_mode = mode or align_mode()
    eff_preset = preset or target_preset()
    cov = evaluate_pool_coverage(candidates)
    if cov["tier"] != "full":
        return candidates, (cov["notice"] if (eff_mode == "strict" or curation_method in ("beatmatch_local", "beatmatch_relay")) else None)
    if eff_mode == "off" and curation_method not in ("beatmatch_local", "beatmatch_relay"):
        return candidates, None
    if eff_mode == "auto" and not is_beat_driven_context(prompt=prompt, origin=origin, curation_method=curation_method):
        return candidates, None

    lo, hi, spec = infer_corridor(prompt, fit_method, eff_preset, candidates)
    min_dance = float(spec.get("min_dance") or 0.0)
    in_band, near_band, rest = [], [], []
    for c in candidates:
        b = c.get("bpm")
        if b is None:
            rest.append(c)
            continue
        bf = float(b)
        dance_ok = c.get("danceability") is None or float(c["danceability"]) >= min_dance
        if lo <= bf <= hi and dance_ok and passes_high_bpm_guard(c, lo):
            in_band.append(c)
        elif (lo - 8.0) <= bf <= (hi + 8.0) and passes_high_bpm_guard(c, lo):
            near_band.append(c)
        else:
            rest.append(c)
    if len(in_band) >= 45:
        return in_band + near_band + rest, f"BPM corridor active: {spec.get('label', f'{int(lo)}-{int(hi)} BPM')}"
    if len(in_band) + len(near_band) >= 35:
        return in_band + near_band + rest, f"BPM corridor widened: {int(lo - 8)}-{int(hi + 8)} BPM"
    return candidates, None


def bridge_bonus(t1: Dict[str, Any], t2: Dict[str, Any], cand: Dict[str, Any]) -> float:
    b1, b2, bc = t1.get("bpm"), t2.get("bpm"), cand.get("bpm")
    score = 0.0
    if b1 and b2 and bc:
        d1 = bpm_distance(b1, bc)
        d2 = bpm_distance(bc, b2)
        if d1 is not None and d2 is not None and max(d1, d2) <= 0.30:
            score -= 1.0
    c1, c2, cc = t1.get("camelot_key"), t2.get("camelot_key"), cand.get("camelot_key")
    if cc and (c1 or c2):
        k1 = camelot_distance(c1, cc) if c1 else 0.0
        k2 = camelot_distance(cc, c2) if c2 else 0.0
        if k1 is not None and k2 is not None and max(k1, k2) <= 0.25:
            score -= 0.5
    return score


def should_preserve_tempo_order(tracks: Sequence[Dict[str, Any]]) -> bool:
    if align_mode() == "off":
        return False
    bpm_cnt = sum(1 for t in tracks if t.get("bpm"))
    return bpm_cnt >= max(3, int(len(tracks) * 0.5))


def transition_summary(tracks: Sequence[Dict[str, Any]]) -> Dict[str, Any]:
    deltas: List[float] = []
    harm_ok = harm_total = 0
    bpm_cnt = sum(1 for t in tracks if t.get("bpm"))
    for a, b in zip(tracks, tracks[1:]):
        pair = effective_bpm_delta(a.get("bpm"), b.get("bpm"))
        if pair is not None:
            deltas.append(pair[0])
        cd = camelot_distance(a.get("camelot_key"), b.get("camelot_key"))
        if cd is not None:
            harm_total += 1
            if cd <= 0.25:
                harm_ok += 1
    return {
        "bpm_count": bpm_cnt,
        "avg_bpm_delta": round(sum(deltas) / len(deltas), 2) if deltas else None,
        "max_bpm_delta": round(max(deltas), 2) if deltas else None,
        "harmonic_pct": round(100.0 * harm_ok / harm_total) if harm_total else None,
    }
