"""Cadence Picks: a few genres chosen for right now, built from the library (nothing written to servers).

Score = taste + context fit (weather/season, readiness, time of day) + freshness - recently shown.
Selection keeps picks distinct (no parent/child pairs, <=80% track overlap) and adds one wildcard.
"""
import json
import math
import os
import random
import sqlite3
import tempfile
from datetime import datetime
from typing import Any, Dict, List, Optional

import config
import genre_tree
import live_readiness
import logger
import readiness as readiness_mod
import weather_context
from config import APP_SUPPORT_STATE_DIR, DB_PATH, EXCLUDED_GENRES, get_config
from genre_picks_tracks import artist_cap, build_picks_list, build_track_list, eligible_tracks, genre_capped_capacity, resolve_refresh_state, track_score
from dj import track_filters

STATE_FILE = os.path.join(APP_SUPPORT_STATE_DIR, "cadence_picks_state.json")
MIN_ARTISTS = 8  # a pick must be able to fill a full playlist (Tracks setting) from at least this many artists
OVERLAP_LIMIT = 0.8
RECENT_SHOWN_DAYS = 5

# genre -> (energy 0..1, mood tags). Sub-genres inherit from their top-level parent.
PROFILE: Dict[str, tuple] = {
    "Rock": (0.7, {"bright", "driving"}), "Metal": (0.95, {"driving", "dark"}),
    "Pop": (0.7, {"bright"}), "Electronic": (0.75, {"driving", "night"}),
    "Hip-Hop": (0.7, {"driving", "night"}), "R&B": (0.5, {"warm", "night"}),
    "Soul": (0.55, {"warm", "bright"}), "Jazz": (0.4, {"warm", "cozy", "night"}),
    "Blues": (0.45, {"warm", "cozy"}), "Folk": (0.35, {"warm", "cozy"}),
    "Country": (0.5, {"warm", "bright"}), "Classical": (0.25, {"cozy", "calm"}),
    "Reggae": (0.5, {"bright", "warm"}), "Latin": (0.7, {"bright", "warm"}),
    "World": (0.55, {"bright", "warm"}), "Experimental": (0.4, {"dark", "calm"}),
    "Holiday": (0.5, {"cozy"}), "Comedy": (0.4, set()), "Children's": (0.5, set()),
    "Gospel & Christian": (0.5, {"warm"}),
    "Ambient": (0.1, {"calm", "cozy", "night"}), "Downtempo": (0.3, {"calm", "night", "cozy"}),
    "New Age": (0.15, {"calm"}), "Shoegaze": (0.5, {"dark", "calm"}), "Lo-Fi": (0.3, {"cozy", "calm"}),
    "Post-Rock": (0.45, {"calm", "dark"}), "Neo-Soul": (0.4, {"warm", "cozy"}),
    "Singer-Songwriter": (0.25, {"cozy", "warm"}), "Indie Folk": (0.3, {"cozy", "warm"}),
    "Smooth Jazz": (0.3, {"cozy", "calm"}), "Cool Jazz": (0.3, {"cozy", "night"}),
    "Synthwave": (0.7, {"night", "driving"}), "Disco": (0.85, {"bright", "driving"}),
    "Funk": (0.8, {"bright", "warm"}), "Punk": (0.95, {"driving"}), "Hardcore": (0.98, {"driving"}),
    "House": (0.85, {"bright", "driving"}), "Techno": (0.9, {"driving", "night"}),
    "Trance": (0.9, {"driving"}), "Drum and Bass": (0.95, {"driving"}), "Dub": (0.35, {"calm", "warm"}),
    "New Wave": (0.7, {"bright", "night"}), "Glam Rock": (0.8, {"bright", "driving"}), "Easy Listening": (0.25, {"cozy", "calm", "warm"}),
    "Indie Pop": (0.6, {"bright"}), "Synthpop": (0.7, {"bright", "night"}), "Soft Rock": (0.4, {"warm", "cozy"}),
}


