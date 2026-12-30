"""Push a staged playlist to the enabled servers (Plex, Navidrome, Jellyfin).

Moved out of cli_actions.main(); each run_<flag>(args) returns True when the original block returned.
"""
import json
from datetime import datetime
import os

from commands.cli_common import emit_json
import config
import hevy_bridge
import logger
import jellyfin_playlists
import navidrome_client
import plex_client
import push_dispatch
from core import servers
from pulse.adoption import record_active_playlist_id, stamp_completed_push
from pulse.retention import is_daily_pulse_title, prune_rolling_daily_playlists

_ATTACH_KEY = {"plex": "plex_target", "navidrome": "navidrome_mirror", "jellyfin": "jellyfin_mirror"}
_DAILY_PRUNERS = {
    "plex": lambda keep: prune_rolling_daily_playlists(keep_count=keep),
    "navidrome": lambda keep: navidrome_client.prune_navidrome_daily_playlists(keep_count=keep),
    "jellyfin": lambda keep: jellyfin_playlists.prune_jellyfin_daily_playlists(keep_count=keep),
}


def run_push_playlist(args):
    if not os.path.exists(config.PENDING_PLAYLIST_JSON):
        emit_json({"success": False, "error": f"No staged playlist found in {config.PENDING_PLAYLIST_JSON}"})
        return True
    try:
        from state.repository import StateRepository
        repo = StateRepository()
        active_source, targets = servers.push_plan()

        with repo._exclusive_lock():
            if not os.path.exists(config.PENDING_PLAYLIST_JSON):
                emit_json({"success": False, "error": f"No staged playlist found in {config.PENDING_PLAYLIST_JSON}"})
                return True
            with open(config.PENDING_PLAYLIST_JSON, "r", encoding="utf-8") as f:
                p_data = json.load(f)

        results = {s: push_dispatch.push_to_server(s, p_data) for s in targets}

        # Primary result is main's; the others ride along under their legacy keys.
        order = [active_source] + [s for s in servers.SERVERS if s != active_source]
        primary = next((s for s in order if s in results), None)
        if primary:
            push_res = results[primary]
            for other, res in results.items():
                if other != primary:
                    push_res[_ATTACH_KEY[other]] = res
        else:
            push_res = {"success": False, "error": "No publishing targets succeeded or are enabled."}

        successful_destinations = [
            servers.DISPLAY_NAMES[s] for s in targets if results[s].get("success")
        ]
        if not successful_destinations and push_res.get("success"):
            successful_destinations.append("Plex")

        push_res["destinations"] = successful_destinations
        push_res["destination_summary"] = " & ".join(successful_destinations)
        push_res["title"] = p_data.get("title", "[AI] Playlist")
        push_res["track_count"] = len(p_data.get("tracks", []))

        if push_res.get("success"):
            pub_id = str(push_res.get("rating_key") or push_res.get("playlist_id") or push_res.get("id") or "")
            try:
                from dj.history import record_used_tracks
                if p_data.get("tracks"):
                    record_used_tracks(p_data["tracks"])
                    import play_ledger
                    play_ledger.record_cadence_push(
                        p_data["tracks"],
                        origin=p_data.get("origin") or "staged",
                        playlist_title=p_data.get("title", "[AI] Playlist"),
                    )
            except Exception:
                pass
            try:
                from dj.playlist_archive import archive_pushed_playlist
                archive_pushed_playlist(
                    playlist_id=pub_id,
                    title=p_data.get("title", "[AI] Playlist"),
                    tracks=p_data.get("tracks", []),
                    summary=p_data.get("rationale", ""),
                    model=p_data.get("model", ""),
                    curation_provenance=p_data.get("curation_provenance"),
                )
            except Exception:
                pass
            try:
                if p_data.get("candidate_b") or p_data.get("alternative"):
                    from dj.shootout_history import record_shootout_decision
                    act_slot = str(p_data.get("active_slot") or "A").upper()
                    cand_a_m = (p_data.get("candidate_a") or {}).get("model_id") or "gemini"
                    cand_b_m = (p_data.get("candidate_b") or {}).get("model_id") or (p_data.get("alternative") or {}).get("model") or "chatgpt"
                    win_m = p_data.get("model") or (cand_b_m if act_slot == "B" else cand_a_m)
                    shared_cnt = sum(1 for t in p_data.get("tracks", []) if t.get("is_shared_pick"))
                    record_shootout_decision(
                        decision=act_slot,
                        winner_model=win_m,
                        candidate_a_model=cand_a_m,
                        candidate_b_model=cand_b_m,
                        prompt=p_data.get("prompt") or p_data.get("prompt_used") or "",
                        routine_title=p_data.get("routine_title"),
                        shared_picks_count=shared_cnt,
                        track_count=len(p_data.get("tracks", [])),
                        comparison_summary=p_data.get("comparison_summary"),
                        destinations=successful_destinations,
                    )
            except Exception:
                pass
            try:
                r_title = p_data.get("routine_title") or ""
                if r_title:
                    hevy_bridge.save_routine_snapshot(
                        routine_title=str(r_title),
                        playlist_id=pub_id,
                        playlist_title=str(p_data.get("title", "")),
                    )
            except Exception:
                pass

            title_p = str(p_data.get("title", ""))
            if is_daily_pulse_title(title_p):
                try:
                    kw = int(config.get_config("DAILY_PULSE_WINDOW", str(config.DAILY_PULSE_WINDOW)) or 5)
                except Exception:
                    kw = config.DAILY_PULSE_WINDOW
                for srv, prune in _DAILY_PRUNERS.items():
                    if (results.get(srv) or {}).get("success"):
                        try:
                            prune(kw)
                        except Exception:
                            pass

                try:
                    from pulse.scheduler import load_daily_pulse_state, save_daily_pulse_state
                    st = load_daily_pulse_state()
                    stamp_completed_push(st, title_p, datetime.now())
                    st["pending_push_date"] = ""
                    st["pending_push_playlist"] = None
                    st["last_status"] = "pushed"
                    record_active_playlist_id(st, title_p, pub_id)
                    save_daily_pulse_state(st)
                except Exception:
                    pass

                try:
                    from pulse.history import record_daily_pulse_push
                    dur_ms = sum(int(t.get("duration_ms") or 0) for t in p_data.get("tracks", []))
                    day_ctx = p_data.get("daily_context_summary") or {}
                    pulse_ctx = day_ctx.get("pulse_context") or p_data.get("pulse_context") or {}
                    record_daily_pulse_push(
                        title=title_p,
                        archetype=pulse_ctx.get("archetype") or day_ctx.get("archetype") or p_data.get("archetype", ""),
                        track_count=len(p_data.get("tracks", [])),
                        duration_ms=dur_ms,
                        destinations=successful_destinations,
                        weather_summary=pulse_ctx.get("weather_summary") or day_ctx.get("weather_summary", ""),
                        readiness_summary=pulse_ctx.get("readiness_summary") or day_ctx.get("readiness_summary", ""),
                        workout_summary=pulse_ctx.get("workout_summary") or day_ctx.get("workout_summary", ""),
                        playlist_id=pub_id,
                        summary=p_data.get("rationale", ""),
                        pulse_context=pulse_ctx or None,
                        tracks=p_data.get("tracks", []),
                    )
                except Exception as e:
                    logger.warn(f"Failed to record daily pulse push history: {e}")

        if push_res.get("success") and os.path.exists(config.PENDING_PLAYLIST_JSON):
            try:
                with repo._exclusive_lock():
                    if os.path.exists(config.PENDING_PLAYLIST_JSON):
                        with open(config.PENDING_PLAYLIST_JSON, "r", encoding="utf-8") as f:
                            cur_data = json.load(f)
                        if cur_data.get("created_at") == p_data.get("created_at") and cur_data.get("title") == p_data.get("title"):
                            os.remove(config.PENDING_PLAYLIST_JSON)
            except Exception:
                pass
        emit_json(push_res)
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_push_navidrome(args):
    try:
        import navidrome_client
        emit_json(navidrome_client.push_staged_playlist_to_navidrome())
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_push_jellyfin(args):
    try:
        import jellyfin_playlists
        emit_json(jellyfin_playlists.push_staged_playlist_to_jellyfin())
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True
