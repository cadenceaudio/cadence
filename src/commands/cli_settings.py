"""Vault, cache, Hevy settings, AI usage, and library-source commands.

Moved out of cli_actions.main(); each run_<flag>(args) returns True when the original block returned.
"""
import json
import os
import sys

from commands.cli_common import emit_json
from commands.cli_cooldown import run_get_cooldown_artists, run_set_cooldown_bypass
import ai_dj
from dj.usage_report import ai_usage_payload
import config
from core import servers
import hevy_bridge
import library_db


def run_set_env_variable(args):
    key, val = args.set_env_variable
    config.set_env_variable(key, val)
    emit_json({"success": True, "key": key})
    return True


def run_vault_status(args):
    from core.credential_vault import vault
    from core.env_batch import public_vault_values
    # Names of stored secrets plus non-secret values only; secret values never leave Python.
    emit_json({"success": True, "vault": vault.status(), "public_values": public_vault_values()})
    return True


def run_set_env_batch(args):
    """Reads {key: value, "__clear__": [secret keys]} from stdin (never argv: ps-visible)."""
    from core.env_batch import apply_batch
    try:
        payload = json.loads(sys.stdin.read() or "{}")
        if not isinstance(payload, dict):
            raise ValueError("expected a JSON object")
    except Exception as exc:
        emit_json({"success": False, "saved": [], "errors": {"_payload": f"Invalid batch: {exc}"}})
        return True
    emit_json(apply_batch(payload))
    return True


def run_list_models(args):
    """--list-models [--refresh-models]: the chat models each configured provider offers, with benchmark notes."""
    from dj import model_catalog
    emit_json(model_catalog.catalog(refresh=bool(getattr(args, "refresh_models", False))))
    return True


def run_benchmark_model(args):
    """--benchmark-model <id>: stage-only single-model curation benchmark; updates model_catalog.json."""
    from dj import model_benchmark
    emit_json(model_benchmark.benchmark_single_model_and_save(str(args.benchmark_model).strip()))
    return True


def run_benchmark_local_library(args):
    """--benchmark-local-library: snapshot -> load -> benchmark -> unload -> restore for LM Studio."""
    from dj import local_library_benchmark
    emit_json(local_library_benchmark.benchmark_local_library(only_untested=bool(getattr(args, "only_untested", False))))
    return True


def run_vault_inspect(args):
    """Decrypts vault.enc using a passphrase passed strictly on stdin (never argv)."""
    from core.credential_vault import CryptoError, decrypt_payload, vault
    passphrase = (sys.stdin.read() or "").strip("\r\n")
    if not passphrase:
        emit_json({"success": False, "error": "Vault master passphrase is required."})
        return True
    vp = vault.vault_path
    if not vp.exists():
        emit_json({"success": False, "error": "Vault is not initialized."})
        return True
    try:
        envelope = json.loads(vp.read_text(encoding="utf-8"))
        decrypted = decrypt_payload(envelope, passphrase)
    except CryptoError:
        emit_json({"success": False, "error": "Incorrect vault master passphrase."})
        return True
    except Exception as exc:
        emit_json({"success": False, "error": f"Could not read vault: {exc}"})
        return True
    secrets_map = {str(k): str(v) for k, v in sorted(decrypted.items()) if v is not None and str(v) != ""}
    emit_json({"success": True, "secrets": secrets_map, "count": len(secrets_map)})
    return True


def run_vault_unlock(args):
    from core.credential_vault import vault
    ok, msg = vault.unlock(args.vault_unlock)
    emit_json({"success": ok, "message": msg, "vault": vault.status()})
    return True


def run_vault_save(args):
    from core.credential_vault import vault, is_secret_key
    try:
        creds = json.loads(args.vault_save)
        # An empty secret means "untouched", never "delete"; deletion needs an explicit __clear__ list.
        clears = [str(k) for k in (creds.pop("__clear__", None) or []) if is_secret_key(str(k))]
        creds = {k: v for k, v in creds.items() if not (is_secret_key(k) and not str(v or "").strip())}
        creds.update({k: "" for k in clears})
        ok, msg = vault.save_credentials(creds, passphrase=args.vault_passphrase)
        emit_json({"success": ok, "message": msg, "vault": vault.status()})
    except Exception as exc:
        emit_json({"success": False, "message": f"Failed to save vault: {exc}"})
    return True


