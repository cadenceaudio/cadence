"""List, archive, delete and shootout-history playlist commands.

Moved out of cli_actions.main(); each run_<flag>(args) returns True when the original block returned.
"""
from datetime import datetime
import json
import os
import re

from commands.cli_common import emit_json
import config
import logger
import plex_client
from commands import cli_playlists_jellyfin as jf_pl
from core import playlist_registry, servers
from dj import active_playlist_ratings, archive_ratings


def run_list_playlists(args):
    active = servers.enabled_servers()
    enable_plex, enable_nav, enable_jf = "plex" in active, "navidrome" in active, "jellyfin" in active

    plex_playlists: List[Dict[str, Any]] = []
    nav_playlists: List[Dict[str, Any]] = []

    import concurrent.futures

    def _fetch_plex():
        try:
            res = plex_client.list_ai_playlists()
            return res.get("playlists", []) if res.get("success") else []
        except Exception as e:
            logger.warn(f"Failed to fetch Plex AI playlists: {e}")
            return []

    def _fetch_nav():
        try:
            import navidrome_client
            res = navidrome_client.list_navidrome_pulse_playlists()
            return res.get("playlists", []) if res.get("success") else []
        except Exception as e:
            logger.warn(f"Failed to fetch Navidrome pulse playlists: {e}")
            return []

    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as executor:
        fut_jf = executor.submit(jf_pl.fetch_playlists) if enable_jf else None
        fut_plex = executor.submit(_fetch_plex) if enable_plex else None
        fut_nav = executor.submit(_fetch_nav) if enable_nav else None

        if fut_plex:
            plex_playlists = fut_plex.result()
        if fut_nav:
            nav_playlists = fut_nav.result()
        jf_playlists = fut_jf.result() if fut_jf else []

    # Normalize and merge playlists by title across all active platforms
    def _norm_title(t: str) -> str:
        return re.sub(r"\s+", " ", re.sub(r"[^\w]", "", (t or "").lower())).strip()

    unified_by_title: Dict[str, Dict[str, Any]] = {}

    # 1. Ingest Plex playlists
    for pl in plex_playlists:
        t = pl.get("title", "").strip()
        norm = _norm_title(t)
        if not norm:
            continue
        entry = dict(pl)
        entry["destinations"] = ["plex"]
        entry["plex_rating_key"] = pl.get("rating_key")
        entry["plex_web_url"] = pl.get("web_url", "")
        unified_by_title[norm] = entry

    # 2. Ingest / Merge Navidrome playlists
    for pl in nav_playlists:
        t = pl.get("title", "").strip()
        norm = _norm_title(t)
        if not norm:
            continue
        if norm in unified_by_title:
            if "navidrome" not in unified_by_title[norm]["destinations"]:
                unified_by_title[norm]["destinations"].append("navidrome")
            unified_by_title[norm]["navidrome_id"] = pl.get("rating_key")
            unified_by_title[norm]["navidrome_web_url"] = pl.get("web_url", "")
            if not unified_by_title[norm].get("summary") and pl.get("summary"):
                unified_by_title[norm]["summary"] = pl.get("summary")
            if pl.get("updated_at"):
                unified_by_title[norm]["updated_at"] = max(
                    unified_by_title[norm].get("updated_at", 0) or 0,
                    pl.get("updated_at", 0) or 0
                )
            if pl.get("added_at"):
                curr_added = unified_by_title[norm].get("added_at", 0) or 0
                new_added = pl.get("added_at", 0) or 0
                unified_by_title[norm]["added_at"] = min(curr_added, new_added) if curr_added else new_added
        else:
            entry = dict(pl)
            entry["destinations"] = ["navidrome"]
            entry["navidrome_id"] = pl.get("rating_key")
            entry["navidrome_web_url"] = pl.get("web_url", "")
            unified_by_title[norm] = entry

    jf_pl.merge_into(unified_by_title, jf_playlists, _norm_title)

    # Hydrate curation_provenance from archive if available for unified playlists
    try:
        from dj.playlist_archive import get_archived_playlist
        for item in unified_by_title.values():
            pid = str(item.get("rating_key") or item.get("navidrome_id") or item.get("jellyfin_id") or "")
            title_val = item.get("title", "")
            arch = get_archived_playlist(pid, title=title_val)
            if arch and arch.get("curation_provenance"):
                item["curation_provenance"] = arch.get("curation_provenance")
            if arch and not item.get("updated_at") and arch.get("pushed_at"):
                try: item["updated_at"] = datetime.fromisoformat(str(arch["pushed_at"]).replace("Z", "+00:00")).timestamp()
                except ValueError: pass
    except Exception:
        pass

    merged_list = list(unified_by_title.values())
    kinds = {s: playlist_registry.all_for(s) for s in servers.SERVERS}
    for item in merged_list:  # registry kind (continuous / daily / managed) for the UI chips; "" = not classified
        entry = kinds["plex"].get(str(item.get("plex_rating_key") or "")) or kinds["navidrome"].get(str(item.get("navidrome_id") or "")) or kinds["jellyfin"].get(str(item.get("jellyfin_id") or ""))
        item["kind"] = (entry or {}).get("kind", "")
        if not item.get("updated_at") and entry: item["updated_at"] = entry.get("updated_at") or entry.get("created_at") or 0
    active_playlist_ratings.hydrate_active_playlist_ratings(merged_list)
    emit_json({"success": True, "playlists": merged_list, "count": len(merged_list)})
    return True


