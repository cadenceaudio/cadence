"""Hevy routine playlist curation, push and delete.

Split out of hevy_bridge.py; everything is re-exported from hevy_bridge (import hevy_bridge, not hevy_playlists, to avoid the cycle).
Helpers are called as `hb.<name>` so patches on `hevy_bridge.<name>` keep working.
"""
from config import get_config, get_hevy_duration_padding_pct
from datetime import datetime
from typing import Optional, Dict, Any, List
import json
import os

from core import edition, servers
from dj import local_llm_client, model_catalog
import hevy_bridge as hb
import hevy_jellyfin
import hevy_methods
import push_dispatch


def build_hevy_curation_prompt(
    routine: Optional[Dict[str, Any]] = None,
    target_duration: int = 45,
    raw_duration: int = 45,
    padding_pct: int = 20,
    genre_instruction: Optional[str] = None,
    readiness_tier: Optional[str] = None,
) -> str:
    """Constructs the canonical Hevy workout prompt with athletic context, explicit phase plan, and optional cooldown."""
    r = routine or {}
    clean_title = (r.get("title") or "Full Body Workout").strip()
    exercises = r.get("exercises") or []
    ex_names = []
    for ex in exercises:
        if isinstance(ex, dict):
            ex_names.append(ex.get("title") or ex.get("name") or "")
        elif isinstance(ex, str):
            ex_names.append(ex)
    ex_names = [e for e in ex_names if e]

    muscles = r.get("muscle_summary") or ""
    if not muscles:
        try:
            muscles = ", ".join(hb._infer_muscles(exercises, title=clean_title)[:4])
        except Exception:
            muscles = "Full Body Strength"

    parts = [f"Hevy workout routine: {clean_title}."]
    if muscles:
        parts.append(f"Target focus: {muscles}.")
    if ex_names:
        parts.append(f"Key exercises: {', '.join(ex_names[:6])}.")
    parts.append(f"Workout length: {raw_duration}m planned lifting + {padding_pct}% buffer -> {target_duration}m target mix.")
    if genre_instruction:
        parts.append(genre_instruction)

    # Readiness tier phrase (passes tier phrase only, no raw vitals)
    if readiness_tier and edition.allow_biometrics_in_llm_prompt():
        r_clean = str(readiness_tier).strip().lower()
        if r_clean in ("recovery", "low"):
            parts.append("Readiness tier: recovery (moderate intensity, smooth flow, no harsh dissonance).")
        elif r_clean in ("optimal", "high"):
            parts.append("Readiness tier: optimal (high drive, peak intensity E >= 0.70).")

    # Explicit phase plan targets & cooldown taper setting
    enable_cooldown = get_config("ENABLE_FIT_COOLDOWN_TAPER", "false").lower() in ("true", "1", "yes")
    cooldown_min = min(8, max(5, round(target_duration * 0.12))) if enable_cooldown else 0
    warmup_min = min(8, max(5, round(target_duration * 0.10)))
    peak_min = max(10, target_duration - warmup_min - cooldown_min)

    if enable_cooldown:
        parts.append(f"Phase targets: warmup ~{warmup_min}m (ignition), peak working drive ~{peak_min}m, cooldown taper ~{cooldown_min}m (tail).")
        parts.append("Structure the energy arc with an energizing warmup, driving high-focus flow through the core working sets, and a gradual cooldown/breathing taper at the tail end.")
    else:
        parts.append(f"Phase targets: warmup ~{warmup_min}m (ignition), peak working drive ~{peak_min}m (sustained to final track).")
        parts.append("Structure the energy arc with an energizing warmup and sustained high-focus driving flow through the core working sets to the final track.")

    return " ".join(parts)


