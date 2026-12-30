"""Navidrome test, push toggles, retention settings, prune and ratings sync commands.

Moved out of cli_actions.main(); each run_<flag>(args) returns True when the original block returned.
"""
from commands.cli_common import emit_json
import config
import json
import ratings_sync_resolve


def run_test_navidrome(args):
    try:
        import navidrome_client
        target_url = getattr(args, "navidrome_url", None) or getattr(args, "url", None)
        target_user = getattr(args, "navidrome_user", None)
        target_pw = getattr(args, "navidrome_password", None)
        if target_url:
            config.set_env_variable("NAVIDROME_URL", target_url.strip())
            config.NAVIDROME_URL = target_url.strip()
        if target_user:
            config.set_env_variable("NAVIDROME_USER", target_user.strip())
            config.NAVIDROME_USER = target_user.strip()
        if target_pw:
            config.set_env_variable("NAVIDROME_PASSWORD", target_pw.strip())
            config.NAVIDROME_PASSWORD = target_pw.strip()
        emit_json(navidrome_client.check_navidrome_health(base_url=target_url, username=target_user, password=target_pw))
    except Exception as e:
        emit_json({"success": False, "status": "error", "message": str(e)})
    return True


def run_toggle_ratings_sync(args):
    try:
        import ratings_sync
        if args.toggle_ratings_sync == "on":
            ratings_sync.set_ratings_sync_enabled(True)
            emit_json({"success": True, "enable_ratings_sync": True, "message": "Bidirectional ratings sync enabled"})
        elif args.toggle_ratings_sync == "off":
            ratings_sync.set_ratings_sync_enabled(False)
            emit_json({"success": True, "enable_ratings_sync": False, "message": "Bidirectional ratings sync disabled"})
        else:
            emit_json({"success": True, "enable_ratings_sync": ratings_sync.is_ratings_sync_enabled()})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_toggle_push_plex(args):
    try:
        if args.toggle_push_plex == "on":
            config.set_env_variable("PUSH_TO_PLEX", "true")
            config.PUSH_TO_PLEX = True
            emit_json({"success": True, "push_to_plex": True, "message": "Publishing to Plex enabled"})
        elif args.toggle_push_plex == "off":
            config.set_env_variable("PUSH_TO_PLEX", "false")
            config.PUSH_TO_PLEX = False
            emit_json({"success": True, "push_to_plex": False, "message": "Publishing to Plex disabled"})
        else:
            emit_json({"success": True, "push_to_plex": config.get_config("PUSH_TO_PLEX", "true").lower() in ("true", "1", "yes")})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_toggle_push_navidrome(args):
    try:
        if args.toggle_push_navidrome == "on":
            config.set_env_variable("PUSH_TO_NAVIDROME", "true")
            config.set_env_variable("NAVIDROME_MIRROR_PUSH", "true")
            config.PUSH_TO_NAVIDROME = True
            config.NAVIDROME_MIRROR_PUSH = True
            emit_json({"success": True, "push_to_navidrome": True, "message": "Publishing to Navidrome enabled"})
        elif args.toggle_push_navidrome == "off":
            config.set_env_variable("PUSH_TO_NAVIDROME", "false")
            config.set_env_variable("NAVIDROME_MIRROR_PUSH", "false")
            config.PUSH_TO_NAVIDROME = False
            config.NAVIDROME_MIRROR_PUSH = False
            emit_json({"success": True, "push_to_navidrome": False, "message": "Publishing to Navidrome disabled"})
        else:
            cur = config.get_config("PUSH_TO_NAVIDROME", config.get_config("NAVIDROME_MIRROR_PUSH", "false")).lower() in ("true", "1", "yes")
            emit_json({"success": True, "push_to_navidrome": cur})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_set_retention_days(args):
    try:
        days = max(1, min(30, int(args.set_retention_days)))
        config.set_env_variable("DAILY_PULSE_WINDOW", str(days))
        config.DAILY_PULSE_WINDOW = days
        lc_model = (config.get_config("CADENCE_LIFECYCLE_MODEL", "evergreen") or "evergreen").strip().lower()
        if lc_model == "rolling":
            try:
                from pulse.retention import prune_rolling_daily_playlists
                prune_rolling_daily_playlists(keep_count=days)
            except Exception:
                pass
            try:
                import navidrome_client
                navidrome_client.prune_navidrome_daily_playlists(keep_count=days)
            except Exception:
                pass
        emit_json({"success": True, "daily_pulse_window": days, "message": f"Rolling daily retention set to {days} days"})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_set_ai_playlist_retention(args):
    try:
        lim = max(0, min(100, int(args.set_ai_playlist_retention)))
        config.set_env_variable("AI_PLAYLIST_RETENTION_LIMIT", str(lim))
        config.AI_PLAYLIST_RETENTION_LIMIT = lim
        if lim > 0:
            try:
                from pulse.retention import prune_non_daily_ai_playlists
                prune_non_daily_ai_playlists(limit=lim)
            except Exception:
                pass
        msg = f"Non-daily AI playlist retention set to {lim} playlists" if lim > 0 else "Non-daily AI playlist retention set to unlimited"
        emit_json({"success": True, "ai_playlist_retention_limit": lim, "message": msg})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_prune_ai_playlists(args):
    try:
        from pulse.retention import prune_non_daily_ai_playlists
        emit_json(prune_non_daily_ai_playlists())
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_sync_ratings(args):
    try:
        import ratings_sync
        res = ratings_sync.sync_bidirectional_ratings(dry_run=args.dry_run, verbose=False)
        emit_json(res)
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_resolve_ratings_conflict(args):
    try:
        raw = str(getattr(args, "resolve_ratings_conflict", "") or "").strip()
        payload = json.loads(raw) if raw.startswith("{") else {}
        if not isinstance(payload, dict):
            payload = {}
        winner = str(payload.get("winner") or getattr(args, "winner", "") or "").strip().lower()
        res = ratings_sync_resolve.resolve_conflict(
            winner=winner,
            title=str(payload.get("title") or ""),
            artist=str(payload.get("artist") or ""),
            rating_key=str(payload.get("rating_key") or ""),
            nav_id=str(payload.get("nav_id") or ""),
            plex_10=payload.get("plex"),
            navidrome_stars=payload.get("navidrome_stars"),
        )
        emit_json(res)
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True