def _setting(key: str, default: int, lo: int, hi: int) -> int:
    try:
        return max(lo, min(hi, int(str(get_config(key, str(default)) or default).strip())))
    except ValueError:
        return default


def track_cap() -> int:
    """Tracks per pick (preview and sent playlist alike), from PICKS_TRACK_COUNT."""
    return _setting("PICKS_TRACK_COUNT", 50, 25, 100)


def keep_count() -> int:
    """How many Picks playlists to keep on each server, from PICKS_KEEP."""
    return _setting("PICKS_KEEP", 1, 1, 5)


def energy_and_moods(genre: str) -> tuple:
    for g in [genre] + genre_tree.ancestors(genre):
        if g in PROFILE:
            return PROFILE[g]
    return (0.5, set())


def daypart(hour: int) -> str:
    return "morning" if 5 <= hour < 12 else "afternoon" if 12 <= hour < 18 else "evening" if 18 <= hour < 22 else "night"


def build_context(weather: Optional[dict] = None, readiness: Optional[dict] = None,
                  now: Optional[datetime] = None) -> Dict[str, Any]:
    """Context the picks react to. Weather and readiness degrade silently when unavailable."""
    now = now or datetime.now()
    if weather is None:
        try:
            weather = weather_context.get_current_weather()
        except Exception:
            weather = {}
    if readiness is None:
        try:
            readiness = live_readiness.resolve_live_readiness(now, readiness_mod=readiness_mod)
        except Exception:
            try:
                readiness = readiness_mod.get_living_readiness()
            except Exception:
                readiness = None
    return {
        "season": weather.get("season") or "",
        "condition": str(weather.get("condition") or ""),
        "temp_f": weather.get("temp_f"),
        "readiness": str((readiness or {}).get("readiness") or "").lower(),
        "daypart": daypart(now.hour),
    }


def _energy_target(ctx: Dict[str, Any]) -> tuple:
    """(target energy, wanted mood tags)."""
    target, moods = 0.5, set()
    r = ctx.get("readiness")
    if r == "high":
        target += 0.2
    elif r == "recovery":
        target -= 0.25
        moods |= {"calm", "cozy"}
    dp = ctx.get("daypart")
    target += {"morning": 0.1, "afternoon": 0.05, "evening": -0.1, "night": -0.2}.get(dp, 0)
    if dp in ("evening", "night"):
        moods.add("night")
    cond = ctx.get("condition", "").lower()
    if any(w in cond for w in ("rain", "drizzle", "snow", "fog", "overcast", "thunder")):
        target -= 0.1
        moods |= {"cozy", "calm"}
    elif "clear" in cond:
        target += 0.1
        moods.add("bright")
    t = ctx.get("temp_f")
    if isinstance(t, (int, float)):
        if t < 45:
            target -= 0.1
            moods |= {"warm", "cozy"}
        elif t > 78:
            target += 0.05
            moods.add("bright")
    if ctx.get("season") == "Winter":
        moods.add("cozy")
    elif ctx.get("season") == "Summer":
        moods.add("bright")
    return max(0.0, min(1.0, target)), moods


def context_fit(genre: str, ctx: Dict[str, Any]) -> tuple:
    """(0..1 fit, reason fragments) for a genre under the current context."""
    target, wanted = _energy_target(ctx)
    energy, moods = energy_and_moods(genre)
    fit = min(1.0, max(0.0, 1.0 - abs(energy - target) + 0.15 * len(moods & wanted)))

    why: List[str] = []
    cond = str(ctx.get("condition") or "").strip().lower()
    if any(w in cond for w in ("rain", "drizzle", "snow", "fog", "overcast", "thunder")) and (moods & {"cozy", "calm"}):
        why.append(cond or "gloomy weather")
    elif "clear" in cond and ("bright" in moods or energy >= 0.75):
        why.append("clear skies")

    t = ctx.get("temp_f")
    if isinstance(t, (int, float)):
        if t < 45 and (moods & {"warm", "cozy"}):
            why.append("cold out")
        elif t > 78 and ("bright" in moods or energy >= 0.75):
            why.append("warm out")

    r = str(ctx.get("readiness") or "").lower()
    if r == "high" and energy >= 0.7:
        why.append("high readiness")
    elif r == "recovery" and (energy <= 0.4 or (moods & {"calm", "cozy"})):
        why.append("recovery day")

    dp = ctx.get("daypart")
    if dp in ("evening", "night") and "night" in moods:
        why.append(f"{dp} vibe")

    return fit, why


