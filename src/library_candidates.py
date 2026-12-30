"""Candidate pool query for playlist curation.

Split out of library_db.py; everything is re-exported from library_db (import library_db, not library_candidates, to avoid the cycle).
Helpers are called as `lb.<name>` so patches on `library_db.<name>` keep working.
"""
from config import DB_PATH, EXCLUDE_LIVE, EXCLUDE_HOLIDAY, EXCLUDE_SKITS, EXCLUDED_GENRES, MIN_RATING
import random

import library_db as lb
from dj import track_filters

_SELECT_COLS = (
    "rating_key, title, artist, album, year, duration_ms, "
    "genres, moods, styles, user_rating, view_count, has_sonic, "
    "original_year, loudness_lufs, lra_lu, skip_count, "
    "acoustic_energy_score, affinity_score, deep_cut_score, "
    "organic_plays, artist_popularity, has_synced_lyrics, "
    "release_format, album_critic_rating, "
    "bpm, camelot_key, bpm_source, danceability, bpm_checked_at"
)


def query_candidate_pool(
    keywords=None,
    moods=None,
    genres=None,
    styles=None,
    energy_min=None,
    energy_max=None,
    era_range=None,
    exclude_live=None,
    exclude_holiday=None,
    exclude_skits=None,
    min_rating=None,
    pool_limit=800,
    max_per_artist_in_pool=1,
    curation_mode="balanced",
    deep_cuts_requested=False,
    exclude_keys=None,
    exclude_signatures=None,
    exclude_artists=None,
    boost_terms=None,
    tier_weights=None,
    downweight_genres=None,
    seed_artists=None,
    db_path=DB_PATH
):
    """
    Extracts a high-relevance, stratified 4-tier candidate pool of owned tracks from SQLite.
    Enforces:
      - Option A: Hard pre-filtering of excluded rating_keys, canonical (artist::title) signatures,
        and cooldown artists BEFORE tracks can occupy candidate slots.
      - Option B & E: Stratified 4-tier sampling (Favorites, Mid-Catalog, Forgotten Gems, Unplayed)
        with randomized ordering per tier and proportional slot allocation based on curation_mode.
    """
    lb.init_db(db_path)
    conn = lb.get_connection(db_path)

    ex_live = EXCLUDE_LIVE if exclude_live is None else exclude_live
    ex_holiday = EXCLUDE_HOLIDAY if exclude_holiday is None else exclude_holiday
    ex_skits = EXCLUDE_SKITS if exclude_skits is None else exclude_skits
    rating_thresh = MIN_RATING if min_rating is None else min_rating

    where_clauses = ["1=1"]
    params = {}

    if ex_live:
        where_clauses.append("is_live = 0")
    if ex_holiday:
        where_clauses.append("is_holiday = 0")
    if ex_skits:
        where_clauses.append("duration_ms >= 45000")

    # Hard Quality Floor: Strictly disallow any track rated under 3 stars (< 6.0 in Plex 10-point scale).
    # Unrated tracks (user_rating == 0) are allowed.
    where_clauses.append("(user_rating = 0 OR user_rating >= 6.0)")

    # Quarantine Exclusion: Exclude heavily skipped tracks (3+ skips where skips exceed plays and skipped in last 90 days)
    where_clauses.append("NOT (skip_count >= 3 AND skip_count > (view_count * 1.5) AND (strftime('%s','now') - last_skipped_at) < 7776000)")

    if rating_thresh > 0:
        where_clauses.append("(user_rating >= :min_rating OR user_rating = 0)")
        params["min_rating"] = max(6.0, float(rating_thresh))

    # Tag search expressions - Separate hard Genre/Style boundary from atmospheric Mood boundary
    genre_conditions = []
    if genres:
        for idx, g in enumerate(genres):
            k = f"g_{idx}"
            genre_conditions.append(f"(genres LIKE :{k} OR styles LIKE :{k})")
            params[k] = f"%{g}%"
    if styles:
        for idx, s in enumerate(styles):
            k = f"st_{idx}"
            genre_conditions.append(f"(styles LIKE :{k} OR genres LIKE :{k})")
            params[k] = f"%{s}%"

    mood_conditions = []
    if moods:
        for idx, m in enumerate(moods):
            k = f"m_{idx}"
            mood_conditions.append(f"moods LIKE :{k}")
            params[k] = f"%{m}%"

    # 1. Enforce Genre/Style boundary as hard base filter
    if genre_conditions:
        where_clauses.append(f"({' OR '.join(genre_conditions)})")

    # 2. Intersect with atmospheric mood filter ONLY if sufficient artist diversity exists (>= 12 distinct artists).
    # If distinct artists < 12, intersecting moods will decimate artist variety and shrink the candidate pool to a handful of tracks.
    # In that case, we keep the broader genre filter and let moods act as a soft scoring/ordering preference rather than a hard exclusion.
    mood_filter_applied = False
    if mood_conditions:
        m_clause = f"({' OR '.join(mood_conditions)})"
        if not genre_conditions:
            where_clauses.append(m_clause)
            mood_filter_applied = True
        else:
            test_where = list(where_clauses) + [m_clause]
            test_sql = f"SELECT COUNT(*), COUNT(DISTINCT artist) FROM tracks WHERE {' AND '.join(test_where)}"
            try:
                row_test = conn.execute(test_sql, params).fetchone()
                m_count, m_artists = row_test[0], row_test[1]
                if m_count >= 50 and m_artists >= 12:
                    where_clauses.append(m_clause)
                    mood_filter_applied = True
            except Exception:
                pass

    if energy_min is not None:
        where_clauses.append("acoustic_energy_score >= :energy_min")
        params["energy_min"] = float(energy_min)
    if energy_max is not None:
        where_clauses.append("acoustic_energy_score <= :energy_max")
        params["energy_max"] = float(energy_max)

    if era_range:
        where_clauses.append("((original_year BETWEEN :era_start AND :era_end) OR (year BETWEEN :era_start AND :era_end))")
        params["era_start"] = int(era_range[0])
        params["era_end"] = int(era_range[1])

    # Defensive check: probe if base_where leaves enough tracks in the library
    probe_sql = f"SELECT COUNT(*) FROM tracks WHERE {' AND '.join(where_clauses)}"
    probe_count = 0
    try:
        probe_count = conn.execute(probe_sql, params).fetchone()[0]
    except Exception:
        probe_count = 100

    # If energy or era constraints made the pool too narrow (< 40 tracks), relax energy & era to protect volume
    if probe_count < 40 and (energy_min is not None or energy_max is not None or era_range is not None):
        where_clauses_relaxed = [
            w for w in where_clauses
            if "acoustic_energy_score" not in w and "BETWEEN :era_start" not in w
        ]
        base_where = " AND ".join(where_clauses_relaxed)
    else:
        base_where = " AND ".join(where_clauses)

    # Hard exclusion sets (Option A & D)
    blocked_keys = set(int(k) for k in (exclude_keys or []) if str(k).isdigit())
    blocked_sigs = set(exclude_signatures or [])
    blocked_artists = set(lb.normalize_artist_name(a) for a in (exclude_artists or []) if a)
    seed_norm_set = {lb.normalize_artist_name(a) for a in (seed_artists or []) if a and str(a).strip()}
    bypass_artists = {
        lb.normalize_artist_name(a)
        for a in str(lb.get_config("COOLDOWN_BYPASS_ARTISTS", "") or "").split(",")
        if a.strip()
    } | seed_norm_set
    seed_pool_cap = max(max_per_artist_in_pool, min(14, max(8, pool_limit // 100)))

    def _is_seed_artist_name(artist_val) -> bool:
        if not seed_norm_set:
            return False
        if lb.normalize_artist_name(artist_val) in seed_norm_set:
            return True
        return any(lb.normalize_artist_name(st) in seed_norm_set for st in lb.extract_artist_stems(artist_val or ""))

    heavy_genres = [str(g).lower() for g in (downweight_genres or []) if g]
    soft_cap = {"on": True, "n": 0}
    candidates = []
    seen_keys = set()
    seen_signatures = set()
    artist_counts = {}

    def try_add_track(row_dict, allow_cooldown_artist=False):
        rk = int(row_dict["rating_key"])
        if rk in seen_keys or rk in blocked_keys:
            return False

        # Hard Quality Floor: Any song rated under 3 stars is strictly disallowed
        rating = float(row_dict.get("user_rating") or 0.0)
        if 0 < rating < 6.0:
            return False

        sig = lb.canonical_track_signature(row_dict.get("artist"), row_dict.get("title"))
        if sig in seen_signatures or sig in blocked_sigs:
            return False

        artist_norm = lb.normalize_artist_name(row_dict.get("artist"))
        if not (allow_cooldown_artist or artist_norm in bypass_artists) and artist_norm in blocked_artists:
            return False

        # Excluded genres check (both genres and styles)
        excluded_genres_list = [g.strip().lower() for g in lb.get_config("EXCLUDED_GENRES", "").split(",") if g.strip()] or EXCLUDED_GENRES
        allow_instr = (
            str(lb.get_config("CURATION_METHOD", "") or "").strip().lower() == "flow_instrumental"
            or any("instrumental" in str(t).lower() for t in (list(keywords or ()) + list(genres or ()) + list(styles or ())))
        )
        if track_filters.is_instrumental_excluded(row_dict, excluded_genres=excluded_genres_list, allow_instrumental=allow_instr):
            return False
        if excluded_genres_list:
            g_list = [g.lower() for g in (lb.parse_tag_list(row_dict.get("genres")) + lb.parse_tag_list(row_dict.get("styles")))]
            if any(any(ex_g in g for ex_g in excluded_genres_list) for g in g_list):
                return False

        artist_limit = seed_pool_cap if _is_seed_artist_name(row_dict.get("artist")) else max_per_artist_in_pool
        if artist_counts.get(artist_norm, 0) >= artist_limit:
            return False

        # Soft variety cap: over-represented genres from recent days take at most 20% of the pool
        # (lifted for the final backfill so a small library still fills up).
        if soft_cap["on"] and heavy_genres:
            tags = " ".join(lb.parse_tag_list(row_dict.get("genres"))).lower()
            if any(g in tags for g in heavy_genres):
                if soft_cap["n"] >= int(pool_limit * 0.20):
                    return False
                soft_cap["n"] += 1

        seen_keys.add(rk)
        seen_signatures.add(sig)
        artist_counts[artist_norm] = artist_counts.get(artist_norm, 0) + 1
        candidates.append(row_dict)
        return True

    # 0a. Explicit prompt-named artist seeding: always offer representative tracks first
    if seed_artists:
        for sa in seed_artists:
            sa_clean = str(sa or "").strip()
            if not sa_clean:
                continue
            sa_params = dict(params)
            sa_params["sa_pat"] = f"%{sa_clean.lower()}%"
            sa_params["sa_limit"] = seed_pool_cap * 3
            try:
                rows = conn.execute(
                    f"""SELECT {_SELECT_COLS}
                        FROM tracks WHERE {base_where} AND LOWER(artist) LIKE :sa_pat
                        ORDER BY user_rating DESC, organic_plays DESC, RANDOM() LIMIT :sa_limit;""",
                    sa_params,
                ).fetchall()
                for r in rows:
                    rd = dict(r)
                    if _is_seed_artist_name(rd.get("artist")):
                        try_add_track(rd, allow_cooldown_artist=True)
            except Exception:
                pass

    # 0. Soft boost pass: season/weather styles and recent-listening tags get at most 20% of the pool,
    # so a hint can never turn into a hard genre filter.
    if boost_terms:
        b_params = dict(params)
        b_or = []
        for idx, term in enumerate(list(boost_terms)[:12]):
            b_params[f"bt_{idx}"] = f"%{term}%"
            b_or.append(f"(genres LIKE :bt_{idx} OR styles LIKE :bt_{idx})")
        boost_cap = max(20, int(pool_limit * 0.20))
        b_params["b_limit"] = boost_cap * 3
        try:
            rows = conn.execute(
                f"""SELECT {_SELECT_COLS}
                    FROM tracks WHERE {base_where} AND ({' OR '.join(b_or)})
                    ORDER BY RANDOM() LIMIT :b_limit;""",
                b_params,
            ).fetchall()
            for r in rows:
                if len(candidates) >= boost_cap:
                    break
                try_add_track(dict(r))
        except Exception:
            pass

    # 1. Primary Targeted Pass: Era & Direct Tag Matching (Genres, Moods, Styles)
    # Allows up to 75% of pool to be populated from precise musical taxonomy and release decade
    if era_range is None and keywords:
        era_range = lb.parse_era_from_keywords(keywords)
    tag_clean_words = [w for w in (keywords or []) if w.lower() not in lb.FITNESS_EXCLUSION_WORDS and len(w) > 2]
    # Filter out pure decade words from general genre matching so decade only constrains release year
    pure_decade_words = {"80s", "90s", "70s", "60s", "50s", "00s", "10s", "20s", "eighties", "nineties", "seventies", "sixties", "fifties"}
    genre_match_words = [w for w in tag_clean_words if w.lower() not in pure_decade_words]

    if era_range or genre_match_words:
        targeted_conds = []
        p_targeted = dict(params)
        if era_range:
            p_targeted["era_start"] = era_range[0]
            p_targeted["era_end"] = era_range[1]
            targeted_conds.append("((original_year BETWEEN :era_start AND :era_end) OR (year BETWEEN :era_start AND :era_end))")

        if genre_match_words:
            t_or = []
            for idx, gw in enumerate(genre_match_words[:16]):
                pk = f"tgt_kw_{idx}"
                p_targeted[pk] = f"%{gw}%"
                t_or.append(f"(genres LIKE :{pk} OR styles LIKE :{pk} OR moods LIKE :{pk})")
            if t_or:
                targeted_conds.append(f"({' OR '.join(t_or)})")

        targeted_cap = max(100, int(pool_limit * 0.75))
        targeted_where = f"{base_where} AND {' AND '.join(targeted_conds)}"
        targeted_sql = f"""
            SELECT {_SELECT_COLS}
            FROM tracks
            WHERE {targeted_where}
            ORDER BY RANDOM()
            LIMIT :t_limit;
        """
        p_targeted["t_limit"] = targeted_cap * 3
        try:
            rows = conn.execute(targeted_sql, p_targeted).fetchall()
            for r in rows:
                if len(candidates) >= targeted_cap:
                    break
                try_add_track(dict(r))
        except Exception:
            pass

    # 2. Keyword search via FTS5 if valid musical keywords provided (fills remaining targeted slots)
    if keywords and len(candidates) < pool_limit:
        clean_words = [w for w in keywords if w.lower() not in lb.FITNESS_EXCLUSION_WORDS and len(w) > 2]
        if clean_words:
            clean_kw = " OR ".join('"' + w.replace('"', '""') + '"' for w in clean_words)
            fts_cap = max(80, int(pool_limit * 0.75))
            fts_sql = f"""
                SELECT {_SELECT_COLS}
                FROM tracks
                WHERE rating_key IN (SELECT rating_key FROM tracks_fts WHERE tracks_fts MATCH :query)
                  AND {base_where}
                ORDER BY RANDOM()
                LIMIT :limit;
            """
            p = dict(params)
            p["query"] = clean_kw
            p["limit"] = fts_cap * 3
            try:
                rows = conn.execute(fts_sql, p).fetchall()
                for r in rows:
                    if len(candidates) >= fts_cap:
                        break
                    try_add_track(dict(r))
            except Exception:
                pass

    # 3. Stratified 4-Tier Allocation (Options B & E)
    remaining_slots = max(0, pool_limit - len(candidates))
    mode_key = (curation_mode or "balanced").lower()
    if deep_cuts_requested:
        # Boost Tier 3 (Forgotten Gems) & Tier 4 (Deep Discovery / Unplayed) to 65% of pool
        weights = [0.10, 0.25, 0.35, 0.30]
    else:
        weights = tier_weights or lb.CURATION_TIER_WEIGHTS.get(mode_key, lb.CURATION_TIER_WEIGHTS["balanced"])

    tier_defs = [
        # Tier 1: Favorites & High Rotation (Skip-penalized)
        ("(((organic_plays >= 5 AND (user_rating = 0 OR user_rating >= 6.0)) OR user_rating >= 8.0) AND (skip_count <= 2 OR organic_plays > skip_count * 2))", int(remaining_slots * weights[0])),
        # Tier 2: Mid-Catalog (Excluding tracks where skips exceed plays)
        ("(organic_plays BETWEEN 2 AND 4 AND user_rating < 8.0 AND skip_count <= organic_plays)", int(remaining_slots * weights[1])),
        # Tier 3: Forgotten Gems
        ("(organic_plays = 1 AND user_rating < 8.0 AND skip_count <= 1)", int(remaining_slots * weights[2])),
        # Tier 4: Deep Discovery / Unplayed (0 plays and 0 skips)
        ("(organic_plays = 0 AND user_rating < 8.0 AND skip_count = 0)", int(remaining_slots * weights[3])),
    ]

    for tier_idx, (tier_cond, tier_quota) in enumerate(tier_defs):
        if tier_quota <= 0 or len(candidates) >= pool_limit:
            continue
        target_len = min(pool_limit, len(candidates) + tier_quota)
        if tier_idx == 0:
            qual_target = min(target_len, len(candidates) + min(tier_quota, max(20, int(tier_quota * 0.35))))
            qual_sql = f"""
                SELECT {_SELECT_COLS}
                FROM tracks
                WHERE {base_where} AND {tier_cond}
                ORDER BY COALESCE(user_rating, 0) DESC,
                         CASE WHEN COALESCE(lra_lu, 0) >= 6.0 THEN 1 ELSE 0 END DESC,
                         RANDOM()
                LIMIT :qual_limit;
            """
            qp = dict(params)
            qp["qual_limit"] = max((qual_target - len(candidates)) * 3, 60)
            for r in conn.execute(qual_sql, qp).fetchall():
                if len(candidates) >= qual_target:
                    break
                try_add_track(dict(r))
        if len(candidates) >= target_len:
            continue
        tier_sql = f"""
            SELECT {_SELECT_COLS}
            FROM tracks
            WHERE {base_where} AND {tier_cond}
            ORDER BY RANDOM()
            LIMIT :tier_limit;
        """
        p = dict(params)
        p["tier_limit"] = max(tier_quota * 4, 200)
        rows = conn.execute(tier_sql, p).fetchall()
        for r in rows:
            if len(candidates) >= target_len:
                break
            try_add_track(dict(r))

    soft_cap["on"] = False
    # 3. Backfill pass: if strict tier/artist filters left the pool under target size,
    # fill remaining slots from any tier in random order.
    if len(candidates) < pool_limit:
        backfill_sql = f"""
            SELECT {_SELECT_COLS}
            FROM tracks
            WHERE {base_where}
            ORDER BY RANDOM()
            LIMIT :bf_limit;
        """
        p = dict(params)
        p["bf_limit"] = (pool_limit - len(candidates)) * 3
        rows = conn.execute(backfill_sql, p).fetchall()
        for r in rows:
            if len(candidates) >= pool_limit:
                break
            try_add_track(dict(r))

        # If library is very small or heavily constrained, relax artist cooldown
        if len(candidates) < min(pool_limit, 40):
            for r in rows:
                if len(candidates) >= pool_limit:
                    break
                try_add_track(dict(r), allow_cooldown_artist=True)

        # Relaxation ladder: only activate in large libraries (>= 200 tracks) where specific
        # genre/era filters narrowed candidates below 40 due to strict max_per_artist_in_pool.
        # Uses try_add_track (with allow_cooldown_artist=True and increased quota) so that quality,
        # duplicate title signatures, and excluded genres are strictly honored.
        if len(candidates) < min(pool_limit, 40):
            try:
                total_lib_count = conn.execute("SELECT COUNT(*) FROM tracks").fetchone()[0]
            except Exception:
                total_lib_count = 0
            if total_lib_count >= 200:
                relaxed_artist_cap = max(max_per_artist_in_pool * 2, 4)
                for r in rows:
                    if len(candidates) >= min(pool_limit, 80):
                        break
                    row_dict = dict(r)
                    art_norm = lb.normalize_artist_name(row_dict["artist"])
                    if artist_counts.get(art_norm, 0) < relaxed_artist_cap:
                        # Temporarily decrement to allow try_add_track to pass its quota check
                        saved_c = artist_counts.get(art_norm, 0)
                        artist_counts[art_norm] = 0
                        added = try_add_track(row_dict, allow_cooldown_artist=True)
                        if added:
                            artist_counts[art_norm] = saved_c + 1
                        else:
                            artist_counts[art_norm] = saved_c

    conn.close()
    final_pool = candidates[:pool_limit]
    random.shuffle(final_pool)
    return final_pool
