"""Plex playlist operations (list, delete, items, roster limit, create, push staged).

Split out of plex_client.py. Everything is re-exported from plex_client, which is the module to import
(importing plex_playlists first would hit the import cycle). Helpers are called as `pc.<name>` so tests
and callers that patch `plex_client.<name>` keep working.
"""
import json
import os
import urllib.parse
import urllib.request

import plex_client as pc
from core import in_place_push, playlist_classes, playlist_registry


def list_ai_playlists(base_url=None, token=None):
    """
    Lists all playlists on the server where playlistType == 'audio' and title starts with '[AI]'.
    """
    b_url = (base_url or pc.get_config("PLEX_URL", "http://127.0.0.1:32400")).rstrip("/")
    tok = token if token is not None else pc.get_config("PLEX_TOKEN")
    url = f"{b_url}/playlists?playlistType=audio"
    headers = pc._make_headers(token=tok)
    try:
        m_id = pc.get_config("PLEX_MACHINE_IDENTIFIER", "")
        resp_bytes, effective_b = pc._send_resilient_request(url, headers=headers, method="GET", timeout=10, max_retries=2, base_url=b_url)
        data = json.loads(resp_bytes.decode("utf-8"))
        meta = data.get("MediaContainer", {}).get("Metadata", [])
        ai_playlists = []
        for item in meta:
            title = item.get("title", "")
            if (
                title.startswith("[Continuum") or title.startswith("[Cadence")
                or title.startswith("[Pulse")
                or title.startswith("[AI]")
                or title.startswith("[Smart]")
                or "[ai]" in title.lower()
                or "cadence" in title.lower()
            ):
                rk = item.get("ratingKey")
                web_url = pc.resolve_local_web_url(effective_b, machine_id=m_id, rating_key=rk)
                ai_playlists.append({
                    "rating_key": str(rk),
                    "title": title,
                    "track_count": item.get("leafCount", 0),
                    "duration_ms": item.get("duration", 0),
                    "summary": item.get("summary", ""),
                    "added_at": item.get("addedAt", 0),
                    "updated_at": item.get("updatedAt", 0),
                    "web_url": web_url,
                })
        ai_playlists.sort(key=lambda p: p.get("updated_at", 0), reverse=True)
        # Automatic server-side deduplication: keep newest, purge any exact title duplicates
        unique_playlists = []
        seen_titles = set()
        for pl in ai_playlists:
            norm_title = pl.get("title", "").strip().lower()
            if norm_title in seen_titles:
                try:
                    pc.delete_playlist(pl["rating_key"], base_url=effective_b, token=tok)
                except Exception:
                    pass
            else:
                seen_titles.add(norm_title)
                unique_playlists.append(pl)
        return {"success": True, "playlists": unique_playlists}
    except Exception as e:
        return {"success": False, "error": str(e), "playlists": []}

def delete_playlist(playlist_rating_key, base_url=None, token=None):
    """
    Deletes a playlist from Plex Media Server.
    """
    b_url = (base_url or pc.get_config("PLEX_URL", "http://127.0.0.1:32400")).rstrip("/")
    tok = token if token is not None else pc.get_config("PLEX_TOKEN")
    url = f"{b_url}/playlists/{playlist_rating_key}"
    headers = pc._make_headers(token=tok)
    try:
        pc._send_resilient_request(url, headers=headers, method="DELETE", timeout=10, max_retries=2, base_url=b_url)
        playlist_registry.forget("plex", playlist_rating_key)
        return {"success": True}
    except Exception as e:
        return {"success": False, "error": str(e)}

