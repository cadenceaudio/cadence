"""Plex connection and login, AI test, library sync, playlist generation, weather.

Moved out of cli_actions.main(); each run_<flag>(args) returns True when the original block returned.
"""
import json
import os
import time

from commands.cli_common import emit_json
import ai_dj
from dj.usage_report import ai_usage_payload
import config
import jellyfin_client
from core import servers
import library_bpm
import library_loudness
import library_db
import navidrome_client
import play_ledger
import plex_client
import ratings_sync_auto
import weather_context


def run_test_plex(args):
    target_url = args.url or config.PLEX_URL
    target_tok = args.token or config.PLEX_TOKEN
    res = plex_client.test_connection(base_url=target_url, token=target_tok)
    if res.get("success"):
        # Also auto-discover music sections if possible
        sec_res = plex_client.get_music_sections(base_url=target_url, token=target_tok)
        res["music_sections"] = sec_res.get("sections", [])
    emit_json(res)
    return True


def run_plex_pin_start(args):
    emit_json(plex_client.start_pin_login())
    return True


def run_plex_pin_poll(args):
    poll_res = plex_client.poll_pin_login(args.plex_pin_poll)
    if poll_res.get("status") == "authorized" and poll_res.get("token"):
        auth_token = poll_res["token"]
        # Save token to credentials.env
        config.set_env_variable("PLEX_TOKEN", auth_token)
        config.PLEX_TOKEN = auth_token

        # Auto-discover servers
        disc = plex_client.discover_servers(auth_token)
        servers = disc.get("servers", [])
        discovered_url = None
        if servers:
            # Prefer local LAN IP connection
            first_s = servers[0]
            discovered_url = first_s.get("uri")
            config.set_env_variable("PLEX_SERVER_NAME", first_s.get("name", "Plex Server"))
            config.set_env_variable("PLEX_MACHINE_IDENTIFIER", first_s.get("machine_identifier", ""))
            if discovered_url:
                config.set_env_variable("PLEX_URL", discovered_url)
                config.PLEX_URL = discovered_url

        poll_res["claimed"] = True
        poll_res["discovered_url"] = discovered_url
        poll_res["servers"] = servers
    else:
        poll_res["claimed"] = False
    emit_json(poll_res)
    return True


def run_discover_servers(args):
    emit_json(plex_client.discover_servers(args.discover_servers))
    return True


def run_home_users(args):
    emit_json(plex_client.get_home_users())
    return True


def run_switch_user(args):
    res = plex_client.switch_home_user(args.switch_user, pin=args.pin)
    if res.get("success") and res.get("user_token"):
        config.set_env_variable("PLEX_TOKEN", res["user_token"])
        config.PLEX_TOKEN = res["user_token"]
    emit_json(res)
    return True


def run_music_sections(args):
    emit_json(plex_client.get_music_sections())
    return True


def run_test_ai(args):
    clean_key = args.key.strip() if args.key else None
    clean_model = args.model.strip() if args.model else None
    target_provider = (args.provider or "").strip().lower() or (config.AI_PROVIDER or "gemini").lower()
    res = ai_dj.test_ai_connection(api_key=clean_key, model=clean_model, provider=target_provider)
    if res.get("success") and clean_key:
        if target_provider == "anthropic" or clean_key.startswith("sk-ant-"):
            config.set_env_variable("ANTHROPIC_API_KEY", clean_key)
            config.ANTHROPIC_API_KEY = clean_key
            if clean_model:
                config.set_env_variable("ANTHROPIC_MODEL", clean_model)
                config.ANTHROPIC_MODEL = clean_model
        elif target_provider == "openai" or clean_key.startswith("sk-"):
            config.set_env_variable("OPENAI_API_KEY", clean_key)
            config.OPENAI_API_KEY = clean_key
            if clean_model:
                config.set_env_variable("OPENAI_MODEL", clean_model)
                config.OPENAI_MODEL = clean_model
        elif target_provider == "local":
            config.set_env_variable("LOCAL_LLM_API_KEY", clean_key)
            if clean_model:
                config.set_env_variable("LOCAL_LLM_MODEL", clean_model)
        else:
            config.set_env_variable("GEMINI_API_KEY", clean_key)
            config.GEMINI_API_KEY = clean_key
            if clean_model:
                config.set_env_variable("AI_MODEL", clean_model)
                config.AI_MODEL = clean_model
    res["ai_usage"] = ai_usage_payload()
    emit_json(res)
    return True


LOUDNESS_SECONDS_PER_SYNC = 90  # volume-matching data fills in a little more after every sync


def run_sync_library(args):
    active_source = servers.main_server()
    if active_source == "navidrome":
        emit_json(navidrome_client.sync_navidrome_library(force_full=args.force_full_sync))
        ratings_sync_auto.maybe_auto_sync()
        return True
    if active_source == "jellyfin":
        emit_json(jellyfin_client.sync_jellyfin_library(force_full=args.force_full_sync))
        return True
    return run_sync_plex(args)


