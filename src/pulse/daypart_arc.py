"""Energy curves by daypart for the Daily Pulse.

morning ramps up, afternoon holds steady, evening winds down, night stays flat and low.
Readiness shifts every band (recovery lower, high higher). The AI is asked for the curve in the
prompt; afterwards `enforce_arc` swaps tracks that drifted more than 0.15 outside their band.
`handoff_bridge` smooths the transition when a Living Pulse shift replaces the playlist.
"""
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

DRIFT = 0.15
MAX_SWAP_SPAN = 6      # a track moves at most this many slots: long jumps tear apart the curator's neighbourhoods
FLOW_TOLERANCE = 0.05  # a swap may roughen its four neighbouring transitions by at most this much in total
# (low, high) energy band for each third of the playlist.
BANDS: Dict[str, Tuple[Tuple[float, float], Tuple[float, float], Tuple[float, float]]] = {
    "morning":   ((0.30, 0.50), (0.45, 0.65), (0.60, 0.80)),   # ramps up
    "afternoon": ((0.50, 0.70), (0.50, 0.70), (0.50, 0.70)),   # holds steady
    "evening":   ((0.60, 0.75), (0.45, 0.65), (0.25, 0.45)),   # winds down
    "night":     ((0.15, 0.40), (0.15, 0.40), (0.15, 0.40)),   # flat and low
}
SHAPE_TEXT = {
    "morning": "ramp the energy up gently from the first track to the last",
    "afternoon": "hold a steady, focused energy from start to finish",
    "evening": "wind the energy down gradually toward the close",
    "night": "stay flat, low and unhurried the whole way",
}
READINESS_SHIFT = {"recovery": -0.08, "low": -0.08, "high": 0.08}


def _daypart(name: Optional[str]) -> str:
    n = (name or "").strip().lower()
    return {"pre_morning": "morning", "late_night": "night", "latenight": "night"}.get(n, n if n in BANDS else "afternoon")


def bands_for(daypart: Optional[str], readiness: Optional[str] = None) -> List[Tuple[float, float]]:
    shift = READINESS_SHIFT.get((readiness or "").strip().lower(), 0.0)
    return [(round(max(0.0, lo + shift), 2), round(min(1.0, hi + shift), 2)) for lo, hi in BANDS[_daypart(daypart)]]


def daypart_arc_rule(daypart: Optional[str], readiness: Optional[str] = None) -> str:
    """Prompt text with explicit acoustic-energy bands per third of the playlist."""
    part = _daypart(daypart)
    b = bands_for(part, readiness)
    return (
        f"2b. DAYPART ENERGY CURVE ({part.upper()}): {SHAPE_TEXT[part]}.\n"
        f"   - First third: acoustic energy {b[0][0]:.2f}-{b[0][1]:.2f}; middle third: {b[1][0]:.2f}-{b[1][1]:.2f}; "
        f"final third: {b[2][0]:.2f}-{b[2][1]:.2f} (use the '|E:<score>' values when present)."
    )


def enforce_arc(
    tracks: Sequence[Any],
    energies: Dict[int, Optional[float]],
    daypart: Optional[str],
    readiness: Optional[str] = None,
    step_cost: Optional[Callable[[Any, Any], float]] = None,
) -> Tuple[List[Any], List[str]]:
    """Swaps off-band tracks (> DRIFT outside their third's band) with a better-fitting track elsewhere.

    Sonic-bridge tracks never move. Tracks with unknown energy never move. Swaps stay within
    MAX_SWAP_SPAN slots, and when `step_cost(a, b)` (transition roughness) is given, a swap that
    roughens the neighbouring transitions by more than FLOW_TOLERANCE is rejected: a smooth sequence
    beats a textbook energy curve. Returns (tracks, notes).
    """
    out = list(tracks)
    n = len(out)
    if n < 6:
        return out, []
    bands = bands_for(daypart, readiness)

    def seg(i: int) -> int:
        return min(2, i * 3 // n)

    def e_of(t: Any) -> Optional[float]:
        return energies.get(int(getattr(t, "rating_key", 0) or 0))

    def miss(t: Any, i: int) -> float:
        e = e_of(t)
        if e is None:
            return 0.0
        lo, hi = bands[seg(i)]
        return max(lo - e, e - hi, 0.0)

    def movable(t: Any) -> bool:
        return not getattr(t, "is_sonic_bridge", False) and e_of(t) is not None

    notes: List[str] = []
    for i in range(n):
        if not movable(out[i]) or miss(out[i], i) <= DRIFT:
            continue
        best_j, best_gain = None, 0.0
        for j in range(max(0, i - MAX_SWAP_SPAN), min(n, i + MAX_SWAP_SPAN + 1)):
            if j == i or not movable(out[j]):
                continue
            before = miss(out[i], i) + miss(out[j], j)
            after = miss(out[i], j) + miss(out[j], i)
            if before - after > best_gain + 1e-9 and _flow_ok(out, i, j, step_cost):
                best_j, best_gain = j, before - after
        if best_j is not None:
            out[i], out[best_j] = out[best_j], out[i]
            notes.append(f"Moved '{getattr(out[best_j], 'title', '?')}' (slot {i + 1} -> {best_j + 1}) to fit the {_daypart(daypart)} energy curve")
    return out, notes


def _flow_ok(order: List[Any], i: int, j: int, step_cost: Optional[Callable[[Any, Any], float]]) -> bool:
    """True when swapping slots i and j keeps the touched transitions about as smooth as before."""
    if step_cost is None:
        return True

    def local(seq: List[Any]) -> float:
        edges = {(k, k + 1) for p in (i, j) for k in (p - 1, p) if 0 <= k and k + 1 < len(seq)}
        return sum(step_cost(seq[a], seq[b]) for a, b in edges)

    swapped = list(order)
    swapped[i], swapped[j] = swapped[j], swapped[i]
    try:
        return local(swapped) <= local(order) + FLOW_TOLERANCE
    except Exception:  # noqa: BLE001 - missing features must not block the arc
        return True


def planned_vs_actual(tracks: Sequence[Any], energies: Dict[int, Optional[float]], daypart: Optional[str], readiness: Optional[str]) -> Dict[str, Any]:
    """Mean energy per third, planned (band midpoint) vs actual, for the provenance view."""
    bands = bands_for(daypart, readiness)
    n = len(tracks)
    actual: List[Optional[float]] = []
    for s in range(3):
        vals = [energies.get(int(getattr(t, "rating_key", 0) or 0)) for i, t in enumerate(tracks) if min(2, i * 3 // max(n, 1)) == s]
        vals = [v for v in vals if v is not None]
        actual.append(round(sum(vals) / len(vals), 2) if vals else None)
    return {"planned": [round((lo + hi) / 2, 2) for lo, hi in bands], "actual": actual}


def handoff_bridge(seed_keys: Sequence[int], first_track: Dict[str, Any], seen_keys: set, seen_sigs: set) -> List[Dict[str, Any]]:
    """Up to 2 AudioMuse path tracks from the previous shift's last track to the new first track."""
    if not seed_keys or not first_track:
        return []
    import library_db
    from dj import sonic_path_bridge
    if not sonic_path_bridge.path_bridges_enabled("daily_pulse"):
        return []
    anchor = library_db.get_track_by_rating_key(int(seed_keys[-1]))
    if not anchor:
        return []
    return sonic_path_bridge.try_path_bridges(anchor, first_track, seen_keys, seen_sigs, None, 2)
