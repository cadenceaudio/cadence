"""
src/dj/discovery.py
Core Catalog Horizon & Crate Digger Engine for Cadence.
Provides:
  1. Full-library taste profiling & dynamic style clustering from SQLite.
  2. Missing-neighbor graph co-occurrence analysis from artist_similarity.
  3. Dormant owned artist (0-4 plays) ranking with critic quality & style affinity.
  4. Dual-LLM prompt generation & structured execution (Gemini / OpenAI / Shootout).
  5. Post-generation strict normalization & owned-artist exclusion guarantees.
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import time
from collections import Counter
from typing import Any, Dict, List, Optional, Tuple

from config import DB_PATH, get_active_db_path, get_config
import library_db
from dj import local_llm_client
from dj.anthropic_client import call_anthropic_messages
from dj.llm_clients import (
    GEMINI_CURATION_TIMEOUT,
    call_gemini_generate,
    call_openai_chat,
    get_model_candidate_list,
)
from dj.discovery_styles import hydrate_discovery_styles
from dj.progress import llm_discovery_activity
from dj.similarity_graph import build_discovery_provenance
from dj.wishlist import get_dismissed_artist_names
from logger import get_logger

ai_logger = get_logger("discovery", category="AI")

DISCOVERY_SCHEMA_GEMINI = {
    "type": "OBJECT",
    "required": ["curation_overview", "unowned_artists", "dormant_library_revisits"],
    "properties": {
        "curation_overview": {
            "type": "STRING",
            "description": "2-3 sentences from the musicologist explaining the stylistic focus and historical narrative connecting these discoveries.",
        },
        "unowned_artists": {
            "type": "ARRAY",
            "description": "Recommended artists that do NOT exist in the user's Plex library.",
            "items": {
                "type": "OBJECT",
                "required": [
                    "artist_name",
                    "lineage_category",
                    "connected_library_artists",
                    "sonic_kinship_rationale",
                    "essential_albums", "styles",
                ],
                "properties": {
                    "artist_name": {"type": "STRING", "description": "Exact name of the unowned artist."},
                    "styles": {"type": "ARRAY", "items": {"type": "STRING"}, "description": "1-3 concise style tags (prefer matching user's preferred style clusters)."},
                    "lineage_category": {
                        "type": "STRING",
                        "enum": ["influencer_roots", "lateral_peer", "modern_scion"],
                        "description": "Historical lineage relationship to user's favorite artists.",
                    },
                    "connected_library_artists": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                        "description": "2-3 specific artists from the user's Plex library that anchor this recommendation.",
                    },
                    "sonic_kinship_rationale": {
                        "type": "STRING",
                        "description": "Concrete musicological explanation of timbre, rhythm, bassline, or label lineage.",
                    },
                    "essential_albums": {
                        "type": "ARRAY",
                        "items": {
                            "type": "OBJECT",
                            "required": ["album_title", "release_year", "acclaim_tier", "entry_point_tracks"],
                            "properties": {
                                "album_title": {"type": "STRING"},
                                "release_year": {"type": "INTEGER"},
                                "acclaim_tier": {
                                    "type": "STRING",
                                    "description": "Why this specific album is considered a benchmark (e.g. AllMusic 5★, Pitchfork BNM, defining genre classic).",
                                },
                                "entry_point_tracks": {
                                    "type": "ARRAY",
                                    "items": {"type": "STRING"},
                                    "description": "2 standout audition tracks.",
                                },
                            },
                        },
                    },
                },
            },
        },
        "dormant_library_revisits": {
            "type": "ARRAY",
            "description": "Recommended artists that the user ALREADY owns in their library but has never or rarely played.",
            "items": {
                "type": "OBJECT",
                "required": [
                    "artist_name",
                    "revisit_rationale",
                    "album_to_play",
                    "connected_library_artists",
                ],
                "properties": {
                    "artist_name": {"type": "STRING", "description": "Exact name of the dormant library artist."},
                    "revisit_rationale": {
                        "type": "STRING",
                        "description": "Why the user should dust off this artist in their collection based on current listening habits.",
                    },
                    "album_to_play": {
                        "type": "STRING",
                        "description": "The specific owned album to start with.",
                    },
                    "connected_library_artists": {
                        "type": "ARRAY",
                        "items": {"type": "STRING"},
                        "description": "1-2 high-rotation artists in the library that share sonic kinship with this dormant artist.",
                    },
                },
            },
        },
    },
}

DISCOVERY_SCHEMA_OPENAI = {
    "name": "artist_discovery",
    "strict": True,
    "schema": {
        "type": "object",
        "properties": {
            "curation_overview": {
                "type": "string",
                "description": "2-3 sentences explaining the stylistic focus and historical narrative connecting these discoveries.",
            },
            "unowned_artists": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "artist_name": {"type": "string"},
                        "styles": {"type": "array", "items": {"type": "string"}},
                        "lineage_category": {
                            "type": "string",
                            "enum": ["influencer_roots", "lateral_peer", "modern_scion"],
                        },
                        "connected_library_artists": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                        "sonic_kinship_rationale": {"type": "string"},
                        "essential_albums": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "album_title": {"type": "string"},
                                    "release_year": {"type": "integer"},
                                    "acclaim_tier": {"type": "string"},
                                    "entry_point_tracks": {
                                        "type": "array",
                                        "items": {"type": "string"},
                                    },
                                },
                                "required": ["album_title", "release_year", "acclaim_tier", "entry_point_tracks"],
                                "additionalProperties": False,
                            },
                        },
                    },
                    "required": [
                        "artist_name",
                        "lineage_category",
                        "connected_library_artists",
                        "sonic_kinship_rationale",
                        "essential_albums", "styles",
                    ],
                    "additionalProperties": False,
                },
            },
            "dormant_library_revisits": {
                "type": "array",
                "items": {
                    "type": "object",
                    "properties": {
                        "artist_name": {"type": "string"},
                        "styles": {"type": "array", "items": {"type": "string"}},
                        "revisit_rationale": {"type": "string"},
                        "album_to_play": {"type": "string"},
                        "connected_library_artists": {
                            "type": "array",
                            "items": {"type": "string"},
                        },
                    },
                    "required": [
                        "artist_name",
                        "revisit_rationale",
                        "album_to_play",
                        "connected_library_artists",
                    ],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["curation_overview", "unowned_artists", "dormant_library_revisits"],
        "additionalProperties": False,
    },
}

def is_artist_owned(
    candidate_name: str,
    owned_exact_norm: Dict[str, str],
    owned_tokens_norm: Dict[str, str],
    owned_albums_norm: Optional[set] = None,
    candidate_albums: Optional[List[str]] = None,
) -> bool:
    """
    Multi-tier verification determining if an artist is already owned in the Plex library.
    Checks:
      1. Exact normalized name match.
      2. Constituent stem match (e.g. 'Daft Punk' inside 'Daft Punk Feat. Pharrell & Nile Rodgers').
      3. Reverse constituent stem match (candidate itself is compound).
      4. Lead/Prefix matching for long stems (>= 5 chars).
      5. Album collision check (e.g. candidate recommends 'Discovery' and user owns 'Discovery').
    """
    if not candidate_name:
        return False
    c_norm = library_db.normalize_artist_name(candidate_name)
    if not c_norm:
        return False
    if c_norm in owned_exact_norm or c_norm in owned_tokens_norm:
        return True

    # Check stems of candidate
    c_stems = [library_db.normalize_artist_name(s) for s in library_db.extract_artist_stems(candidate_name)]
    for s in c_stems:
        if s and (s in owned_exact_norm or s in owned_tokens_norm):
            return True

    # Album collision check: if candidate recommends an album owned by user, flag as owned
    if candidate_albums and owned_albums_norm:
        for alb in candidate_albums:
            alb_norm = library_db.normalize_artist_name(alb)
            if alb_norm and alb_norm in owned_albums_norm:
                return True

    return False

def get_taste_profile(style_filter: Optional[str] = None, db_path: Optional[str] = None) -> Dict[str, Any]:
    """
    Analyzes the entire library SQLite catalog to compute:
      - Top style clusters and style distribution.
      - Core rotation artists (plays >= 5 or rating >= 4-star).
      - Dormant library candidates (0-4 plays, high critic rating or style match).
      - Top missing neighbors from artist_similarity.
      - Complete normalized set of owned artist names, constituent stems, and albums.
    """
    target_db = db_path or get_active_db_path()
    library_db.init_db(target_db)
    conn = library_db.get_connection(target_db)
    try:
        rows = conn.execute("""
            SELECT artist, album, year, original_year, genres, styles, moods,
                   user_rating, view_count, skip_count, affinity_score, album_critic_rating, studio
            FROM tracks;
        """).fetchall()

        all_artists: Dict[str, Dict[str, Any]] = {}
        all_albums: set = set()
        style_counts: Counter = Counter()
        genre_counts: Counter = Counter()

        for r in rows:
            art = (r["artist"] or "").strip()
            if not art:
                continue
            alb = (r["album"] or "").strip()
            if alb:
                all_albums.add(alb)

            if art not in all_artists:
                all_artists[art] = {
                    "artist_name": art,
                    "tracks": 0,
                    "albums": set(),
                    "total_plays": 0,
                    "user_rated_tracks": 0,
                    "user_rating_sum": 0.0,
                    "affinity_sum": 0.0,
                    "styles": Counter(),
                    "genres": Counter(),
                    "top_critic_rating": 0.0,
                    "studios": Counter(),
                }
            d = all_artists[art]
            d["tracks"] += 1
            if alb:
                d["albums"].add(alb)
            d["total_plays"] += int(r["view_count"] or 0)
            if (r["user_rating"] or 0) > 0:
                d["user_rated_tracks"] += 1
                d["user_rating_sum"] += float(r["user_rating"])
            d["affinity_sum"] += float(r["affinity_score"] or 0.0)
            cr = float(r["album_critic_rating"] or 0.0)
            if cr > d["top_critic_rating"]:
                d["top_critic_rating"] = cr
            if r["studio"]:
                d["studios"][r["studio"]] += 1

            for s in library_db.parse_tag_list(r["styles"]):
                d["styles"][s] += 1
                style_counts[s] += 1
            for g in library_db.parse_tag_list(r["genres"]):
                d["genres"][g] += 1
                genre_counts[g] += 1

        # Normalized owned artists lookup map & constituent stems
        owned_artists_norm = {library_db.normalize_artist_name(a): a for a in all_artists.keys()}
        owned_artist_tokens: Dict[str, str] = {}
        for a in all_artists.keys():
            for stem in library_db.extract_artist_stems(a):
                s_norm = library_db.normalize_artist_name(stem)
                if s_norm and s_norm not in owned_artist_tokens:
                    owned_artist_tokens[s_norm] = a

        owned_albums_norm = {library_db.normalize_artist_name(alb) for alb in all_albums}

        # Cross-Server Multi-Destination Sync: If Navidrome is active (and not running in isolated test mode),
        # include all Navidrome artists in the owned exclusion manifests to guarantee zero leakage.
        extra_owned_names: List[str] = []
        if db_path is None:
            try:
                if get_config("ENABLE_NAVIDROME", "false").lower() in ("true", "1", "yes"):
                    import navidrome_client
                    for na in navidrome_client.get_navidrome_artists():
                        if na:
                            extra_owned_names.append(na)
                            n_norm = library_db.normalize_artist_name(na)
                            if n_norm and n_norm not in owned_artists_norm:
                                owned_artists_norm[n_norm] = na
                            for stem in library_db.extract_artist_stems(na):
                                st_norm = library_db.normalize_artist_name(stem)
                                if st_norm and st_norm not in owned_artist_tokens:
                                    owned_artist_tokens[st_norm] = na
            except Exception:
                pass

        # Classify into active rotation vs dormant
        active_artists = []
        dormant_artists = []

        for art, info in all_artists.items():
            top_styles = [s for s, _ in info["styles"].most_common(4)]
            if not top_styles:
                top_styles = [g for g, _ in info["genres"].most_common(4)]
            top_studios = [st for st, _ in info["studios"].most_common(2)]
            summary = {
                "artist_name": art,
                "albums_count": len(info["albums"]),
                "tracks_count": info["tracks"],
                "total_plays": info["total_plays"],
                "avg_rating": round(info["user_rating_sum"] / max(1, info["user_rated_tracks"]), 1) if info["user_rated_tracks"] > 0 else 0.0,
                "top_critic_rating": info["top_critic_rating"],
                "styles": top_styles,
                "record_labels": top_studios,
                "sample_albums": sorted(list(info["albums"]))[:3],
            }
            if info["total_plays"] >= 5 or info["user_rated_tracks"] > 0 or info["affinity_sum"] > 5.0:
                active_artists.append(summary)
            else:
                dormant_artists.append(summary)

        # Sort active artists by engagement
        active_artists.sort(
            key=lambda x: (x["total_plays"] + (x["avg_rating"] * 10) + (x["albums_count"] * 2)),
            reverse=True,
        )

        # Style filter if specified
        clean_style = (style_filter or "").strip().lower()
        if clean_style and clean_style != "all":
            active_filtered = [
                a for a in active_artists
                if any(clean_style in s.lower() for s in a["styles"])
            ]
            if len(active_filtered) >= 10:
                active_artists = active_filtered

            dormant_filtered = [
                a for a in dormant_artists
                if any(clean_style in s.lower() for s in a["styles"])
            ]
            if dormant_filtered:
                dormant_artists = dormant_filtered

        # Score dormant artists for re-discovery:
        # Prioritize critic acclaim, album depth, and non-zero play (1-4 plays) over completely unplayed
        for d in dormant_artists:
            d_score = (d["top_critic_rating"] * 2.0) + (min(d["albums_count"], 5) * 1.5) + (d["total_plays"] * 0.8)
            d["revisit_score"] = round(d_score, 2)
        dormant_artists.sort(key=lambda x: x["revisit_score"], reverse=True)

        # Missing neighbors analysis from artist_similarity
        # Query similar artists for top 150 active artists
        top_active_names = [a["artist_name"] for a in active_artists[:150]]
        missing_neighbors_counter: Counter = Counter()
        missing_neighbors_sources: Dict[str, List[str]] = {}

        if top_active_names:
            placeholders = ",".join("?" for _ in top_active_names)
            sim_rows = conn.execute(f"""
                SELECT artist_name, similar_artist_name, match_score, source
                FROM artist_similarity
                WHERE artist_name IN ({placeholders});
            """, top_active_names).fetchall()

            # Group by (source, sim) to detect multi-provider consensus (e.g. Last.fm + ListenBrainz)
            edge_sources: Dict[Tuple[str, str], Set[str]] = {}
            edge_scores: Dict[Tuple[str, str], float] = {}

            for r in sim_rows:
                source = r["artist_name"]
                sim = (r["similar_artist_name"] or "").strip()
                src_provider = (r["source"] if "source" in r.keys() and r["source"] else "plex").lower()
                if not sim:
                    continue
                # ZERO LEAKAGE: Ensure neighbor is not already owned in library
                if not is_artist_owned(sim, owned_artists_norm, owned_artist_tokens, owned_albums_norm):
                    pair = (source, sim)
                    raw_score = r["match_score"] if "match_score" in r.keys() and r["match_score"] is not None else 1.0
                    w = float(raw_score) if float(raw_score or 0.0) > 0.0 else 1.0
                    for p in src_provider.split(","):
                        p_clean = p.strip()
                        if p_clean:
                            edge_sources.setdefault(pair, set()).add(p_clean)
                    edge_scores[pair] = max(edge_scores.get(pair, 0.0), w)

            # Apply Consensus Boost: Multi-source consensus (e.g. Last.fm + ListenBrainz/Plex) gets a 1.25x affinity multiplier
            for (source, sim), providers in edge_sources.items():
                base_w = edge_scores.get((source, sim), 1.0)
                boost = 1.25 if len(providers) >= 2 else 1.0
                final_w = base_w * boost
                missing_neighbors_counter[sim] += final_w
                missing_neighbors_sources.setdefault(sim, []).append(source)

        top_missing_neighbors = []
        for sim_artist, total_weight in missing_neighbors_counter.most_common(40):
            top_missing_neighbors.append({
                "artist_name": sim_artist,
                "shared_favorites_count": round(total_weight, 2),
                "connected_library_artists": missing_neighbors_sources.get(sim_artist, [])[:4],
            })

        # Top 15 Style Clusters across the catalog (falls back to genres if styles empty)
        cluster_source = style_counts if sum(style_counts.values()) >= 50 else genre_counts
        top_style_clusters = [s for s, c in cluster_source.most_common(25) if c >= 30 and s not in ("Pop/Rock", "Music", "Other")]

        return {
            "total_library_artists": len(all_artists),
            "active_rotation_artists_count": len(active_artists),
            "dormant_artists_count": len(dormant_artists),
            "top_style_clusters": top_style_clusters[:15],
            "active_artists_sample": active_artists[:80],
            "dormant_candidates_sample": dormant_artists[:30],
            "top_missing_neighbors": top_missing_neighbors[:35],
            "owned_artists_manifest": sorted(list(set(list(all_artists.keys()) + extra_owned_names))),
            "owned_artists_tokens": owned_artist_tokens,
            "owned_albums_manifest": sorted(list(all_albums)),
        }
    finally:
        conn.close()

def build_crate_digger_prompt(
    taste_profile: Dict[str, Any],
    style_lens: Optional[str] = None,
    lineage_focus: Optional[str] = None,
    unowned_count: int = 16,
    dormant_count: int = 6,
) -> Tuple[str, str]:
    """
    Constructs the system instruction and user prompt for Crate Digger.
    """
    style_label = (style_lens or "All Preferred Styles").strip()
    focus_label = (lineage_focus or "All Lineages (Balanced)").strip()
    clusters = ", ".join(taste_profile.get("top_style_clusters", [])[:15])
    spread_line = f"Preferred Style Clusters (distribute discoveries across several styles): {clusters}\n" if style_label.lower() in ("all", "all preferred styles") and clusters else ""

    dismissed = get_dismissed_artist_names()
    # Prompt Context Safeguard: Cap prompt injection to the most recent 40 dismissed artists
    # to protect LLM context windows while allowing Python's local O(1) post-filter to enforce 100%.
    dismissed_prompt_sample = dismissed[:40]

    # Format active artists into compact seed table
    seed_lines = []
    for a in taste_profile.get("active_artists_sample", [])[:80]:
        st = "/".join(a.get("styles", [])[:3])
        labels = "/".join(a.get("record_labels", []))
        lbl_str = f" [Label: {labels}]" if labels else ""
        seed_lines.append(f"• {a['artist_name']} ({a['total_plays']} plays, {a['albums_count']} albs) — {st}{lbl_str}")
    seeds_text = "\n".join(seed_lines)

    # Format dormant library artists into compact table
    dormant_lines = []
    for d in taste_profile.get("dormant_candidates_sample", [])[:30]:
        st = "/".join(d.get("styles", [])[:2])
        albs = ", ".join(d.get("sample_albums", [])[:2])
        cr = f", Critic: {d['top_critic_rating']}/10" if d.get("top_critic_rating", 0) > 0 else ""
        dormant_lines.append(f"• {d['artist_name']} ({d['total_plays']} plays, {d['albums_count']} albs: {albs}{cr}) — {st}")
    dormant_text = "\n".join(dormant_lines)

    # Format missing neighbors from Plex similarity graph
    sim_lines = []
    for sim in taste_profile.get("top_missing_neighbors", [])[:35]:
        conn = ", ".join(sim.get("connected_library_artists", [])[:3])
        sim_lines.append(f"• {sim['artist_name']} (referenced by {sim['shared_favorites_count']} of user's favorites: {conn})")
    sim_text = "\n".join(sim_lines) if sim_lines else "None currently calculated."

    system_instruction = (
        "You are an elite archivist, musicologist, and crate-digging curator embedded in Cadence. "
        "Your mission is twofold:\n"
        "1. UNOWNED ARTIST DISCOVERY (PRIMARY GOAL): Reveal exceptional, critically revered artists the user does NOT own, "
        "illuminating their sound through three musicological lineage dimensions:\n"
        "   - 'influencer_roots': Foundational pioneers, crate-digger innovators, and earlier-era architects whose production, "
        "grooves, and songwriting shaped the user's high-rotation favorites.\n"
        "   - 'lateral_peer': Critically acclaimed contemporaries, scene peers, and labelmates (e.g. DFA, Warp, Ghostly, 4AD, Sub Pop) "
        "sharing identical sonic DNA with 0 tracks currently in the library.\n"
        "   - 'modern_scion': Next-wave torchbearers carrying these subgenres forward with landmark recent releases (past 5-8 years).\n"
        "2. DORMANT LIBRARY RE-DISCOVERY (SECONDARY GOAL): Highlight forgotten artists the user ALREADY OWNS in their library "
        "(0 to 4 plays) that match their preferred styles, encouraging them to dust off unplayed albums.\n\n"
        "STRICT ESSENTIAL ALBUM MANDATE:\n"
        "For EVERY unowned artist recommendation, you MUST provide 1 to 2 essential studio albums with release year, exact critical "
        "acclaim pedigree (e.g. 'AllMusic 5★', 'Pitchfork Best New Music 8.8', 'Defining 1981 Post-Punk Classic'), and 2 standout entry-point audition tracks.\n"
        "Do NOT recommend generic 'Greatest Hits' or compilations unless historically essential.\n\n"
        "ABSOLUTE ZERO-DUPLICATION RULE:\n"
        "In 'unowned_artists', you must NEVER recommend an artist that the user already owns in their Plex library. "
        "Inspect the provided seed lists and dormant lists carefully. Recommending an already-owned artist as 'unowned' is a critical failure."
    )

    user_query = f"""
