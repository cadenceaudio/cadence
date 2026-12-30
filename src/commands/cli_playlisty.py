"""
src/commands/cli_playlisty.py
Send staged or archived playlists to Apple Music through the Playlisty hand-off.
Supports interactive .plif preview, background Shortcut, and shared iCloud inbox.
"""
from __future__ import annotations

from commands.cli_common import emit_json
from commands.cli_playlists import clear_staged_playlist, load_staged_playlist_dict
from dj.m3u_export import archive_m3u_playlist
from dj.playlist_archive import get_archived_playlist
from dj.playlisty_bridge import process_icloud_inbox, send_to_playlisty, trigger_playlisty_handoff
from dj.playlisty_shortcut_builder import generate_and_sign_shortcuts


def run_send_playlisty_staged(args) -> bool:
    p_data = load_staged_playlist_dict()
    if not p_data or not p_data.get("tracks"):
        emit_json({"success": False, "error": "No staged playlist available to send."})
        return True

    title = p_data.get("title", "[Continuum AI] Mix")
    tracks = p_data.get("tracks", [])
    summary = p_data.get("rationale", "")
    mode = getattr(args, "playlisty_mode", None)
    res = trigger_playlisty_handoff(title, tracks, summary=summary, handoff_mode=mode)

    if res.get("success") and bool(getattr(args, "archive_and_clear", False)):
        res["archive_id"] = archive_m3u_playlist(
            title, tracks,
            summary=summary,
            model=p_data.get("model", ""),
            curation_provenance=p_data.get("curation_provenance"),
            destinations=["apple_music"],
        )
        res["archived"] = True
        clear_staged_playlist()
        res["cleared_staged"] = True

    emit_json(res)
    return True


def run_send_playlisty_archive(args) -> bool:
    archive_id = str(getattr(args, "send_playlisty_archive", "")).strip()
    arch = get_archived_playlist(archive_id)
    if not arch or not arch.get("tracks"):
        emit_json({"success": False, "error": f"Archived playlist '{archive_id}' not found or has no tracks."})
        return True

    title = arch.get("title", "Archived Playlist")
    tracks = arch.get("tracks", [])
    summary = arch.get("summary", "")
    mode = getattr(args, "playlisty_mode", None)
    res = trigger_playlisty_handoff(title, tracks, summary=summary, handoff_mode=mode)

    emit_json(res)
    return True


def run_install_playlisty_shortcuts(args) -> bool:
    """Builds and signs the Cadence shortcuts for Playlisty."""
    output_dir = getattr(args, "output_dir", None)
    res = generate_and_sign_shortcuts(output_dir=output_dir)
    emit_json(res)
    return True


def run_process_playlisty_inbox(args) -> bool:
    """Consumes pending playlist files in iCloud Drive/Cadence/Playlists/inbox/."""
    mode = getattr(args, "playlisty_mode", None)
    use_sc = (mode != "plif_preview")
    res = process_icloud_inbox(use_shortcut=use_sc)
    emit_json(res)
    return True