def run_vault_reset(args):
    from core.credential_vault import vault
    ok, msg = vault.reset_vault()
    emit_json({"success": ok, "message": msg, "vault": vault.status()})
    return True


def run_vault_purge_plaintext(args):
    from core.credential_vault import vault
    purged = vault.purge_plaintext_credentials()
    emit_json({"success": True, "purged": purged})
    return True


def run_prune_caches(args):
    from dj.playlist_archive import prune_app_support_caches
    emit_json(prune_app_support_caches(max_age_days=args.max_age_days or 30))
    return True


def run_set_hevy_sync_limit(args):
    new_lim = config.set_hevy_routine_playlists_limit(args.set_hevy_sync_limit)
    res = {"success": True, "hevy_routine_playlists_limit": new_lim}
    if args.sync_hevy_playlists:
        from hevy_playlist_sync import sync_recent_hevy_playlists
        res["sync"] = sync_recent_hevy_playlists(limit=new_lim)
    emit_json(res)
    return True


def run_get_hevy_sync_limit(args):
    emit_json({"success": True, "hevy_routine_playlists_limit": config.get_hevy_routine_playlists_limit()})
    return True


def run_sync_hevy_playlists(args):
    from hevy_playlist_sync import sync_recent_hevy_playlists
    lim = args.hevy_sync_limit or config.get_hevy_routine_playlists_limit()
    sync_res = sync_recent_hevy_playlists(limit=lim, force_refresh=args.force_refresh)
    emit_json({"success": True, "sync": sync_res})
    return True


def run_get_hevy_padding_pct(args):
    emit_json({"success": True, "hevy_duration_padding_pct": config.get_hevy_duration_padding_pct()})
    return True


def run_set_hevy_padding_pct(args):
    new_pct = config.set_hevy_duration_padding_pct(args.set_hevy_padding_pct)
    emit_json({"success": True, "hevy_duration_padding_pct": new_pct})
    return True


def run_get_hevy_auto_curate(args):
    emit_json({"success": True, "hevy_auto_curate_playlists": config.get_hevy_auto_curate_enabled()})
    return True


def run_set_hevy_auto_curate(args):
    val = args.set_hevy_auto_curate.strip().lower() in ("true", "1", "yes")
    config.set_hevy_auto_curate_enabled(val)
    emit_json({"success": True, "hevy_auto_curate_playlists": val})
    return True


def run_curate_hevy_routine(args):
    trig = getattr(args, "trigger", None)
    if not isinstance(trig, str):
        trig = None
    kwargs = {
        "padding_pct": args.padding_pct,
        "force_refresh": args.force_refresh,
        "provider": args.provider,
        "target_routine_id": args.curate_hevy_routine,
        "force_reroll": bool(args.force_reroll or args.reroll),
        "sonic_bridge_mode": args.sonic_bridge_mode,
        "genre_override": getattr(args, "genre", None),
        "model": getattr(args, "model", None),
    }
    if trig:
        kwargs["trigger"] = trig
    res = hevy_bridge.auto_sync_hevy_events(**kwargs)
    emit_json(res)
    return True


def run_get_fit_genre_settings(args):
    import hevy_genre_steering as hgs
    emit_json(hgs.get_fit_genre_settings())
    return True


def run_set_fit_genre_settings(args):
    import hevy_genre_steering as hgs
    sel = [g.strip() for g in args.set_fit_selected_genres.split(",") if g.strip()] if getattr(args, "set_fit_selected_genres", None) is not None else None
    excl = [g.strip() for g in args.set_fit_excluded_genres.split(",") if g.strip()] if getattr(args, "set_fit_excluded_genres", None) is not None else None
    cool = args.set_fit_cooldown_recent_genres.strip().lower() in ("true", "1", "yes") if getattr(args, "set_fit_cooldown_recent_genres", None) is not None else None
    sticky = args.set_fit_sticky_routine_genres.strip().lower() in ("true", "1", "yes") if getattr(args, "set_fit_sticky_routine_genres", None) is not None else None
    res = hgs.set_fit_genre_settings(
        selected_genres=sel,
        excluded_genres=excl,
        cooldown_recent_genres=cool,
        sticky_routine_genres=sticky,
    )
    emit_json(res)
    return True


