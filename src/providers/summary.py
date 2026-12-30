#!/usr/bin/env python3
"""
Provider Data Telemetry & Usage Summary Aggregator for Cadence.
Extracts live highlights of what data is currently pulled and how it is used
across music, biometric, fitness, intelligence, and AI providers.
Standard library only: zero external dependencies.
"""
from datetime import date
from typing import Dict, Any, List, Optional
import os
import time
import config
import library_db
import oura_telemetry
import scrobble_health
from providers.listenbrainz_summary import get_listenbrainz_summary as _get_listenbrainz_summary


def _format_num(n: Optional[int]) -> str:
    if n is None:
        return "0"
    return f"{n:,}"


def _format_relative_sync_age(age_hours: Optional[float], day_str: Optional[str] = None) -> str:
    if age_hours is None or age_hours < 0:
        return "Not yet synced"
    if age_hours < (1.0 / 60.0):
        rel = "Updated just now"
    elif age_hours < 1.0:
        rel = f"Updated {max(1, int(round(age_hours * 60)))}m ago"
    elif age_hours < 24.0:
        rel = f"Updated {age_hours:.1f}h ago"
    else:
        rel = f"Cached ({int(age_hours / 24)}d old)"
    return f"Day {day_str} • {rel}" if day_str else rel


def _get_plex_summary() -> Dict[str, Any]:
    enable_plex = config.get_config("ENABLE_PLEX", "true").lower() in ("true", "1", "yes")
    plex_configured = bool(config.PLEX_TOKEN and config.PLEX_URL)
    status = "connected" if (enable_plex and plex_configured) else ("disabled" if not enable_plex else "unconfigured")
    
    stats = library_db.get_library_stats(db_path=config.DB_PATH) if plex_configured else {}
    tot_tracks = stats.get("total_tracks") or 0
    sonic_tracks = stats.get("sonic_tracks") or 0
    sonic_pct = stats.get("sonic_coverage_pct") or 0.0
    mood_tracks = stats.get("mood_tracks") or 0
    mood_pct = stats.get("mood_coverage_pct") or 0.0
    unique_moods = stats.get("unique_moods_count") or 0
    rated_tracks = stats.get("rated_tracks") or 0
    loudness_tracks = stats.get("loudness_tracks") or 0
    loudness_pct = stats.get("loudness_coverage_pct") or 0.0
    
    headline = f"{_format_num(tot_tracks)} tracks • {_format_num(sonic_tracks)} sonic ({sonic_pct}%) • {unique_moods} moods • {_format_num(rated_tracks)} ratings"
    
    samples = [
        {"label": "Library Size", "value": f"{_format_num(tot_tracks)} tracks ({_format_num(stats.get('total_albums') or 0)} albums)"},
        {"label": "Sonic Analysis", "value": f"{_format_num(sonic_tracks)} analyzed ({sonic_pct}%)"},
        {"label": "Acoustic Moods", "value": f"{unique_moods} unique tags ({mood_pct}% tracks)"},
        {"label": "User Ratings", "value": f"{_format_num(rated_tracks)} 5-star ratings"},
        {"label": "Loudness Scan", "value": f"{_format_num(loudness_tracks)} ReplayGain ({loudness_pct}%)"},
    ]
    
    sample_moods = stats.get("sample_moods") or []
    if sample_moods:
        samples.append({"label": "Sample Moods", "value": ", ".join(sample_moods[:4])})
        
    return {
        "provider_id": "plex",
        "display_name": "Plex Media Server",
        "category": "music",
        "status": status,
        "headline": headline,
        "active_usage": "Primary library index, acoustic distance transitions, mood clustering, and playlist publishing.",
        "sample_highlights": samples,
        "freshness": "In sync with local SQLite cache",
    }