def run_list_archived_playlists(args):
    from dj.playlist_archive import list_archived_playlists
    emit_json({"success": True, "archived_playlists": list_archived_playlists()})
    return True


def run_repush_archived_playlist(args):
    from dj.archive_repush import repush_archived_playlist
    emit_json(repush_archived_playlist(args.repush_archived_playlist, title_override=getattr(args, "title_override", None)))
    return True


def run_delete_archived_playlists(args):
    from dj.playlist_archive import delete_archived_playlists
    raw_val = args.delete_archived_playlists.strip()
    ids = []
    if raw_val.startswith("["):
        try:
            ids = json.loads(raw_val)
        except Exception:
            ids = [s.strip() for s in raw_val.strip("[]").split(",") if s.strip()]
    else:
        ids = [s.strip() for s in raw_val.split(",") if s.strip()]
    emit_json(delete_archived_playlists(ids))
    return True


def run_clear_archived_playlists(args):
    from dj.playlist_archive import clear_all_archived_playlists
    emit_json(clear_all_archived_playlists())
    return True


def run_rate_archived_playlist(args):
    res = archive_ratings.rate_archived_playlist(
        args.rate_archived_playlist,
        getattr(args, "mix_rating", "ok"),
    )
    emit_json(res)
    return True


def run_shootout_history(args):
    try:
        from dj.shootout_history import get_shootout_telemetry
        telemetry = get_shootout_telemetry()
        emit_json({"success": True, "shootout_telemetry": telemetry})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_clear_shootout_history(args):
    try:
        from dj.shootout_history import clear_shootout_history
        res = clear_shootout_history()
        emit_json({"success": res, "message": "Shootout history cleared successfully." if res else "Could not clear shootout history."})
    except Exception as e:
        emit_json({"success": False, "error": str(e)})
    return True