def run_set_fit_routine_genre(args):
    import hevy_genre_steering as hgs
    rid, genre = args.set_fit_routine_genre
    hgs.set_routine_genre_override(rid, genre)
    emit_json({"success": True, "routine_id": rid, "genre": genre})
    return True


def run_clear_fit_routine_genre(args):
    import hevy_genre_steering as hgs
    rid = args.clear_fit_routine_genre
    hgs.clear_routine_genre_override(rid)
    emit_json({"success": True, "routine_id": rid, "cleared": True})
    return True


def run_get_fit_routine_suggestions(args):
    import hevy_genre_steering as hgs
    import hevy_bridge as hb
    rid = args.get_fit_routine_suggestions
    routines = hb.get_all_hevy_routines(force_refresh=False)
    matched = next((r for r in routines if str(r.get("id") or r.get("routine_id")) == str(rid)), {})
    title = str(matched.get("title") or "Workout")
    muscles = str(matched.get("muscle_summary") or "")
    emit_json(hgs.get_fit_routine_suggestions_payload(rid, title, muscles))
    return True


def run_auto_sync_hevy_playlists(args):
    trig = getattr(args, "trigger", None)
    if not isinstance(trig, str):
        trig = None
    kwargs = {
        "padding_pct": args.padding_pct,
        "force_refresh": args.force_refresh,
        "provider": args.provider,
    }
    if trig:
        kwargs["trigger"] = trig
    res = hevy_bridge.auto_sync_hevy_events(**kwargs)
    emit_json(res)
    return True


def run_ai_usage(args):
    emit_json({"success": True, "ai_usage": ai_usage_payload()})
    return True


def run_reset_ai_usage(args):
    emit_json({"success": True, "ai_usage": ai_dj.reset_ai_usage_ledger()})
    return True


def run_set_library_source(args):
    src = args.set_library_source.strip().lower()
    if src not in servers.SERVERS:
        emit_json({"success": False, "error": "Invalid source. Choose 'plex', 'navidrome' or 'jellyfin'."})
        return True
    config.set_env_variable("LIBRARY_SOURCE", src)
    config.LIBRARY_SOURCE = src
    stats = library_db.get_library_stats(db_path=config.get_active_db_path())
    emit_json({
        "success": True,
        "library_source": src,
        "library_stats": stats,
    })
    return True


def run_backup_status(args):
    from core import backup_manager
    emit_json(backup_manager.get_backup_status())
    return True


def run_backup_now(args):
    from core import backup_manager
    emit_json(backup_manager.create_backup(kind="manual"))
    return True


def run_backup_daily_check(args):
    from core import backup_manager
    emit_json(backup_manager.ensure_daily_backup())
    return True


def run_set_auto_backup(args):
    from core import backup_manager
    val = args.set_auto_backup.strip().lower() in ("true", "1", "yes")
    backup_manager.set_auto_backup_enabled(val)
    emit_json({"success": True, "enabled": val})
    return True


def run_restore_backup(args):
    from core import backup_manager
    emit_json(backup_manager.restore_backup(args.restore_backup))
    return True