def _parse_list(raw) -> List[str]:
    if isinstance(raw, list):
        return [str(x) for x in raw]
    try:
        v = json.loads(raw or "[]")
        return [str(x) for x in v] if isinstance(v, list) else [str(v)]
    except (TypeError, ValueError):
        return [s for s in str(raw or "").split(",") if s.strip()]


FAMILY_SHARE = 0.5  # a top-level family must have >=50% of the leading family's tag votes


SUB_FIT = 0.2  # a sub-genre needs >=20% of a track's genre tags (one stray tag of many is not enough)


def track_genre_fit(r: Dict[str, Any]) -> Dict[str, float]:
    """Genre -> share of the track's genre tags that support it (ancestors included).

    Rules: only dominant top-level families count (FAMILY_SHARE); ambiguous tags ("Garage") are resolved by
    those families; a sub-genre must reach SUB_FIT, so an artist with one New Wave tag among ten is not New Wave."""
    tags = list(dict.fromkeys(t.strip() for t in _parse_list(r.get("genres")) + _parse_list(r.get("styles"))
                              if t.strip()))
    votes: Dict[str, int] = {}
    per_tag: List[List[str]] = []
    pending: List[str] = []
    for t in tags:
        canon = genre_tree.normalize_tag(t)
        if not canon and t.strip().lower() in genre_tree.AMBIGUOUS:
            pending.append(t)
            continue
        per_tag.append(canon)
        for fam in {genre_tree.top_level(c) for c in canon}:
            votes[fam] = votes.get(fam, 0) + 1
    for t in pending:
        canon = genre_tree.resolve_ambiguous(t, votes)
        if canon:
            per_tag.append(canon)
    per_tag = [c for c in per_tag if c]
    if not votes or not per_tag:
        return {}
    top = max(votes.values())
    keep = {f for f, v in votes.items() if v >= FAMILY_SHARE * top}
    support: Dict[str, int] = {}
    for canon in per_tag:
        for g in set(genre_tree.with_ancestors(canon)):
            if genre_tree.top_level(g) in keep:
                support[g] = support.get(g, 0) + 1
    n = len(per_tag)
    return {g: c / n for g, c in support.items()
            if genre_tree.parent_of(g) is None or c / n >= SUB_FIT}


def track_genres(r: Dict[str, Any]) -> List[str]:
    """Genres a track belongs to (see track_genre_fit), most supported first."""
    fit = track_genre_fit(r)
    return sorted(fit, key=lambda g: -fit[g])


def group_by_genre(rows: List[Dict[str, Any]], excluded: Optional[List[str]] = None) -> Dict[str, List[Dict[str, Any]]]:
    """Genre -> tracks. Each track carries `_fit` (genre -> share) for ordering. Excluded genres are skipped."""
    if excluded is None:
        raw_ex = [g.strip().lower() for g in str(get_config("EXCLUDED_GENRES", "") or "").split(",") if g.strip()]
        excluded_set = set(raw_ex) if raw_ex else {e.lower() for e in EXCLUDED_GENRES}
    else:
        excluded_set = {e.lower() for e in excluded}
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        fit = track_genre_fit(r)
        tags = _parse_list(r.get("genres")) + _parse_list(r.get("styles"))
        if not fit or any(x.strip().lower() in excluded_set for x in tags + list(fit)) or track_filters.is_instrumental_excluded(r, excluded_genres=excluded_set):
            continue
        r["_fit"] = fit
        for g in fit:
            groups.setdefault(g, []).append(r)
    return groups


