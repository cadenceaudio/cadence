"""Pending playlist, staged edits and track rating commands.

Moved out of cli_actions.main(); each run_<flag>(args) returns True when the original block returned.
"""
import json
import os

from commands.cli_common import emit_json
import config
import library_db
import navidrome_client
import now_playing
import plex_client


def run_pending_playlist(args):
    try:
        from state.repository import StateRepository
        repo = StateRepository()
        env = repo.load_staged_playlist()
        if env and (len(env.active_candidate.tracks) > 0 or (env.candidate_b and len(env.candidate_b.tracks) > 0)):
            emit_json({"success": True, "has_pending": True, "playlist": env.to_wire_dict()})
        else:
            emit_json({"success": True, "has_pending": False})
    except Exception as e:
        if os.path.exists(config.PENDING_PLAYLIST_JSON):
            try:
                with open(config.PENDING_PLAYLIST_JSON, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    raw_trks = data.get("tracks") or []
                    if len(raw_trks) > 0:
                        emit_json({"success": True, "has_pending": True, "playlist": data})
                    else:
                        emit_json({"success": True, "has_pending": False})
            except Exception as ex:
                emit_json({"success": False, "error": str(ex)})
        else:
            emit_json({"success": True, "has_pending": False})
    return True


def run_clear_pending(args):
    cleared = False
    try:
        from state.repository import StateRepository
        repo = StateRepository()
        cleared = repo.clear_staged_playlist()
    except Exception:
        if os.path.exists(config.PENDING_PLAYLIST_JSON):
            try:
                os.remove(config.PENDING_PLAYLIST_JSON)
                cleared = True
            except Exception:
                pass
    legacy_pending = os.path.join(config.DATA_DIR, "pending_playlist.json")
    if os.path.exists(legacy_pending):
        try:
            os.remove(legacy_pending)
            cleared = True
        except Exception:
            pass
    emit_json({"success": True, "cleared": cleared})
    return True


def _bridge_compare_source(args):
    """(label, tracks, origin): the staged candidate, else the newest archived playlist holding bridges."""
    from state.repository import StateRepository
    env = StateRepository().load_staged_playlist()
    if env:
        slot = (args.slot or env.active_slot).upper()
        cand = env.candidate_b if (slot == "B" and env.candidate_b) else env.candidate_a
        return f"staged slot {slot} ({cand.model_id})", [vars(t) for t in cand.tracks], env.origin
    from dj.playlist_archive import get_archived_playlist, list_archived_playlists
    for item in list_archived_playlists():
        full = get_archived_playlist(item["playlist_id"], item["title"]) or {}
        tracks = full.get("tracks") or []
        if any(t.get("is_sonic_bridge") for t in tracks):
            return f"archive: {item['title']} ({item['pushed_at'][:16]})", tracks, "manual_dj"
    return None, [], "manual_dj"


def run_bridge_compare(args):
    """--bridge-compare [--slot A|B]: read-only Similar Tracks vs AudioMuse Song Path comparison."""
    try:
        from dj.bridge_compare import compare_candidate
        label, tracks, origin = _bridge_compare_source(args)
        if not label:
            emit_json({"success": False, "error": "No staged or archived playlist with bridges to compare"})
            return True
        emit_json({"success": True, "source": label, **compare_candidate(tracks, origin)})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_swap_pending(args):
    try:
        from state.repository import StateRepository
        repo = StateRepository()
        if args.slot:
            swapped = repo.set_active_slot(args.slot.upper())
        else:
            swapped = repo.swap_active_slot()
        if swapped:
            emit_json({"success": True, "active_slot": swapped.active_slot, "playlist": swapped.to_wire_dict()})
        else:
            emit_json({"success": False, "error": "No staged playlist available to swap"})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_set_staged_bridges(args):
    try:
        from state.repository import StateRepository
        slot = args.slot.upper() if args.slot else None
        updated = StateRepository().set_staged_bridges(include=(args.set_staged_bridges == "on"), slot=slot)
        if updated:
            emit_json({"success": True, "playlist": updated.to_wire_dict()})
        else:
            emit_json({"success": False, "error": "No staged playlist available."})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_remove_staged_track(args):
    try:
        from state.repository import StateRepository
        repo = StateRepository()
        rk = int(args.remove_staged_track)
        slot = args.slot.upper() if args.slot else None
        updated = repo.remove_staged_track(rating_key=rk, slot=slot)
        if updated:
            emit_json({"success": True, "rating_key": rk, "playlist": updated.to_wire_dict()})
        else:
            emit_json({"success": False, "error": f"Track {rk} could not be removed or no staged playlist exists."})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_swap_staged_track(args):
    try:
        from state.repository import StateRepository
        repo = StateRepository()
        rk = int(args.swap_staged_track)
        slot = args.slot.upper() if args.slot else None
        updated = repo.swap_staged_track(rating_key=rk, slot=slot)
        if updated:
            emit_json({"success": True, "rating_key": rk, "playlist": updated.to_wire_dict()})
        else:
            emit_json({"success": False, "error": f"Track {rk} could not be swapped or no candidate found."})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def rate_track_payload(rating_key, rating_val, scale: str = "auto"):
    """Shared track-rating helper used by CLI --rate-track and the persistent IPC worker."""
    try:
        rk = int(rating_key)
        val = float(rating_val)
        scale_norm = str(scale or "auto").strip().lower()
        if val <= 0.0:
            r10 = 0.0
        elif scale_norm == "10":
            r10 = min(10.0, round(val, 1))
        elif scale_norm == "5" or val <= 5.0:
            r10 = min(10.0, round(val * 2.0, 1))
        else:
            r10 = min(10.0, round(val, 1))

        db_res = library_db.update_track_user_rating(rating_key=rk, user_rating=r10, is_ten_point=True)
        now_playing.record_live_rating(rk, r10)
        if rk >= 2_000_000_000 and os.path.exists(config.NAVIDROME_DB_PATH):
            nav_db_ok = library_db.update_track_user_rating(
                rating_key=rk, user_rating=r10, is_ten_point=True, db_path=config.NAVIDROME_DB_PATH
            )
            db_res = db_res or nav_db_ok

        enable_plex = config.get_config("ENABLE_PLEX", "true").lower() in ("true", "1", "yes")
        enable_nav = config.get_config("ENABLE_NAVIDROME", "false").lower() in ("true", "1", "yes")

        plex_res = {}
        if enable_plex and rk < 2_000_000_000:
            plex_res = plex_client.rate_track(rating_key=rk, rating=r10, is_ten_point=True)

        nav_res = {}
        if enable_nav:
            try:
                trk_info = library_db.get_track_by_rating_key(rk)
                if not trk_info and os.path.exists(config.NAVIDROME_DB_PATH):
                    trk_info = library_db.get_track_by_rating_key(rk, db_path=config.NAVIDROME_DB_PATH)
                trk_info = trk_info or {}
                if trk_info:
                    nav_res = navidrome_client.set_navidrome_track_rating(
                        artist=trk_info.get("artist"),
                        title=trk_info.get("title"),
                        rating_10=r10,
                    )
            except Exception as nav_err:
                nav_res = {"success": False, "error": str(nav_err)}

        try:
            from state.repository import StateRepository
            repo = StateRepository()
            repo.update_staged_track_rating(rating_key=rk, user_rating=r10)
        except Exception:
            pass
        return {
            "success": bool(plex_res.get("success") or nav_res.get("success") or db_res),
            "rating_key": rk,
            "rating": r10,
            "plex": plex_res,
            "navidrome": nav_res,
            "db_updated": db_res,
        }
    except Exception as e:
        return {"success": False, "error": str(e)}


def run_rate_track(args):
    scale = str(getattr(args, "rating_scale", "auto") or "auto")
    emit_json(rate_track_payload(args.rate_track[0], args.rate_track[1], scale=scale))
    return True


def run_now_playing(args):
    emit_json(now_playing.get_now_playing())
    return True
