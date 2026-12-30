"""Recent-listening cues for the Daily Pulse prompt: local libraries first, decayed, rotated.

The old cue was Last.fm's raw 7-day artist chart, so one album played last Tuesday kept leading every mix until it aged
out. Here every play is scored with a time decay (half-life 2 days). Plays on the local servers (Plex history) count
fully; external scrobbles (Spotify / Apple Music via Last.fm) fill in at lower weight. Plays of tracks Cadence itself
queued are dropped (they would feed the cue back into the next mix), an artist needs at least two distinct tracks, and
artists used as a cue in the last mixes are down-weighted so the list rotates. The 7-day chart is only a fallback.
"""
import json
import logging
import os
import tempfile
import time
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence, Set, Tuple

import listenbrainz_client
from config import APP_SUPPORT_STATE_DIR

logger = logging.getLogger(__name__)

CUES_FILE = Path(APP_SUPPORT_STATE_DIR) / "listening_cues.json"
WINDOW_DAYS = 14
HALF_LIFE_DAYS = 14.0
EXTERNAL_WEIGHT = 1.0       # Plex and Last.fm organic plays count alike
MIN_TRACKS = 2
MIN_SCORE = 1.0
ROTATION_MIXES = 3          # cues used in the last N mixes are down-weighted
ROTATION_FACTOR = 0.5       # per recent use
KEEP_ENTRIES = 12

Play = Tuple[str, str, float, str]   # (artist, track id, epoch, source)


def _norm(name: str) -> str:
    return " ".join(str(name or "").lower().split())


def decay(age_s: float) -> float:
    """14-day flat window: durable organic plays retain full weight."""
    return 1.0 if 0 <= age_s <= (WINDOW_DAYS * 86400.0) else 0.0


def score_plays(plays: Iterable[Play], now: float, rotation: Optional[Dict[str, int]] = None) -> List[Tuple[str, float, int]]:
    """[(artist, score, distinct tracks)] best first. Organic plays count alike within 14-day flat window."""
    score: Dict[str, float] = defaultdict(float)
    tracks: Dict[str, Set[str]] = defaultdict(set)
    shown: Dict[str, str] = {}
    for artist, tid, ts, source in plays:
        key = _norm(artist)
        if not key or now - ts > WINDOW_DAYS * 86400 or now < ts:
            continue
        score[key] += decay(now - ts)
        tracks[key].add(tid)
        shown.setdefault(key, artist)
    out = []
    for key, s in score.items():
        if len(tracks[key]) < MIN_TRACKS or s < MIN_SCORE:
            continue
        s *= ROTATION_FACTOR ** (rotation or {}).get(key, 0)
        out.append((shown[key], s, len(tracks[key])))
    return sorted(out, key=lambda r: (-r[1], r[0].lower()))


# ---------------------------------------------------------------- sources (mockable)

def _cadence_keys() -> Set[int]:
    try:
        from dj.history import load_dj_history
        return {int(k) for k in load_dj_history(max_keys=2500).get("recent_keys", set())}
    except Exception:  # noqa: BLE001 - history is only used to drop feedback plays
        return set()


def local_plays(now: float, history_fn: Optional[Callable[[float], List[Dict[str, int]]]] = None,
                track_fn: Optional[Callable[[int], Optional[Dict[str, Any]]]] = None,
                skip_keys: Optional[Set[int]] = None) -> List[Play]:
    """Plex play history (verified feed in `pulse.outcomes`), minus tracks Cadence queued itself."""
    if history_fn is None:
        from pulse import outcomes
        history_fn = outcomes.fetch_plex_history
    if track_fn is None:
        import library_db
        track_fn = library_db.get_track_by_rating_key
    skip = _cadence_keys() if skip_keys is None else skip_keys
    out: List[Play] = []
    for p in history_fn(now - WINDOW_DAYS * 86400):
        rk = int(p["rating_key"])
        if rk in skip:
            continue
        row = track_fn(rk)
        if row and row.get("artist"):
            out.append((str(row["artist"]), f"rk:{rk}", float(p["viewed_at"]), "local"))
    return out


def external_plays(now: float, username: str = "") -> List[Play]:
    """Last.fm scrobbles from every client; covers listening outside the local servers."""
    import lastfm_client
    out: List[Play] = []
    for r in lastfm_client.get_user_recent_tracks(username=username or None, limit=200):
        if r.get("uts") and r.get("artist"):
            out.append((str(r["artist"]), f"{_norm(r['artist'])}|{_norm(r.get('title', ''))}", float(r["uts"]), "external"))
    return out


