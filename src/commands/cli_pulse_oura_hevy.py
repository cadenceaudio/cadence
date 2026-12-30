"""Daily Pulse, Oura and Hevy commands.

Moved out of cli_actions.main(); each run_<flag>(args) returns True when the original block returned.
"""
import sys

from commands.cli_common import emit_json
import config
import daily_pulse
import hevy_bridge
from mixes import publish as mixes_publish
import picks_publish
import play_ledger_auto
import ratings_sync_auto
import scrobble_health


def _has_flag(flag):
    return any(a == flag or a.startswith(flag + "=") for a in sys.argv[1:])


def run_daily_pulse(args):
    explicit_dur = args.duration if _has_flag("--duration") else None
    explicit_mode = args.mode if _has_flag("--mode") else None
    gemini_ok = bool(config.GEMINI_API_KEY and config.ENABLE_GEMINI)
    openai_ok = bool(config.OPENAI_API_KEY and config.ENABLE_OPENAI)
    anthropic_ok = bool(config.ANTHROPIC_API_KEY and config.ENABLE_ANTHROPIC)
    has_dual = sum((gemini_ok, openai_ok, anthropic_ok)) >= 2
    should_dual = bool(args.dual_compare and has_dual)
    res = daily_pulse.generate_daily_pulse(
        duration_minutes=explicit_dur,
        curation_mode=explicit_mode,
        push_immediately=not args.stage_only and not should_dual,
        dual_compare=should_dual,
        manual_push=True,
    )
    emit_json(res)
    ratings_sync_auto.maybe_auto_sync()
    return True


def run_skip_next_shift(args):
    """--skip-next-shift [--dry-run]: report (dry run) or skip the next scheduled daypart shift today."""
    from datetime import datetime
    from pulse.adoption import skip_next_shift
    from pulse.scheduler import load_daily_pulse_state, save_daily_pulse_state
    st = load_daily_pulse_state()
    nxt = skip_next_shift(st, datetime.now(), apply=not args.dry_run)
    if nxt and not args.dry_run:
        save_daily_pulse_state(st)
    emit_json({"success": True, "next_shift": nxt, "skipped": bool(nxt and not args.dry_run)})
    return True


def run_daily_pulse_check(args):
    res = daily_pulse.check_and_run_auto_daily_pulse(
        force_retry=args.force_retry,
    )
    emit_json(res)
    ratings_sync_auto.maybe_auto_sync()
    _maybe_auto_publish_picks()
    _maybe_auto_publish_personal_mixes()
    _maybe_check_scrobble_health()
    _maybe_sync_play_ledger()
    return True


def _maybe_auto_publish_picks():
    """Piggybacks on the same periodic check the Mac app already runs; a no-op unless the user turned
    ENABLE_PICKS_AUTOPUBLISH or PICKS_REFRESH_PUSHED on. Never blocks the Daily Cadence response."""
    pub = None
    try:
        pub = picks_publish.check_and_run_auto_publish()
    except Exception:
        pass
    skip_genres = [pub["genre"]] if isinstance(pub, dict) and pub.get("action") == "published" and pub.get("genre") else None
    try:
        picks_publish.check_and_run_auto_refresh_pushed(skip_genres=skip_genres)
    except Exception:
        pass


def _maybe_auto_publish_personal_mixes():
    """Runs opt-in Personal Mixes auto-publish and pushed-mix refresh on active servers."""
    pub = None
    try:
        pub = mixes_publish.check_and_run_auto_publish()
    except Exception:
        pass
    skip_ids = set(pub.get("published") or ()) if isinstance(pub, dict) else set()
    try:
        mixes_publish.check_and_run_auto_refresh_pushed(skip_mix_ids=skip_ids)
    except Exception:
        pass


def _maybe_check_scrobble_health():
    """Throttled scrobble freshness check for setups where the Remote Web server is off."""
    try:
        scrobble_health.check_quietly()
    except Exception:
        pass


def _maybe_sync_play_ledger():
    """Detached, throttled catch-up sync of Plex/ListenBrainz/Last.fm play_events."""
    try:
        play_ledger_auto.maybe_auto_sync()
    except Exception:
        pass


def run_daily_pulse_history(args):
    from pulse.history import get_daily_pulse_history
    emit_json({"success": True, "daily_pulse_history": get_daily_pulse_history()})
    return True


def run_clear_daily_pulse_history(args):
    from pulse.history import clear_daily_pulse_history
    clear_daily_pulse_history()
    emit_json({"success": True, "message": "Daily pulse history cleared"})
    return True


def run_rate_pulse_mix(args):
    from pulse.mix_ratings import rate_daily_pulse_entry
    res = rate_daily_pulse_entry(args.rate_pulse_mix, getattr(args, "mix_rating", "ok"))
    emit_json(res)
    return True


def run_mix_ratings_summary(args):
    from pulse.mix_ratings import get_mix_ratings_summary
    emit_json({"success": True, "ratings_summary": get_mix_ratings_summary()})
    return True


def run_reset_mix_ratings(args):
    from pulse.mix_ratings import reset_mix_ratings
    emit_json(reset_mix_ratings())
    return True


def run_reconcile_daily_pulse(args):
    from pulse.retention import reconcile_duplicate_daily_pulses
    res = reconcile_duplicate_daily_pulses()
    emit_json({"success": True, "reconcile_result": res})
    return True


def run_clean_daily_playlists(args):
    from pulse.retention import clean_all_daily_playlists
    res = clean_all_daily_playlists(keep_current=bool(args.keep_current))
    emit_json(res)
    return True