def curate_and_push_hevy_routine(
    routine: Dict[str, Any],
    padding_pct: Optional[int] = None,
    curation_mode: Optional[str] = None,
    force_reroll: bool = False,
    existing_entry: Optional[Dict[str, Any]] = None,
    provider: Optional[str] = None,
    sonic_bridge_mode: Optional[str] = None,
    genre_override: Optional[str] = None,
    model: Optional[str] = None,
    trigger: Optional[str] = None,
    refresh_providers: bool = True,
) -> Dict[str, Any]:
    """
    CANONICAL SINGLE SOURCE OF TRUTH for Hevy routine playlist curation.
    Used identically by:
      1. Manual GUI clicks: '+ Curate Mix' and 'Re-roll' in HevyWorkoutsStudioTab.swift
      2. Autonomous event sync: Equilibrium routine create/update triggers
    """
    routine_id = str(routine.get("id") or routine.get("routine_id") or "")
    clean_title = (routine.get("title") or "Workout").strip()
    formatted_title = hb.format_hevy_playlist_title(clean_title)

    trigger_map = {
        "routine_update": "Routine Updated",
        "routine_updated": "Routine Updated",
        "new_routine": "New Routine",
        "routine_created": "New Routine",
        "reroll": "Manual Re-roll",
        "manual_reroll": "Manual Re-roll",
        "manual_curate": "Manual Curate",
        "manual": "Manual Curate",
    }
    raw_trigger = (trigger or ("reroll" if force_reroll else "manual_curate")).strip().lower()
    trigger_label = trigger_map.get(raw_trigger, raw_trigger.replace("_", " ").title())

    raw_dur = int(routine.get("duration_minutes") or hb._estimate_duration(clean_title, routine.get("exercises") or [], default=45))
    eff_pct = get_hevy_duration_padding_pct() if padding_pct is None else int(padding_pct)
    target_duration = hb.calculate_padded_workout_duration(raw_dur, padding_pct=eff_pct)

    import hevy_genre_steering as hgs
    genre_resolution = hgs.resolve_fit_curation_genres(routine, explicit_genre=genre_override)
    genre_inst = genre_resolution.get("prompt_instruction")
    cooldown_artists = genre_resolution.get("cooldown_artists", [])

    fit_info = hevy_methods.resolve_fit_snapshot(routine, "", force_refresh=refresh_providers)
    prompt = hb.build_hevy_curation_prompt(
        routine, target_duration=target_duration, raw_duration=raw_dur,
        padding_pct=eff_pct, genre_instruction=genre_inst, readiness_tier=fit_info["readiness_tier"],
    )
    fit_info = hevy_methods.resolve_fit_snapshot(routine, prompt, force_refresh=False)
    prompt = fit_info["prompt"]

    tracks = []
    rks = []
    summary_text = f"Cadence AI playlist for Hevy routine: {clean_title} ({raw_dur}m + {eff_pct}% buffer -> {target_duration}m)"
    curation_prov = None
    gen_res = {}

    def _cfg_on(key: str) -> bool:
        return str(get_config(key, "true") or "true").strip().lower() in ("true", "1", "yes")

    gemini_key = (get_config("GEMINI_API_KEY", "") or "").strip() if _cfg_on("ENABLE_GEMINI") else ""
    openai_key = (get_config("OPENAI_API_KEY", "") or "").strip() if _cfg_on("ENABLE_OPENAI") else ""
    anthropic_key = (get_config("ANTHROPIC_API_KEY", "") or "").strip() if _cfg_on("ENABLE_ANTHROPIC") else ""

    local_ok = local_llm_client.is_local_llm_configured()
    has_ai = bool(gemini_key or openai_key or anthropic_key or local_ok)
    fit_model = (model or get_config("CADENCE_FIT_MODEL", "default") or "default").strip()
    target_model = None
    ai_prov = provider

    if fit_model and fit_model != "default":
        if fit_model == "local":
            ai_prov = "smart_local"
        else:
            detected_prov = model_catalog.provider_of(fit_model)
            if detected_prov:
                ai_prov = detected_prov
                target_model = fit_model

    if not ai_prov:
        configured_ai = (get_config("AI_PROVIDER", "") or "").strip().lower()
        if configured_ai in ("gemini", "openai", "anthropic", "local"):
            ai_prov = configured_ai
        else:
            ai_prov = "gemini" if gemini_key else ("openai" if openai_key else ("anthropic" if anthropic_key else ("local" if local_ok else "smart_local")))

    try:
        if fit_info["resolved_method"] in ("fast_relay", "beatmatch_relay"):
            relay = hevy_methods.generate_fast_relay(clean_title, target_duration, prompt, cooldown_artists, fit_info["reason"], method=fit_info["resolved_method"])
            tracks, rks, summary_text, curation_prov = relay["tracks"], relay["rks"], relay["rationale"], relay["curation_provenance"]
        elif has_ai and ai_prov in ("gemini", "openai", "anthropic", "local"):
            try:
                import ai_dj
            except ImportError:
                from src import ai_dj
            gen_res = ai_dj.generate_ai_playlist(
                prompt=prompt, duration_minutes=target_duration, curation_mode=curation_mode or "balanced",
                routine_title=clean_title, provider=ai_prov, model=target_model, is_reroll=force_reroll,
                origin="cadence_fit", persist_staged=False, sonic_bridge_mode=sonic_bridge_mode,
                exclude_artists=cooldown_artists, curation_method=fit_info["ai_method"],
            )
            if not gen_res.get("success", bool(gen_res.get("tracks"))):
                raise RuntimeError(gen_res.get("error") or "AI Fit curation failed")
            tracks = gen_res.get("tracks", [])
            rks = [t.get("rating_key") for t in tracks if t.get("rating_key")]
            if gen_res.get("rationale"):
                summary_text = gen_res.get("rationale")
            curation_prov = gen_res.get("curation_provenance")
        else:
            import smart_dj
            curated = smart_dj.generate_workout_playlist(
                duration_minutes=target_duration, prompt=prompt, routine_title=clean_title, exclude_artists=cooldown_artists,
            )
            tracks = curated.get("tracks", [])
            rks = [t.get("rating_key") for t in tracks if t.get("rating_key")]
            if curated.get("dj_rationale") or curated.get("rationale"):
                summary_text = curated.get("dj_rationale") or curated.get("rationale")
    except Exception as e:
        hb.logger.error(f"Error curating tracks for routine '{clean_title}': {e}")
        try:
            import smart_dj
            curated = smart_dj.generate_workout_playlist(
                duration_minutes=target_duration, prompt=prompt, routine_title=clean_title, exclude_artists=cooldown_artists,
            )
            tracks = curated.get("tracks", [])
            rks = [t.get("rating_key") for t in tracks if t.get("rating_key")]
            if curated.get("dj_rationale") or curated.get("rationale"):
                summary_text = curated.get("dj_rationale") or curated.get("rationale")
        except Exception as fb_err:
            hb.logger.error(f"Smart DJ fallback failed for routine '{clean_title}': {fb_err}")
    if tracks:
        tracks = hevy_methods.apply_fit_pacing(tracks, fit_info["resolved_method"])
        rks = [t.get("rating_key") for t in tracks if t.get("rating_key")]
        hevy_methods.record_fit_method_used(fit_info["resolved_method"])

    trigger_prefix = f"[Trigger: {trigger_label}]"
    if trigger_prefix not in summary_text and not summary_text.startswith("Trigger:"):
        summary_text = f"{trigger_prefix} {summary_text}"

    if curation_prov is None:
        curation_prov = {
            "sonic_engine": "local_library",
            "sonic_label": "Local Sonic DJ",
            "sonic_status": "local",
            "sonic_summary": "Offline local algorithmic sequencing.",
            "bridges_count": 0,
            "audiomuse_bridges": 0,
            "plex_bridges": 0,
            "volume_matched": False,
            "modules": [],
        }
    if isinstance(curation_prov, dict):
        curation_prov["trigger"] = raw_trigger
        curation_prov["trigger_label"] = trigger_label
        curation_prov["trigger_description"] = f"Playlist generation initiated via {trigger_label.lower()}."
        hevy_methods.attach_fit_method_provenance(curation_prov, fit_info)
        prov_mods = curation_prov.setdefault("modules", [])
        if not any(m.get("module_id") == "curation_trigger" for m in prov_mods):
            prov_mods.insert(0, {
                "module_id": "curation_trigger",
                "display_name": "Curation Trigger",
                "category": "trigger",
                "status": "active",
                "input_summary": f"Trigger: {trigger_label}",
                "output_summary": f"Playlist curated via {trigger_label.lower()}.",
                "data_returned": f"Trigger: {raw_trigger} • Label: {trigger_label}",
            })

    _main, push_targets = servers.fit_push_plan(get_config)
    push_plex, push_nav, push_jf = (s in push_targets for s in servers.SERVERS)

    existing_rk = None
    if existing_entry:
        existing_rk = existing_entry.get("plex_rating_key")
    if not existing_rk:
        existing_rk = routine.get("existing_playlist_id")

    rating_key = None
    destinations = []

    # 2A. Plex Upsert with Self-Healing Fallback
    plex_rks = push_dispatch.plex_rating_keys(tracks) if (tracks and push_plex) else []
    if plex_rks and push_plex:
        try:
            try:
                import plex_client
            except ImportError:
                from src import plex_client
            res = plex_client.create_audio_playlist(
                registry_meta={"source": "hevy", "routine_id": str(routine.get("id") or routine.get("routine_id") or "")},
                title=formatted_title,
                rating_keys=plex_rks,
                summary=summary_text,
                replace_rating_key=existing_rk if (force_reroll or existing_rk) else None,
            )
            if res.get("success"):
                rating_key = res.get("ratingKey") or res.get("rating_key")
                destinations.append("plex")
            else:
                if existing_rk:
                    hb.logger.warn(f"Plex in-place replace failed for '{existing_rk}', self-healing with new playlist.")
                    res2 = plex_client.create_audio_playlist(
                        registry_meta={"source": "hevy", "routine_id": str(routine.get("id") or routine.get("routine_id") or "")},
                        title=formatted_title,
                        rating_keys=plex_rks,
                        summary=summary_text,
                        replace_rating_key=None,
                    )
                    if res2.get("success"):
                        rating_key = res2.get("ratingKey") or res2.get("rating_key")
                        destinations.append("plex")
        except Exception as e:
            hb.logger.error(f"Plex upsert error: {e}")

    # 2B. Navidrome Upsert
    if tracks and push_nav:
        try:
            try:
                import navidrome_client
            except ImportError:
                from src import navidrome_client
            nav_res = navidrome_client.push_playlist_to_navidrome(
                registry_meta={"source": "hevy", "routine_id": str(routine.get("id") or routine.get("routine_id") or "")},
                title=formatted_title,
                tracks=tracks,
                comment=summary_text,
            )
            if nav_res.get("success"):
                destinations.append("navidrome")
                if not rating_key:
                    rating_key = nav_res.get("playlist_id")
        except Exception as e:
            hb.logger.error(f"Navidrome upsert error: {e}")

    # 2C. Jellyfin Upsert
    if tracks and push_jf:
        try:
            jf_res = hevy_jellyfin.upsert(formatted_title, tracks, summary_text, str(routine.get("id") or routine.get("routine_id") or ""))
            if jf_res.get("success"):
                destinations.append("jellyfin")
                if not rating_key:
                    rating_key = jf_res.get("playlist_id")
        except Exception as e:
            hb.logger.error(f"Jellyfin upsert error: {e}")

    # 3. Snapshot State & Archive Generation
    if rating_key:
        try:
            hb.save_routine_snapshot(
                routine_title=clean_title,
                playlist_id=str(rating_key or ""),
                playlist_title=formatted_title,
                routine_data=routine,
            )
        except Exception:
            pass

    # Archive generation details for inspector & re-push
    if tracks and (rating_key or destinations):
        try:
            from dj.playlist_archive import archive_pushed_playlist
            arch_id = str(rating_key or routine_id)
            archive_pushed_playlist(
                playlist_id=arch_id,
                title=formatted_title,
                tracks=tracks,
                summary=summary_text,
                model=gen_res.get("model") or ai_prov,
                provider=gen_res.get("provider") or ai_prov,
                curation_provenance=curation_prov,
            )
        except Exception as e:
            hb.logger.warn(f"Failed to archive Hevy routine generation: {e}")

        try:
            import play_ledger
            play_ledger.record_cadence_push(tracks, "cadence_fit", formatted_title)
        except Exception as e:
            hb.logger.debug(f"Failed to record cadence push in ledger: {e}")

    content_hash = hb.compute_routine_content_hash(routine)

    return {
        "success": bool(destinations),
        "routine_id": routine_id,
        "routine_title": clean_title,
        "playlist_title": formatted_title,
        "plex_rating_key": rating_key,
        "routine_updated_at": routine.get("updated_at") or routine.get("created_at") or "",
        "content_hash": content_hash,
        "sync_reason": raw_trigger,
        "trigger": raw_trigger,
        "trigger_label": trigger_label,
        "summary": summary_text,
        "synced_at": datetime.now().isoformat(),
        "track_count": len(tracks),
        "destinations": destinations,
        "raw_duration_minutes": raw_dur,
        "padded_duration_minutes": target_duration,
        "padding_pct": eff_pct,
        "provider": ai_prov,
        "model": target_model or fit_model,
        "resolved_genres": genre_resolution.get("resolved_genres", []),
        "genre_instruction": genre_inst or "",
        "curation_provenance": curation_prov,
    }