def run_delete_playlist(args):
    active = servers.enabled_servers()
    enable_plex, enable_nav, enable_jf = "plex" in active, "navidrome" in active, "jellyfin" in active

    target_id = str(args.delete_playlist).strip()
    target_title = (args.playlist_title or "").strip()

    deleted_from: List[str] = []
    not_found_on: List[str] = []
    failed_on: List[str] = []

    if enable_plex:
        try:
            plex_done = plex_err = False
            if target_id.isdigit():
                res = plex_client.delete_playlist(target_id)
                if res.get("success"):
                    deleted_from.append("Plex"); plex_done = True
                elif not target_title:
                    plex_err = True
            if not plex_done and target_title:
                ai_res = plex_client.list_ai_playlists()
                plex_err = plex_err or not ai_res.get("success", True)
                for pl in ai_res.get("playlists", []):
                    if pl.get("title", "").strip().lower() == target_title.lower() and pl.get("rating_key"):
                        if plex_client.delete_playlist(str(pl["rating_key"])).get("success"):
                            deleted_from.append("Plex"); plex_done = True; break
                        plex_err = True
            if not plex_done:
                (failed_on if plex_err else not_found_on).append("Plex")
        except Exception as e:
            logger.warn(f"Plex deletion attempt exception: {e}"); failed_on.append("Plex")

    if enable_nav:
        try:
            import navidrome_client
            nav_done = nav_err = False
            if not target_id.isdigit() and not jf_pl.is_jellyfin_id(target_id):
                res = navidrome_client.delete_navidrome_playlist(target_id)
                if res.get("success"):
                    deleted_from.append("Navidrome"); nav_done = True
                elif not target_title:
                    nav_err = True
            if not nav_done and target_title:
                nav_res = navidrome_client.list_navidrome_pulse_playlists()
                nav_err = nav_err or not nav_res.get("success", True)
                for pl in nav_res.get("playlists", []):
                    if pl.get("title", "").strip().lower() == target_title.lower():
                        nid = str(pl.get("rating_key") or pl.get("id") or "")
                        if nid and navidrome_client.delete_navidrome_playlist(nid).get("success"):
                            deleted_from.append("Navidrome"); nav_done = True; break
                        if nid:
                            nav_err = True
            if not nav_done:
                (failed_on if nav_err else not_found_on).append("Navidrome")
        except Exception as e:
            logger.warn(f"Navidrome deletion attempt exception: {e}"); failed_on.append("Navidrome")

    if enable_jf:
        (deleted_from if jf_pl.delete_one(target_id, target_title) else not_found_on).append("Jellyfin")

    overall_success = len(deleted_from) > 0
    msg_parts = ([f"Deleted from {', '.join(deleted_from)}"] if deleted_from else []) + ([f"Failed on {', '.join(failed_on)}"] if failed_on else [])
    if not_found_on and not deleted_from and not failed_on:
        msg_parts.append(f"Already removed or not found on {', '.join(not_found_on)}")
    elif not_found_on:
        msg_parts.append(f"Not found on {', '.join(not_found_on)}")

    # 4. Clean corresponding routine playlist state if applicable
    if target_title:
        try:
            from hevy_playlist_sync import load_playlist_sync_state, save_playlist_sync_state
            st = load_playlist_sync_state(config.HEVY_PLAYLIST_STATE_PATH)
            pls = st.get("playlists", {})
            matched_rids = [rid for rid, info in pls.items() if (info.get("playlist_title") or "").strip().lower() == target_title.lower() or str(info.get("plex_rating_key") or "") == target_id or str(info.get("navidrome_playlist_id") or "") == target_id]
            if matched_rids:
                for rid in matched_rids:
                    pls.pop(rid, None)
                st["playlists"] = pls
                save_playlist_sync_state(st, config.HEVY_PLAYLIST_STATE_PATH)
        except Exception as e:
            logger.warn(f"Failed unlinking from hevy state: {e}")

    emit_json({
        "success": overall_success,
        "deleted_from": deleted_from,
        "not_found_on": not_found_on,
        "message": ". ".join(msg_parts) if msg_parts else "Deletion completed."
    })
    return True


def run_delete_playlists_json(args):
    try:
        items_to_delete = json.loads(args.delete_playlists_json)
    except Exception as e:
        emit_json({"success": False, "error": f"Invalid JSON for bulk delete: {e}"})
        return True

    active = servers.enabled_servers()
    enable_plex, enable_nav, enable_jf = "plex" in active, "navidrome" in active, "jellyfin" in active

    plex_active = []
    if enable_plex:
        try:
            plex_active = plex_client.list_ai_playlists().get("playlists", [])
        except Exception as e:
            logger.warn(f"Error fetching Plex playlists for bulk delete: {e}")

    nav_active = []
    if enable_nav:
        try:
            import navidrome_client
            nav_active = navidrome_client.list_navidrome_pulse_playlists().get("playlists", [])
        except Exception as e:
            logger.warn(f"Error fetching Navidrome playlists for bulk delete: {e}")

    jf_active = jf_pl.fetch_playlists() if enable_jf else []

    deleted_count = 0
    failed_count = 0
    deleted_titles = []

    for item in items_to_delete:
        t_id = str(item.get("rating_key") or item.get("id") or "").strip()
        t_title = str(item.get("title") or "").strip().lower()
        deleted_plex = False
        deleted_nav = False
        deleted_jf = False

        # Plex
        if enable_plex:
            if t_id.isdigit():
                try:
                    res = plex_client.delete_playlist(t_id)
                    if res.get("success"):
                        deleted_plex = True
                except Exception:
                    pass
            if not deleted_plex and t_title:
                for pl in plex_active:
                    if pl.get("title", "").strip().lower() == t_title:
                        rk = str(pl.get("rating_key") or "")
                        if rk:
                            try:
                                res = plex_client.delete_playlist(rk)
                                if res.get("success"):
                                    deleted_plex = True
                                    break
                            except Exception:
                                pass

        # Navidrome
        if enable_nav:
            import navidrome_client
            if not t_id.isdigit() and t_id and not jf_pl.is_jellyfin_id(t_id):
                try:
                    res = navidrome_client.delete_navidrome_playlist(t_id)
                    if res.get("success"):
                        deleted_nav = True
                except Exception:
                    pass
            if not deleted_nav and t_title:
                for pl in nav_active:
                    if pl.get("title", "").strip().lower() == t_title:
                        nid = str(pl.get("rating_key") or pl.get("id") or "")
                        if nid:
                            try:
                                res = navidrome_client.delete_navidrome_playlist(nid)
                                if res.get("success"):
                                    deleted_nav = True
                                    break
                            except Exception:
                                pass

        if enable_jf:
            deleted_jf = bool(jf_pl.delete_one(t_id, t_title, jf_active))

        if deleted_plex or deleted_nav or deleted_jf:
            deleted_count += 1
            if item.get("title"):
                deleted_titles.append(item["title"])
        else:
            failed_count += 1

    # Clean matching Hevy state entries
    try:
        from hevy_playlist_sync import load_playlist_sync_state, save_playlist_sync_state
        st = load_playlist_sync_state(config.HEVY_PLAYLIST_STATE_PATH)
        pls = st.get("playlists", {})
        del_titles_lower = {t.lower() for t in deleted_titles}
        del_ids = {str(item.get("rating_key") or item.get("id") or "") for item in items_to_delete}
        matched_rids = [rid for rid, info in pls.items() if (info.get("playlist_title") or "").strip().lower() in del_titles_lower or str(info.get("plex_rating_key") or "") in del_ids or str(info.get("navidrome_playlist_id") or "") in del_ids]
        if matched_rids:
            for rid in matched_rids:
                pls.pop(rid, None)
            st["playlists"] = pls
            save_playlist_sync_state(st, config.HEVY_PLAYLIST_STATE_PATH)
    except Exception as e:
        logger.warn(f"Failed unlinking from hevy state during bulk delete: {e}")

    emit_json({
        "success": deleted_count > 0 or len(items_to_delete) == 0,
        "deleted_count": deleted_count,
        "failed_count": failed_count,
        "message": f"Deleted {deleted_count} playlist(s) across active servers" + (f" ({failed_count} failed)." if failed_count else "."),
    })
    return True


