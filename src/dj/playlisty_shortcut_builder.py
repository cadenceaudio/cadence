"""
src/dj/playlisty_shortcut_builder.py
Programmatically constructs and signs native Apple .shortcut workflows for
handing Cadence playlists to Playlisty for Apple Music.
Zero external dependencies: uses Python stdlib plistlib and macOS /usr/bin/shortcuts sign.
"""
from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Optional

import config

SHORTCUTS_BIN = "/usr/bin/shortcuts"
BUNDLE_ID = "com.obdura.playlistimport"
APP_NAME = "Playlisty"

_NAME_ACTION_UUID = "66666666-7777-8888-9999-000000000001"
_TEXT_ACTION_UUID = "11111111-2222-3333-4444-555555555502"
_REPEAT_GROUP_UUID = "99999999-8888-7777-6666-555555555503"


def _extension_input_attachment() -> Dict[str, Any]:
    """Binds a parameter directly to the Shortcut Input (Receive Files / Share Sheet)."""
    return {
        "Value": {"Type": "ExtensionInput"},
        "WFSerializationType": "WFTextTokenAttachment",
    }


def _action_output_token_string(output_name: str, output_uuid: str) -> Dict[str, Any]:
    """Binds a text parameter (WFTextInputParameter) to a preceding action's output UUID."""
    return {
        "Value": {
            "string": "\ufffc",
            "attachmentsByRange": {
                "{0, 1}": {
                    "OutputName": output_name,
                    "OutputUUID": output_uuid,
                    "Type": "ActionOutput",
                }
            },
        },
        "WFSerializationType": "WFTextTokenString",
    }


def _build_playlisty_import_actions(comment_text: str, replace_mode: bool = False) -> List[Dict[str, Any]]:
    """
    Constructs the zero-prompt action sequence matching Playlisty's official workflow:
    1. Comment
    2. Get Details of Files (Name) from Shortcut Input -> UUID _NAME_ACTION_UUID
    3. Get Text from Input from Shortcut Input -> UUID _TEXT_ACTION_UUID
    4. Playlisty Import Playlist:
       - playlistUrlOrText = Text from step 3
       - playlistName = Name from step 2
       - playlistDescription = "Created by Cadence AI" (explicitly bound so SiriKit never prompts)
       - autoSave = True, minTracks = 1, minMatchRatePC = 70
       - syncMode = False, replaceMode = False (Replace Mode is rejected by Playlisty on macOS: 'Replace mode requires iOS'), ShowWhenRun = False
    5. Repeat 30 times: Playlisty Check imports have finished (ShowWhenRun = False)
    """
    return [
        {
            "WFWorkflowActionIdentifier": "is.workflow.actions.comment",
            "WFWorkflowActionParameters": {
                "WFCommentActionText": comment_text,
            },
        },
        {
            "WFWorkflowActionIdentifier": "is.workflow.actions.properties.files",
            "WFWorkflowActionParameters": {
                "UUID": _NAME_ACTION_UUID,
                "WFContentItemPropertyName": "Name",
                "WFInput": _extension_input_attachment(),
            },
        },
        {
            "WFWorkflowActionIdentifier": "is.workflow.actions.detect.text",
            "WFWorkflowActionParameters": {
                "UUID": _TEXT_ACTION_UUID,
                "WFInput": _extension_input_attachment(),
            },
        },
        {
            "WFWorkflowActionIdentifier": f"{BUNDLE_ID}.MakePlaylistFromURLIntent",
            "WFWorkflowActionParameters": {
                "ShowWhenRun": False,
                "playlistUrlOrText": _action_output_token_string("Text", _TEXT_ACTION_UUID),
                "playlistName": _action_output_token_string("Name", _NAME_ACTION_UUID),
                "playlistDescription": "Created by Cadence AI",
                "autoSave": True,
                "minTracks": 1,
                "minMatchRatePC": 70,
                "syncMode": False,
                "replaceMode": replace_mode,
            },
        },
        {
            "WFWorkflowActionIdentifier": "is.workflow.actions.repeat.count",
            "WFWorkflowActionParameters": {
                "GroupingIdentifier": _REPEAT_GROUP_UUID,
                "WFControlFlowMode": 0,
                "WFRepeatCount": 30,
            },
        },
        {
            "WFWorkflowActionIdentifier": f"{BUNDLE_ID}.AllImportsFinishedIntent",
            "WFWorkflowActionParameters": {
                "ShowWhenRun": False,
            },
        },
        {
            "WFWorkflowActionIdentifier": "is.workflow.actions.repeat.count",
            "WFWorkflowActionParameters": {
                "GroupingIdentifier": _REPEAT_GROUP_UUID,
                "WFControlFlowMode": 2,
            },
        },
    ]


