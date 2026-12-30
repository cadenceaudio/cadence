"""After-play scoring: learn from what actually got listened to (no manual rating).

About 24 hours after each Daily Pulse push, Plex play history shows how far into the mix
you got. Only tracks up to the furthest one reached are *exposed*; the rest are ignored, so
not having time to listen is never counted as dislike. Fewer than ~3 reached tracks marks the
mix `insufficient_exposure` and contributes nothing.

Per exposed track:  played through +1 | rated up +2 | started and skipped -1.
Results are aggregated per (archetype, daypart, weekday group) and per genre, decayed with a
30-day half-life, and nudge archetype choice, tier weights and genre down-weights by <= 10%.
"""
import json
import logging
import os
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Tuple

import library_db
import plex_client
from config import APP_SUPPORT_STATE_DIR, get_config
from dj import method_rotation

logger = logging.getLogger(__name__)

OUTCOMES_FILE = Path(APP_SUPPORT_STATE_DIR) / "pulse_outcomes.json"
HALF_LIFE_DAYS = 30.0
MIN_EXPOSED = 3
EVAL_DELAY_S = 24 * 3600
EVAL_MAX_AGE_S = 7 * 24 * 3600
MAX_NUDGE = 0.10
RATED_UP_AT = 8.0  # Plex 10-point scale (4 stars)
NEGATIVE_GENRE = -0.3


def weekday_group(dt: datetime) -> str:
    return "weekend" if dt.weekday() >= 5 else "weekday"


def _iso_to_epoch(ts: str) -> float:
    return datetime.fromisoformat(str(ts).replace("Z", "+00:00")).timestamp()


# ---------------------------------------------------------------- storage

def _outcomes_path() -> Path:
    return Path(OUTCOMES_FILE)


def load_outcomes() -> Dict[str, Any]:
    try:
        with open(Path(_outcomes_path()), "r", encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data, dict) and isinstance(data.get("buckets"), dict):
            return data
    except (OSError, ValueError):
        pass
    return {"version": 1, "buckets": {}}


def save_outcomes(data: Dict[str, Any]) -> None:
    path = Path(_outcomes_path())
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".pulse_outcomes.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, path)
    except Exception:
        Path(tmp).unlink(missing_ok=True)
        raise


def _decay(age_s: float, half_life_days: float = HALF_LIFE_DAYS) -> float:
    return 0.5 ** (max(0.0, age_s) / (half_life_days * 86400.0))


def _add(
    buckets: Dict[str, Dict[str, float]],
    key: str,
    total: float,
    weight: float,
    now: float,
    half_life_days: float = HALF_LIFE_DAYS,
) -> None:
    b = buckets.get(key) or {"sum": 0.0, "weight": 0.0, "t": now}
    f = _decay(now - float(b.get("t", now)), half_life_days=half_life_days)
    buckets[key] = {"sum": b["sum"] * f + total, "weight": b["weight"] * f + weight, "t": now}


def _score(b: Optional[Dict[str, float]], now: float, half_life_days: float = HALF_LIFE_DAYS) -> float:
    """Decayed mean signal, shrunk toward 0 until there is enough evidence (weight >= 8)."""
    if not b:
        return 0.0
    f = _decay(now - float(b.get("t", now)), half_life_days=half_life_days)
    weight = b["weight"] * f
    if weight <= 0:
        return 0.0
    return (b["sum"] * f / weight) * min(1.0, weight / 8.0)


# ---------------------------------------------------------------- data sources (mockable)

def fetch_plex_history(since_epoch: float) -> List[Dict[str, int]]:
    """Plex play history since `since_epoch`: [{"rating_key", "viewed_at"}] oldest first.

    Verified against a live server (Nov 2026): `/status/sessions/history/all` returns
    MediaContainer.Metadata[] with string `ratingKey`, integer `viewedAt`, `accountID` (all home
    users share one feed) and `type`; `sort=viewedAt:asc` and `viewedAt>=` are honored.
    Only tracks are kept; set PLEX_ACCOUNT_ID to count a single home user's plays.
    """
    base = get_config("PLEX_URL", "http://127.0.0.1:32400").rstrip("/")
    url = f"{base}/status/sessions/history/all?sort=viewedAt:asc&viewedAt%3E={int(since_epoch)}"
    raw, _ = plex_client._send_resilient_request(url, headers=plex_client._make_headers(get_config("PLEX_TOKEN")),
                                                 method="GET", timeout=20, base_url=base)
    return parse_plex_history(json.loads(raw.decode("utf-8")), get_config("PLEX_ACCOUNT_ID", ""))