def get_playlist_items(playlist_rating_key, base_url=None, token=None):
    """
    Fetches all track items in a playlist from Plex Media Server.
    Returns list of track dicts with ratingKey, title, artist, album, duration, userRating.
    """
    b_url = (base_url or pc.get_config("PLEX_URL", "http://127.0.0.1:32400")).rstrip("/")
    tok = token if token is not None else pc.get_config("PLEX_TOKEN")
    url = f"{b_url}/playlists/{playlist_rating_key}/items"
    headers = pc._make_headers(token=tok)
    try:
        resp_bytes, _ = pc._send_resilient_request(url, headers=headers, method="GET", timeout=10, max_retries=2, base_url=b_url)
        data = json.loads(resp_bytes.decode("utf-8"))
        meta = data.get("MediaContainer", {}).get("Metadata", [])
        items = []
        for it in meta:
            items.append({
                "rating_key": int(it.get("ratingKey") or 0),
                "title": it.get("title", "Untitled Track"),
                "artist": it.get("grandparentTitle") or it.get("originalTitle") or "Unknown Artist",
                "album": it.get("parentTitle", ""),
                "duration_ms": int(it.get("duration") or 0),
                "user_rating": float(it.get("userRating") or 0.0),
            })
        return {"success": True, "items": items}
    except Exception as e:
        return {"success": False, "error": str(e), "items": []}

def enforce_ai_roster_limit(max_limit=None, base_url=None, token=None, exclude_rating_key=None):
    """Deletes the oldest non-daily managed playlists once the roster cap is reached."""
    from plex_roster import roster_victims
    res = pc.list_ai_playlists(base_url=base_url, token=token)
    if not res.get("success"):
        return
    pls = res.get("playlists", [])
    if exclude_rating_key is not None:
        excl = str(exclude_rating_key)
        pls = [p for p in pls if str(p.get("rating_key")) != excl]
    for p in roster_victims(pls, max_limit or pc.MAX_AI_PLAYLISTS):
        pc.delete_playlist(p["rating_key"], base_url=base_url, token=token)

