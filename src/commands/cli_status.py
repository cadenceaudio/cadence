"""The --status telemetry and --health commands.

Moved out of cli_actions.main(); each run_<flag>(args) returns True when the original block returned.
"""
import concurrent.futures
import json
import logging
import os
import time

from commands.cli_common import emit_json
import ai_dj
from dj.usage_report import ai_usage_payload
from dj.icloud_playlist_retention import (
    get_icloud_playlists_max_age_days,
    get_icloud_playlists_max_count,
    get_icloud_playlists_scope,
    get_icloud_playlists_stats,
)
from dj import audiomuse_client, progress as dj_progress
import config
from core import servers
from core.credential_vault import vault
import daily_pulse
from core import edition
equilibrium_bridge = None
try:
    import equilibrium_bridge
except ImportError:
    pass
import hevy_bridge
import library_db
import live_readiness
import navidrome_client
import plex_client
from providers.music.registry import get_music_registry
from providers.biometrics.registry import get_biometric_registry
import providers.summary
import ratings_sync
import readiness
from state.repository import StateRepository
import weather_context
import whoop_client
from commands import status_cache

logger = logging.getLogger(__name__)


def _safe(fn, default=None, name=None, warnings=None):
    try:
        return fn()
    except Exception as exc:
        field_name = name or getattr(fn, "__name__", "field")
        msg = f"Failed resolving {field_name}: {exc}"
        logger.debug(msg, exc_info=True)
        if warnings is not None:
            warnings.append(msg)
        return default