def run_playlist_tracks(args):
    from dj.playlist_archive import get_playlist_tracks
    target_title = (args.playlist_title or "").strip() or None
    emit_json(get_playlist_tracks(str(args.playlist_tracks).strip(), title=target_title))
    return True


def load_staged_playlist_dict():
    """Returns the staged playlist as a wire dict, or None when nothing is staged."""
    try:
        from state.repository import StateRepository
        env = StateRepository().load_staged_playlist()
        if env:
            return env.to_wire_dict()
    except Exception:
        pass
    if os.path.exists(config.PENDING_PLAYLIST_JSON):
        try:
            with open(config.PENDING_PLAYLIST_JSON, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return None


def clear_staged_playlist():
    try:
        from state.repository import StateRepository
        StateRepository().clear_staged_playlist()
    except Exception:
        if os.path.exists(config.PENDING_PLAYLIST_JSON):
            try:
                os.remove(config.PENDING_PLAYLIST_JSON)
            except Exception:
                pass


def run_export_m3u_staged(args):
    from commands.cli_remote_helpers import export_playlist_payload
    from dj.m3u_export import archive_m3u_playlist
    out_path = getattr(args, "export_m3u_staged", "") or getattr(args, "output_path", "") or ""
    fmt = getattr(args, "export_format", "m3u8") or "m3u8"
    archive_clear = bool(getattr(args, "archive_and_clear", False))

    p_data = load_staged_playlist_dict()
    if not p_data or not p_data.get("tracks"):
        emit_json({"success": False, "error": "No staged playlist available to export."})
        return True

    title = p_data.get("title", "[Continuum AI] Mix")
    tracks = p_data.get("tracks", [])
    summary = p_data.get("rationale", "")
    res = export_playlist_payload(title, tracks, out_path=out_path, fmt=fmt, summary=summary)

    if archive_clear:
        archive_id = archive_m3u_playlist(title, tracks, summary=summary, model=p_data.get("model", ""), curation_provenance=p_data.get("curation_provenance"))
        res["archive_id"] = archive_id
        res["archived"] = True
        clear_staged_playlist()
        res["cleared_staged"] = True

    emit_json(res)
    return True


def run_export_m3u_archive(args):
    from commands.cli_remote_helpers import export_playlist_payload
    from dj.playlist_archive import get_archived_playlist

    archive_id = str(getattr(args, "export_m3u_archive", "")).strip()
    out_path = getattr(args, "output_path", "") or ""
    fmt = getattr(args, "export_format", "m3u8") or "m3u8"

    arch = get_archived_playlist(archive_id)
    if not arch or not arch.get("tracks"):
        emit_json({"success": False, "error": f"Archived playlist '{archive_id}' not found or has no tracks."})
        return True

    emit_json(export_playlist_payload(
        arch.get("title", "Archived Playlist"),
        arch.get("tracks", []),
        out_path=out_path,
        fmt=fmt,
        summary=arch.get("summary", ""),
    ))
    return True

