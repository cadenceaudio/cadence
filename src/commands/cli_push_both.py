"""Push a staged playlist to every enabled destination.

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


def run_push_both(args):
    try:
        from state.repository import StateRepository
        from state.models import StagedPlaylistEnvelope
        repo = StateRepository()
        env = repo.load_staged_playlist()
        if not env and os.path.exists(config.PENDING_PLAYLIST_JSON):
            try:
                with open(config.PENDING_PLAYLIST_JSON, "r", encoding="utf-8") as f:
                    env = StagedPlaylistEnvelope.from_dict(json.load(f))
            except Exception:
                env = None

        if not env:
            emit_json({"success": False, "error": f"No staged playlist found in {config.PENDING_PLAYLIST_JSON}"})
            return True

        active_source, targets = servers.push_plan()
        push_to_plex = "plex" in targets
        push_to_nav = "navidrome" in targets
        push_to_jf = "jellyfin" in targets

        cand_a = env.candidate_a
        cand_b = env.candidate_b

        # Fall back to single push if no alternative candidate
        if cand_b is None or not cand_b.tracks:
            tracks_a = [
                {"rating_key": t.rating_key, "title": t.title, "artist": t.artist, "album": t.album, "duration_ms": t.duration_ms}
                for t in cand_a.tracks
            ]
            rks_a = push_dispatch.plex_rating_keys(tracks_a) if push_to_plex else []
            single_res = {}
            single_ok = False

            if push_to_plex:
                plex_res = plex_client.create_audio_playlist(
                    registry_meta={"source": "staged_push"},
                    title=cand_a.playlist_title,
                    rating_keys=rks_a,
                    summary=cand_a.rationale,
                    replace_rating_key=env.replace_playlist_id,
                )
                single_res["plex"] = plex_res
                if plex_res.get("success"):
                    single_ok = True

            if push_to_nav:
                try:
                    nav_res = navidrome_client.push_playlist_to_navidrome(
                        registry_meta={"source": "staged_push"},
                        title=cand_a.playlist_title,
                        tracks=tracks_a,
                        comment=cand_a.rationale,
                    )
                    single_res["navidrome"] = nav_res
                    if nav_res.get("success"):
                        single_ok = True
                except Exception as nav_err:
                    single_res["navidrome"] = {"success": False, "error": str(nav_err)}

            if push_to_jf:
                jf_res = push_dispatch.push_to_server("jellyfin", {
                    "title": cand_a.playlist_title, "tracks": tracks_a, "rationale": cand_a.rationale})
                single_res["jellyfin"] = jf_res
                single_ok = single_ok or bool(jf_res.get("success"))

            if single_ok:
                repo.clear_staged_playlist()
                try:
                    from dj.history import record_used_tracks
                    record_used_tracks(tracks_a)
                    import play_ledger
                    play_ledger.record_cadence_push(tracks_a, env.origin or "staged", cand_a.playlist_title)
                except Exception:
                    pass
                if env.origin == "daily_pulse":
                    try:
                        kw = int(config.get_config("DAILY_PULSE_WINDOW", str(config.DAILY_PULSE_WINDOW)) or 5)
                    except Exception:
                        kw = config.DAILY_PULSE_WINDOW
                    if push_to_plex:
                        prune_rolling_daily_playlists(keep_count=kw)
                    if push_to_nav:
                        navidrome_client.prune_navidrome_daily_playlists(keep_count=kw)
                    if push_to_jf:
                        jellyfin_playlists.prune_jellyfin_daily_playlists(keep_count=kw)

            primary = next((single_res[x] for x in [active_source, "plex", "navidrome", "jellyfin"] if x in single_res), None) or {"success": False, "error": "No targets configured"}
            primary["targets"] = single_res
            emit_json(primary)
            return True

        def get_model_label(model_id: str, provider: str) -> str:
            m = (model_id or "").lower()
            p = (provider or "").lower()
            if "gemini" in m or "gemini" in p:
                return "Gemini"
            if "gpt" in m or "openai" in p or "chatgpt" in m:
                return "ChatGPT"
            if "claude" in m or "anthropic" in p:
                return "Claude"
            if "local" in p or "/" in m:
                return "Local LLM"
            return model_id or provider or "AI"

        label_a = get_model_label(cand_a.model_id, cand_a.provider)
        label_b = get_model_label(cand_b.model_id, cand_b.provider)

        title_a = cand_a.playlist_title
        title_b = cand_b.playlist_title

        if title_a == title_b:
            title_a = f"{title_a} ({label_a})"
            title_b = f"{title_b} ({label_b})"
        else:
            tag_a = f"({label_a})"
            tag_b = f"({label_b})"
            if tag_a.lower() not in title_a.lower():
                title_a = f"{title_a} {tag_a}"
            if tag_b.lower() not in title_b.lower():
                title_b = f"{title_b} {tag_b}"

        tracks_a = [
            {"rating_key": t.rating_key, "title": t.title, "artist": t.artist, "album": t.album, "duration_ms": t.duration_ms}
            for t in cand_a.tracks
        ]
        tracks_b = [
            {"rating_key": t.rating_key, "title": t.title, "artist": t.artist, "album": t.album, "duration_ms": t.duration_ms}
            for t in cand_b.tracks
        ]

        plex_a = None
        plex_b = None
        nav_a = None
        nav_b = None
        jf_a = None
        jf_b = None
        overall_success = False

        if push_to_plex:
            rks_a = push_dispatch.plex_rating_keys(tracks_a)
            rks_b = push_dispatch.plex_rating_keys(tracks_b)
            plex_a = plex_client.create_audio_playlist(
                registry_meta={"source": "staged_push"},
                title=title_a,
                rating_keys=rks_a,
                summary=cand_a.rationale,
                replace_rating_key=env.replace_playlist_id,
            )
            plex_b = plex_client.create_audio_playlist(
                registry_meta={"source": "staged_push"},
                title=title_b,
                rating_keys=rks_b,
                summary=cand_b.rationale,
            )
            if plex_a.get("success") and plex_b.get("success"):
                overall_success = True

        if push_to_nav:
            try:
                nav_a = navidrome_client.push_playlist_to_navidrome(title=title_a, tracks=tracks_a, comment=cand_a.rationale)
                nav_b = navidrome_client.push_playlist_to_navidrome(title=title_b, tracks=tracks_b, comment=cand_b.rationale)
                if nav_a.get("success") and nav_b.get("success"):
                    overall_success = True
            except Exception as nav_err:
                nav_a = {"success": False, "error": str(nav_err)}
                nav_b = {"success": False, "error": str(nav_err)}

        if push_to_jf:
            jf_a = push_dispatch.push_to_server("jellyfin", {"title": title_a, "tracks": tracks_a, "rationale": cand_a.rationale})
            jf_b = push_dispatch.push_to_server("jellyfin", {"title": title_b, "tracks": tracks_b, "rationale": cand_b.rationale})
            if jf_a.get("success") and jf_b.get("success"):
                overall_success = True

        # Select primary response dicts
        if plex_a:
            res_a = dict(plex_a)
            res_b = dict(plex_b)
            if nav_a:
                res_a["navidrome_target"] = nav_a
                res_b["navidrome_target"] = nav_b
            if jf_a:
                res_a["jellyfin_target"] = jf_a
                res_b["jellyfin_target"] = jf_b
        elif nav_a:
            res_a = dict(nav_a)
            res_b = dict(nav_b)
            if jf_a:
                res_a["jellyfin_target"] = jf_a
                res_b["jellyfin_target"] = jf_b
        elif jf_a:
            res_a = dict(jf_a)
            res_b = dict(jf_b)
        else:
            res_a = {"success": False, "error": "No destinations enabled"}
            res_b = {"success": False, "error": "No destinations enabled"}

        if overall_success:
            id_a = str(res_a.get("rating_key") or res_a.get("playlist_id") or res_a.get("id") or "")
            id_b = str(res_b.get("rating_key") or res_b.get("playlist_id") or res_b.get("id") or "")
            try:
                from dj.history import record_used_tracks
                all_pushed = []
                if id_a:
                    all_pushed.extend(tracks_a)
                if id_b:
                    all_pushed.extend(tracks_b)
                if all_pushed:
                    record_used_tracks(all_pushed)
                    try:
                        import play_ledger
                        play_ledger.record_cadence_push(all_pushed, env.origin or "shootout", cand_a.playlist_title)
                    except Exception:
                        pass
            except Exception:
                pass
            try:
                from dj.playlist_archive import archive_pushed_playlist
                if id_a:
                    archive_pushed_playlist(
                        playlist_id=id_a,
                        title=title_a,
                        tracks=tracks_a,
                        summary=cand_a.rationale,
                        model=cand_a.model_id,
                        curation_provenance=getattr(env, "curation_provenance", None),
                    )
                if id_b:
                    archive_pushed_playlist(
                        playlist_id=id_b,
                        title=title_b,
                        tracks=tracks_b,
                        summary=cand_b.rationale,
                        model=cand_b.model_id,
                        curation_provenance=getattr(env, "curation_provenance", None),
                    )
                if env.routine_title:
                    hevy_bridge.save_routine_snapshot(
                        routine_title=str(env.routine_title),
                        playlist_id=id_a or id_b,
                        playlist_title=title_a,
                    )
            except Exception:
                pass
            try:
                from dj.shootout_history import record_shootout_decision
                keys_a = {t.rating_key for t in cand_a.tracks if t.rating_key}
                keys_b = {t.rating_key for t in cand_b.tracks if t.rating_key}
                shared_cnt = len(keys_a.intersection(keys_b))

                successful_destinations = []
                if push_to_plex and ((plex_a and plex_a.get("success")) or (plex_b and plex_b.get("success"))):
                    successful_destinations.append("Plex")
                if push_to_nav and ((nav_a and nav_a.get("success")) or (nav_b and nav_b.get("success"))):
                    successful_destinations.append("Navidrome")
                if push_to_jf and ((jf_a and jf_a.get("success")) or (jf_b and jf_b.get("success"))):
                    successful_destinations.append("Jellyfin")
                if not successful_destinations and overall_success:
                    successful_destinations.append("Plex")

                record_shootout_decision(
                    decision="BOTH",
                    winner_model="both",
                    candidate_a_model=cand_a.model_id,
                    candidate_b_model=cand_b.model_id,
                    prompt=env.prompt_used or "",
                    routine_title=env.routine_title,
                    shared_picks_count=shared_cnt,
                    track_count=len(cand_a.tracks) + len(cand_b.tracks),
                    comparison_summary=env.judge_evaluation.judge_rationale if env.judge_evaluation else None,
                    destinations=successful_destinations,
                )
            except Exception:
                pass
            repo.clear_staged_playlist()
            if env.origin == "daily_pulse" or is_daily_pulse_title(title_a):
                try:
                    from pulse.scheduler import load_daily_pulse_state, save_daily_pulse_state
                    st = load_daily_pulse_state()
                    stamp_completed_push(st, title_a, datetime.now())
                    st["pending_push_date"] = ""
                    st["pending_push_playlist"] = None
                    st["last_status"] = "pushed"
                    record_active_playlist_id(st, title_a, id_a)
                    save_daily_pulse_state(st)
                except Exception:
                    pass

                try:
                    from pulse.history import record_daily_pulse_push
                    daily_ctx = env.daily_context_summary or {}
                    pulse_ctx = daily_ctx.get("pulse_context") or {}
                    dur_ms = sum(int(t.duration_ms if hasattr(t, "duration_ms") else t.get("duration_ms", 0)) for t in tracks_a)
                    record_daily_pulse_push(
                        title=title_a,
                        archetype=pulse_ctx.get("archetype") or daily_ctx.get("archetype", ""),
                        track_count=len(tracks_a),
                        duration_ms=dur_ms,
                        destinations=successful_destinations,
                        weather_summary=pulse_ctx.get("weather_summary") or daily_ctx.get("weather_summary", ""),
                        readiness_summary=pulse_ctx.get("readiness_summary") or daily_ctx.get("readiness_summary", ""),
                        workout_summary=pulse_ctx.get("workout_summary") or daily_ctx.get("workout_summary", ""),
                        playlist_id=id_a,
                        summary=cand_a.rationale or "",
                        pulse_context=pulse_ctx or None,
                        tracks=tracks_a,
                    )
                except Exception as e:
                    logger.warn(f"Failed to record daily pulse push history in push-both: {e}")
                try:
                    kw = int(config.get_config("DAILY_PULSE_WINDOW", str(config.DAILY_PULSE_WINDOW)) or 5)
                except Exception:
                    kw = config.DAILY_PULSE_WINDOW
                if push_to_plex:
                    prune_rolling_daily_playlists(keep_count=kw)
                if push_to_nav:
                    try:
                        navidrome_client.prune_navidrome_daily_playlists(keep_count=kw)
                    except Exception:
                        pass
                if push_to_jf:
                    try:
                        jellyfin_playlists.prune_jellyfin_daily_playlists(keep_count=kw)
                    except Exception:
                        pass

        emit_json({
            "success": overall_success,
            "pushed_count": 2 if overall_success else 0,
            "title_a": title_a,
            "title_b": title_b,
            "candidate_a": res_a,
            "candidate_b": res_b,
            "web_url": res_a.get("web_url") or res_b.get("web_url") or "https://app.plex.tv/desktop",
            "destinations": successful_destinations,
            "destination_summary": " & ".join(successful_destinations),
            "track_count": len(tracks_a) + len(tracks_b),
        })
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True
