"""
src/dj/playlisty_bridge.py
Hands a Cadence playlist to the Playlisty app through a user-built macOS Shortcut, which
matches each "Artist - Title" line against the Apple Music catalogue and creates the playlist.

Music.app cannot resolve catalogue tracks from an imported M3U file; Playlisty's
"Import Playlist" Shortcuts action can. The Shortcut receives a text file whose name is the
playlist name and whose contents are the track list.
"""
from __future__ import annotations

import csv
import io
import json
import os
import re
import shutil
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import config
from dj.m3u_export import export_plif_file, export_to_icloud_inbox, sanitize_filename

SHORTCUTS_BIN = "/usr/bin/shortcuts"
DEFAULT_SHORTCUT_NAME = "Cadence to Apple Music"
# Playlisty's docs suggest polling "Check imports have finished" ~30 times at up to 5 s each.
RUN_TIMEOUT_SECONDS = 300
LIST_TIMEOUT_SECONDS = 20
_TS_PREFIX_RE = re.compile(r"^\d{8}_\d{6}_")


def _processed_dest_path(proc_dir: Path, filename: str, proc_ts: str) -> Path:
    """Preserves history in processed/ by timestamping clean-named inbox files."""
    dest_name = filename if _TS_PREFIX_RE.match(filename) else f"{proc_ts}_{filename}"
    return proc_dir / dest_name

SETUP_STEPS = (
    "Set up the Apple Music hand-off once:\n"
    "1. Install Playlisty for Apple Music.\n"
    f'2. In Shortcuts, create a shortcut named "{DEFAULT_SHORTCUT_NAME}" that receives Files.\n'
    "3. Add Get Details of Files (Name), then Get Text from Input.\n"
    "4. Add Playlisty's Import Playlist: Playlist Name = the file name, "
    "Playlist Text = the text, Run in Background on.\n"
    "5. Add Repeat 30 Times containing Playlisty's Check Imports Have Finished."
)


def generate_tracklist_text(tracks: List[Dict[str, Any]]) -> Tuple[str, int]:
    """Returns ("Artist - Title" lines, number of tracks skipped for missing metadata)."""
    lines: List[str] = []
    skipped = 0
    for t in tracks or []:
        if not isinstance(t, dict):
            skipped += 1
            continue
        title = " ".join(str(t.get("title") or "").split())
        artist = " ".join(str(t.get("artist") or "").split())
        if not title or not artist or title == "Unknown Title" or artist == "Unknown Artist":
            skipped += 1
            continue
        lines.append(f"{artist} - {title}")
    return ("\n".join(lines) + "\n" if lines else ""), skipped


def _fault(action: str, proc: subprocess.CompletedProcess) -> Dict[str, Any]:
    detail = (proc.stderr or proc.stdout or "").strip()[-300:]
    return {"success": False, "error": f"Internal CLI Fault ({action} exit {proc.returncode}): {detail}"}


def _not_configured(reason: str) -> Dict[str, Any]:
    return {"success": False, "not_configured": True, "error": f"{reason}\n\n{SETUP_STEPS}"}


def shortcut_names() -> Dict[str, Any]:
    """Lists the user's Shortcuts. Returns {"success": True, "names": [...]} or a failure dict."""
    if not os.path.exists(SHORTCUTS_BIN):
        return _not_configured("The macOS Shortcuts command-line tool is not available.")
    try:
        proc = subprocess.run([SHORTCUTS_BIN, "list"], capture_output=True, text=True, timeout=LIST_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        return {"success": False, "error": "Internal CLI Fault: 'shortcuts list' timed out."}
    if proc.returncode != 0:
        return _fault("shortcuts list", proc)
    return {"success": True, "names": [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]}


def send_to_playlisty(
    title: str,
    tracks: List[Dict[str, Any]],
    shortcut_name: str = DEFAULT_SHORTCUT_NAME,
) -> Dict[str, Any]:
    """Runs the hand-off Shortcut with the track list. Never raises for expected failures."""
    text, skipped = generate_tracklist_text(tracks)
    if not text:
        return {"success": False, "error": "No tracks with both an artist and a title to send."}

    listed = shortcut_names()
    if not listed.get("success"):
        return listed
    if shortcut_name not in listed["names"]:
        return _not_configured(f'No shortcut named "{shortcut_name}" was found.')

    playlist_name = sanitize_filename(title or "Cadence Mix")
    tmp_dir = tempfile.mkdtemp(prefix="cadence_playlisty_")
    try:
        in_path = os.path.join(tmp_dir, f"{playlist_name}.txt")
        with open(in_path, "w", encoding="utf-8") as f:
            f.write(text)
        try:
            proc = subprocess.run(
                [SHORTCUTS_BIN, "run", shortcut_name, "--input-path", in_path],
                capture_output=True, text=True, timeout=RUN_TIMEOUT_SECONDS,
            )
        except subprocess.TimeoutExpired:
            return {"success": False, "error": f"Internal CLI Fault: shortcut did not finish in {RUN_TIMEOUT_SECONDS}s."}
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)

    if proc.returncode != 0:
        err_lower = (proc.stderr or proc.stdout or "").lower()
        if "action could not be found" in err_lower or "could not be found" in err_lower:
            return _not_configured(
                f"Shortcut '{shortcut_name}' failed because a required action could not be found.\n"
                "Please re-install the signed shortcut from Settings › Music Sources & Sync, "
                "or switch Handoff Mode to 'Open .plif in Playlisty (Interactive Preview)'."
            )
        return _fault("shortcuts run", proc)
    return {
        "success": True,
        "playlist_name": playlist_name,
        "track_count": len(text.splitlines()),
        "skipped_count": skipped,
        "shortcut": shortcut_name,
    }