def _get_navidrome_summary() -> Dict[str, Any]:
    enable_nav = config.get_config("ENABLE_NAVIDROME", "false").lower() in ("true", "1", "yes")
    nav_url = config.get_config("NAVIDROME_URL", "")
    nav_user = config.get_config("NAVIDROME_USER", "")
    nav_configured = bool(nav_url and nav_user)
    status = "connected" if (enable_nav and nav_configured) else ("disabled" if not enable_nav else "unconfigured")
    
    db_stats = dict(library_db.get_library_stats(db_path=config.NAVIDROME_DB_PATH)) if nav_configured else {}
    if enable_nav and nav_configured:
        try:
            import navidrome_client
            live = navidrome_client.get_navidrome_library_stats()
            if live and live.get("connected"):
                for k in ("total_tracks", "total_albums", "total_artists", "genre_tracks", "genre_coverage_pct", "rated_tracks", "starred_tracks", "latency_ms", "server_version"):
                    if live.get(k) is not None:
                        db_stats[k] = live[k]
        except Exception:
            pass

    tot_tracks = db_stats.get("total_tracks") or 0
    tot_albums = db_stats.get("total_albums") or 0
    tot_artists = db_stats.get("total_artists") or 0
    genre_pct = db_stats.get("genre_coverage_pct") or 0.0
    rated_tracks = db_stats.get("rated_tracks") or 0
    starred_tracks = db_stats.get("starred_tracks") or 0
    latency = db_stats.get("latency_ms")
    version = db_stats.get("server_version", "")
    
    headline = f"{_format_num(tot_tracks)} tracks • {_format_num(tot_albums)} albums • {_format_num(rated_tracks)} ratings • {_format_num(starred_tracks)} starred"
    
    samples = [
        {"label": "Library Size", "value": f"{_format_num(tot_tracks)} tracks ({_format_num(tot_artists)} artists)"},
        {"label": "Albums & Folders", "value": f"{_format_num(tot_albums)} albums"},
        {"label": "User Ratings", "value": f"{_format_num(rated_tracks)} 5-star ratings"},
        {"label": "Starred Tracks", "value": f"{_format_num(starred_tracks)} favorites"},
        {"label": "Genre Coverage", "value": f"{genre_pct}% tagged"},
    ]
    if latency:
        samples.append({"label": "API Ping", "value": f"{latency} ms"})
    if version:
        samples.append({"label": "Navidrome Build", "value": f"v{version}"})
    
    return {
        "provider_id": "navidrome",
        "display_name": "Navidrome (Subsonic API)",
        "category": "music",
        "status": status,
        "headline": headline,
        "active_usage": "Dual-push mirror target, OpenSubsonic playback stream, and bidirectional 5-star rating sync.",
        "sample_highlights": samples,
        "freshness": "Synced via Subsonic API",
    }


def _get_jellyfin_summary() -> Dict[str, Any]:
    enable_jf = config.get_config("ENABLE_JELLYFIN", "false").lower() in ("true", "1", "yes")
    configured = bool(config.get_config("JELLYFIN_URL", "") and config.get_config("JELLYFIN_API_KEY", ""))
    status = "connected" if (enable_jf and configured) else ("disabled" if not enable_jf else "unconfigured")
    stats = dict(library_db.get_library_stats(db_path=config.JELLYFIN_DB_PATH)) if configured else {}
    tracks, albums, artists = (stats.get(k) or 0 for k in ("total_tracks", "total_albums", "total_artists"))
    return {
        "provider_id": "jellyfin",
        "display_name": "Jellyfin Media Server",
        "category": "music",
        "status": status,
        "headline": f"{_format_num(tracks)} tracks \u2022 {_format_num(albums)} albums",
        "active_usage": "Playlist push target and optional main library. Jellyfin has no star ratings, so ratings sync stays Plex and Navidrome only.",
        "sample_highlights": [
            {"label": "Library Size", "value": f"{_format_num(tracks)} tracks ({_format_num(artists)} artists)"},
            {"label": "Albums", "value": f"{_format_num(albums)} albums"},
        ],
        "freshness": "Synced via Jellyfin API",
    }


from providers.biometrics_summary import (
    get_readiness_csv_summary as _get_readiness_csv_summary,
    get_oura_summary as _get_oura_summary,
    get_whoop_summary as _get_whoop_summary,
    get_hevy_summary as _get_hevy_summary,
    sleep_window_label as _sleep_window_label,
    stress_label as _stress_label,
)


