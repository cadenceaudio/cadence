"""
src/dj/flow_order.py
Local flow ordering and a flow score for Daily Pulse mixes.

Reorders the AI's picks inside "movements" (about a quarter of the playlist each, so the AI's coarse energy arc is
kept) along a nearest-neighbour path with 2-opt clean-up, then reports how smooth the result is. Distance comes from
sub-genre/style, mood, era, loudness and (real, non-placeholder) energy. Bridges and the first track are never moved.
"""
import contextvars
import functools
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple

import config
import library_db
from dj import sonic_graph, tempo_flow
from dj.pool_rank import GENERIC_TAGS, PLACEHOLDER_ENERGY, _tags, _year

MOVEMENTS = 4
JUMP = 0.60  # pair distance above this counts as a jarring transition
WEIGHTS = {"style": 0.30, "mood": 0.30, "era": 0.15, "loud": 0.10, "energy": 0.15}


def _jaccard(a: Set[str], b: Set[str]) -> Optional[float]:
    if not a or not b:
        return None
    return 1.0 - len(a & b) / len(a | b)


def _style_tags(track: Dict[str, Any]) -> Set[str]:
    return _tags(track.get("genres")) | _tags(track.get("styles"))


def _specific(track: Dict[str, Any]) -> Set[str]:
    tags = _style_tags(track)
    return (tags - GENERIC_TAGS) or tags  # "Pop/Rock" alone says nothing about sound


def _comparable(a: Dict[str, Any], b: Dict[str, Any]) -> Tuple[Set[str], Set[str]]:
    ta, tb = _style_tags(a), _style_tags(b)
    sa, sb = ta - GENERIC_TAGS, tb - GENERIC_TAGS
    return (sa, sb) if sa and sb else (ta, tb)


_SONIC_ON: contextvars.ContextVar[bool] = contextvars.ContextVar("flow_order_sonic_on", default=False)   # set by sonic_context()
_TEMPO_WEIGHT: contextvars.ContextVar[float] = contextvars.ContextVar("flow_order_tempo_weight", default=0.25)


class _SonicProxy:
    def __getitem__(self, key: str) -> bool:
        if key == "on":
            return _SONIC_ON.get()
        raise KeyError(key)

    def __setitem__(self, key: str, value: bool) -> None:
        if key == "on":
            _SONIC_ON.set(bool(value))
        else:
            raise KeyError(key)


_SONIC = _SonicProxy()
SONIC_WEIGHT = 0.65


