"""src/popularity.py
Echo-resistant track familiarity and artist popularity scoring.

Implements pure functions and materialization routines for:
1. Play weights: origin (organic 1.0 vs cadence 0.25) x maturity (0.2 under 14d,
   linear ramp to 1.0 at 90d, flat after).
2. Track familiarity: log1p(sum(weights)).
3. Artist popularity: log1p(sum(weights)) x breadth factor (distinct tracks played).
4. Materialization of organic_plays, artist_popularity, and affinity_score onto tracks.
"""
from __future__ import annotations

import math
import time
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

# Constants
ORIGIN_WEIGHT_ORGANIC = 1.0
ORIGIN_WEIGHT_CADENCE = 0.25

MATURITY_DAYS_MIN = 14.0
MATURITY_DAYS_MAX = 90.0
MATURITY_WEIGHT_MIN = 0.2
MATURITY_WEIGHT_MAX = 1.0

# Breadth factor thresholds
BREADTH_TARGET_TRACKS = 3


def play_weight(origin: str, played_at: float, now: Optional[float] = None) -> float:
    """
    Computes play weight = origin x maturity.
    - Origin: organic 1.0, cadence 0.25.
    - Maturity: 0.2 under 14 days, linear ramp to 1.0 at 90 days, 1.0 flat after.
    Recent plays therefore count little until they prove durable.
    """
    now_ts = time.time() if now is None else float(now)
    origin_w = ORIGIN_WEIGHT_CADENCE if str(origin).strip().lower() == "cadence" else ORIGIN_WEIGHT_ORGANIC

    age_days = max(0.0, (now_ts - float(played_at)) / 86400.0)
    if age_days <= MATURITY_DAYS_MIN:
        maturity = MATURITY_WEIGHT_MIN
    elif age_days >= MATURITY_DAYS_MAX:
        maturity = MATURITY_WEIGHT_MAX
    else:
        ramp = (age_days - MATURITY_DAYS_MIN) / (MATURITY_DAYS_MAX - MATURITY_DAYS_MIN)
        maturity = MATURITY_WEIGHT_MIN + ramp * (MATURITY_WEIGHT_MAX - MATURITY_WEIGHT_MIN)

    return origin_w * maturity


def breadth_factor(distinct_tracks: int) -> float:
    """
    Breadth factor for artist popularity:
    - 0 tracks: 0.0
    - 1 track (looped single): 0.50
    - 2 tracks: 0.75
    - 3+ tracks: 1.0
    Ensures a single looped track does not inflate an artist to 'popular'.
    """
    d = max(0, int(distinct_tracks or 0))
    if d <= 0:
        return 0.0
    if d == 1:
        return 0.5
    if d == 2:
        return 0.75
    return 1.0


def track_familiarity(weights: Iterable[float]) -> float:
    """Track familiarity = log1p(sum(weights))."""
    return round(math.log1p(max(0.0, sum(weights))), 4)


def artist_popularity(weights: Iterable[float], distinct_tracks: int) -> float:
    """Artist popularity = log1p(sum(weights)) x breadth factor (distinct tracks played)."""
    return round(math.log1p(max(0.0, sum(weights))) * breadth_factor(distinct_tracks), 4)


def compute_affinity_score(
    organic_plays: Any,
    user_rating: Any,
    skip_count: Any,
    last_skipped_at: Any = 0,
    now_epoch: Optional[float] = None,
    outcome_nudge: float = 0.0,
) -> float:
    """
    Effective Affinity Score combining positive engagement, Bayesian skip penalty,
    and outcome nudges from Cadence push feedback.
    Uses organic_plays instead of raw view_count to resist Cadence echo feedback.
    Skips count fully regardless of origin.
    """
    op = max(0, int(organic_plays or 0))
    sc = max(0, int(skip_count or 0))
    ur = float(user_rating or 0.0)

    # Positive signal from organic plays and user rating (5-star mapped to 0..5)
    pos_signal = math.log1p(op) + 0.8 * (ur / 2.0 if ur > 5.0 else ur)

    # Bayesian smoothed skip probability with prior alpha = 2.0
    p_skip = sc / (op + sc + 2.0)

    # Skip recency multiplier (half-life of 30 days = 2592000s)
    now = float(now_epoch if now_epoch is not None else time.time())
    last_skip = float(last_skipped_at or 0)
    if sc > 0 and last_skip > 0 and now > last_skip:
        days_since_skip = (now - last_skip) / 86400.0
        r_skip = 1.0 + 0.5 * math.exp(-days_since_skip / 43.28)
    else:
        r_skip = 1.0 if sc == 0 else 1.25

    affinity = pos_signal - 3.5 * (p_skip * r_skip) + float(outcome_nudge)
    return round(affinity, 3)