def run_test_oura(args):
    from providers.biometrics.oura_provider import OuraBiometricProvider
    if args.oura_client_id:
        config.set_env_variable("OURA_CLIENT_ID", args.oura_client_id.strip())
        config.OURA_CLIENT_ID = args.oura_client_id.strip()
    if args.oura_client_secret:
        config.set_env_variable("OURA_CLIENT_SECRET", args.oura_client_secret.strip())
        config.OURA_CLIENT_SECRET = args.oura_client_secret.strip()
    token = args.oura_token or args.key or args.token
    emit_json(OuraBiometricProvider().test_connection(token))
    return True


def run_sync_oura(args):
    try:
        from oura_client import OuraClient
        if args.oura_client_id:
            config.set_env_variable("OURA_CLIENT_ID", args.oura_client_id.strip())
        if args.oura_client_secret:
            config.set_env_variable("OURA_CLIENT_SECRET", args.oura_client_secret.strip())
        client = OuraClient()
        if not client.is_configured():
            emit_json({"success": False, "error": "Oura OAuth2 or Personal Access Token is not configured."})
            return True
        payload = client.sync_to_disk(days=14)
        latest = payload.get("latest", {})
        pinfo = payload.get("personal_info", {})
        emit_json({
            "success": True,
            "day": latest.get("day"),
            "readiness_score": latest.get("readiness_score"),
            "sleep_score": latest.get("sleep_score"),
            "resilience_level": latest.get("resilience_level"),
            "temperature_deviation_c": latest.get("temperature_deviation_c"),
            "hrv_rmssd_ms": latest.get("hrv_rmssd_ms"),
            "lowest_heart_rate_bpm": latest.get("lowest_heart_rate_bpm"),
            "total_sleep_hours": latest.get("sleep_architecture", {}).get("total_sleep_hours"),
            "exercise_minutes": latest.get("exercise_minutes"),
            "active_calories": latest.get("active_calories"),
            "workouts": latest.get("workouts", []),
            "email": pinfo.get("email"),
        })
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_get_oura_auth_url(args):
    try:
        from oura_client import build_authorization_url
        if args.oura_client_id:
            config.set_env_variable("OURA_CLIENT_ID", args.oura_client_id.strip())
        if args.oura_client_secret:
            config.set_env_variable("OURA_CLIENT_SECRET", args.oura_client_secret.strip())
        auth_url, state = build_authorization_url(client_id=args.oura_client_id)
        emit_json({"success": True, "auth_url": auth_url, "state": state})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_exchange_oura_code(args):
    try:
        from oura_client import OuraClient, exchange_code_for_tokens
        token_data = exchange_code_for_tokens(
            code=args.exchange_oura_code,
            client_id=args.oura_client_id,
            client_secret=args.oura_client_secret,
        )
        client = OuraClient(token=token_data.get("access_token"))
        verify_res = client.verify_credentials()
        try:
            client.sync_to_disk(days=14)
        except Exception:
            pass
        emit_json({
            "success": True,
            "valid": verify_res.get("valid", True),
            "email": verify_res.get("email"),
            "has_access_token": bool(token_data.get("access_token")),
            "has_refresh_token": bool(token_data.get("refresh_token")),
        })
    except Exception as e:
        emit_json({"success": False, "valid": False, "error": str(e)})
    return True


def run_test_hevy(args):
    key = args.key or hevy_bridge.get_hevy_api_key()
    emit_json(hevy_bridge.test_hevy_connection(key))
    return True


def run_hevy_status(args):
    emit_json(hevy_bridge.get_hevy_status())
    return True


def run_list_hevy_routines(args):
    folders = hevy_bridge.get_hevy_routine_folders(force_refresh=args.force_refresh)
    routines = hevy_bridge.get_all_hevy_routines(force_refresh=args.force_refresh)
    enriched_folders = []
    for f in folders:
        f_copy = dict(f)
        f_copy["routine_count"] = sum(1 for r in routines if r.get("folder_id") == f.get("id"))
        enriched_folders.append(f_copy)
    enriched_folders.sort(key=lambda f: (f.get("title") or "").lower())

    # Aggregate bracket category tags (e.g. "Home DB", "Cables/Pins", "Peloton")
    tag_counts: Dict[str, int] = {}
    for r in routines:
        tag = (r.get("category_tag") or "").strip()
        if tag:
            tag_counts[tag] = tag_counts.get(tag, 0) + 1

    category_tags = [
        {"id": f"tag:{tag}", "title": tag, "routine_count": count}
        for tag, count in sorted(tag_counts.items(), key=lambda x: x[0].lower())
    ]

    unassigned_cnt = sum(1 for r in routines if r.get("folder_id") is None)
    sync_meta = hevy_bridge.get_hevy_sync_metadata()
    emit_json({
        "success": True,
        "folders": enriched_folders,
        "category_tags": category_tags,
        "unassigned_count": unassigned_cnt,
        "routines": routines,
        "count": len(routines),
        "padding_pct": config.get_hevy_duration_padding_pct(),
        "auto_curate_enabled": config.get_hevy_auto_curate_enabled(),
        "last_sync_epoch": sync_meta.get("last_sync_epoch", 0),
        "last_sync_iso": sync_meta.get("last_sync_iso", ""),
        "sync_source": sync_meta.get("sync_source", "cache"),
    })
    return True


def run_delete_routine_playlist(args):
    emit_json(hevy_bridge.delete_routine_playlist(
        routine_id=args.delete_routine_playlist,
        routine_title=args.routine_title,
        playlist_id=args.playlist_id,
        playlist_title=args.playlist_title,
    ))
    return True