def _tag_distance(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    """0 (same sound) .. 1 (unrelated) from tags, era, loudness and real energy. Missing components are skipped, not zeroed."""
    parts: Dict[str, Optional[float]] = {
        "style": _jaccard(*_comparable(a, b)),
        "mood": _jaccard(_tags(a.get("moods")), _tags(b.get("moods"))),
    }
    ya, yb = _year(a), _year(b)
    parts["era"] = min(1.0, abs(ya - yb) / 25.0) if ya and yb else None
    la, lb = a.get("loudness_lufs"), b.get("loudness_lufs")
    parts["loud"] = min(1.0, abs(float(la) - float(lb)) / 8.0) if la is not None and lb is not None else None
    ea, eb = a.get("acoustic_energy_score"), b.get("acoustic_energy_score")
    real = ea is not None and eb is not None and abs(float(ea) - PLACEHOLDER_ENERGY) > 1e-6 and abs(float(eb) - PLACEHOLDER_ENERGY) > 1e-6
    parts["energy"] = min(1.0, abs(float(ea) - float(eb)) / 0.4) if real else None
    used = {k: v for k, v in parts.items() if v is not None}
    if not used:
        return 0.5
    wsum = sum(WEIGHTS[k] for k in used)
    return sum(WEIGHTS[k] * v for k, v in used.items()) / wsum


def _tempo_distance(a: Dict[str, Any], b: Dict[str, Any]) -> Optional[float]:
    bd = tempo_flow.bpm_distance(a.get("bpm"), b.get("bpm"))
    cd = tempo_flow.camelot_distance(a.get("camelot_key"), b.get("camelot_key"))
    if bd is not None and cd is not None:
        return 0.70 * bd + 0.30 * cd
    return bd if bd is not None else cd


def pair_distance(a: Dict[str, Any], b: Dict[str, Any]) -> float:
    """Tag distance, blended with BPM/Camelot and sonic-graph distance when available."""
    d = _tag_distance(a, b)
    tw = _TEMPO_WEIGHT.get()
    if tw > 0.0 and tempo_flow.align_mode() != "off":
        td = _tempo_distance(a, b)
        if td is not None:
            d = (1.0 - tw) * d + tw * td
    if _SONIC_ON.get():
        try:
            sd = sonic_graph.distance(int(a.get("rating_key") or 0), int(b.get("rating_key") or 0))
        except (TypeError, ValueError):
            sd = None
        if sd is not None:
            return (1 - SONIC_WEIGHT) * d + SONIC_WEIGHT * sd
    return d


class sonic_context:
    """`with sonic_context(keys):` warms the neighbour cache for those tracks (bounded wait) and blends audio distance in."""

    def __init__(self, keys: Sequence[int], budget_s: float = 8.0):
        self.keys, self.budget_s = [int(k) for k in keys if k], budget_s

    def __enter__(self) -> "sonic_context":
        self._token = None
        try:
            if sonic_graph.enabled() and self.keys:
                sonic_graph.prefetch(self.keys, budget_s=self.budget_s)
                on = any(sonic_graph.neighbors(k, fetch=False) for k in self.keys[:5])
                self._token = _SONIC_ON.set(on)
            else:
                self._token = _SONIC_ON.set(False)
        except Exception:  # noqa: BLE001 - the sonic map is an enhancement, never a requirement
            self._token = _SONIC_ON.set(False)
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._token is not None:
            _SONIC_ON.reset(self._token)


@functools.lru_cache(maxsize=4096)
def _row_by_db(db_path: str, rating_key: int) -> Dict[str, Any]:
    return library_db.get_track_by_rating_key(int(rating_key)) or {}


def _row(rating_key: int) -> Dict[str, Any]:
    return _row_by_db(str(config.get_active_db_path() or ""), int(rating_key))


_row.cache_clear = _row_by_db.cache_clear  # type: ignore[attr-defined]


def _features(track: Any) -> Dict[str, Any]:
    rk = track.get("rating_key") if isinstance(track, dict) else getattr(track, "rating_key", 0)
    row = _row(int(rk or 0))
    return row if row else (track if isinstance(track, dict) else {})


def _path_cost(order: Sequence[int], d: List[List[float]], prev: Optional[int]) -> float:
    cost = d[prev][order[0]] if prev is not None else 0.0
    return cost + sum(d[a][b] for a, b in zip(order, order[1:]))


def _artist(track: Any) -> str:
    name = track.get("artist") if isinstance(track, dict) else getattr(track, "artist", "")
    return str(name or "").strip().lower()


def artist_gap() -> int:
    """Minimum tracks between two songs by the same artist (the engine's own setting)."""
    try:
        return max(0, min(8, int(config.get_config("MIN_ARTIST_SEPARATION_TRACKS", "5") or 5)))
    except (TypeError, ValueError):
        return 5


def _violations(artists: Sequence[str], gap: int) -> int:
    """Pairs of the same artist closer than `gap` positions."""
    if gap <= 1:
        return 0
    return sum(1 for i, a in enumerate(artists) for b in artists[i + 1:i + gap] if a and a == b)


def _order_window(idx: List[int], d: List[List[float]], prev: Optional[int],
                  names: Optional[Dict[int, str]] = None, gap: int = 0, tail: Sequence[str] = (),
                  anchor_dists: Optional[Sequence[float]] = None) -> List[int]:
    """Nearest-neighbour path through `idx` starting from `prev` (or idx[0] when there is no previous track), then 2-opt.
    When `prev` is set, the closest valid neighbour to the previous movement/bridge is anchored first.
    With `names`/`gap`, same-artist tracks are kept `gap` apart (`tail` = artists already placed before this window)."""
    names = names or {}
    keep = max(0, gap - 1)
    remaining = list(idx)
    path: List[int] = []
    cur = prev
    if cur is None:
        cur = remaining.pop(0)
        path.append(cur)
    else:
        blocked0 = {n for n in tail[-keep:] if keep and n}
        pool0 = [j for j in remaining if names.get(j, "") not in blocked0] or remaining
        cur = min(pool0, key=lambda j: (anchor_dists[j] if anchor_dists is not None else d[prev][j], j))
        remaining.remove(cur)
        path.append(cur)

    def recent() -> List[str]:
        return ([*tail, *(names.get(j, "") for j in path)])[-keep:] if keep else []

    while remaining:
        blocked = {n for n in recent() if n}
        pool = [j for j in remaining if names.get(j, "") not in blocked] or remaining
        nxt = min(pool, key=lambda j: (d[cur][j], j))
        remaining.remove(nxt)
        path.append(nxt)
        cur = nxt
    start = 1

    def bad(order: List[int]) -> int:
        return _violations([*tail, *(names.get(j, "") for j in order)], gap)

    improved = True
    while improved:
        improved = False
        for i in range(start, len(path) - 1):
            for j in range(i + 1, len(path)):
                cand = path[:i] + path[i:j + 1][::-1] + path[j + 1:]
                if _path_cost(cand, d, prev) + 1e-9 < _path_cost(path, d, prev) and bad(cand) <= bad(path):
                    path, improved = cand, True
    return path


OUTLIER = 0.60   # average distance to both neighbours above this marks a track as not fitting where it sits
MIN_GAIN = 0.15  # a swap must improve the fit by at least this much
MAX_SWAP_SHARE = 0.25


def _usable(row: Dict[str, Any]) -> bool:
    if not row or row.get("is_live") or row.get("is_holiday"):
        return False
    if not 90_000 <= (row.get("duration_ms") or 0) <= 330_000:
        return False
    return not 0 < float(row.get("user_rating") or 0.0) < 6.0


def repair_outliers(tracks: List[Dict[str, Any]], pool_keys: Optional[Set[int]],
                    outlier: float = OUTLIER, swap_share: float = MAX_SWAP_SHARE) -> List[Dict[str, Any]]:
    """Swaps the worst-fitting picks for a closer candidate from the same shortlist (never the opener, bridges or repeats)."""
    if not pool_keys:
        return tracks
    out = list(tracks)
    movable = [i for i, t in enumerate(out) if not t.get("is_sonic_bridge")]
    used_keys = {int(t["rating_key"]) for t in out}
    used_artists = {str(t.get("artist", "")).strip().lower() for t in out}
    pool = [r for r in (_row(int(k)) for k in pool_keys if int(k) not in used_keys) if _usable(r)]
    budget = max(1, int(len(movable) * swap_share))
    for n, i in enumerate(movable[1:-1], start=1):
        if budget <= 0:
            break
        prev, nxt, cur = _features(out[movable[n - 1]]), _features(out[movable[n + 1]]), _features(out[i])
        cost = (pair_distance(prev, cur) + pair_distance(cur, nxt)) / 2
        if cost <= outlier or str(out[i].get("phase", "")).lower() == "discovery":  # discovery picks are deliberate surprises
            continue
        best, best_cost = None, cost - MIN_GAIN
        for r in pool:
            if str(r.get("artist", "")).strip().lower() in used_artists:  # a swapped-in artist is always new to the mix
                continue
            if _SONIC_ON.get() and not sonic_graph._nbr_map(int(r["rating_key"])):
                continue  # no sonic data for this candidate: its cost would not be comparable
            c = (pair_distance(prev, r) + pair_distance(r, nxt)) / 2
            if c < best_cost:
                best, best_cost = r, c
        if best is None:
            continue
        old = out[i]
        genres_raw = best.get("genres") or ""
        g_list = library_db.parse_tag_list(genres_raw)[:3]
        out[i] = {
            **old, "rating_key": int(best["rating_key"]), "title": best["title"], "artist": best["artist"],
            "album": best.get("album", ""), "duration_ms": best["duration_ms"], "loudness_lufs": best.get("loudness_lufs"),
            "genre": ", ".join(g_list) if g_list else "", "genres": genres_raw, "moods": best.get("moods") or "",
            "acoustic_energy_score": best.get("acoustic_energy_score"), "bpm": best.get("bpm"), "camelot_key": best.get("camelot_key"),
            "user_rating": float(best.get("user_rating") or 0.0), "is_shared_pick": False, "sonic_provider": "",
            "reason": f"Flow swap: fits the neighbouring tracks better than {old.get('title', 'the original pick')}",
        }
        used_keys.add(int(best["rating_key"]))
        used_artists.add(str(best.get("artist", "")).strip().lower())
        pool = [r for r in pool if int(r["rating_key"]) != int(best["rating_key"])]
        budget -= 1
    return out


def reorder_for_flow(tracks: List[Dict[str, Any]], pool_keys: Optional[Set[int]] = None, movements: int = MOVEMENTS,
                     plan: Optional[Any] = None) -> List[Dict[str, Any]]:
    """Swaps outliers (when a shortlist is given), then smooths adjacent transitions inside each movement.
    Never moves bridges or the opener. Never raises."""
    try:
        tw_tok = None
        if plan is not None:
            movements = plan.movements
            tw_tok = _TEMPO_WEIGHT.set(float(getattr(plan, "tempo_weight", 0.25) or 0.0))
        keys = [int(t["rating_key"]) for t in tracks if not t.get("is_sonic_bridge")]
        try:
            with sonic_context(keys + sorted(pool_keys or ())[:120], budget_s=8.0):
                tracks = _reorder(tracks, movements)
                repaired = repair_outliers(tracks, pool_keys, *(plan.outlier, plan.swap_share) if plan is not None else ())
                return _reorder(repaired, movements) if repaired is not tracks else tracks
        finally:
            if tw_tok is not None:
                _TEMPO_WEIGHT.reset(tw_tok)
    except Exception:  # noqa: BLE001 - ordering polish must never block a mix
        return tracks


def _windows(movable_tracks: List[Dict[str, Any]], movements: int) -> List[List[int]]:
    """Positions grouped into movements. Real phase blocks (warm-up / peak, or intro / flow / outro) are kept as they are
    so a reorder never crosses an energy phase; with no usable phases the list is cut into equal movements."""
    n = len(movable_tracks)
    runs: List[List[int]] = []
    for pos, t in enumerate(movable_tracks):
        if runs and str(movable_tracks[runs[-1][-1]].get("phase", "")) == str(t.get("phase", "")):
            runs[-1].append(pos)
        else:
            runs.append([pos])
    merged: List[List[int]] = []
    for r in runs:  # a run shorter than 3 joins its neighbour
        if merged and (len(r) < 3 or len(merged[-1]) < 3):
            merged[-1] += r
        else:
            merged.append(r)
    if len(merged) >= 2 and all(len(r) >= 3 for r in merged):
        return merged
    size = max(3, round(n / max(1, movements)))
    windows = [list(range(s, min(s + size, n))) for s in range(0, n, size)]
    if len(windows) > 1 and len(windows[-1]) < 3:  # fold a tiny tail into the previous movement
        tail = windows.pop()
        windows[-1] += tail
    return windows


def _reorder(tracks: List[Dict[str, Any]], movements: int = MOVEMENTS) -> List[Dict[str, Any]]:
    try:
        movable = [i for i, t in enumerate(tracks) if not t.get("is_sonic_bridge")]
        if len(movable) < 5:
            return tracks
        feats = {i: _features(tracks[i]) for i in movable}
        pos = {i: n for n, i in enumerate(movable)}
        d = [[pair_distance(feats[a], feats[b]) for b in movable] for a in movable]
        windows = _windows([tracks[i] for i in movable], movements)
        names = {n: _artist(tracks[i]) for n, i in enumerate(movable)}
        gap = artist_gap()
        order: List[int] = []
        for n, w in enumerate(windows):
            tail = [names[j] for j in order[-max(0, gap - 1):]] if gap > 1 else []
            anchor_dists = None
            if n > 0 and w:
                first_orig = movable[w[0]]
                if first_orig > 0 and tracks[first_orig - 1].get("is_sonic_bridge"):
                    bf = _features(tracks[first_orig - 1])
                    if bf.get("genres") or bf.get("moods") or bf.get("year") or bf.get("acoustic_energy_score") is not None:
                        anchor_dists = [pair_distance(bf, feats[m]) for m in movable]
            order += _order_window(w, d, None if n == 0 else order[-1], names, gap, tail, anchor_dists=anchor_dists)
        out = list(tracks)
        for slot, k in zip(movable, order):
            out[slot] = tracks[movable[k]]
        if _violations([_artist(t) for t in out], gap) > _violations([_artist(t) for t in tracks], gap):
            return tracks  # never trade flow for back-to-back artists
        return out
    except Exception:  # noqa: BLE001 - ordering polish must never block a mix
        return tracks


def flow_report(tracks: Sequence[Any]) -> Dict[str, Any]:
    """Smoothness facts for provenance: mean/max step, jarring jumps, sub-genre spread, era span, worst two transitions."""
    feats = [(t, _features(t)) for t in tracks]
    pairs = [(a, b, pair_distance(fa, fb)) for (a, fa), (b, fb) in zip(feats, feats[1:])]
    if not pairs:
        return {}
    years = [y for _, f in feats if (y := _year(f))]
    families = {next(iter(sorted(_specific(f))), "") for _, f in feats if _specific(f)}
    name = lambda t: f"{t.get('title') if isinstance(t, dict) else getattr(t, 'title', '')} - {t.get('artist') if isinstance(t, dict) else getattr(t, 'artist', '')}"  # noqa: E731
    worst = sorted(pairs, key=lambda p: -p[2])[:2]
    sonic = None
    try:
        if sonic_graph.enabled():
            ks = [int(getattr(t, "rating_key", None) or (t.get("rating_key") if isinstance(t, dict) else 0) or 0) for t in tracks]
            sonic_graph.prefetch(ks, budget_s=6.0)
            sonic = sonic_graph.adjacency(ks)
    except Exception:  # noqa: BLE001
        sonic = None
    tsum = tempo_flow.transition_summary([f for _, f in feats])
    return {
        "sonic_adjacent": None if sonic is None else round(sonic, 2),
        "mean_step": round(sum(p[2] for p in pairs) / len(pairs), 2),
        "max_step": round(max(p[2] for p in pairs), 2),
        "jumps": sum(1 for p in pairs if p[2] > JUMP),
        "transitions": len(pairs),
        "style_families": len(families),
        "era_span": (max(years) - min(years)) if years else 0,
        "worst": [f"{name(a)} -> {name(b)} ({dist:.2f})" for a, b, dist in worst],
        "avg_bpm_delta": tsum.get("avg_bpm_delta"),
        "harmonic_pct": tsum.get("harmonic_pct"),
    }


def flow_lines(report: Optional[Dict[str, Any]]) -> Tuple[str, List[str]]:
    """(one-line summary, detail lines) for Why This Mix."""
    if not report:
        return "", []
    summary = (f"Flow: {report['transitions'] - report['jumps']} of {report['transitions']} transitions are smooth "
               f"(average step {report['mean_step']:.2f}, {report['style_families']} style families, {report['era_span']} years)")
    if report.get("sonic_adjacent") is not None:
        summary += f"; {round(report['sonic_adjacent'] * 100)}% of neighbouring tracks are sonic neighbours"
    if report.get("avg_bpm_delta") is not None:
        summary += f"; avg Δ{report['avg_bpm_delta']} BPM"
        if report.get("harmonic_pct") is not None:
            summary += f" ({report['harmonic_pct']}% harmonic)"
    return summary, [f"Roughest transition: {w}" for w in report.get("worst", [])]


def backfill_order(staged: List[Dict[str, Any]], candidates: List[Dict[str, Any]], seen_keys: Set[int],
                   limit: int = 60, pool: int = 300) -> List[Dict[str, Any]]:
    """Order for top-up tracks: a nearest-neighbour chain that starts from the last track of the mix and keeps the
    same artist `artist_gap()` apart, instead of appending candidates in rank order (which put whole albums together)."""
    try:
        eligible = [c for c in candidates[:pool] if int(c.get("rating_key", 0)) not in seen_keys]
        if not eligible:
            return candidates
        with sonic_context([int(t["rating_key"]) for t in staged[-3:] if t.get("rating_key")] + [int(c["rating_key"]) for c in eligible[:120]], 8.0):
            return _backfill_chain(staged, candidates, eligible, limit, pool)
    except Exception:  # noqa: BLE001 - backfill ordering must never block a mix
        return candidates


def _backfill_chain(staged: List[Dict[str, Any]], candidates: List[Dict[str, Any]], eligible: List[Dict[str, Any]],
                    limit: int, pool: int) -> List[Dict[str, Any]]:
    try:
        real = [t for t in staged if not t.get("is_sonic_bridge")]
        cur = _features(real[-1]) if real else eligible[0]
        gap = artist_gap()
        recent = [_artist(t) for t in real][-max(0, gap - 1):] if gap > 1 else []
        chain: List[Dict[str, Any]] = []
        remaining = list(eligible)
        while remaining and len(chain) < limit:
            blocked = {a for a in recent if a}
            allowed = [c for c in remaining if _artist(c) not in blocked] or remaining
            nxt = min(allowed, key=lambda c: pair_distance(cur, c))
            remaining.remove(nxt)
            chain.append(nxt)
            cur = nxt
            recent = ([*recent, _artist(nxt)])[-max(0, gap - 1):] if gap > 1 else []
        return chain + remaining + [c for c in candidates[pool:]]
    except Exception:  # noqa: BLE001 - backfill ordering must never block a mix
        return candidates