def create_audio_playlist(title, rating_keys, summary="", machine_id=None, base_url=None, token=None, replace_rating_key=None, registry_meta=None):
    """
    Creates an audio playlist in Plex using comma-separated track ratingKeys.
    Updates the playlist summary with the AI DJ Rationale.
    Instantly appears in Plexamp!
    """
    if not [rk for rk in (rating_keys or []) if rk]:
        return {"success": False, "error": "Refusing to create an empty playlist (no tracks)."}
    b_url = (base_url or pc.get_config("PLEX_URL", "http://127.0.0.1:32400")).rstrip("/")
    tok = token if token is not None else pc.get_config("PLEX_TOKEN")
    m_id = machine_id or pc.get_config("PLEX_MACHINE_IDENTIFIER")
    if not m_id:
        conn_res = pc.test_connection(base_url=b_url, token=tok)
        if conn_res.get("success"):
            m_id = conn_res.get("machine_identifier")

    if not m_id:
        return {"success": False, "error": "Could not determine Plex machineIdentifier."}

    # Prefix enforcement: preserve [Continuum...], [Cadence...], [Pulse...], [AI], [Smart], or add [Continuum]
    clean_title = playlist_classes.normalize_title(title)
    if not clean_title.startswith(("[Continuum", "[Cadence", "[Pulse", "[AI]", "[Smart]", "[Sonic Depth]", "[Song Path]")):
        clean_title = f"[Continuum] - {clean_title}"

    # Snapshot prior matching playlists so we only delete them AFTER the new playlist succeeds.
    old_rks_to_delete = []
    if replace_rating_key:
        old_rks_to_delete.append(str(replace_rating_key))
    try:
        existing_res = pc.list_ai_playlists(base_url=b_url, token=tok)
        if existing_res.get("success"):
            clean_canon = playlist_classes.canonical_match_key(clean_title)
            for pl in existing_res.get("playlists", []):
                pl_t = pl.get("title", "").strip()
                if pl_t.lower() == clean_title.lower() or playlist_classes.canonical_match_key(pl_t) == clean_canon:
                    old_rk = str(pl.get("rating_key") or "")
                    if old_rk and old_rk not in old_rks_to_delete:
                        old_rks_to_delete.append(old_rk)
    except Exception:
        pass

    csv_keys = ",".join(str(rk) for rk in rating_keys)
    item_uri = f"server://{m_id}/com.plexapp.plugins.library/library/metadata/{csv_keys}"
    query = urllib.parse.urlencode({
        "type": "audio",
        "title": clean_title,
        "smart": 0,
        "uri": item_uri,
    })

    create_url = f"{b_url}/playlists?{query}"
    headers = pc._make_headers(token=tok)

    if old_rks_to_delete and in_place_push.is_in_place_eligible(clean_title, registry_meta):
        target_rk = str(replace_rating_key or old_rks_to_delete[0])
        in_place_res = in_place_push.update_plex_playlist_in_place(
            base_url=b_url,
            token=tok,
            target_rk=target_rk,
            clean_title=clean_title,
            item_uri=item_uri,
            summary=summary,
            headers=headers,
            send_fn=pc._send_resilient_request,
        )
        if in_place_res:
            eff_url = in_place_res["effective_base_url"]
            playlist_registry.record("plex", target_rk, clean_title, **(registry_meta or {}))
            for old_rk in old_rks_to_delete:
                if old_rk and str(old_rk) != str(target_rk):
                    try:
                        pc.delete_playlist(old_rk, base_url=eff_url, token=tok)
                    except Exception:
                        pass
            try:
                pc.enforce_ai_roster_limit(base_url=eff_url, token=tok, exclude_rating_key=target_rk)
            except TypeError:
                pc.enforce_ai_roster_limit(base_url=eff_url, token=tok)
            web_url = pc.resolve_local_web_url(eff_url, machine_id=m_id, rating_key=target_rk)
            if pc.plex_logger:
                pc.plex_logger.info(f"Plex playlist '{clean_title}' updated in place ({len(rating_keys)} tracks, rk={target_rk})")
            return {
                "success": True,
                "rating_key": target_rk,
                "title": clean_title,
                "track_count": len(rating_keys),
                "web_url": web_url,
                "updated_in_place": True,
            }

    try:
        resp_bytes, effective_b_url = pc._send_resilient_request(
            create_url,
            headers=headers,
            method="POST",
            data=b"",
            timeout=15,
            max_retries=2,
            base_url=b_url,
        )
        data = json.loads(resp_bytes.decode("utf-8"))
        meta = data.get("MediaContainer", {}).get("Metadata", [])
        if not meta:
            return {"success": False, "error": "Plex did not return created playlist metadata."}
        if str(meta[0].get("leafCount", "1")) == "0":
            pc.delete_playlist(str(meta[0].get("ratingKey")), base_url=b_url, token=tok)
            return {"success": False, "error": "Plex created the playlist with 0 playable tracks (stale rating keys); removed it."}

        created_rk = meta[0].get("ratingKey")

        if summary and created_rk:
            summary_query = urllib.parse.urlencode({"summary": summary.strip()})
            put_url = f"{effective_b_url}/playlists/{created_rk}?{summary_query}"
            try:
                pc._send_resilient_request(
                    put_url,
                    headers=headers,
                    method="PUT",
                    data=b"",
                    timeout=8,
                    max_retries=1,
                    base_url=effective_b_url,
                )
            except Exception:
                pass

        playlist_registry.record("plex", created_rk, clean_title, **(registry_meta or {}))
        for old_rk in old_rks_to_delete:
            if old_rk and str(old_rk) != str(created_rk):
                try:
                    pc.delete_playlist(old_rk, base_url=effective_b_url, token=tok)
                except Exception:
                    pass
        try:
            pc.enforce_ai_roster_limit(base_url=effective_b_url, token=tok, exclude_rating_key=created_rk)
        except TypeError:
            pc.enforce_ai_roster_limit(base_url=effective_b_url, token=tok)
        web_url = pc.resolve_local_web_url(effective_b_url, machine_id=m_id, rating_key=created_rk)
        if pc.plex_logger:
            pc.plex_logger.info(f"Plex playlist '{clean_title}' successfully created ({len(rating_keys)} tracks)")

        return {
            "success": True,
            "rating_key": created_rk,
            "title": clean_title,
            "track_count": len(rating_keys),
            "web_url": web_url,
        }
    except Exception as e:
        clean_err = str(e)
        if pc._is_transient_network_error(e):
            clean_err = f"Plex server at {b_url} was temporarily unreachable (No route to host). Please check network and retry."
        return {"success": False, "error": clean_err}


