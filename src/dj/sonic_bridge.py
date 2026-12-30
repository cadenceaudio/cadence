"""
src/dj/sonic_bridge.py
Native Plex Sonic Analysis waveform similarity expansion and transition bridging.
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional, Set, Tuple

import config
from config import PREFER_SONIC_ANALYSIS, AUDIOMUSE_ENABLED, PREFER_AUDIOMUSE
from dj import bridge_source, flow_order, tempo_flow
from dj.sonic_path_bridge import path_bridges_enabled, try_path_bridges
import library_db
import listenbrainz_labs
import plex_client
from dj import bridge_fallback, track_filters
from dj.bridge_gap import shares_genre, transition_gap

def get_lastfm_collaborative_similar_tracks(seed_title: str, seed_artist: str, limit: int = 5) -> List[int]:
    """
    Resolves culturally and collaboratively similar tracks via Last.fm
    by intersecting Last.fm's crowd graph with local SQLite library_db.
    """
    try:
        import lastfm_client
        found_keys: List[int] = []

        # 1. Try track-level collaborative similarity
        sim_tracks = lastfm_client.get_similar_tracks(seed_artist, seed_title, limit=25)
        for st in sim_tracks:
            m = library_db.find_track_by_title_artist(st.get("title", ""), st.get("artist", ""))
            if m and m.get("rating_key"):
                rk = int(m["rating_key"])
                if rk not in found_keys:
                    found_keys.append(rk)
            if len(found_keys) >= limit:
                return found_keys

        # 2. If needed, fall back to artist-level collaborative neighbors
        if len(found_keys) < limit:
            sim_artists = lastfm_client.get_similar_artists(seed_artist, limit=12)
            conn = library_db.get_connection()
            try:
                for sa in sim_artists:
                    sa_name = sa.get("name", "").strip()
                    if not sa_name:
                        continue
                    rows = conn.execute(
                        "SELECT rating_key FROM tracks WHERE artist = ? ORDER BY view_count DESC, user_rating DESC LIMIT 2;",
                        (sa_name,)
                    ).fetchall()
                    for r in rows:
                        rk = int(r["rating_key"])
                        if rk not in found_keys:
                            found_keys.append(rk)
                        if len(found_keys) >= limit:
                            break
                    if len(found_keys) >= limit:
                        break
            finally:
                conn.close()

        return found_keys[:limit]
    except Exception:
        return []


def get_listenbrainz_collaborative_similar_tracks(seed_title: str, seed_artist: str, limit: int = 5) -> List[int]:
    """
    Owned tracks that ListenBrainz listeners play alongside the seed (labs similar-recordings),
    best match first. Returns [] when the seed can't be resolved; never substitutes unrelated tracks.
    """
    try:
        seed_key = (seed_title.strip().lower(), seed_artist.strip().lower())
        found_keys: List[int] = []
        for rec in listenbrainz_labs.get_similar_recordings(seed_title, seed_artist, count=50):
            if (rec["title"].strip().lower(), rec["artist"].strip().lower()) == seed_key:
                continue
            hit = library_db.find_track_by_title_artist(rec["title"], rec["artist"])
            if hit and hit.get("rating_key") is not None:
                rk = int(hit["rating_key"])
                if rk not in found_keys:
                    found_keys.append(rk)
                    if len(found_keys) >= limit:
                        break
        return found_keys
    except Exception:
        return []


def get_similar_tracks_with_provider(
    rating_key: int | str,
    limit: int = 5,
    curation_mode: str = "balanced",
) -> Tuple[List[int], str]:
    """
    Unified sonic similarity resolver returning (rating_keys, provider_name).
    provider_name is 'audiomuse', 'plex', 'navidrome', 'lastfm', 'listenbrainz', or 'local'.
    1. If AudioMuse-AI is enabled and preferred, queries AudioMuse-AI first (aligning depth mode with curation_mode).
    2. Falls back to Plex Sonic Analysis (/library/metadata/{key}/similar).
    3. Falls back to Navidrome Subsonic Similarity if available.
    4. Falls back to Last.fm collaborative similarity.
    5. Falls back to ListenBrainz collaborative affinity.
    6. Returns ([], 'none') on any error with zero disruption or exceptions.
    """
    if getattr(config, "AUDIOMUSE_ENABLED", False) and getattr(config, "PREFER_AUDIOMUSE", True):
        try:
            from dj import audiomuse_client
            if curation_mode == "deep_cuts":
                hyp_items = audiomuse_client.get_hyperbolic_similar(rating_key, mode="niche", limit=limit)
                rks = [int(i["item_id"]) for i in hyp_items if str(i.get("item_id", "")).isdigit()]
            elif curation_mode == "crowd_pleasers":
                hyp_items = audiomuse_client.get_hyperbolic_similar(rating_key, mode="roots", limit=limit)
                rks = [int(i["item_id"]) for i in hyp_items if str(i.get("item_id", "")).isdigit()]
            else:
                rks = audiomuse_client.get_sonically_similar_tracks(rating_key, limit=limit)

            if rks:
                return rks, "audiomuse"
        except Exception:
            pass

    # Fallback Tier 2: Native Plex Sonic Analysis
    try:
        rks = plex_client.get_sonically_similar_tracks(rating_key, limit=limit)
        if rks:
            return rks, "plex"
    except Exception:
        pass

    # Fallback Tier 3: Navidrome Subsonic Acoustic Similarity
    try:
        enable_nav = config.get_config("ENABLE_NAVIDROME", "false").lower() in ("true", "1", "yes")
        if enable_nav:
            import navidrome_client
            meta = library_db.get_track_by_rating_key(int(rating_key)) or {}
            title = meta.get("title", "")
            artist = meta.get("artist", "")
            if title and artist:
                nv_sim = navidrome_client.get_sonically_similar_tracks(seed_title=title, seed_artist=artist, limit=limit)
                nv_keys = []
                for s in nv_sim:
                    m_trk = library_db.find_track_by_title_artist(s.get("title", ""), s.get("artist", ""))
                    if m_trk and "rating_key" in m_trk:
                        nv_keys.append(int(m_trk["rating_key"]))
                if nv_keys:
                    return nv_keys, "navidrome"
    except Exception:
        pass

    # Fallback Tier 4a: Last.fm collaborative graph
    if config.lastfm_enabled():
        try:
            meta = library_db.get_track_by_rating_key(int(rating_key)) or {}
            title = meta.get("title", "")
            artist = meta.get("artist", "")
            if title and artist:
                lfm_sim = get_lastfm_collaborative_similar_tracks(title, artist, limit=limit)
                if lfm_sim:
                    return lfm_sim, "lastfm"
        except Exception:
            pass

    # Fallback Tier 4b: ListenBrainz collaborative graph
    if config.listenbrainz_enabled():
        try:
            meta = library_db.get_track_by_rating_key(int(rating_key)) or {}
            title = meta.get("title", "")
            artist = meta.get("artist", "")
            if title and artist:
                lb_sim = get_listenbrainz_collaborative_similar_tracks(title, artist, limit=limit)
                if lb_sim:
                    return lb_sim, "listenbrainz"
        except Exception:
            pass

    return [], "none"

def get_similar_tracks_multi_source(
    rating_key: int | str,
    seed_meta: Optional[Dict[str, Any]] = None,
    limit: int = 8,
    sources: Tuple[str, ...] = ("audiomuse", "plex", "lastfm", "listenbrainz", "navidrome"),
) -> Tuple[List[int], List[str]]:
    """
    Queries all enabled & accessible local sonic and collaborative analysis backends
    (AudioMuse-AI, Plex Sonic Analysis, Last.fm Cultural Graph, ListenBrainz Open Graph, and Navidrome Subsonic Similarity),
    interleaving and deduplicating the resulting ratingKeys.

    Returns:
        (deduplicated_rating_keys, active_providers_used)
        e.g. ([1042, 8831, 4910, ...], ["AudioMuse", "Plex", "Last.fm", "ListenBrainz", "Navidrome"])
    """
    collected_by_source: Dict[str, List[int]] = {}
    active_providers: List[str] = []

    # 1. AudioMuse-AI (Acoustic Vector & CLAP similarity)
    if "audiomuse" in sources and (getattr(config, "AUDIOMUSE_ENABLED", False) or getattr(config, "PREFER_AUDIOMUSE", False)):
        try:
            from dj import audiomuse_client
            am_keys = audiomuse_client.get_sonically_similar_tracks(rating_key, limit=limit)
            if am_keys:
                collected_by_source["audiomuse"] = [int(k) for k in am_keys if str(k).isdigit()]
                active_providers.append("AudioMuse")
        except Exception:
            pass

    # 2. Plex Sonic Analysis (Native spectral similarity)
    if "plex" in sources:
        try:
            plex_keys = plex_client.get_sonically_similar_tracks(rating_key, limit=limit)
            if plex_keys:
                collected_by_source["plex"] = [int(k) for k in plex_keys if str(k).isdigit()]
                active_providers.append("Plex")
        except Exception:
            pass

    # 3. Last.fm Collaborative Similarity
    if "lastfm" in sources and config.lastfm_enabled():
        try:
            meta = seed_meta or library_db.get_track_by_rating_key(int(rating_key)) or {}
            title = meta.get("title", "")
            artist = meta.get("artist", "")
            if title and artist:
                lfm_keys = get_lastfm_collaborative_similar_tracks(title, artist, limit=limit)
                if lfm_keys:
                    collected_by_source["lastfm"] = lfm_keys
                    active_providers.append("Last.fm")
        except Exception:
            pass

    # 4. ListenBrainz Collaborative Similarity
    if "listenbrainz" in sources and config.listenbrainz_enabled():
        try:
            meta = seed_meta or library_db.get_track_by_rating_key(int(rating_key)) or {}
            title = meta.get("title", "")
            artist = meta.get("artist", "")
            if title and artist:
                lb_keys = get_listenbrainz_collaborative_similar_tracks(title, artist, limit=limit)
                if lb_keys:
                    collected_by_source["listenbrainz"] = lb_keys
                    active_providers.append("ListenBrainz")
        except Exception:
            pass

    # 5. Navidrome Subsonic Similarity
    if "navidrome" in sources and (getattr(config, "ENABLE_NAVIDROME", False) or getattr(config, "NAVIDROME_ENABLED", False) or getattr(config, "NAVIDROME_URL", None)):
        try:
            import navidrome_client
            meta = seed_meta or library_db.get_track_by_rating_key(int(rating_key)) or {}
            title = meta.get("title", "")
            artist = meta.get("artist", "")
            if title and artist:
                nv_sim = navidrome_client.get_sonically_similar_tracks(
                    seed_title=title,
                    seed_artist=artist,
                    limit=limit,
                )
                nv_keys = []
                for s in nv_sim:
                    m_trk = library_db.find_track_by_title_artist(s.get("title", ""), s.get("artist", ""))
                    if m_trk and "rating_key" in m_trk:
                        nv_keys.append(int(m_trk["rating_key"]))
                if nv_keys:
                    collected_by_source["navidrome"] = nv_keys
                    active_providers.append("Navidrome")
        except Exception:
            pass

    # Interleave round-robin across active sources
    merged_keys: List[int] = []
    seen: Set[int] = {int(rating_key)} if str(rating_key).isdigit() else set()
    max_len = max((len(v) for v in collected_by_source.values()), default=0)
    for i in range(max_len):
        for src in ("audiomuse", "plex", "lastfm", "listenbrainz", "navidrome"):
            bucket = collected_by_source.get(src, [])
            if i < len(bucket):
                rk = bucket[i]
                if rk not in seen:
                    seen.add(rk)
                    merged_keys.append(rk)
                    if len(merged_keys) >= limit:
                        return merged_keys, active_providers

    return merged_keys, active_providers

def get_similar_tracks_unified(rating_key: int | str, limit: int = 5) -> List[int]:
    """
    Unified sonic similarity resolver (backward-compatible list return):
    1. If AudioMuse-AI is enabled and preferred, queries AudioMuse-AI first.
    2. Falls back to Plex Sonic Analysis (/library/metadata/{key}/similar).
    3. Falls back to Navidrome Subsonic Similarity.
    4. Returns [] on any error with zero disruption or exceptions.
    """
    rks, _ = get_similar_tracks_with_provider(rating_key, limit=limit)
    return rks

def find_theme_guarded_local_bridge(
    t1: Dict[str, Any],
    t2: Dict[str, Any],
    allowed_candidate_keys: Optional[Set[int]],
    seen_keys: Set[int],
    seen_signatures: Set[str],
) -> Optional[Dict[str, Any]]:
    """
    Tier 5 Fallback: Local SQLite midpoint bridge.
    Finds a track from the theme-filtered candidate pool with intermediate
    energy or loudness between t1 and t2 to bridge wide acoustic jumps.
    """
    # Get loudness / energy of t1 and t2 if available
    t1_lufs = t1.get("loudness_lufs")
    t2_lufs = t2.get("loudness_lufs")
    mid_lufs = None
    if t1_lufs is not None and t2_lufs is not None:
        try:
            mid_lufs = (float(t1_lufs) + float(t2_lufs)) / 2.0
        except Exception:
            pass

    available_keys = [k for k in (allowed_candidate_keys or ()) if k not in seen_keys]
    best_track = None
    best_dist = float("inf")

    for rk in available_keys[:40]:  # sample candidates for speed
        tr = library_db.get_track_by_rating_key(rk)
        if not tr or tr.get("is_live") or tr.get("is_holiday") or track_filters.is_instrumental_excluded(tr):
            continue
        trk_dur = int(tr.get("duration_ms") or 0)
        if trk_dur < 90_000 or trk_dur > 330_000:
            continue
        if 0 < float(tr.get("user_rating") or 0.0) < 6.0:
            continue
        sig = library_db.canonical_track_signature(tr["artist"], tr["title"])
        if sig in seen_signatures:
            continue

        dist = 1.0
        if mid_lufs is not None and tr.get("loudness_lufs") is not None:
            try:
                dist = abs(float(tr["loudness_lufs"]) - mid_lufs)
            except Exception:
                dist = 1.0
        dist += tempo_flow.bridge_bonus(t1, t2, tr)

        if dist < best_dist:
            best_dist = dist
            best_track = tr
            if best_dist < 1.0:
                break

    if best_track is None:
        return bridge_fallback.find_small_pool_local_bridge(t1, t2, seen_keys, seen_signatures, mid_lufs=mid_lufs)
    return best_track


def apply_sonic_bridges(
    staged_tracks: List[Dict[str, Any]],
    total_dur_ms: int,
    target_ms: int,
    seen_keys: Set[int],
    seen_signatures: Set[str],
    curation_mode: str = "balanced",
    allowed_candidate_keys: Optional[Set[int]] = None,
    allow_duration_growth: bool = True,
    sonic_bridge_mode: str = "balanced",
    origin: Optional[str] = None,
    flow: Optional[Any] = None,
) -> Tuple[List[Dict[str, Any]], int]:
    """
    If Sonic Analysis is enabled and available, inspect adjacent tracks
    and insert sonically similar bridge tracks to smooth wide acoustic gaps.
    Modes:
      'off': zero bridge insertions (pure LLM order)
      'subtle': max 2 bridges
      'balanced': max 3 bridges (default)
      'expressive': max 6 bridges
      'acoustic_flow': runs resequence_tracks_by_acoustic_flow first, then up to 3 bridges
    """
    bridge_mode = (sonic_bridge_mode or "balanced").strip().lower()
    if flow is not None:  # generation only: smooth the AI's order inside each movement before bridges are placed
        staged_tracks = flow_order.reorder_for_flow(staged_tracks, allowed_candidate_keys, plan=flow)

    # 1. If acoustic_flow, resequence LLM tracks within phases first
    if bridge_mode == "acoustic_flow":
        staged_tracks = resequence_tracks_by_acoustic_flow(staged_tracks, curation_mode=curation_mode)

    if not PREFER_SONIC_ANALYSIS or curation_mode == "pure_ai" or bridge_mode == "off" or len(staged_tracks) < 2:
        return staged_tracks, total_dur_ms

    # Determine maximum bridges to inject based on mode and playlist length
    dur_minutes = target_ms / (60 * 1000)
    if bridge_mode == "subtle":
        max_bridges = min(2, len(staged_tracks) - 1)
    elif bridge_mode == "expressive":
        max_bridges = 6 if dur_minutes > 90 else (4 if dur_minutes > 45 else 3)
    else:  # 'balanced' or 'acoustic_flow'
        max_bridges = 2 if dur_minutes <= 45 else (3 if dur_minutes <= 90 else 4)

    # If duration growth is disallowed, obey target_ms cap
    if not allow_duration_growth and total_dur_ms >= target_ms:
        return staged_tracks, total_dur_ms

    # If already at or above target duration, only bridge if the acoustic gap is genuinely wide (delta >= 3.0)
    # to avoid unnecessary track inflation on tight playlists
    min_delta_threshold = 3.0 if total_dur_ms >= target_ms else 0.0

    # Identify candidate insertion points between adjacent tracks with wide acoustic deltas
    gaps: List[Tuple[float, int]] = []
    for i in range(len(staged_tracks) - 1):
        delta = transition_gap(staged_tracks[i], staged_tracks[i + 1])
        # Only inject bridges if delta meets threshold
        if delta >= min_delta_threshold:
            gaps.append((delta, i))

    if not gaps and total_dur_ms >= target_ms:
        return staged_tracks, total_dur_ms

    # Sort gaps descending by acoustic transition delta
    gaps.sort(key=lambda g: g[0], reverse=True)
    target_indices = {idx for _, idx in gaps[:max_bridges]}

    expanded_tracks: List[Dict[str, Any]] = []
    bridges_added = 0
    use_path = path_bridges_enabled(origin)

    for i, t in enumerate(staged_tracks):
        expanded_tracks.append(t)
        if i in target_indices and bridges_added < max_bridges and (allow_duration_growth or total_dur_ms < target_ms):
            if use_path and i < len(staged_tracks) - 1:  # opt-in AudioMuse song-path bridge; falls through if none fit
                path_b = try_path_bridges(t, staged_tracks[i + 1], seen_keys, seen_signatures, allowed_candidate_keys, max_bridges - bridges_added)
                if path_b:
                    expanded_tracks.extend(path_b)
                    bridges_added += len(path_b)
                    total_dur_ms += sum(b["duration_ms"] for b in path_b)
                    continue
            # Attempt 5-tier resolution
            next_anchor = staged_tracks[i + 1] if i < len(staged_tracks) - 1 else None
            similar_rks, provider = bridge_source.similar_with_provider(t, next_anchor, curation_mode, origin, limit=8)
            found_bridge = None
            found_provider = provider

            for s_rk in similar_rks:
                if s_rk not in seen_keys:
                    # Theme-guard check: if allowed_candidate_keys provided, enforce theme pool membership
                    # (a similar track outside the LLM candidate pool is still on-theme when it shares a genre with the anchor)
                    if allowed_candidate_keys is not None and s_rk not in allowed_candidate_keys:
                        probe = library_db.get_track_by_rating_key(s_rk)
                        anchor = t if t.get("genres") else (library_db.get_track_by_rating_key(t["rating_key"]) or t)
                        next_ok = bool(next_anchor and probe and shares_genre(next_anchor, probe))
                        if not (probe and (shares_genre(anchor, probe) or next_ok)):
                            continue
                    s_track = library_db.get_track_by_rating_key(s_rk)
                    if s_track and not s_track.get("is_live") and not s_track.get("is_holiday") and not track_filters.is_instrumental_excluded(s_track):
                        # Duration Guard: disallow skits (<90s) and marathon tracks (>330s) as transition bridges
                        trk_dur = s_track.get("duration_ms") or 0
                        if trk_dur < 90_000 or trk_dur > 330_000:
                            continue
                        if 0 < float(s_track.get("user_rating") or 0.0) < 6.0:
                            continue
                        s_sig = library_db.canonical_track_signature(s_track["artist"], s_track["title"])
                        if s_sig not in seen_signatures:
                            found_bridge = s_track
                            break

            # Tier 5 Fallback: Local Midpoint Bridge (only if an explicit transition delta warrants bridging)
            if not found_bridge and i < len(staged_tracks) - 1 and len(gaps) > 0:
                next_t = staged_tracks[i + 1]
                if t.get("loudness_lufs") is not None or next_t.get("loudness_lufs") is not None:
                    local_b = find_theme_guarded_local_bridge(
                        t, next_t, allowed_candidate_keys, seen_keys, seen_signatures
                    )
                    if local_b:
                        l_dur = local_b.get("duration_ms") or 0
                        if 90_000 <= l_dur <= 330_000:
                            found_bridge = local_b
                            found_provider = "local"

            if found_bridge:
                b_rk = int(found_bridge["rating_key"])
                b_sig = library_db.canonical_track_signature(found_bridge["artist"], found_bridge["title"])
                seen_keys.add(b_rk)
                seen_signatures.add(b_sig)
                bridges_added += 1

                found_provider = bridge_source.provider_for(b_rk, found_provider) if found_provider != "local" else found_provider
                engine_label = bridge_source.engine_label(found_provider)

                expanded_tracks.append({
                    "rating_key": b_rk,
                    "title": found_bridge["title"],
                    "artist": found_bridge["artist"],
                    "album": found_bridge.get("album", ""),
                    "duration_ms": found_bridge["duration_ms"],
                    "phase": t.get("phase", "flow"),
                    "reason": f"Transition Bridge: Acoustically smoothed between {t['title']} via {engine_label}",
                    "is_sonic_bridge": True,
                    "sonic_provider": found_provider,
                    "sonic_anchor_title": t.get("title", ""),
                    "bridge_options": bridge_source.pop_options(t["rating_key"], b_rk),
                    "loudness_lufs": found_bridge.get("loudness_lufs"),
                    "bpm": found_bridge.get("bpm"), "camelot_key": found_bridge.get("camelot_key"),
                    "user_rating": float(found_bridge.get("user_rating") or 0.0),
                })
                total_dur_ms += found_bridge["duration_ms"]
            else:
                bridge_source.pop_options(t["rating_key"], 0)

    return expanded_tracks, total_dur_ms

def annotate_loudness_deltas(tracks: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """
    Annotates adjacent loudness delta (dB) without altering track sequence or LLM narrative ordering.
    """
    for i in range(len(tracks)):
        if i > 0:
            curr_l = tracks[i].get("loudness_lufs")
            prev_l = tracks[i - 1].get("loudness_lufs")
            if curr_l is not None and prev_l is not None:
                try:
                    delta = round(float(curr_l) - float(prev_l), 1)
                    tracks[i]["loudness_delta_db"] = delta
                except Exception:
                    pass
    return tracks


def resequence_tracks_by_acoustic_flow(
    staged_tracks: List[Dict[str, Any]],
    curation_mode: str = "balanced",
) -> List[Dict[str, Any]]:
    """
    Acoustic Flow Mode: Re-orders LLM-selected tracks within their energy phase blocks
    along the smoothest harmonic and acoustic transition path.
    Preserves:
      1. Phase boundaries (warmup -> build -> peak -> cooldown -> flow).
      2. The LLM's chosen opening track for each phase.
    Uses: AudioMuse neighbor matches, key compatibility, BPM proximity, and LUFS.
    Degrades across the 5-Tier Fallback Cascade if AudioMuse is offline:
      Tier 2: Plex Sonic waveform similarity + acoustic energy
      Tier 3: Navidrome Subsonic similarity + genre/mood
      Tier 4: Last.fm / ListenBrainz peer affinity + release era
      Tier 5: Local Library Genre/Mood + Energy + minimal LUFS step
    """
    if len(staged_tracks) < 3:
        return annotate_loudness_deltas(staged_tracks)

    # Group by contiguous phase blocks
    blocks: List[List[Dict[str, Any]]] = []
    current_phase = None
    current_block: List[Dict[str, Any]] = []

    for t in staged_tracks:
        phase = t.get("phase", "flow")
        if phase != current_phase:
            if current_block:
                blocks.append(current_block)
            current_block = [t]
            current_phase = phase
        else:
            current_block.append(t)
    if current_block:
        blocks.append(current_block)

    resequenced_all: List[Dict[str, Any]] = []

    for block in blocks:
        if len(block) <= 2:
            resequenced_all.extend(block)
            continue

        # Keep LLM's phase opener
        remaining = list(block)
        ordered: List[Dict[str, Any]] = [remaining.pop(0)]

        # Map available track IDs for quick lookup
        block_keys = {int(t["rating_key"]) for t in remaining if str(t.get("rating_key", "")).isdigit()}

        while remaining:
            curr = ordered[-1]
            curr_rk = curr.get("rating_key")

            # Try to query acoustic/flow neighbors for curr
            sim_keys, provider = ([], "none")
            if curr_rk:
                try:
                    sim_keys, provider = get_similar_tracks_with_provider(curr_rk, limit=12, curation_mode=curation_mode)
                except Exception:
                    sim_keys, provider = [], "none"

            best_idx = 0
            best_score = float("inf")

            curr_lufs = float(curr["loudness_lufs"]) if curr.get("loudness_lufs") is not None else None
            curr_artist = curr.get("artist", "").lower()

            for idx, candidate in enumerate(remaining):
                cand_rk = int(candidate.get("rating_key") or 0)
                score = 10.0

                # 1. Similarity provider match (AudioMuse / Plex / Navidrome / Last.fm)
                if cand_rk in sim_keys:
                    sim_rank = sim_keys.index(cand_rk)
                    score -= (6.0 - min(sim_rank * 0.4, 4.0))

                # 2. Artist repetition penalty
                if candidate.get("artist", "").lower() == curr_artist:
                    score += 8.0

                # 3. Loudness jump penalty
                if curr_lufs is not None and candidate.get("loudness_lufs") is not None:
                    try:
                        lufs_diff = abs(float(candidate["loudness_lufs"]) - curr_lufs)
                        score += min(lufs_diff * 0.5, 4.0)
                    except Exception:
                        pass

                # 4. Genre / Mood affinity bonus
                curr_genres = set(library_db.parse_tag_list(curr.get("genres") or ""))
                cand_genres = set(library_db.parse_tag_list(candidate.get("genres") or ""))
                if curr_genres and cand_genres and (curr_genres & cand_genres):
                    score -= 1.5

                if score < best_score:
                    best_score = score
                    best_idx = idx

            picked = remaining.pop(best_idx)
            ordered.append(picked)

        resequenced_all.extend(ordered)

    return annotate_loudness_deltas(resequenced_all)


def smooth_loudness_transitions(tracks: List[Dict[str, Any]], reorder: bool = True) -> List[Dict[str, Any]]:
    """
    Smooths adjacent loudness transitions.
    If reorder is True and no sonic bridges are present, sequences tracks within identical energy phases
    to minimize adjacent loudness delta (|ΔLUFS|).
    If sonic bridges are present or reorder is False, preserves exact sequence and annotates loudness_delta_db.
    """
    if not reorder or len(tracks) < 3 or any(t.get("is_sonic_bridge") for t in tracks) or tempo_flow.should_preserve_tempo_order(tracks):
        return annotate_loudness_deltas(tracks)

    # Group by contiguous phase blocks
    blocks: List[List[Dict[str, Any]]] = []
    current_phase = None
    current_block: List[Dict[str, Any]] = []

    for t in tracks:
        phase = t.get("phase", "flow")
        if phase != current_phase:
            if current_block:
                blocks.append(current_block)
            current_block = [t]
            current_phase = phase
        else:
            current_block.append(t)
    if current_block:
        blocks.append(current_block)

    smoothed_all: List[Dict[str, Any]] = []
    last_lufs: Optional[float] = None

    for block in blocks:
        if len(block) <= 2:
            smoothed_all.extend(block)
            if block and block[-1].get("loudness_lufs") is not None:
                try:
                    last_lufs = float(block[-1]["loudness_lufs"])
                except Exception:
                    pass
            continue

        first = block[0]
        remaining = block[1:]
        ordered = [first]
        curr_lufs = float(first["loudness_lufs"]) if first.get("loudness_lufs") is not None else (last_lufs if last_lufs is not None else -14.0)

        while remaining:
            best_idx = 0
            best_diff = 999.0
            for idx, r in enumerate(remaining):
                r_lufs = float(r["loudness_lufs"]) if r.get("loudness_lufs") is not None else curr_lufs
                diff = abs(r_lufs - curr_lufs)
                if diff < best_diff:
                    best_diff = diff
                    best_idx = idx

            picked = remaining.pop(best_idx)
            ordered.append(picked)
            curr_lufs = float(picked["loudness_lufs"]) if picked.get("loudness_lufs") is not None else curr_lufs

        smoothed_all.extend(ordered)
        last_lufs = curr_lufs

    return annotate_loudness_deltas(smoothed_all)