def register_args(parser):
    """Register vault, backup, cache, and settings CLI flags."""
    parser.add_argument("--set-hevy-sync-limit", type=int, default=None, metavar="N", help="Persistently set HEVY_ROUTINE_PLAYLISTS_LIMIT in credentials.env (1-20).")
    parser.add_argument("--get-hevy-sync-limit", action="store_true", help="Get current HEVY_ROUTINE_PLAYLISTS_LIMIT.")
    parser.add_argument("--sync-hevy-playlists", action="store_true", help="Sync recent Hevy routines to Plex playlists.")
    parser.add_argument("--auto-sync-hevy-playlists", action="store_true", help="Strict event-driven auto-sync for newly created or modified Hevy routines")
    parser.add_argument("--curate-hevy-routine", type=str, metavar="ROUTINE_ID", help="Curate and push an AI playlist for a specific Hevy routine")
    parser.add_argument("--trigger", type=str, default=None, help="Curation trigger context (e.g. routine_update, new_routine, manual_curate, reroll)")
    parser.add_argument("--genre", type=str, default=None, help="Explicit genre or style steer for routine curation")
    parser.add_argument("--get-fit-genre-settings", action="store_true", help="Get Cadence Fit genre steering and cooldown settings")
    parser.add_argument("--set-fit-selected-genres", type=str, default=None, help="Comma-separated selected global genres for Cadence Fit")
    parser.add_argument("--set-fit-excluded-genres", type=str, default=None, help="Comma-separated excluded global genres for Cadence Fit")
    parser.add_argument("--set-fit-cooldown-recent-genres", type=str, default=None, metavar="BOOL", help="Toggle Variety Guard auto-cooldown for recent genres (true/false)")
    parser.add_argument("--set-fit-sticky-routine-genres", type=str, default=None, metavar="BOOL", help="Toggle sticky per-routine genre memory (true/false)")
    parser.add_argument("--set-fit-routine-genre", nargs=2, metavar=("ROUTINE_ID", "GENRE"), help="Set sticky genre for a specific Hevy routine")
    parser.add_argument("--clear-fit-routine-genre", type=str, metavar="ROUTINE_ID", help="Clear sticky genre for a specific Hevy routine")
    parser.add_argument("--get-fit-routine-suggestions", type=str, metavar="ROUTINE_ID", help="Get smart pre-roll genre pills and vibe suggestions for a routine")
    parser.add_argument("--padding-pct", type=int, default=None, help="Padding percentage for workout mix duration (default 20)")
    parser.add_argument("--get-hevy-padding-pct", action="store_true", help="Get current HEVY_DURATION_PADDING_PCT.")
    parser.add_argument("--set-hevy-padding-pct", type=int, default=None, metavar="N", help="Persistently set HEVY_DURATION_PADDING_PCT in credentials.env.")
    parser.add_argument("--get-hevy-auto-curate", action="store_true", help="Get current HEVY_AUTO_CURATE_PLAYLISTS setting.")
    parser.add_argument("--set-hevy-auto-curate", type=str, default=None, metavar="BOOL", help="Persistently set HEVY_AUTO_CURATE_PLAYLISTS in credentials.env (true/false).")
    parser.add_argument("--prune-caches", action="store_true", help="Prune aged playlist archive and cache files in Application Support.")
    parser.add_argument("--max-age-days", type=int, default=30, help="Maximum age in days for cache/archive pruning (default: 30).")
    parser.add_argument("--vault-status", action="store_true", help="Inspect Zero-Plaintext Credential Vault status")
    parser.add_argument("--vault-inspect", action="store_true", help="Decrypt and return vault entries using passphrase on stdin")
    parser.add_argument("--vault-unlock", metavar="PASSPHRASE", help="Unlock Credential Vault with passphrase")
    parser.add_argument("--vault-save", metavar="JSON_PAYLOAD", help="Save credentials dictionary into encrypted vault")
    parser.add_argument("--vault-passphrase", metavar="PASSPHRASE", help="Passphrase to use when saving/initializing vault")
    parser.add_argument("--vault-reset", action="store_true", help="Reset Credential Vault and clear local Keychain")
    parser.add_argument("--vault-purge-plaintext", action="store_true", help="Securely shred legacy plaintext credentials.env files")
    parser.add_argument("--backup-status", action="store_true", help="Inspect app backup bundles in shared drive")
    parser.add_argument("--backup-now", action="store_true", help="Create a manual backup bundle of app settings, vault, and data")
    parser.add_argument("--backup-daily-check", action="store_true", help="Check and ensure today's daily backup bundle exists")
    parser.add_argument("--set-auto-backup", type=str, default=None, metavar="BOOL", help="Enable or disable daily automatic backups (true/false)")
    parser.add_argument("--restore-backup", type=str, default=None, metavar="FILE_OR_PATH", help="Restore app settings, vault, and state from backup bundle (.zip)")
    parser.add_argument("--ai-usage", action="store_true", help="Get LLM usage, rate-limit, and cost summary")
    parser.add_argument("--reset-ai-usage", action="store_true", help="Reset LLM usage ledger")
    parser.add_argument("--set-library-source", help="Set active library source: plex, navidrome or jellyfin")
    parser.add_argument("--list-models", action="store_true", help="List the LLM models available from your configured providers")
    parser.add_argument("--refresh-models", action="store_true", help="With --list-models: bypass the 12 hour cache")
    parser.add_argument("--set-env-batch", action="store_true", help="Batch-save settings from a JSON object on stdin (secrets go to the vault)")
    parser.add_argument("--set-env-variable", nargs=2, metavar=("KEY", "VALUE"), help="Set environment variable in vault or env file")
    parser.add_argument("--get-cooldown-artists", action="store_true", help="List artists currently in the cooldown window with days remaining and bypass status")
    parser.add_argument("--set-cooldown-bypass", type=str, default=None, metavar="JSON_LIST", help="Persistently set COOLDOWN_BYPASS_ARTISTS from a JSON list of artist names")