def build_direct_shortcut_dict() -> Dict[str, Any]:
    """
    Constructs the Apple Workflow plist structure for 'Cadence to Apple Music'.
    Receives a playlist file (.plif, .m3u8, or .txt), extracts its filename and text,
    and imports it into Apple Music via Playlisty with zero interactive prompts.
    """
    actions = _build_playlisty_import_actions(
        comment_text="Cadence to Apple Music: Imports playlist tracks into Apple Music via Playlisty without prompts.",
        replace_mode=False,
    )

    return {
        "WFWorkflowClientVersion": "2600.0.0",
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowTypes": ["ActionExtension", "ReceivesOnScreenContent"],
        "WFWorkflowInputContentItemClasses": [
            "WFGenericFileContentItem",
            "WFStringContentItem",
            "WFFolderContentItem",
        ],
        "WFWorkflowActions": actions,
    }


def build_inbox_sync_shortcut_dict() -> Dict[str, Any]:
    """
    Constructs the Apple Workflow plist structure for 'Cadence iCloud Inbox Sync'.
    Designed for iOS and macOS Automations: imports a .plif, .m3u8, or text tracklist
    from iCloud Drive/Cadence/Playlists/ into Apple Music using Playlisty without prompts.
    """
    actions = _build_playlisty_import_actions(
        comment_text=(
            "Cadence iCloud Inbox Sync: Imports mixes from Cadence/Playlists/ "
            "in iCloud Drive into Apple Music using Playlisty without prompts."
        ),
        replace_mode=False,
    )

    return {
        "WFWorkflowClientVersion": "2600.0.0",
        "WFWorkflowMinimumClientVersion": 900,
        "WFWorkflowTypes": ["ActionExtension", "ReceivesOnScreenContent"],
        "WFWorkflowInputContentItemClasses": [
            "WFGenericFileContentItem",
            "WFStringContentItem",
            "WFFolderContentItem",
        ],
        "WFWorkflowActions": actions,
    }


def sign_shortcut_file(unsigned_path: str | Path, signed_path: str | Path) -> bool:
    """Signs an Apple .shortcut file using macOS /usr/bin/shortcuts sign --mode anyone."""
    if not os.path.exists(SHORTCUTS_BIN):
        return False
    try:
        proc = subprocess.run(
            [SHORTCUTS_BIN, "sign", "--mode", "anyone", "--input", str(unsigned_path), "--output", str(signed_path)],
            capture_output=True, text=True, timeout=30
        )
        return proc.returncode == 0 and os.path.exists(signed_path)
    except Exception:
        return False


def build_and_save_shortcut(
    workflow_dict: Dict[str, Any],
    name: str,
    target_dir: str | Path,
) -> Dict[str, Any]:
    """Serializes the workflow dictionary as binary plist and attempts signing."""
    dest_dir = Path(target_dir).expanduser().resolve()
    dest_dir.mkdir(parents=True, exist_ok=True)

    unsigned_path = dest_dir / f"{name}_unsigned.shortcut"
    signed_path = dest_dir / f"{name}.shortcut"

    with open(unsigned_path, "wb") as f:
        plistlib.dump(workflow_dict, f, fmt=plistlib.FMT_BINARY)

    is_signed = sign_shortcut_file(unsigned_path, signed_path)
    if not is_signed:
        # Fall back to using the unsigned file as the main shortcut file
        if unsigned_path.exists():
            shutil.copyfile(str(unsigned_path), str(signed_path))

    return {
        "name": name,
        "path": str(signed_path),
        "signed": is_signed,
        "size_bytes": os.path.getsize(signed_path) if signed_path.exists() else 0,
    }


def generate_and_sign_shortcuts(output_dir: Optional[str] = None) -> Dict[str, Any]:
    """
    Generates and signs both 'Cadence to Apple Music' and 'Cadence iCloud Inbox Sync' shortcuts.
    Saves to the specified directory, or iCloud Drive/Cadence/Playlists/Shortcuts/
    and Application Support/Cadence/Shortcuts/.
    """
    dirs_to_write: List[Path] = []
    if output_dir:
        dirs_to_write.append(Path(output_dir).expanduser().resolve())
    else:
        cloud_sc = Path(config.CLOUD_SYNC_DIR) / "Playlists" / "Shortcuts"
        dirs_to_write.append(cloud_sc)
        local_sc = Path(config.APP_SUPPORT_DIR) / "Shortcuts"
        dirs_to_write.append(local_sc)

    direct_dict = build_direct_shortcut_dict()
    inbox_dict = build_inbox_sync_shortcut_dict()

    results: List[Dict[str, Any]] = []
    for d in dirs_to_write:
        try:
            r1 = build_and_save_shortcut(direct_dict, "Cadence to Apple Music", d)
            r2 = build_and_save_shortcut(inbox_dict, "Cadence iCloud Inbox Sync", d)
            results.append({"directory": str(d), "shortcuts": [r1, r2]})
        except Exception as exc:
            results.append({"directory": str(d), "error": str(exc)})

    primary = results[0] if results else {}
    return {
        "success": True,
        "results": results,
        "primary_directory": primary.get("directory"),
        "direct_shortcut_path": primary.get("shortcuts", [{}])[0].get("path"),
        "sync_shortcut_path": primary.get("shortcuts", [{}])[1].get("path") if len(primary.get("shortcuts", [])) > 1 else None,
    }