def parse_plex_history(payload: Dict[str, Any], account_id: str = "") -> List[Dict[str, int]]:
    out = []
    for it in payload.get("MediaContainer", {}).get("Metadata", []) or []:
        if it.get("type") != "track":
            continue
        if account_id and str(it.get("accountID")) != str(account_id):
            continue
        try:
            out.append({"rating_key": int(it["ratingKey"]), "viewed_at": int(it["viewedAt"])})
        except (KeyError, TypeError, ValueError):
            continue
    return out


def library_track_state(keys: Iterable[int]) -> Dict[int, Dict[str, Any]]:
    """Current rating/skip/view counts and genres for tracks (library cache)."""
    keys = [int(k) for k in keys]
    if not keys:
        return {}
    conn = library_db.get_connection()
    try:
        marks = ",".join("?" for _ in keys)
        rows = conn.execute(
            f"SELECT rating_key, user_rating, skip_count, last_skipped_at, view_count, genres FROM tracks WHERE rating_key IN ({marks})",
            keys).fetchall()
    finally:
        conn.close()
    return {int(r["rating_key"]): {"rating": float(r["user_rating"] or 0), "skip_count": int(r["skip_count"] or 0),
                                   "last_skipped_at": int(r["last_skipped_at"] or 0), "view_count": int(r["view_count"] or 0),
                                   "genres": [g.lower() for g in library_db.parse_tag_list(r["genres"])][:3]} for r in rows}


def baseline_for(keys: Iterable[int]) -> Dict[str, List[float]]:
    """Snapshot taken at push time: {key: [rating, skip_count, view_count]}."""
    return {str(k): [v["rating"], v["skip_count"], v["view_count"]] for k, v in library_track_state(keys).items()}


# ---------------------------------------------------------------- scoring

def score_push(entry: Dict[str, Any], plays: List[Dict[str, int]], state_now: Dict[int, Dict[str, Any]]) -> Dict[str, Any]:
    keys = [int(k) for k in entry.get("track_keys") or []]
    push_ts = _iso_to_epoch(entry["timestamp"])
    baseline = entry.get("baseline") or {}
    played = {int(p["rating_key"]) for p in plays if int(p["viewed_at"]) >= push_ts}
    skipped = set()
    for k in keys:
        now_s, base = state_now.get(k), baseline.get(str(k))
        if now_s and base and (now_s["skip_count"] > base[1] or now_s["last_skipped_at"] >= push_ts):
            skipped.add(k)
    reached = [i for i, k in enumerate(keys) if k in played or k in skipped]
    if not reached or reached[-1] + 1 < MIN_EXPOSED:
        return {"status": "insufficient_exposure", "exposed": 0, "signals": {}}
    exposed = keys[: reached[-1] + 1]
    signals: Dict[str, int] = {}
    for k in exposed:
        now_s, base = state_now.get(k, {}), baseline.get(str(k)) or [0, 0, 0]
        rated_up = bool(now_s) and now_s["rating"] >= RATED_UP_AT and now_s["rating"] > float(base[0])
        if rated_up:
            signals[str(k)] = 2
        elif k in skipped:
            signals[str(k)] = -1
        elif k in played:
            signals[str(k)] = 1
        else:
            signals[str(k)] = 0
    return {"status": "scored", "exposed": len(exposed), "signals": signals}


def aggregate(entry: Dict[str, Any], result: Dict[str, Any], state_now: Dict[int, Dict[str, Any]], now: Optional[float] = None) -> None:
    """Fold one scored mix into pulse_outcomes.json (atomic write)."""
    if result.get("status") != "scored":
        return
    now = now or time.time()
    when = datetime.fromtimestamp(_iso_to_epoch(entry["timestamp"]))
    daypart = str((entry.get("pulse_context") or {}).get("daypart") or "morning")
    wk = weekday_group(when)
    data = load_outcomes()
    b = data["buckets"]
    sigs = result["signals"]
    _add(b, f"arch|{entry.get('archetype', '')}|{daypart}|{wk}", float(sum(sigs.values())), float(len(sigs)), now)
    method_id = str((entry.get("pulse_context") or {}).get("pulse_method") or "")
    if method_id:
        _add(b, f"method|{method_id}|{daypart}", float(sum(sigs.values())), float(len(sigs)), now)
    baseline = entry.get("baseline") or {}
    for k, s in sigs.items():
        info = state_now.get(int(k), {})
        for g in info.get("genres", []):
            _add(b, f"genre|{daypart}|{wk}|{g}", float(s), 1.0, now)
        if (baseline.get(k) or [0, 0, 1])[2] == 0:  # was unplayed when pushed
            _add(b, f"novel|{daypart}|{wk}", float(s), 1.0, now)
    save_outcomes(data)


# ---------------------------------------------------------------- using what was learned