def materialize_popularity(db_path: Optional[str] = None, now: Optional[float] = None) -> Dict[str, int]:
    """
    Materializes organic_plays, artist_popularity, and affinity_score onto tracks table.
    - Organic plays = max(0, view_count - cadence_plays) + external_organic_plays.
    - Artist popularity = log1p(sum(artist_weights)) * breadth_factor.
    - Affinity score recomputed with organic_plays.
    """
    from config import DB_PATH
    import library_db as lb

    target_db = db_path or DB_PATH
    lb.init_db(target_db)
    conn = lb.get_connection(target_db)
    now_ts = time.time() if now is None else float(now)

    try:
        with conn:
            # 1. Fetch cadence plays and external organic plays per track from play_events
            # If play_events table does not exist or is empty, fallback cleanly
            table_check = conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table' AND name='play_events';"
            ).fetchone()

            cadence_map: Dict[int, int] = {}
            external_organic_map: Dict[int, int] = {}
            artist_events_map: Dict[str, List[Tuple[float, str, Optional[int]]]] = {}

            if table_check:
                # Count cadence plays per track
                for r in conn.execute(
                    "SELECT track_id, COUNT(*) as c FROM play_events WHERE track_id IS NOT NULL AND origin = 'cadence' GROUP BY track_id;"
                ).fetchall():
                    cadence_map[int(r["track_id"])] = int(r["c"])

                # Count external organic plays per track (non-plex sources like Last.fm scrobbles)
                for r in conn.execute(
                    "SELECT track_id, COUNT(*) as c FROM play_events WHERE track_id IS NOT NULL AND origin = 'organic' AND source != 'plex' GROUP BY track_id;"
                ).fetchall():
                    external_organic_map[int(r["track_id"])] = int(r["c"])

                # Gather all events by normalized artist for artist popularity
                for r in conn.execute(
                    "SELECT artist, played_at, origin, track_id FROM play_events WHERE artist IS NOT NULL AND artist != '';"
                ).fetchall():
                    art_key = lb.normalize_artist_name(r["artist"])
                    if art_key:
                        artist_events_map.setdefault(art_key, []).append(
                            (float(r["played_at"]), str(r["origin"]), r["track_id"])
                        )

            # 2. Fetch all tracks
            track_rows = conn.execute(
                "SELECT rating_key, artist, view_count, user_rating, skip_count, last_skipped_at FROM tracks;"
            ).fetchall()

            if not track_rows:
                return {"tracks_updated": 0, "artists_updated": 0}

            # Pre-compute artist distinct tracks and prior weights from catalog
            artist_tracks_in_lib: Dict[str, Set[int]] = {}
            artist_prior_weights: Dict[str, List[float]] = {}
            for trk in track_rows:
                rk = int(trk["rating_key"])
                art_norm = lb.normalize_artist_name(trk["artist"])
                if art_norm:
                    artist_tracks_in_lib.setdefault(art_norm, set()).add(rk)
                    vc = int(trk["view_count"] or 0)
                    c_plays = cadence_map.get(rk, 0)
                    prior_org = max(0, vc - c_plays)
                    if prior_org > 0:
                        # Prior plays have maturity 1.0, origin organic 1.0 -> weight 1.0
                        artist_prior_weights.setdefault(art_norm, []).extend([1.0] * prior_org)
                    if c_plays > 0:
                        # Prior cadence plays have origin weight 0.25, maturity 1.0 -> 0.25
                        artist_prior_weights.setdefault(art_norm, []).extend([0.25] * c_plays)

            # Compute artist popularity scores
            artist_pop_map: Dict[str, float] = {}
            for art_norm, rks in artist_tracks_in_lib.items():
                weights: List[float] = list(artist_prior_weights.get(art_norm, []))
                played_tids: Set[Any] = set()

                # Add events from ledger if present
                for played_at, origin, tid in artist_events_map.get(art_norm, []):
                    weights.append(play_weight(origin, played_at, now=now_ts))
                    if tid is not None:
                        played_tids.add(tid)
                    else:
                        played_tids.add(f"ext:{played_at}")

                # Distinct tracks played includes library tracks with organic plays > 0 plus external scrobbles
                distinct_count = max(len(played_tids), 1 if weights else 0)
                artist_pop_map[art_norm] = artist_popularity(weights, distinct_count)

            # 3. Update each track's organic_plays, artist_popularity, and affinity_score
            track_nudges: Dict[int, float] = {}
            artist_nudges: Dict[str, float] = {}
            try:
                from pulse import outcomes
                track_nudges, artist_nudges = outcomes.get_outcome_nudges(now=now_ts)
            except Exception:
                pass

            updates = []
            for trk in track_rows:
                rk = int(trk["rating_key"])
                vc = int(trk["view_count"] or 0)
                ur = float(trk["user_rating"] or 0.0)
                sc = int(trk["skip_count"] or 0)
                lsa = int(trk["last_skipped_at"] or 0)
                art_norm = lb.normalize_artist_name(trk["artist"])

                c_plays = cadence_map.get(rk, 0)
                ext_org = external_organic_map.get(rk, 0)
                organic_plays = max(0, vc - c_plays) + ext_org
                art_pop = artist_pop_map.get(art_norm, 0.0)
                nudge_val = track_nudges.get(rk, 0.0) + 0.5 * artist_nudges.get(art_norm, 0.0)
                aff = compute_affinity_score(organic_plays, ur, sc, lsa, now_epoch=now_ts, outcome_nudge=nudge_val)

                updates.append((organic_plays, art_pop, aff, rk))

            conn.executemany(
                """
                UPDATE tracks
                SET organic_plays = ?,
                    artist_popularity = ?,
                    affinity_score = ?,
                    updated_at = CURRENT_TIMESTAMP
                WHERE rating_key = ?;
                """,
                updates,
            )

        return {"tracks_updated": len(updates), "artists_updated": len(artist_pop_map)}
    finally:
        conn.close()