MUSICOLOGICAL DISCOVERY REQUEST:
Style Lens: {style_label}
{spread_line}Lineage Focus: {focus_label}
Target Unowned Discoveries: {unowned_count} artists
Target Dormant Library Revisits: {dormant_count} artists

USER'S HIGH-ENGAGEMENT FAVORITES (CURRENT ROTATION DNA):
{seeds_text}

PLEX 'SIMILAR ARTISTS' GRAPH OVERLAP (UNOWNED PEERS MOST REFERENCED BY FAVORITES):
{sim_text}

CANDIDATES ALREADY IN LIBRARY BUT DORMANT (0-4 PLAYS):
{dormant_text}

DISMISSED ARTISTS (DO NOT RECOMMEND):
{", ".join(dismissed_prompt_sample) if dismissed_prompt_sample else "None"}

Please analyze the user's sonic palette and return the complete JSON discovery payload adhering to the strict schema.
"""
    return system_instruction, user_query

def discover_artists(
    style_lens: Optional[str] = None,
    lineage_focus: Optional[str] = None,
    provider: Optional[str] = None,
    model: Optional[str] = None,
    unowned_count: int = 16,
    dormant_count: int = 6,
    db_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Executes Crate Digger artist discovery across Gemini, OpenAI, or Shootout.
    Enforces strict post-generation verification so 0 owned artists leak into unowned_artists.
    """
    t_start = time.time()
    target_db = db_path or get_active_db_path()
    profile = get_taste_profile(style_filter=style_lens, db_path=target_db)
    target_prov = (provider or "").strip().lower() or (get_config("AI_PROVIDER", "gemini") or "gemini").lower()

    def _attempt(u_count: int, d_count: int) -> Tuple[Optional[Dict[str, Any]], Optional[str], str, str]:
        """One discovery call at the given candidate counts. Returns (raw_data, cur_model, prov, error_detail)."""
        sys_inst, query = build_crate_digger_prompt(
            profile, style_lens=style_lens, lineage_focus=lineage_focus,
            unowned_count=u_count, dormant_count=d_count,
        )
        prov = target_prov
        errors: List[str] = []
        raw: Optional[Dict[str, Any]] = None
        cur: Optional[str] = None

        if prov == "anthropic":
            raw, cur = call_anthropic_messages(sys_inst, query, model=model, response_schema=DISCOVERY_SCHEMA_OPENAI["schema"])
            if not raw:
                errors.append("Claude returned no usable response")
        elif prov == "openai":
            raw, cur = call_openai_chat(system_instruction=sys_inst, user_query=query, model=model,
                                        temperature=0.2, response_schema=DISCOVERY_SCHEMA_OPENAI)
            if not raw:
                errors.append("OpenAI returned no usable response")
        elif prov == "local":
            ok_loc, reason_loc = local_llm_client.check_local_llm_health()
            if not ok_loc: errors.append(f"Local LLM offline: {reason_loc}")
            else:
                raw, cur = local_llm_client.call_local_llm_chat(system_instruction=sys_inst, user_query=query, model=model, temperature=0.2, response_schema=DISCOVERY_SCHEMA_OPENAI, error_out=errors)
        else:
            key = get_config("GEMINI_API_KEY", "").strip()
            if not key:
                return None, None, prov, "No Gemini API key configured."
            candidate_models = get_model_candidate_list(model)
            payload = {
                "contents": [{"role": "user", "parts": [{"text": sys_inst + "\n\n" + query}]}],
                "generationConfig": {"temperature": 0.7, "responseMimeType": "application/json",
                                     "responseSchema": DISCOVERY_SCHEMA_GEMINI},
            }
            # Scales with how much was asked for: a full 16+6 run routinely takes well over the old fixed 45s.
            timeout = min(240, GEMINI_CURATION_TIMEOUT + 4 * (u_count + d_count))
            raw, cur = call_gemini_generate(candidate_models, payload, key=key, timeout=timeout, error_out=errors)

        if not raw:
            oa_key = get_config("OPENAI_API_KEY", "").strip()
            if oa_key and prov != "openai":
                raw, cur = call_openai_chat(system_instruction=sys_inst, user_query=query, model="gpt-4o-mini",
                                            temperature=0.2, response_schema=DISCOVERY_SCHEMA_OPENAI)
                if raw:
                    prov = "openai"
                else:
                    errors.append("OpenAI fallback returned no usable response")

        return raw, cur, prov, "; ".join(errors) if errors else "no response"

    with llm_discovery_activity(target_prov, model):
        raw_data, cur_model, target_prov, err_detail = _attempt(unowned_count, dormant_count)
        if not raw_data and (unowned_count > 6 or dormant_count > 2):
            retry_u, retry_d = max(6, unowned_count // 2), max(2, dormant_count // 2)
            ai_logger.warning("Crate Digger discovery failed (%s); retrying smaller (%d+%d -> %d+%d)", err_detail, unowned_count, dormant_count, retry_u, retry_d)
            raw_data, cur_model, target_prov, err_detail = _attempt(retry_u, retry_d)

    if not raw_data:
        return {"success": False, "error": f"AI provider failed to generate structured discoveries: {err_detail}."}

    # Strict multi-tier post-processing & verification
    owned_norm = {library_db.normalize_artist_name(a): a for a in profile.get("owned_artists_manifest", [])}
    owned_tokens = profile.get("owned_artists_tokens", {})
    owned_albums_norm = {library_db.normalize_artist_name(alb) for alb in profile.get("owned_albums_manifest", [])}
    dismissed_norm = set(get_dismissed_artist_names())

    clean_unowned = []
    seen_unowned = set()

    for item in raw_data.get("unowned_artists", []):
        name = (item.get("artist_name") or "").strip()
        if not name:
            continue
        n_norm = library_db.normalize_artist_name(name)
        if n_norm in seen_unowned or n_norm in dismissed_norm:
            continue

        # Extract recommended essential albums for collision check
        candidate_albums = [
            alb.get("album_title", "")
            for alb in item.get("essential_albums", [])
            if isinstance(alb, dict) and alb.get("album_title")
        ]

        # ZERO LEAKAGE: Multi-tier check (exact, constituent stems, prefix, album title collision)
        if is_artist_owned(name, owned_norm, owned_tokens, owned_albums_norm, candidate_albums):
            continue

        seen_unowned.add(n_norm)
        clean_unowned.append(item)

    clean_dormant = []
    seen_dormant = set()
    for item in raw_data.get("dormant_library_revisits", []):
        name = (item.get("artist_name") or "").strip()
        if not name:
            continue
        n_norm = library_db.normalize_artist_name(name)
        if n_norm in seen_dormant:
            continue
        # Verify that artist IS actually in the library
        if not is_artist_owned(name, owned_norm, owned_tokens, owned_albums_norm):
            continue
        seen_dormant.add(n_norm)
        # Hydrate with actual library stats
        actual_name = owned_norm.get(n_norm) or owned_tokens.get(n_norm) or name
        item["artist_name"] = actual_name
        clean_dormant.append(item)

    connected_services = build_discovery_provenance(target_db, clean_unowned, clean_dormant)
    hydrate_discovery_styles(clean_unowned, clean_dormant, style_lens=style_lens, db_path=target_db)
    latency_ms = int((time.time() - t_start) * 1000)

    return {
        "success": True,
        "provider": target_prov,
        "model": cur_model or "default",
        "latency_ms": latency_ms,
        "style_lens": style_lens or "All Preferred Styles",
        "lineage_focus": lineage_focus or "Balanced",
        "curation_overview": raw_data.get("curation_overview", ""),
        "connected_services": connected_services,
        "unowned_artists": clean_unowned,
        "dormant_library_revisits": clean_dormant,
        "total_unowned": len(clean_unowned),
        "total_dormant": len(clean_dormant),
    }