def load_feedback(daypart: str, when: datetime, archetype: Optional[str] = None, now: Optional[float] = None) -> Dict[str, Any]:
    """{archetype, genres, unplayed_bias, notes} for this daypart/weekday group (all gentle)."""
    now = now or time.time()
    wk = weekday_group(when)
    buckets = load_outcomes()["buckets"]
    genres = {k.split("|", 3)[3]: round(_score(v, now), 2) for k, v in buckets.items()
              if k.startswith(f"genre|{daypart}|{wk}|")}
    novel = _score(buckets.get(f"novel|{daypart}|{wk}"), now)
    notes = []
    label = f"{wk.capitalize()} {daypart}s"
    for g, sc in sorted(genres.items(), key=lambda kv: kv[1]):
        if sc <= NEGATIVE_GENRE:
            notes.append(f"Learned: {label} skip {g} ({sc:+.1f})")
    return {
        "archetype": round(_score(buckets.get(f"arch|{archetype}|{daypart}|{wk}"), now), 2) if archetype else 0.0,
        "genres": genres,
        "unplayed_bias": max(-MAX_NUDGE, min(MAX_NUDGE, novel * 0.05)),
        "downweight_genres": [g for g, sc in genres.items() if sc <= NEGATIVE_GENRE],
        "notes": notes,
    }


def nudge(score: float) -> float:
    """Learned score (-1..2) -> multiplicative nudge, at most +/-10%."""
    return max(-MAX_NUDGE, min(MAX_NUDGE, score * MAX_NUDGE))


def choose_archetype(base: Any, alternates: List[Any], daypart: str, when: datetime, now: Optional[float] = None) -> Any:
    """Classifier pick scored 1.0, same-category alternates 0.95; learned nudges (+/-10%) decide.
    With no learned data for `base`, the classifier's choice always wins so untested archetypes are heard."""
    now = now or time.time()
    buckets = load_outcomes()["buckets"]
    wk = weekday_group(when)
    base_bucket = buckets.get(f"arch|{base.name}|{daypart}|{wk}")
    if not base_bucket or float(base_bucket.get("weight", 0.0) or 0.0) <= 0.0:
        return base

    def total(a: Any, prior: float) -> float:
        return prior * (1.0 + nudge(_score(buckets.get(f"arch|{a.name}|{daypart}|{wk}"), now)))

    best, best_score = base, total(base, 1.0)
    for alt in alternates:
        s = total(alt, 0.95)
        if s > best_score:
            best, best_score = alt, s
    return best


def get_outcome_nudges(now: Optional[float] = None) -> Tuple[Dict[int, float], Dict[str, float]]:
    """Returns ({track_id: nudge}, {artist_norm: nudge}) with 60-day decay and [-1.0, 1.0] cap."""
    now_ts = now or time.time()
    data = load_outcomes()
    buckets = data.get("buckets", {})
    track_nudges: Dict[int, float] = {}
    artist_nudges: Dict[str, float] = {}

    for k, v in buckets.items():
        if k.startswith("track|"):
            parts = k.split("|", 1)
            if len(parts) == 2 and parts[1].isdigit():
                tid = int(parts[1])
                sc = _score(v, now_ts, half_life_days=60.0)
                track_nudges[tid] = round(max(-1.0, min(1.0, sc)), 3)
        elif k.startswith("artist|"):
            parts = k.split("|", 1)
            if len(parts) == 2:
                art = parts[1]
                sc = _score(v, now_ts, half_life_days=60.0)
                artist_nudges[art] = round(max(-1.0, min(1.0, sc)), 3)

    return track_nudges, artist_nudges