def handle(args):
    """Dispatch settings, vault, and backup flags. Returns True if handled."""
    if getattr(args, "get_cooldown_artists", False) and run_get_cooldown_artists(args):
        return True
    if getattr(args, "set_cooldown_bypass", None) is not None and run_set_cooldown_bypass(args):
        return True
    if getattr(args, "list_models", False) and run_list_models(args):
        return True
    if getattr(args, "set_env_batch", False) and run_set_env_batch(args):
        return True
    if getattr(args, "set_env_variable", None) and run_set_env_variable(args):
        return True
    if getattr(args, "vault_status", False) and run_vault_status(args):
        return True
    if getattr(args, "vault_inspect", False) and run_vault_inspect(args):
        return True
    if getattr(args, "vault_unlock", None) and run_vault_unlock(args):
        return True
    if getattr(args, "vault_save", None) and run_vault_save(args):
        return True
    if getattr(args, "vault_reset", False) and run_vault_reset(args):
        return True
    if getattr(args, "vault_purge_plaintext", False) and run_vault_purge_plaintext(args):
        return True
    if getattr(args, "backup_status", False) and run_backup_status(args):
        return True
    if getattr(args, "backup_now", False) and run_backup_now(args):
        return True
    if getattr(args, "backup_daily_check", False) and run_backup_daily_check(args):
        return True
    if getattr(args, "set_auto_backup", None) is not None and run_set_auto_backup(args):
        return True
    if getattr(args, "restore_backup", None) is not None and run_restore_backup(args):
        return True
    if getattr(args, "prune_caches", False) and run_prune_caches(args):
        return True
    if getattr(args, "set_hevy_sync_limit", None) is not None and run_set_hevy_sync_limit(args):
        return True
    if getattr(args, "get_hevy_sync_limit", False) and run_get_hevy_sync_limit(args):
        return True
    if getattr(args, "sync_hevy_playlists", False) and run_sync_hevy_playlists(args):
        return True
    if getattr(args, "get_hevy_padding_pct", False) and run_get_hevy_padding_pct(args):
        return True
    if getattr(args, "set_hevy_padding_pct", None) is not None and run_set_hevy_padding_pct(args):
        return True
    if getattr(args, "get_hevy_auto_curate", False) and run_get_hevy_auto_curate(args):
        return True
    if getattr(args, "set_hevy_auto_curate", None) is not None and run_set_hevy_auto_curate(args):
        return True
    if getattr(args, "get_fit_genre_settings", False) and run_get_fit_genre_settings(args):
        return True
    if (
        getattr(args, "set_fit_selected_genres", None) is not None
        or getattr(args, "set_fit_excluded_genres", None) is not None
        or getattr(args, "set_fit_cooldown_recent_genres", None) is not None
        or getattr(args, "set_fit_sticky_routine_genres", None) is not None
    ) and run_set_fit_genre_settings(args):
        return True
    if getattr(args, "set_fit_routine_genre", None) and run_set_fit_routine_genre(args):
        return True
    if getattr(args, "clear_fit_routine_genre", None) and run_clear_fit_routine_genre(args):
        return True
    if getattr(args, "get_fit_routine_suggestions", None) and run_get_fit_routine_suggestions(args):
        return True
    if getattr(args, "curate_hevy_routine", None) and run_curate_hevy_routine(args):
        return True
    if getattr(args, "auto_sync_hevy_playlists", False) and run_auto_sync_hevy_playlists(args):
        return True
    if getattr(args, "ai_usage", False) and run_ai_usage(args):
        return True
    if getattr(args, "reset_ai_usage", False) and run_reset_ai_usage(args):
        return True
    if getattr(args, "set_library_source", None) and run_set_library_source(args):
        return True
    return False