def open_in_playlisty_app(
    title: str,
    tracks: List[Dict[str, Any]],
    summary: str = "",
) -> Dict[str, Any]:
    """Exports a .plif file and opens it in Playlisty for Apple Music for interactive preview."""
    clean_title = sanitize_filename(title or "Cadence Mix")
    cache_dir = Path(config.APP_SUPPORT_CACHE_DIR) / "playlisty_previews"
    cache_dir.mkdir(parents=True, exist_ok=True)
    out_path = cache_dir / f"{clean_title}.plif"

    res = export_plif_file(clean_title, tracks, out_path, summary=summary)

    app_path = "/Applications/Playlisty for Apple Music.app"
    cmd = ["open", "-a", app_path, str(out_path)] if os.path.exists(app_path) else ["open", str(out_path)]
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if proc.returncode != 0:
            return _fault("open plif", proc)
    except Exception as exc:
        return {"success": False, "error": f"Internal CLI Fault (open plif): {exc}"}

    return {
        "success": True,
        "mode": "plif_preview",
        "playlist_name": clean_title,
        "track_count": res.get("track_count", len(tracks)),
        "file_path": str(out_path),
    }


def trigger_playlisty_handoff(
    title: str,
    tracks: List[Dict[str, Any]],
    summary: str = "",
    handoff_mode: Optional[str] = None,
    shortcut_name: Optional[str] = None,
    is_rolling_daily: Optional[bool] = None,
) -> Dict[str, Any]:
    """
    Executes the configured Playlisty hand-off:
    - 'plif_preview': Opens native .plif in Playlisty app for interactive catalog matching.
    - 'shortcut_background': Runs macOS Shortcuts in background with track list.
    - 'icloud_inbox': Writes .playlisty.json + .plif to shared iCloud Drive inbox folder.
    """
    mode = (handoff_mode or config.PLAYLISTY_HANDOFF_MODE or "plif_preview").strip().lower()
    sc_name = shortcut_name or config.PLAYLISTY_SHORTCUT_NAME or DEFAULT_SHORTCUT_NAME

    if mode == "shortcut_background":
        return send_to_playlisty(title, tracks, shortcut_name=sc_name)
    elif mode == "icloud_inbox":
        return export_to_icloud_inbox(title, tracks, summary=summary, is_rolling_daily=is_rolling_daily)
    else:
        return open_in_playlisty_app(title, tracks, summary=summary)


def process_icloud_inbox(
    inbox_dir: Optional[str] = None,
    shortcut_name: Optional[str] = None,
    use_shortcut: bool = True,
) -> Dict[str, Any]:
    """
    Processes pending playlist files in iCloud Drive/Cadence/Playlists/inbox/,
    imports them into Apple Music via Shortcut or Playlisty .plif, and moves them to processed/.
    Designed for macOS Folder Actions, LaunchAgents, or Shortcuts CLI invocations.
    """
    base_dir = Path(inbox_dir) if inbox_dir else Path(config.CLOUD_SYNC_DIR) / "Playlists"
    inbox_p = base_dir / "inbox"
    proc_p = base_dir / "processed"
    inbox_p.mkdir(parents=True, exist_ok=True)
    proc_p.mkdir(parents=True, exist_ok=True)

    sc_name = shortcut_name or config.PLAYLISTY_SHORTCUT_NAME or DEFAULT_SHORTCUT_NAME
    processed_items: List[Dict[str, Any]] = []
    errors: List[Dict[str, Any]] = []

    for jf in sorted(inbox_p.glob("*.playlisty.json")):
        try:
            with open(jf, "r", encoding="utf-8") as f:
                data = json.load(f)
            playlist_name = str(data.get("playlist_name") or jf.stem.replace(".playlisty", "")).strip()
            csv_text = str(data.get("csv_text") or "")
            tracks: List[Dict[str, Any]] = []
            if csv_text:
                reader = csv.DictReader(io.StringIO(csv_text))
                for row in reader:
                    tracks.append({
                        "title": row.get("name", ""),
                        "artist": row.get("artist", ""),
                        "album": row.get("album", ""),
                    })

            if use_shortcut:
                res = send_to_playlisty(playlist_name, tracks, shortcut_name=sc_name)
            else:
                res = open_in_playlisty_app(playlist_name, tracks, summary=str(data.get("playlist_description") or ""))

            if res.get("success"):
                proc_ts = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
                dest_jf = _processed_dest_path(proc_p, jf.name, proc_ts)
                os.replace(str(jf), str(dest_jf))
                stem_base = jf.name[:-len(".playlisty.json")]
                clean_title = sanitize_filename(playlist_name)
                seen_candidates = set()
                for candidate in (
                    inbox_p / f"{stem_base}.plif",
                    inbox_p / f"{stem_base}.m3u8",
                    inbox_p / f"{clean_title}.plif",
                    inbox_p / f"{clean_title}.m3u8",
                ):
                    key = str(candidate)
                    if key in seen_candidates:
                        continue
                    seen_candidates.add(key)
                    if candidate.exists():
                        os.replace(key, str(_processed_dest_path(proc_p, candidate.name, proc_ts)))
                processed_items.append({
                    "playlist_name": playlist_name,
                    "track_count": len(tracks),
                    "processed_file": str(dest_jf),
                })
            else:
                errors.append({"file": jf.name, "error": res.get("error", "Unknown error")})
        except Exception as exc:
            errors.append({"file": jf.name, "error": str(exc)})

    return {
        "success": len(errors) == 0,
        "inbox_dir": str(inbox_p),
        "processed_dir": str(proc_p),
        "processed_count": len(processed_items),
        "processed": processed_items,
        "errors": errors,
    }