def load_rows(db_path: Optional[str] = None) -> List[Dict[str, Any]]:
    resolved_db = db_path or config.get_active_db_path() or DB_PATH
    conn = sqlite3.connect(resolved_db)
    conn.row_factory = sqlite3.Row
    try:
        cols = {c["name"] for c in conn.execute("PRAGMA table_info(tracks)")}
        if not cols:  # library not synced yet
            return []
        want = ["rating_key", "title", "artist", "album", "year", "duration_ms", "genres", "styles",
                "user_rating", "view_count", "last_viewed_at", "skip_count", "is_live", "is_holiday"]
        sel = ", ".join(c if c in cols else f"0 AS {c}" for c in want)
        return [dict(r) for r in conn.execute(f"SELECT {sel} FROM tracks" + (
            " WHERE COALESCE(is_holiday,0)=0" if "is_holiday" in cols else ""))]
    finally:
        conn.close()


def _eligible(genre: str, tracks: List[Dict[str, Any]], cap: Optional[int] = None) -> bool:
    """Only genres that can fill a full, varied playlist become picks without single-artist skew."""
    target, pool = cap or track_cap(), eligible_tracks(tracks)
    artists = {str(t.get("artist") or "").lower() for t in pool}
    return len(pool) >= target and len(artists) >= MIN_ARTISTS and genre_capped_capacity(pool, artist_cap(target)) >= min(target, MIN_ARTISTS * artist_cap(target))


def _taste(tracks: List[Dict[str, Any]]) -> float:
    top = sorted((track_score(t) for t in tracks), reverse=True)[:30]
    return sum(top) / len(top) if top else 0.0


def _staleness(tracks: List[Dict[str, Any]], now_ts: float) -> float:
    last = max((int(t.get("last_viewed_at") or 0) for t in tracks), default=0)
    if last <= 0:
        return 1.0
    return min(1.0, max(0.0, (now_ts - last) / 86400.0) / 30.0)


def load_state(path: str = STATE_FILE) -> Dict[str, Any]:
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except (OSError, ValueError):
        return {}


def save_state(state: Dict[str, Any], path: str = STATE_FILE) -> None:
    tmp = None
    try:
        parent = os.path.dirname(path) or "."
        os.makedirs(parent, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=parent, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f)
        os.replace(tmp, path)
        tmp = None
    except OSError as exc:
        logger.warning(f"Failed saving Cadence Picks state {path}: {exc}")
        if tmp and os.path.exists(tmp):
            try: os.unlink(tmp)
            except OSError: pass


def set_next_continuous_seed(
    genre: Optional[str],
    rating_keys: Optional[List[Any]] = None,
    state_path: Optional[str] = None,
    db_path: Optional[str] = None,
) -> Optional[Dict[str, Any]]:
    """Queues (or clears when genre is empty/None) a Cadence Pick to seed the next Continuous run."""
    sp = state_path or STATE_FILE
    dp = db_path or config.get_active_db_path() or DB_PATH
    state = load_state(sp)
    g = str(genre or "").strip()[:60]
    if not g:
        state.pop("next_continuous_seed", None)
        save_state(state, sp)
        return None
    keys = [str(k).strip() for k in (rating_keys or []) if str(k).strip()][:track_cap()]
    if not keys:
        groups = group_by_genre(load_rows(dp))
        matched = next((k for k in groups if k.lower() == g.lower()), None)
        if matched:
            g = matched
            tracks = build_track_list(groups[matched], datetime.now().strftime("%G-W%V"), cap=track_cap(), genre=matched)
            keys = [str(t["rating_key"]) for t in tracks if t.get("rating_key")]
    if not keys:
        return None
    entry = {"genre": g, "rating_keys": keys, "set_at": int(datetime.now().timestamp())}
    state["next_continuous_seed"] = entry
    save_state(state, sp)
    return entry