def push_staged_playlist(base_url=None, token=None, machine_id=None):
    """
    Pushes the playlist currently staged in PENDING_PLAYLIST_JSON to Plex.
    Archives playlist details and records shootout telemetry if applicable.
    """
    from config import PENDING_PLAYLIST_JSON
    if not os.path.exists(PENDING_PLAYLIST_JSON):
        return {"success": False, "error": f"No staged playlist found in {PENDING_PLAYLIST_JSON}"}
    try:
        with open(PENDING_PLAYLIST_JSON, "r", encoding="utf-8") as f:
            p_data = json.load(f)
        rks = []
        seen_rks = set()
        for t in p_data.get("tracks", []):
            rk = t.get("rating_key")
            if rk is not None and str(rk).isdigit() and int(rk) < 2_000_000_000:
                if str(rk) not in seen_rks:
                    seen_rks.add(str(rk))
                    rks.append(rk)
            elif t.get("title"):
                hit = pc.search_track(t.get("title", ""), t.get("artist"))
                if hit and hit.get("ratingKey") and str(hit["ratingKey"]) not in seen_rks:
                    seen_rks.add(str(hit["ratingKey"]))
                    rks.append(hit["ratingKey"])
        replace_rk = p_data.get("replace_playlist_id")
        title = p_data.get("title", "[AI] Playlist")
        res = pc.create_audio_playlist(
            title=title,
            rating_keys=rks,
            summary=p_data.get("rationale", ""),
            base_url=base_url,
            token=token,
            machine_id=machine_id,
            replace_rating_key=replace_rk,
        )
        if res.get("success"):
            try:
                from dj.history import record_used_tracks
                if p_data.get("tracks"):
                    record_used_tracks(p_data["tracks"])
            except Exception:
                pass
            try:
                from dj.playlist_archive import archive_pushed_playlist
                archive_pushed_playlist(
                    playlist_id=str(res.get("rating_key") or ""),
                    title=title,
                    tracks=p_data.get("tracks", []),
                    summary=p_data.get("rationale", ""),
                    model=p_data.get("model", ""),
                    curation_provenance=p_data.get("curation_provenance"),
                )
            except Exception:
                pass
            try:
                # Trigger rolling retention pruning for non-daily AI playlists
                from pulse.retention import prune_non_daily_ai_playlists
                prune_non_daily_ai_playlists(base_url=base_url, token=token)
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
                    )
            except Exception:
                pass
        return res
    except Exception as e:
        return {"success": False, "error": str(e)}


def rename_plex_playlist(rating_key: str, new_title: str, base_url=None, token=None):
    """Renames an existing Plex playlist in place via PUT /playlists/{ratingKey} and updates playlist_registry."""
    clean_rk = str(rating_key or "").strip()
    clean_title = (new_title or "").strip()
    if not clean_rk or not clean_title:
        return {"success": False, "error": "rating_key and new_title are required"}
    b_url = (base_url or pc.get_config("PLEX_URL", "http://127.0.0.1:32400")).rstrip("/")
    tok = token if token is not None else pc.get_config("PLEX_TOKEN")
    headers = pc._make_headers(token=tok)
    query = urllib.parse.urlencode({"title": clean_title})
    put_url = f"{b_url}/playlists/{clean_rk}?{query}"
    try:
        pc._send_resilient_request(
            put_url, headers=headers, method="PUT", data=b"", timeout=10, max_retries=1, base_url=b_url,
        )
        playlist_registry.record("plex", clean_rk, clean_title)
        return {"success": True, "rating_key": clean_rk, "title": clean_title}
    except Exception as e:
        return {"success": False, "error": str(e)}