def score_cadence_pushes(
    db_path: Optional[str] = None,
    now: Optional[float] = None,
) -> int:
    """Scores any Cadence push (Daily, Fit, manual) via cadence_pushes and play_events.
    Attributing only plays inside the playlist's live window.
    Adds capped per-track and per-artist nudges with 60-day decay.
    """
    import sqlite3
    import library_db
    from config import get_active_db_path

    path = db_path or get_active_db_path()
    if not path or not os.path.exists(path):
        return 0

    now_ts = now or time.time()
    conn = sqlite3.connect(path, timeout=10.0)
    conn.row_factory = sqlite3.Row

    try:
        t_check = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='cadence_pushes';"
        ).fetchone()
        if not t_check:
            return 0

        cur = conn.execute(
            "SELECT DISTINCT origin, playlist_title, pushed_at, active_until "
            "FROM cadence_pushes WHERE (active_until <= ? OR ? - pushed_at >= ?) "
            "AND pushed_at >= ? ORDER BY pushed_at ASC;",
            (int(now_ts), int(now_ts), EVAL_DELAY_S, int(now_ts - 60 * 86400)),
        )
        pushes = cur.fetchall()
        if not pushes:
            return 0

        data = load_outcomes()
        scored_set = set(data.get("scored_pushes", []))
        buckets = data.get("buckets", {})
        done = 0

        for p in pushes:
            push_key = f"{p['origin']}|{p['playlist_title']}|{p['pushed_at']}"
            if push_key in scored_set:
                continue

            p_start = int(p["pushed_at"])
            p_end = int(p["active_until"])

            cur_t = conn.execute(
                "SELECT track_id FROM cadence_pushes WHERE playlist_title = ? AND pushed_at = ?;",
                (p["playlist_title"], p_start),
            )
            t_rows = cur_t.fetchall()
            track_ids = [int(r["track_id"]) for r in t_rows if r["track_id"] is not None]
            if not track_ids:
                scored_set.add(push_key)
                continue

            marks = ",".join("?" for _ in track_ids)
            played_keys = set()
            cur_plays = conn.execute(
                f"SELECT track_id FROM play_events WHERE track_id IN ({marks}) AND played_at >= ? AND played_at <= ?;",
                track_ids + [p_start, p_end],
            )
            for pr in cur_plays.fetchall():
                played_keys.add(int(pr["track_id"]))

            cur_meta = conn.execute(
                f"SELECT rating_key, artist, skip_count, last_skipped_at, user_rating FROM tracks WHERE rating_key IN ({marks});",
                track_ids,
            )
            meta_map = {int(r["rating_key"]): r for r in cur_meta.fetchall()}

            for tid in track_ids:
                meta = meta_map.get(tid)
                if not meta:
                    continue

                ur = float(meta["user_rating"] or 0)
                l_skip = int(meta["last_skipped_at"] or 0)
                art = str(meta["artist"] or "").strip()
                art_norm = library_db.normalize_artist_name(art) or art.lower()

                sig = 0
                if p_start <= l_skip <= p_end:
                    sig = -1
                elif ur >= RATED_UP_AT:
                    sig = 2
                elif tid in played_keys:
                    sig = 1

                if sig != 0:
                    _add(buckets, f"track|{tid}", float(sig), 1.0, now_ts, half_life_days=60.0)
                    if art_norm:
                        _add(buckets, f"artist|{art_norm}", float(sig), 1.0, now_ts, half_life_days=60.0)

            scored_set.add(push_key)
            done += 1

        if done > 0:
            data["scored_pushes"] = list(scored_set)
            save_outcomes(data)

        return done
    except Exception as exc:
        logger.debug("Error scoring cadence pushes: %s", exc)
        return 0
    finally:
        conn.close()


# ---------------------------------------------------------------- scheduler hook

def run_due_outcomes(
    now: Optional[float] = None,
    history_fn: Callable[[float], List[Dict[str, int]]] = fetch_plex_history,
    state_fn: Callable[[Iterable[int]], Dict[int, Dict[str, Any]]] = library_track_state,
) -> int:
    """Scores pushes 24h-7d old that have no outcome yet. Returns how many were evaluated."""
    from pulse.history import load_daily_pulse_entries, save_daily_pulse_entries
    now = now or time.time()
    score_cadence_pushes(now=now)
    entries = load_daily_pulse_entries()
    done = 0
    for e in entries:
        if e.get("outcome") or not e.get("track_keys") or not e.get("timestamp"):
            continue
        age = now - _iso_to_epoch(e["timestamp"])
        if age < EVAL_DELAY_S or age > EVAL_MAX_AGE_S:
            continue
        try:
            plays = history_fn(_iso_to_epoch(e["timestamp"]))
            state_now = state_fn(e["track_keys"])
            result = score_push(e, plays, state_now)
            aggregate(e, result, state_now, now)
            e["outcome"] = {"status": result["status"], "exposed": result["exposed"], "evaluated_at": int(now)}
            done += 1
        except Exception as exc:  # noqa: BLE001 - never break the scheduler; retry next tick
            logger.debug("outcome scoring failed for %s: %s", e.get("id"), exc)
    if done:
        save_daily_pulse_entries(entries)
    return done


def get_method_scores(
    method_ids: Sequence[str],
    daypart: Optional[str] = None,
    now: Optional[float] = None,
) -> Dict[str, float]:
    """Returns decayed learned score per curation method id (daypart-specific when present, else all-daypart average)."""
    return method_rotation.get_method_scores(
        method_ids, daypart=daypart, now=now, outcomes_file=Path(OUTCOMES_FILE)
    )


def pick_weighted_method(
    candidates: Sequence[str],
    recent: Sequence[str],
    daypart: Optional[str] = None,
    now: Optional[float] = None,
) -> Tuple[str, Dict[str, float], str]:
    """Selects next method weighted by learned outcome scores, never repeating back-to-back."""
    return method_rotation.pick_weighted_method(
        candidates, recent, daypart=daypart, now=now, outcomes_file=Path(OUTCOMES_FILE)
    )
