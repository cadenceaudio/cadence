"""Jellyfin CLI commands: connection test and push toggle.

Each run_<flag>(args) emits one JSON object and returns True.
"""
from commands.cli_common import emit_json
import config
import jellyfin_client
import library_bpm


def _save(key, attr, value):
    if value:
        config.set_env_variable(key, value.strip())
        setattr(config, attr, value.strip())


def run_test_jellyfin(args):
    """Saves any supplied URL / API key / user (like --test-navidrome), then tests them."""
    try:
        _save("JELLYFIN_URL", "JELLYFIN_URL", getattr(args, "jellyfin_url", None))
        _save("JELLYFIN_API_KEY", "JELLYFIN_API_KEY", getattr(args, "jellyfin_api_key", None))
        _save("JELLYFIN_USER", "JELLYFIN_USER", getattr(args, "jellyfin_user", None))
        emit_json(jellyfin_client.test_connection(
            base_url=getattr(args, "jellyfin_url", None),
            api_key=getattr(args, "jellyfin_api_key", None),
            user=getattr(args, "jellyfin_user", None),
        ))
    except Exception as exc:
        emit_json({"success": False, "error": str(exc)})
    return True


def run_sync_jellyfin(args):
    """Syncs the Jellyfin library into its own cache, whether or not Jellyfin is the main server."""
    try:
        res = jellyfin_client.sync_jellyfin_library(force_full=bool(getattr(args, "force_full_sync", False)))
        res["stats"] = res.get("stats") or {}
        if res.get("success"):
            try:
                res["bpm"] = library_bpm.hydrate_all(db_path=res.get("db_path"), budget_s=15.0)
            except Exception:
                pass
        emit_json(res)
    except Exception as exc:
        emit_json({"success": False, "error": str(exc)})
    return True


def run_toggle_push_jellyfin(args):
    try:
        mode = args.toggle_push_jellyfin
        if mode in ("on", "off"):
            config.set_env_variable("PUSH_TO_JELLYFIN", "true" if mode == "on" else "false")
            config.PUSH_TO_JELLYFIN = mode == "on"
            emit_json({"success": True, "push_to_jellyfin": mode == "on",
                       "message": f"Publishing to Jellyfin {'enabled' if mode == 'on' else 'disabled'}"})
        else:
            emit_json({"success": True,
                       "push_to_jellyfin": config.get_config("PUSH_TO_JELLYFIN", "false").lower() in ("true", "1", "yes")})
    except Exception as exc:
        emit_json({"success": False, "error": str(exc)})
    return True