def _get_lastfm_summary() -> Dict[str, Any]:
    username = config.get_config("LASTFM_USERNAME", "")
    status = "connected" if config.lastfm_enabled() else "disabled"

    headline = f"Cultural listening graph active for @{username}" if username else "Last.fm Cultural Graph"
    intelligence = "Crowd tags, artist similarity, loved tracks"
    freshness = "Last.fm Web API 2.0"

    lfm_health = scrobble_health.current_status().get("providers", {}).get("lastfm") or {}
    if config.lastfm_enabled() and lfm_health.get("stale"):
        if lfm_health.get("error_kind") == "pro_required":
            status = "error"
            headline = "Last.fm Pro required for API read access (Error 33)"
            freshness = "Blocked (Error 33)"
            intelligence = "Blocked — Last.fm Pro required (use ListenBrainz)"
        else:
            status = "warning"
            headline = f"Last.fm sync degraded for @{username}" if username else "Last.fm sync degraded"
            freshness = lfm_health.get("reason") or "Stale"

    samples = [
        {"label": "Account", "value": f"@{username}" if username else "Not configured"},
        {"label": "Scrobble Mode", "value": config.get_config("LASTFM_SCROBBLE_MODE", "both")},
        {"label": "Intelligence", "value": intelligence},
    ]

    return {
        "provider_id": "lastfm",
        "display_name": "Last.fm (Cultural Graph)",
        "category": "intelligence",
        "status": status,
        "headline": headline,
        "active_usage": "Cross-references media library with global listening trends to surface forgotten gems in Crate Digger.",
        "sample_highlights": samples,
        "freshness": freshness,
    }


def _get_audiomuse_summary() -> Dict[str, Any]:
    am_enabled = config.get_config("AUDIOMUSE_ENABLED", "false").lower() in ("true", "1", "yes")
    status = "connected" if am_enabled else "disabled"
    
    headline = "Local neural audio embeddings (CLAP) & acoustic feature extraction"
    samples = [
        {"label": "Engine", "value": "AudioMuse-AI Local Neural Embeddings"},
        {"label": "Features", "value": "CLAP vectors, energy, danceability, valence, bpm"},
        {"label": "State", "value": "Enabled" if am_enabled else "Standby (Plex Sonic active)"},
    ]
    
    return {
        "provider_id": "audiomuse",
        "display_name": "AudioMuse-AI (Local Neural)",
        "category": "intelligence",
        "status": status,
        "headline": headline,
        "active_usage": "Local neural audio embeddings and harmonic transitions when Plex sonic analysis is unavailable.",
        "sample_highlights": samples,
        "freshness": "Local Subsonic / OpenSubsonic agent",
    }


def _get_ai_curators_summary() -> Dict[str, Any]:
    ai_provider = config.AI_PROVIDER
    shootout_partner = config.AI_SHOOTOUT_PARTNER
    
    samples = [
        {"label": "Default Engine", "value": ai_provider.upper()},
        {"label": "Shootout Partner", "value": shootout_partner.upper() if shootout_partner else "Automatic"},
        {"label": "Candidate Scoring", "value": "Vibe archetypes, harmonic flow, biometric pacing"},
    ]
    
    return {
        "provider_id": "ai_curators",
        "display_name": "AI Curators & Dual Shootout",
        "category": "ai",
        "status": "connected",
        "headline": f"Default: {ai_provider.upper()} • Shootout Partner: {(shootout_partner or 'Automatic').upper()}",
        "active_usage": "Deep thematic candidate ranking, vibe classification, and Dual Shootout comparative curation.",
        "sample_highlights": samples,
        "freshness": "Google AI Studio, Anthropic & OpenAI REST APIs",
    }


def get_all_provider_summaries() -> Dict[str, Dict[str, Any]]:
    """
    Returns unified telemetry and usage summaries across all registered providers.
    Non-blocking: reads from local SQLite caches, configs, and active state.
    """
    return {
        "plex": _get_plex_summary(),
        "navidrome": _get_navidrome_summary(),
        "jellyfin": _get_jellyfin_summary(),
        "readiness_csv": _get_readiness_csv_summary(),
        "oura": _get_oura_summary(),
        "whoop": _get_whoop_summary(),
        "hevy": _get_hevy_summary(),
        "lastfm": _get_lastfm_summary(),
        "listenbrainz": _get_listenbrainz_summary(),
        "audiomuse": _get_audiomuse_summary(),
        "ai_curators": _get_ai_curators_summary(),
    }