def _read_sync_progress(warnings=None):
    if not os.path.exists(config.SYNC_PROGRESS_FILE):
        return None
    try:
        with open(config.SYNC_PROGRESS_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    except Exception as exc:
        logger.debug("Failed reading sync progress: %s", exc)
        if warnings is not None:
            warnings.append(f"sync_progress read error: {exc}")
        return None


def run_status(args):
    enable_plex = config.get_config("ENABLE_PLEX", "true").lower() in ("true", "1", "yes")
    enable_navidrome = config.get_config("ENABLE_NAVIDROME", "false").lower() in ("true", "1", "yes")
    enable_jellyfin = servers.is_enabled("jellyfin")
    active_source = servers.main_server()

    plex_ok = enable_plex and bool(config.PLEX_TOKEN and config.PLEX_URL)
    navidrome_ok = enable_navidrome and bool(config.get_config("NAVIDROME_URL") and config.get_config("NAVIDROME_USER"))
    jellyfin_ok = bool(config.get_config("JELLYFIN_URL") and config.get_config("JELLYFIN_API_KEY"))
    gemini_key_present = bool(config.GEMINI_API_KEY)
    openai_key_present = bool(config.OPENAI_API_KEY)
    gemini_ok = gemini_key_present and config.ENABLE_GEMINI
    openai_ok = openai_key_present and config.ENABLE_OPENAI
    anthropic_key_present = bool(config.ANTHROPIC_API_KEY)
    anthropic_ok = anthropic_key_present and config.ENABLE_ANTHROPIC
    from dj import local_llm_client
    local_llm_ok = local_llm_client.is_local_llm_configured()
    local_llm_key_present = bool(local_llm_client.local_llm_api_key())
    ai_ok = bool(gemini_ok or openai_ok or anthropic_ok or local_llm_ok or config.ENABLE_OLLAMA)
    active_db = config.get_active_db_path()
    stats = library_db.get_library_stats(db_path=active_db)
    watermark_info = library_db.get_sync_watermark(config.PLEX_MUSIC_SECTION_ID) if config.PLEX_MUSIC_SECTION_ID else {}
    nav_watermark = library_db.get_sync_watermark("navidrome_library", db_path=config.NAVIDROME_DB_PATH) if enable_navidrome else {}
    jellyfin_watermark = library_db.get_sync_watermark("jellyfin_library", db_path=config.JELLYFIN_DB_PATH) if enable_jellyfin else {}

    has_pending = False
    pending_summary = None
    try:
        env = StateRepository().load_staged_playlist()
        if env and (len(env.active_candidate.tracks) > 0 or (env.candidate_b and len(env.candidate_b.tracks) > 0)):
            has_pending = True
            active = env.active_candidate
            pending_summary = {
                "title": active.playlist_title,
                "track_count": active.track_count,
                "duration_minutes": active.duration_minutes,
                "rationale": active.rationale,
            }
    except Exception:
        if os.path.exists(config.PENDING_PLAYLIST_JSON):
            try:
                with open(config.PENDING_PLAYLIST_JSON, "r", encoding="utf-8") as f:
                    p_data = json.load(f)
                    raw_trks = p_data.get("tracks") or []
                    if len(raw_trks) > 0:
                        has_pending = True
                        pending_summary = {
                            "title": p_data.get("title"),
                            "track_count": len(raw_trks),
                            "duration_minutes": p_data.get("duration_minutes"),
                            "rationale": p_data.get("rationale"),
                        }
            except Exception:
                pass

    warnings = []

    # Run slow/network operations concurrently, each with its own time budget. Slow fields fall back
    # to their last good value (flagged stale) instead of null, so a big library never reads as offline.
    network_results = {}
    tasks = {}
    budgets = {}
    SLOW_BUDGET = 8.0
    FRESH_SECONDS = 60.0  # a slow field fetched within the last minute is reused, keeping frequent polls fast
    fresh = {}
    for tname in ("nav_live_stats", "provider_summaries"):
        cached, saved_at = status_cache.load(tname)
        if cached and saved_at and time.time() - saved_at < FRESH_SECONDS:
            fresh[tname] = cached
    executor = concurrent.futures.ThreadPoolExecutor(max_workers=6)
    if enable_navidrome and "nav_live_stats" not in fresh:
        tasks["nav_live_stats"] = executor.submit(_safe, navidrome_client.get_navidrome_library_stats, default=None, name="nav_live_stats", warnings=warnings)
        budgets["nav_live_stats"] = SLOW_BUDGET
    if config.get_config("AUDIOMUSE_URL", "") or config.get_config("AUDIOMUSE_ENABLED", "false").lower() in ("true", "1", "yes"):
        tasks["audiomuse_status"] = executor.submit(_safe, lambda: audiomuse_client.get_audiomuse_status(timeout=1.5), default=None, name="audiomuse_status", warnings=warnings)
    if plex_ok:
        tasks["current_user"] = executor.submit(_safe, plex_client.get_current_user, default=None, name="current_user", warnings=warnings)
        tasks["home_users"] = executor.submit(_safe, lambda: plex_client.get_home_users().get("users", []), default=[], name="home_users", warnings=warnings)
    if config.get_config("ENABLE_RATINGS_SYNC", "true").lower() in ("true", "1", "yes"):
        tasks["ratings_sync"] = executor.submit(_safe, ratings_sync.get_ratings_sync_status, default={}, name="ratings_sync_status", warnings=warnings)
    if "provider_summaries" not in fresh:
        tasks["provider_summaries"] = executor.submit(_safe, providers.summary.get_all_provider_summaries, default={}, name="provider_data_summaries", warnings=warnings)
        budgets["provider_summaries"] = SLOW_BUDGET
    if equilibrium_bridge is not None and not edition.is_public_edition() and equilibrium_bridge.is_enabled() and config.get_config("EQUILIBRIUM_BRIDGE_URL", "").strip():
        tasks["eq_bridge_refresh"] = executor.submit(
            _safe,
            lambda: equilibrium_bridge.load_raw_bridge_payload(allow_lan=True),
            default=None,
            name="eq_bridge_refresh",
            warnings=warnings,
        )
        budgets["eq_bridge_refresh"] = 1.6
    network_results.update(fresh)

    started = time.monotonic()
    for tname, fut in tasks.items():
        remaining = max(0.0, started + budgets.get(tname, 2.5) - time.monotonic())
        try:
            network_results[tname] = fut.result(timeout=remaining)
        except concurrent.futures.TimeoutError:
            network_results[tname] = None
            warnings.append(f"{tname} timed out after {budgets.get(tname, 2.5):g}s budget")
        except Exception as exc:
            network_results[tname] = None
            warnings.append(f"{tname} task error: {exc}")
    executor.shutdown(wait=False, cancel_futures=True)

    for tname in ("nav_live_stats", "provider_summaries"):
        if tname not in tasks:
            continue
        val = network_results.get(tname)
        if val:
            status_cache.store(tname, val)
        else:
            cached, saved_at = status_cache.load(tname)
            if cached:
                network_results[tname] = dict(cached, stale=True, stale_since=saved_at) if tname == "nav_live_stats" else cached
                warnings.append(f"{tname}: showing last good value")

    nav_live_stats = network_results.get("nav_live_stats")
    plex_library_stats = library_db.get_library_stats(db_path=config.DB_PATH) if enable_plex else None
    music_capabilities = get_music_registry().get_capabilities()
    biometric_capabilities = get_biometric_registry().get_capabilities()

    navidrome_library_stats = None
    if enable_navidrome:
        nav_db_stats = dict(library_db.get_library_stats(db_path=config.NAVIDROME_DB_PATH))
        if nav_live_stats and nav_live_stats.get("connected"):
            for stat_k in (
                "total_tracks", "total_albums", "total_artists", "genre_tracks", "genre_albums",
                "track_genre_coverage_pct", "album_genre_coverage_pct", "genre_coverage_pct",
                "rated_tracks", "starred_tracks"
            ):
                if nav_live_stats.get(stat_k) is not None:
                    if nav_db_stats.get(stat_k, 0) == 0 or stat_k in ("track_genre_coverage_pct", "album_genre_coverage_pct", "genre_coverage_pct"):
                        nav_db_stats[stat_k] = nav_live_stats[stat_k]
        # Enrich Navidrome Sonic coverage from single AudioMuse query
        am_stat = network_results.get("audiomuse_status")
        if am_stat and am_stat.get("status") == "ok":
            tot_t = max(1, int(nav_db_stats.get("total_tracks") or 1))
            if am_stat.get("is_scanning"):
                am_pct = float(am_stat.get("progress_pct") or 0.0)
                am_proc = int(am_stat.get("processed_items") or round(tot_t * (am_pct / 100.0)))
                nav_db_stats["sonic_coverage_pct"] = round(am_pct, 1)
                nav_db_stats["sonic_tracks"] = am_proc
            else:
                am_proc = int(am_stat.get("processed_items") or tot_t)
                nav_db_stats["sonic_tracks"] = am_proc
                nav_db_stats["sonic_coverage_pct"] = 100.0 if nav_db_stats.get("total_tracks", 0) > 0 else 0.0
        navidrome_library_stats = nav_db_stats
        if active_source == "navidrome":
            stats = navidrome_library_stats

    jellyfin_library_stats = library_db.get_library_stats(db_path=config.JELLYFIN_DB_PATH) if enable_jellyfin else None
    if enable_jellyfin and active_source == "jellyfin":
        stats = jellyfin_library_stats

    eq_readiness = _safe(
        lambda: live_readiness.resolve_live_readiness(),
        default=None,
        name="live_readiness",
        warnings=warnings,
    ) or readiness.get_living_readiness()

    try:
        icloud_pl_stats = (
            {"playlist_count": 0, "file_count": 0}
            if os.environ.get("CADENCE_ENV") == "test"
            else get_icloud_playlists_stats()
        )
    except Exception:
        icloud_pl_stats = {"playlist_count": 0, "file_count": 0}

    emit_json({
        "success": True,
        "warnings": warnings,
        "enable_plex": enable_plex,
        "library_source": active_source,
        "plex_configured": plex_ok,
        "enable_navidrome": enable_navidrome,
        "navidrome_configured": bool(config.get_config("NAVIDROME_URL") and config.get_config("NAVIDROME_USER")),
        "navidrome_url": config.get_config("NAVIDROME_URL", ""),
        "navidrome_user": config.get_config("NAVIDROME_USER", ""),
        "navidrome_mirror_push": enable_navidrome and (config.get_config("NAVIDROME_MIRROR_PUSH", "false").lower() in ("true", "1", "yes")),
        "enable_jellyfin": enable_jellyfin,
        "jellyfin_configured": jellyfin_ok,
        "jellyfin_url": config.get_config("JELLYFIN_URL", ""),
        "jellyfin_user": config.get_config("JELLYFIN_USER", ""),
        "push_to_jellyfin": config.get_config("PUSH_TO_JELLYFIN", "false").lower() in ("true", "1", "yes"),
        "jellyfin_library_stats": jellyfin_library_stats,
        "enabled_servers": servers.enabled_servers(),
        "max_active_servers": servers.MAX_ACTIVE,
        "enable_ratings_sync": config.get_config("ENABLE_RATINGS_SYNC", "true").lower() in ("true", "1", "yes"),
        "enable_lastfm": config.lastfm_enabled(),
        "enable_playlisty": config.get_config("ENABLE_PLAYLISTY", "false").lower() in ("true", "1", "yes"),
        "playlisty_handoff_mode": config.get_config("PLAYLISTY_HANDOFF_MODE", "plif_preview"),
        "playlisty_shortcut_name": config.get_config("PLAYLISTY_SHORTCUT_NAME", "Cadence to Apple Music"),
        "auto_export_icloud_playlists": config.get_config("AUTO_EXPORT_ICLOUD_PLAYLISTS", "false").lower() in ("true", "1", "yes"),
        "icloud_playlists_scope": get_icloud_playlists_scope(),
        "icloud_playlists_max_count": get_icloud_playlists_max_count(),
        "icloud_playlists_max_age_days": get_icloud_playlists_max_age_days(),
        "icloud_playlists_count": icloud_pl_stats.get("playlist_count", 0),
        "icloud_playlists_file_count": icloud_pl_stats.get("file_count", 0),
        "push_to_plex": config.get_config("PUSH_TO_PLEX", "true").lower() in ("true", "1", "yes"),
        "push_to_navidrome": config.get_config("PUSH_TO_NAVIDROME", config.get_config("NAVIDROME_MIRROR_PUSH", "false")).lower() in ("true", "1", "yes"),
        "daily_pulse_window": int(config.get_config("DAILY_PULSE_WINDOW", "5") or "5"),
        "ai_playlist_retention_limit": int(config.get_config("AI_PLAYLIST_RETENTION_LIMIT", "20") or "20"),
        "navidrome_stats": nav_live_stats,
        "plex_library_stats": plex_library_stats,
        "navidrome_library_stats": navidrome_library_stats,
        "ratings_sync_status": network_results.get("ratings_sync") or {},
        "ai_configured": ai_ok,
        "ai_provider": config.AI_PROVIDER,
        "gemini_configured": gemini_ok,
        "openai_configured": openai_ok,
        "anthropic_configured": anthropic_ok,
        "enable_gemini": config.ENABLE_GEMINI,
        "enable_openai": config.ENABLE_OPENAI,
        "enable_anthropic": config.ENABLE_ANTHROPIC,
        "gemini_key_present": gemini_key_present,
        "openai_key_present": openai_key_present,
        "anthropic_key_present": anthropic_key_present,
        "anthropic_model": config.ANTHROPIC_MODEL,
        "local_llm_configured": local_llm_ok,
        "local_llm_online": bool(local_llm_ok and local_llm_client.check_local_llm_health()[0]),
        "enable_local_llm": local_llm_client.is_local_llm_enabled(),
        "local_llm_base_url": local_llm_client.local_llm_base_url(),
        "local_llm_model": local_llm_client.local_llm_model(),
        "local_llm_timeout": int(local_llm_client.local_llm_timeout()),
        "local_llm_candidate_cap": local_llm_client.local_llm_candidate_cap(),
        "local_llm_key_present": local_llm_key_present,
        "active_llm_activity": dj_progress.read_llm_activity(),
        "cadence_fit_model": config.CADENCE_FIT_MODEL,
        "ai_shootout_partner": config.AI_SHOOTOUT_PARTNER,
        "server_name": config.PLEX_SERVER_NAME or "Plex Media Server",
        "server_url": config.PLEX_URL,
        "machine_identifier": config.PLEX_MACHINE_IDENTIFIER,
        "web_url": plex_client.resolve_local_web_url(config.PLEX_URL, config.PLEX_MACHINE_IDENTIFIER),
        "has_pending_playlist": has_pending,
        "pending_playlist": pending_summary,
        "library_stats": stats,
        "watermark": watermark_info,
        "navidrome_watermark": nav_watermark,
        "jellyfin_watermark": jellyfin_watermark,
        "equilibrium_available": bool(config.is_equilibrium_available() or eq_readiness),
        "equilibrium_installed": config.is_equilibrium_available(),
        "equilibrium_bridge": _safe(
            lambda: equilibrium_bridge.get_bridge_status() if (equilibrium_bridge is not None and not edition.is_public_edition()) else {},
            default={},
            name="equilibrium_bridge",
            warnings=warnings,
        ),
        "apple_health_available": readiness.has_apple_health_data(),
        "equilibrium_readiness": eq_readiness,
        "oura_oauth_connected": bool(config.get_oura_config().get("refresh_token") or config.get_oura_config().get("access_token")),
        "oura_client_id": config.get_oura_config().get("client_id", ""),
        "oura_configured": bool(config.get_oura_token() or config.get_oura_config().get("refresh_token")),
        "whoop_configured": bool(whoop_client.WhoopClient().is_configured()),
        "hevy_configured": _safe(lambda: hevy_bridge.get_hevy_api_key_info()["configured"], default=False, name="hevy_configured", warnings=warnings),
        "hevy_source": _safe(lambda: hevy_bridge.get_hevy_api_key_info()["source"], default=None, name="hevy_source", warnings=warnings),
        "hevy_routines_available": _safe(lambda: bool(hevy_bridge.get_all_hevy_routines()), default=False, name="hevy_routines_available", warnings=warnings),
        "hevy_status": _safe(lambda: hevy_bridge.get_hevy_status(), default={}, name="hevy_status", warnings=warnings),
        "athlete_profile": {
            "athlete_name": getattr(config, "ATHLETE_NAME", ""),
            "user_location": getattr(config, "USER_LOCATION", ""),
            "baseline_wake_time": getattr(config, "BASELINE_WAKE_TIME", "07:00"),
            "baseline_bedtime": getattr(config, "BASELINE_BEDTIME", "23:00"),
            "baseline_workout_time": getattr(config, "BASELINE_WORKOUT_TIME", "flexible"),
            "baseline_energy_vibe": getattr(config, "BASELINE_ENERGY_VIBE", "balanced"),
        },
        "weather": _safe(lambda: weather_context.get_current_weather(), default=None, name="weather", warnings=warnings),
        "workout_alignment": _safe(lambda: hevy_bridge.get_today_workout_alignment(readiness_ctx=eq_readiness), default=None, name="workout_alignment", warnings=warnings),
        "daily_pulse_status": _safe(lambda: daily_pulse.get_daily_pulse_status(), default={}, name="daily_pulse_status", warnings=warnings),
        "default_dual_compare": config.DEFAULT_DUAL_COMPARE,
        "sonic_bridges_enabled": config.get_config("SONIC_BRIDGES_ENABLED", "true").strip().lower() not in ("false", "0", "no", "off"),
        "sonic_bridge_mode": config.get_config("SONIC_BRIDGE_MODE", getattr(config, "SONIC_BRIDGE_MODE", "balanced")),
        "daily_pulse_bridge_mode": config.get_config("DAILY_PULSE_BRIDGE_MODE", getattr(config, "DAILY_PULSE_BRIDGE_MODE", "balanced")),
        "cadence_fit_bridge_mode": config.get_config("CADENCE_FIT_BRIDGE_MODE", getattr(config, "CADENCE_FIT_BRIDGE_MODE", "subtle")),
        "curation_method": config.get_config("CURATION_METHOD", getattr(config, "CURATION_METHOD", "adaptive")),
        "daily_pulse_method": config.get_config("DAILY_PULSE_METHOD", getattr(config, "DAILY_PULSE_METHOD", "context_archetype")),
        "cadence_fit_method": config.get_config("CADENCE_FIT_METHOD", getattr(config, "CADENCE_FIT_METHOD", "auto_routine")),
        "ai_usage": _safe(lambda: ai_usage_payload(), default={}, name="ai_usage", warnings=warnings),
        "vault": _safe(lambda: vault.status(), default={"state": "UNINITIALIZED", "configured_key_names": []}, name="vault", warnings=warnings),
        "excluded_genres": config.EXCLUDED_GENRES,
        "artist_cap_policy": config.get_config("ARTIST_CAP_POLICY", "dynamic"),
        "enable_cooldown_history": config.get_config("ENABLE_COOLDOWN_HISTORY", "true").lower() in ("true", "1", "yes"),
        "artist_cooldown_days": config._parse_cooldown_days(config.get_config("ARTIST_COOLDOWN_DAYS", "21")),
        "cooldown_bypass_artists": [a.strip().lower() for a in config.get_config("COOLDOWN_BYPASS_ARTISTS", "").split(",") if a.strip()],
        "min_artist_separation_tracks": int(config.get_config("MIN_ARTIST_SEPARATION_TRACKS", "5") or "5"),
        "smart_dj_available": True,
        "curation_engine": "ai" if ai_ok else "smart_local",
        "current_user": network_results.get("current_user"),
        "home_users": network_results.get("home_users") or [],
        "audiomuse_status": network_results.get("audiomuse_status"),
        "sync_progress": _read_sync_progress(warnings=warnings),
        "music_providers": music_capabilities,
        "biometric_providers": biometric_capabilities,
        "capabilities": {
            "music": music_capabilities,
            "biometrics": biometric_capabilities,
        },
        "provider_data_summaries": network_results.get("provider_summaries") or {},
    })
    return True


def run_health(args):
    """Emits comprehensive provider health check results with fresh live pings."""
    warnings = []
    music_caps = get_music_registry().get_capabilities(fresh_health=True)
    bio_caps = get_biometric_registry().get_capabilities()
    emit_json({
        "success": True,
        "healthy": len(music_caps.get("active_provider_ids", [])) > 0,
        "music": music_caps,
        "biometrics": bio_caps,
        "warnings": warnings,
    })
    return True


def run_provider_summary(args):
    """Emits standalone provider data summaries and active usage payload."""
    summaries = providers.summary.get_all_provider_summaries()
    emit_json({
        "success": True,
        "provider_data_summaries": summaries,
    })
    return True