def run_sync_plex(args):
    sec_id = config.PLEX_MUSIC_SECTION_ID
    if not sec_id:
        sec_res = plex_client.get_music_sections()
        sections = sec_res.get("sections", [])
        if sections:
            sec_id = sections[0]["id"]
            config.set_env_variable("PLEX_MUSIC_SECTION_ID", sec_id)
            config.PLEX_MUSIC_SECTION_ID = sec_id
        else:
            emit_json({"success": False, "error": "No music section found on Plex server."})
            return True
    try:
        pre_stats = library_db.get_library_stats()
        needs_hierarchy_backfill = (
            pre_stats.get("total_tracks", 0) > 0 and pre_stats.get("mood_tracks", 0) == 0
        )
        watermark_info = library_db.get_sync_watermark(sec_id)
        sync_epoch = (
            0
            if (args.force_full_sync or needs_hierarchy_backfill)
            else watermark_info.get("last_sync_epoch", 0)
        )
        is_full = (sync_epoch == 0)

        def write_sync_progress(active, processed, total, batch_num, total_batches):
            try:
                payload = {
                    "active": active,
                    "source": "plex",
                    "processed_tracks": processed,
                    "total_tracks": total,
                    "progress_pct": round((processed / total * 100.0), 1) if total > 0 else 0.0,
                    "current_batch": batch_num,
                    "total_batches": total_batches,
                    "updated_at": int(time.time()),
                }
                tmp_p = config.SYNC_PROGRESS_FILE + ".tmp"
                with open(tmp_p, "w", encoding="utf-8") as pf:
                    json.dump(payload, pf)
                os.replace(tmp_p, config.SYNC_PROGRESS_FILE)
            except Exception:
                pass

        total_ingested = 0
        cur_time = int(time.time())
        batch_count = 0
        write_sync_progress(active=True, processed=0, total=0, batch_num=0, total_batches=0)

        for batch, total_server_tracks in plex_client.fetch_all_tracks(
            section_id=sec_id,
            batch_size=2000,
            updated_since=sync_epoch if not is_full else None
        ):
            batch_count += 1
            library_db.upsert_tracks_batch(batch)
            total_ingested += len(batch)
            est_batches = (total_server_tracks + 1999) // 2000 if total_server_tracks else 0
            write_sync_progress(active=True, processed=total_ingested, total=total_server_tracks or total_ingested, batch_num=batch_count, total_batches=est_batches)

        if is_full:
            library_db.rebuild_fts_index()

        # Mark sync complete in progress ledger
        write_sync_progress(active=False, processed=total_ingested, total=total_ingested, batch_num=batch_count, total_batches=batch_count)

        # Update sync watermark
        library_db.update_sync_watermark(
            section_id=sec_id,
            last_sync_epoch=cur_time,
            is_full=is_full,
            total_tracks=total_ingested
        )
        loudness = library_loudness.hydrate_for(LOUDNESS_SECONDS_PER_SYNC)
        try:
            bpm_info = library_bpm.hydrate_all(budget_s=20.0)
        except Exception:
            bpm_info = {"success": False}
        stats = library_db.get_library_stats()
        try:
            play_ledger.sync_all_ledgers()
        except Exception:
            pass
        emit_json({
            "success": True,
            "incremental": not is_full,
            "tracks_updated": total_ingested,
            "stats": stats,
            "loudness": loudness,
            "bpm": bpm_info,
        })
        ratings_sync_auto.maybe_auto_sync()
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_generate_playlist(args):
    ex_sigs = []
    if args.exclude_signatures:
        raw_s = args.exclude_signatures.strip()
        if raw_s.startswith("["):
            try:
                ex_sigs = json.loads(raw_s)
            except Exception:
                ex_sigs = [s.strip() for s in raw_s.split(",") if s.strip()]
        else:
            ex_sigs = [s.strip() for s in raw_s.split(",") if s.strip()]

    ex_keys = []
    if args.exclude_keys:
        raw_k = args.exclude_keys.strip()
        if raw_k.startswith("["):
            try:
                ex_keys = json.loads(raw_k)
            except Exception:
                ex_keys = [int(k.strip()) for k in raw_k.split(",") if k.strip().isdigit()]
        else:
            ex_keys = [int(k.strip()) for k in raw_k.split(",") if k.strip().isdigit()]

    gemini_ok = bool(config.GEMINI_API_KEY and config.ENABLE_GEMINI)
    openai_ok = bool(config.OPENAI_API_KEY and config.ENABLE_OPENAI)
    anthropic_ok = bool(config.ANTHROPIC_API_KEY and config.ENABLE_ANTHROPIC)
    has_dual = sum((gemini_ok, openai_ok, anthropic_ok)) >= 2
    req_provider = (args.provider or "").strip().lower()
    if args.single or not has_dual:
        should_dual = False
    else:
        should_dual = (
            args.compare_dual
            or (config.DEFAULT_DUAL_COMPARE and has_dual and req_provider not in ("smart_local", "gemini", "openai", "anthropic"))
            or req_provider in ("both", "compare")
        )

    res = ai_dj.generate_ai_playlist(
        prompt=args.prompt,
        duration_minutes=args.duration,
        curation_mode=args.mode,
        preset=args.preset,
        include_warmup=not args.no_warmup,
        is_reroll=args.reroll,
        exclude_signatures=ex_sigs,
        exclude_keys=ex_keys,
        routine_title=args.routine_title,
        provider=args.provider,
        compare_dual=should_dual,
        sonic_bridge_mode=args.sonic_bridge_mode,
    )
    emit_json(res)
    return True


def run_weather_status(args):
    emit_json(weather_context.get_current_weather())
    return True


def run_set_location(args):
    try:
        payload = json.loads(getattr(args, "set_location", "") or "{}")
        if not isinstance(payload, dict):
            raise ValueError("Location payload must be a JSON object.")
        res = weather_context.set_device_location(
            payload.get("lat"),
            payload.get("lon"),
            timezone=str(payload.get("timezone") or ""),
            source=str(payload.get("source") or "device"),
        )
        emit_json({"success": True, "weather": res})
    except ValueError as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_clear_location(args):
    res = weather_context.clear_device_location()
    emit_json({"success": True, "weather": res})
    return True