def listenbrainz_plays(username: str = "") -> List[Play]:
    """ListenBrainz listens from every client that scrobbles there (same shape as external_plays)."""
    out: List[Play] = []
    for r in listenbrainz_client.get_user_listens(username=username or None, count=100):
        if r.get("uts") and r.get("artist"):
            out.append((str(r["artist"]), f"{_norm(r['artist'])}|{_norm(r.get('title', ''))}", float(r["uts"]), "external"))
    return out


# ---------------------------------------------------------------- rotation state

def _load() -> List[Dict[str, Any]]:
    try:
        with open(CUES_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except (OSError, ValueError):
        return []


def _save(entries: List[Dict[str, Any]]) -> None:
    CUES_FILE.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(CUES_FILE.parent), prefix=".listening_cues.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(entries[-KEEP_ENTRIES:], f)
        os.replace(tmp, CUES_FILE)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def rotation_counts() -> Dict[str, int]:
    counts: Dict[str, int] = defaultdict(int)
    for e in _load()[-ROTATION_MIXES:]:
        for a in e.get("cues", []):
            counts[_norm(a)] += 1
    return dict(counts)


def record_cues(cues: Sequence[str], now: Optional[float] = None) -> None:
    if not cues:
        return
    entries = _load()
    entries.append({"ts": now or time.time(), "cues": list(cues)})
    _save(entries)


# ---------------------------------------------------------------- entry point

def chart_artists(cfg_fn: Callable[..., str], config_mod: Any) -> List[str]:
    """Fallback: the raw 7-day Last.fm / ListenBrainz charts (the previous behaviour)."""
    names: List[str] = []
    try:
        use_lastfm = str(cfg_fn("ENABLE_LASTFM", "false")).strip().lower() in ("true", "1", "yes")
        user = getattr(config_mod, "LASTFM_USERNAME", "") or cfg_fn("LASTFM_USERNAME", "")
        if use_lastfm and user:
            import lastfm_client
            names = [a.get("artist") for a in lastfm_client.get_user_top_artists(username=user, period="7day", limit=5) if a.get("artist")]
    except Exception:  # noqa: BLE001
        pass
    try:
        use_lb = str(cfg_fn("ENABLE_LISTENBRAINZ", "false")).strip().lower() in ("true", "1", "yes")
        lb_user = getattr(config_mod, "LISTENBRAINZ_USERNAME", "") or cfg_fn("LISTENBRAINZ_USERNAME", "")
        if use_lb and lb_user:
            import listenbrainz_client
            for a in listenbrainz_client.get_user_top_artists(username=lb_user, time_range="this_week", count=5):
                if a.get("artist") and a["artist"] not in names:
                    names.append(a["artist"])
    except Exception:  # noqa: BLE001
        pass
    return names


def ledger_plays(now: float) -> List[Play]:
    """Organic plays from play_events (Plex + Last.fm alike, Cadence origin excluded)."""
    try:
        import play_ledger
        rows = play_ledger.get_recent_organic_plays(now - WINDOW_DAYS * 86400)
        return [(str(r["artist"]), f"trk:{r['track_id'] or r['artist']}", float(r["played_at"]), str(r["source"])) for r in rows if r.get("artist")]
    except Exception:
        return []


def momentum_artists(cfg_fn: Callable[..., str], config_mod: Any, now: Optional[datetime] = None, n: int = 4,
                     plays: Optional[List[Play]] = None, record: bool = True) -> List[str]:
    """Up to `n` cue artists for the prompt. `plays` is injectable for tests; otherwise ledger organic plays."""
    ts = (now or datetime.now()).timestamp()
    if plays is None:
        plays = ledger_plays(ts)
        if not plays:
            try:
                plays += local_plays(ts)
            except Exception as e:  # noqa: BLE001 - an offline server must never block a mix
                logger.debug("Local listening cues unavailable: %s", e)
            try:
                if str(cfg_fn("ENABLE_LASTFM", "false")).strip().lower() in ("true", "1", "yes"):
                    plays += external_plays(ts, getattr(config_mod, "LASTFM_USERNAME", "") or cfg_fn("LASTFM_USERNAME", ""))
            except Exception as e:  # noqa: BLE001
                logger.debug("External listening cues unavailable: %s", e)
            try:
                if str(cfg_fn("ENABLE_LISTENBRAINZ", "false")).strip().lower() in ("true", "1", "yes"):
                    plays += listenbrainz_plays(getattr(config_mod, "LISTENBRAINZ_USERNAME", "") or cfg_fn("LISTENBRAINZ_USERNAME", ""))
            except Exception as e:  # noqa: BLE001
                logger.debug("ListenBrainz listening cues unavailable: %s", e)
    ranked = score_plays(plays, ts, rotation_counts())
    cues = [a for a, _, _ in ranked[:n]]
    if not cues:
        return chart_artists(cfg_fn, config_mod)[:n]
    if record:
        try:
            record_cues(cues, ts)
        except OSError:
            pass
    return cues