def delete_routine_playlist(
    routine_id: str,
    routine_title: Optional[str] = None,
    playlist_id: Optional[str] = None,
    playlist_title: Optional[str] = None,
    snapshot_path: Optional[str] = None,
) -> Dict[str, Any]:
    """
    Deletes an associated workout routine playlist across all configured libraries
    (Plex, Navidrome) and unlinks it from local routine snapshots.
    If the playlist cannot be found remotely (e.g. renamed or already deleted),
    it still cleanly unlinks local state and reports not_found gracefully.
    """
    target_path = snapshot_path or hb.HEVY_SNAPSHOTS_FILE
    snapshots = hb.load_routine_snapshots(target_path)

    r_id = str(routine_id or "").strip()
    r_norm = hb._norm_routine_key(routine_title or "")

    prev_snap = snapshots.get(f"id:{r_id}") or snapshots.get(r_norm) or {}
    target_pid = playlist_id or prev_snap.get("playlist_id") or ""
    target_title = playlist_title or prev_snap.get("playlist_title") or (hb.format_hevy_playlist_title(routine_title) if routine_title else "")

    deleted_from: List[str] = []

    # 1. Plex Deletion
    try:
        import plex_client
        plex_deleted = False
        if target_pid:
            p_res = plex_client.delete_playlist(target_pid)
            if p_res.get("success"):
                deleted_from.append("Plex")
                plex_deleted = True
        if not plex_deleted and target_title:
            ai_pls = plex_client.list_ai_playlists().get("playlists", [])
            norm_rt = hb._norm_routine_key(routine_title) if routine_title else ""
            for pl in ai_pls:
                curr_t = (pl.get("title") or "").strip()
                pl_norm = hb._norm_routine_key(curr_t.split(" - ", 1)[-1] if " - " in curr_t else curr_t)
                if curr_t.lower() == target_title.lower() or (norm_rt and pl_norm == norm_rt):
                    rk = str(pl.get("rating_key") or "")
                    if rk:
                        p_res = plex_client.delete_playlist(rk)
                        if p_res.get("success"):
                            deleted_from.append("Plex")
                            break
    except Exception as e:
        hb.logger.warn(f"Error attempting Plex playlist deletion: {e}")

    # 2. Navidrome Deletion
    try:
        import navidrome_client
        nav_pls_res = navidrome_client.list_navidrome_pulse_playlists()
        if nav_pls_res.get("success"):
            norm_rt = hb._norm_routine_key(routine_title) if routine_title else ""
            for pl in nav_pls_res.get("playlists", []):
                curr_t = (pl.get("title") or "").strip()
                pl_norm = hb._norm_routine_key(curr_t.split(" - ", 1)[-1] if " - " in curr_t else curr_t)
                if (target_title and curr_t.lower() == target_title.lower()) or (norm_rt and pl_norm == norm_rt):
                    n_id = str(pl.get("rating_key") or pl.get("id") or "")
                    if n_id:
                        del_res = navidrome_client.delete_navidrome_playlist(n_id)
                        if del_res.get("success"):
                            deleted_from.append("Navidrome")
                            break
    except Exception as e:
        hb.logger.warn(f"Error attempting Navidrome playlist deletion: {e}")

    # 3. Jellyfin Deletion
    try:
        if hevy_jellyfin.delete_matching(target_title, routine_title):
            deleted_from.append("Jellyfin")
    except Exception as e:
        hb.logger.warn(f"Error attempting Jellyfin playlist deletion: {e}")

    # 4. Unlink from local routine snapshots
    changed = False
    if f"id:{r_id}" in snapshots:
        del snapshots[f"id:{r_id}"]
        changed = True
    if r_norm and r_norm in snapshots:
        del snapshots[r_norm]
        changed = True

    if changed:
        try:
            os.makedirs(os.path.dirname(os.path.abspath(target_path)), exist_ok=True)
            tmp_path = f"{target_path}.tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump(snapshots, f, indent=2, ensure_ascii=False)
            os.replace(tmp_path, target_path)
        except Exception as e:
            hb.logger.warn(f"Failed to update snapshots after playlist deletion: {e}")

    not_found = (len(deleted_from) == 0)
    if not_found:
        msg = f"Playlist '{target_title or routine_title}' was not found on connected music servers (it may have been renamed or removed). Routine snapshot was unlinked."
    else:
        msg = f"Successfully removed playlist from {', '.join(deleted_from)} and unlinked routine."

    return {
        "success": True,
        "deleted_from": deleted_from,
        "not_found": not_found,
        "message": msg,
        "routine_id": r_id,
    }