def peek_next_continuous_seed(state_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Returns the queued Cadence Pick Continuous seed without consuming it, if any."""
    seed = load_state(state_path or STATE_FILE).get("next_continuous_seed")
    return seed if isinstance(seed, dict) and seed.get("genre") else None


def consume_next_continuous_seed(state_path: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Pops and returns the queued Cadence Pick Continuous seed once used."""
    sp = state_path or STATE_FILE
    state = load_state(sp)
    seed = state.pop("next_continuous_seed", None)
    if seed is not None:
        save_state(state, sp)
    return seed if isinstance(seed, dict) and seed.get("genre") else None


def _related(a: str, b: str) -> bool:
    return a in genre_tree.ancestors(b) or b in genre_tree.ancestors(a)


def _overlap(a: List[Dict[str, Any]], b: List[Dict[str, Any]]) -> float:
    ka, kb = {t["rating_key"] for t in a}, {t["rating_key"] for t in b}
    return len(ka & kb) / max(1, min(len(ka), len(kb)))


def _days_since_shown(genre: str, shown: Dict[str, Any], now: datetime) -> float:
    """Calendar days since `genre` was last recorded as shown; 99 (no penalty) if never, or if that was
    today -- a genre already chosen today shouldn't out-compete itself on a second view the same day."""
    ts = shown.get(genre)
    if not ts:
        return 99
    shown_date = datetime.fromtimestamp(float(ts)).date()
    return 99 if shown_date == now.date() else (now.date() - shown_date).days


def pick_genres(groups: Dict[str, List[Dict[str, Any]]], ctx: Dict[str, Any], state: Dict[str, Any],
                count: int = 5, now: Optional[datetime] = None, seed: Optional[str] = None,
                cap: Optional[int] = None, refresh_seen: Optional[set] = None) -> List[Dict[str, Any]]:
    now = now or datetime.now()
    now_ts = now.timestamp()
    shown = state.get("shown", {}) if isinstance(state.get("shown"), dict) else {}
    hidden = {str(g) for g in state.get("hidden", [])}
    pinned = [str(g) for g in state.get("pinned", []) if str(g) in groups]
    seen_refresh = refresh_seen or set()
    scored = []
    for g, tracks in groups.items():
        if g in hidden or not _eligible(g, tracks, cap):
            continue
        fit, why = context_fit(g, ctx)
        stale = _staleness(tracks, now_ts)
        taste = _taste(tracks)
        days = _days_since_shown(g, shown, now)
        penalty = 0.6 * (1 - days / RECENT_SHOWN_DAYS) if days < RECENT_SHOWN_DAYS else 0.0
        if g in seen_refresh and g not in pinned:
            penalty += 0.55
        score = 0.35 * taste + 0.35 * fit + 0.2 * stale - penalty
        reasons = list(why[:1])
        if stale >= 0.6:
            reasons.append("not played in a while")
        elif taste >= 0.5:
            reasons.append("a favorite")
        elif len(why) > 1:
            reasons.append(why[1])
        elif not reasons:
            reasons.append("fits right now")
        scored.append({"genre": g, "score": score, "taste": taste, "reasons": reasons})
    scored.sort(key=lambda x: x["score"], reverse=True)
    by_genre = {s["genre"]: s for s in scored}

    chosen: List[Dict[str, Any]] = []

    def admit(s, force=False, relax=False):
        if len(chosen) >= count:
            return False
        for c in chosen:
            if _related(s["genre"], c["genre"]) or (
                    not relax and _overlap(groups[s["genre"]], groups[c["genre"]]) > OVERLAP_LIMIT):
                if not force:
                    return False
        chosen.append(s)
        return True

    for g in pinned:
        if g in by_genre:
            by_genre[g]["reasons"] = ["pinned"]
            admit(by_genre[g], force=True)
    for s in scored:
        if len(chosen) >= max(0, count - 1):
            break
        if s["genre"] not in {c["genre"] for c in chosen}:
            admit(s)
    rng = random.Random(seed or now.strftime("%G-%V-%j"))
    rest = [s for s in scored if s["genre"] not in {c["genre"] for c in chosen} and s["taste"] > 0]
    rng.shuffle(rest)
    for s in rest:
        prev_reasons = list(s.get("reasons") or [])
        s["reasons"] = ["wildcard"]
        if admit(s):
            break
        s["reasons"] = prev_reasons
    for s in scored:  # still short: accept heavier overlap (never parent/child) rather than leave gaps
        if len(chosen) >= count:
            break
        if s["genre"] not in {c["genre"] for c in chosen}:
            admit(s, relax=True)
    return chosen[:count]


def build_picks(db_path: str = DB_PATH, ctx: Optional[Dict[str, Any]] = None, count: int = 5,
                now: Optional[datetime] = None, state_path: str = STATE_FILE, record: bool = True,
                refresh: bool = False) -> Dict[str, Any]:
    """Full payload for the web UI/CLI: context, picks with tracks, and counts for every eligible genre."""
    count, now = max(4, min(8, int(count))), now or datetime.now()
    rows = load_rows(db_path)
    groups, ctx, state, cap = group_by_genre(rows), (ctx if ctx is not None else build_context(now=now)), load_state(state_path), track_cap()
    today_key = now.strftime("%Y-%m-%d")
    pinned_set, hidden_set = {str(g) for g in state.get("pinned", [])}, {str(g) for g in state.get("hidden", [])}
    elig_non_pinned = [g for g, t in groups.items() if g not in hidden_set and g not in pinned_set and _eligible(g, t, cap)]
    r_step, r_seen, state_dirty = resolve_refresh_state(state, today_key, refresh, elig_non_pinned)
    seed = f"{now.strftime('%G-%V')}-r{r_step}" if r_step > 0 else now.strftime("%G-%V")
    chosen = pick_genres(groups, ctx, state, count=count, now=now,
                         seed=(f"{now.strftime('%G-%V-%j')}-r{r_step}" if r_step > 0 else None), cap=cap, refresh_seen=r_seen)
    picks = build_picks_list(groups, chosen, seed, cap, state, now.timestamp(), genre_tree.parent_of)
    all_genres = sorted(
        ({"genre": g, "tracks": len(t), "eligible": _eligible(g, t, cap)} for g, t in groups.items()),
        key=lambda x: (-x["tracks"], x["genre"]))
    if picks and (record or refresh):
        cur_non_pinned = [p["genre"] for p in picks if p["genre"] not in pinned_set]
        if state.get("refresh_last_genres") != cur_non_pinned:
            state["refresh_last_genres"], state_dirty = cur_non_pinned, True
        if record and state.get("last_recorded_date") != today_key:
            shown = state.get("shown", {}) if isinstance(state.get("shown"), dict) else {}
            shown.update({p["genre"]: now.timestamp() for p in picks})
            state["shown"], state["last_recorded_date"], state_dirty = shown, today_key, True
        if state_dirty:
            save_state(state, state_path)
    autopublish = str(get_config("ENABLE_PICKS_AUTOPUBLISH", "false")).strip().lower() in ("true", "1", "yes")
    refresh_pushed = str(get_config("PICKS_REFRESH_PUSHED", "off") or "off").strip().lower()
    return {"success": True, "context": ctx, "picks": picks, "all_genres": all_genres[:60],
            "settings": {"tracks": cap, "keep": keep_count(), "autopublish": autopublish, "refresh_pushed": refresh_pushed},
            **({} if rows else {"note": "Sync your library to see Cadence Picks."})}
