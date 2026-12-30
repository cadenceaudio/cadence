"""Cadence App Backup Manager.

Creates, prunes, and inspects daily & manual backup bundles (.zip) in the
shared folder (e.g. iCloud Drive / Backups), capturing settings, vault,
state JSONs, playlist archive metadata, and logs.
Zero external dependencies (stdlib only).
"""
from __future__ import annotations

from datetime import datetime, timedelta
import json
import logging
import os
from pathlib import Path
import platform
import re
import shutil
import sys
import tempfile
from typing import Any, Dict, List, Optional, Tuple, Union
import zipfile

import config
from config import (
    APP_SUPPORT_DIR,
    APP_SUPPORT_STATE_DIR,
    CLOUD_BACKUP_DIR,
    get_config,
    set_env_variable,
)
import logger

log = logging.getLogger(__name__)

DAILY_BACKUP_PATTERN = re.compile(r"^cadence_(?:host_)?backup_(\d{4}-\d{2}-\d{2})\.zip$")
MANUAL_BACKUP_PATTERN = re.compile(r"^cadence_(?:host_)?backup_manual_.*\.zip$")
MAX_MANUAL_BACKUPS = 3


def _is_host_backup_mode() -> bool:
    if os.environ.get("CADENCE_DAEMON_MODE") == "1":
        return True
    try:
        app_dir = os.environ.get("CADENCE_APP_SUPPORT_DIR") or APP_SUPPORT_DIR
        cfg_path = Path(app_dir) / "web_remote.json"
        if cfg_path.exists():
            data = json.loads(cfg_path.read_text(encoding="utf-8"))
            return bool(data.get("host_mode"))
    except Exception:
        pass
    return False


def _backup_prefix() -> str:
    return "cadence_host_backup" if _is_host_backup_mode() else "cadence_backup"


def _read_app_version() -> str:
    try:
        v_file = Path(config.PROJECT_DIR) / "VERSION"
        if v_file.exists():
            return v_file.read_text(encoding="utf-8").strip()
    except Exception:
        pass
    return "unknown"


def get_backup_dir() -> Path:
    override = (os.environ.get("CADENCE_BACKUP_DIR") or "").strip()
    if override:
        target = Path(override)
    elif (sys.platform != "darwin" or os.environ.get("CADENCE_DAEMON_MODE") == "1") and not (
        os.environ.get("CLOUD_SYNC_DIR") or ""
    ).strip():
        target = Path(APP_SUPPORT_DIR) / "backups"
    else:
        target = Path(CLOUD_BACKUP_DIR)

    parent = target.parent
    if parent.exists():
        legacy_lower = parent / "backups"
        old_zip = legacy_lower / "cadence_codebase_backup.zip"
        if old_zip.exists():
            old_zip.unlink(missing_ok=True)

        if legacy_lower != target and legacy_lower.exists() and not target.exists():
            try:
                legacy_lower.rename(target)
            except OSError:
                pass

    try:
        target.mkdir(parents=True, exist_ok=True)
    except Exception as exc:
        log.warning("Could not create backup directory %s: %s", target, exc)

    old_zip_in_target = target / "cadence_codebase_backup.zip"
    if old_zip_in_target.exists():
        old_zip_in_target.unlink(missing_ok=True)

    return target


def is_auto_backup_enabled() -> bool:
    return get_config("ENABLE_AUTO_BACKUP", "true").lower() in ("true", "1", "yes")


def set_auto_backup_enabled(enabled: bool) -> bool:
    val_str = "true" if enabled else "false"
    os.environ["ENABLE_AUTO_BACKUP"] = val_str
    set_env_variable("ENABLE_AUTO_BACKUP", val_str)
    return enabled


def get_retention_days() -> int:
    try:
        return max(1, int(get_config("BACKUP_RETENTION_DAYS", "7") or 7))
    except (ValueError, TypeError):
        return 7


def collect_backup_files() -> List[Tuple[Path, str]]:
    entries: List[Tuple[Path, str]] = []
    app_support = Path(os.environ.get("CADENCE_APP_SUPPORT_DIR") or APP_SUPPORT_DIR)

    # 1. Settings
    for fname in ("credentials.env", ".env"):
        f = app_support / fname
        if f.exists() and f.is_file():
            entries.append((f, f"settings/{fname}"))

    web_settings = app_support / "web" / "settings.json"
    if web_settings.exists() and web_settings.is_file():
        entries.append((web_settings, "settings/web_settings.json"))

    # 2. Vault
    state_dir = app_support / "state"
    for vname in ("vault.enc", "vault.enc.bak"):
        vf = state_dir / vname
        if vf.exists() and vf.is_file():
            entries.append((vf, f"vault/{vname}"))

    # 3. State JSONs and archive
    if state_dir.exists():
        for item in state_dir.glob("*.json"):
            if item.is_file() and not item.name.startswith("."):
                entries.append((item, f"state/{item.name}"))

        archive_dir = state_dir / "playlist_archive"
        if archive_dir.exists():
            for item in archive_dir.glob("*.json"):
                if item.is_file() and not item.name.startswith("."):
                    entries.append((item, f"state/playlist_archive/{item.name}"))

    # 4. Non-sqlite data files
    data_dir = app_support / "data"
    if data_dir.exists():
        for item in data_dir.glob("*"):
            if item.is_file() and not any(item.name.endswith(ext) for ext in (".sqlite", ".sqlite-wal", ".sqlite-shm")):
                entries.append((item, f"data/{item.name}"))

    # 5. Logs
    log_dir = Path(logger.LOG_DIR)
    if log_dir.exists():
        for item in log_dir.glob("cadence.log*"):
            if item.is_file():
                entries.append((item, f"logs/{item.name}"))

    return entries


def create_backup(
    kind: str = "manual",
    backup_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    target_dir = backup_dir or get_backup_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    now = datetime.now()
    prefix = _backup_prefix()
    if kind == "daily":
        filename = f"{prefix}_{now.strftime('%Y-%m-%d')}.zip"
    else:
        filename = f"{prefix}_manual_{now.strftime('%Y-%m-%d_%H%M%S')}.zip"

    final_path = target_dir / filename
    temp_path = target_dir / f".{filename}.tmp"

    files_to_pack = collect_backup_files()
    manifest_files = []

    try:
        with zipfile.ZipFile(temp_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for src_path, arcname in files_to_pack:
                try:
                    zf.write(src_path, arcname)
                    manifest_files.append({"arcname": arcname, "size": src_path.stat().st_size})
                except Exception as write_err:
                    log.warning("Could not archive %s: %s", src_path, write_err)

            manifest = {
                "timestamp": now.isoformat(timespec="seconds"),
                "version": _read_app_version(),
                "hostname": platform.node(),
                "kind": kind,
                "files": manifest_files,
            }
            zf.writestr("manifest.json", json.dumps(manifest, indent=2))

        temp_path.replace(final_path)
    except Exception as exc:
        if temp_path.exists():
            temp_path.unlink(missing_ok=True)
        return {"success": False, "error": str(exc)}

    prune_result = prune_backups(backup_dir=target_dir)
    size_bytes = final_path.stat().st_size if final_path.exists() else 0

    return {
        "success": True,
        "path": str(final_path),
        "filename": filename,
        "size_bytes": size_bytes,
        "size_kb": round(size_bytes / 1024.0, 1),
        "kind": kind,
        "files_count": len(manifest_files),
        "pruned": prune_result.get("pruned_count", 0),
    }


def prune_backups(
    backup_dir: Optional[Path] = None,
    retention_days: Optional[int] = None,
) -> Dict[str, Any]:
    target_dir = backup_dir or get_backup_dir()
    if not target_dir.exists():
        return {"success": True, "pruned_count": 0}

    days = retention_days if retention_days is not None else get_retention_days()
    cutoff_date = (datetime.now() - timedelta(days=days)).date()

    daily_backups: List[Tuple[datetime.date, Path]] = []
    manual_backups: List[Tuple[float, Path]] = []
    pruned: List[str] = []

    for entry in target_dir.iterdir():
        if not entry.is_file():
            continue
        if entry.name == "cadence_codebase_backup.zip":
            entry.unlink(missing_ok=True)
            pruned.append(entry.name)
            continue

        m_daily = DAILY_BACKUP_PATTERN.match(entry.name)
        if m_daily:
            try:
                b_date = datetime.strptime(m_daily.group(1), "%Y-%m-%d").date()
                daily_backups.append((b_date, entry))
            except ValueError:
                pass
            continue

        if MANUAL_BACKUP_PATTERN.match(entry.name):
            try:
                manual_backups.append((entry.stat().st_mtime, entry))
            except Exception:
                pass

    # Prune daily backups older than retention_days
    for b_date, path in daily_backups:
        if b_date < cutoff_date:
            try:
                path.unlink(missing_ok=True)
                pruned.append(path.name)
            except Exception:
                pass

    # Prune manual backups beyond the most recent MAX_MANUAL_BACKUPS
    manual_backups.sort(key=lambda x: x[0], reverse=True)
    if len(manual_backups) > MAX_MANUAL_BACKUPS:
        for _, path in manual_backups[MAX_MANUAL_BACKUPS:]:
            try:
                path.unlink(missing_ok=True)
                pruned.append(path.name)
            except Exception:
                pass

    return {"success": True, "pruned_count": len(pruned), "pruned_files": pruned}


def ensure_daily_backup(backup_dir: Optional[Path] = None) -> Dict[str, Any]:
    if not is_auto_backup_enabled():
        return {"success": True, "action": "disabled"}

    target_dir = backup_dir or get_backup_dir()
    today_str = datetime.now().strftime("%Y-%m-%d")
    today_file = target_dir / f"{_backup_prefix()}_{today_str}.zip"

    if today_file.exists() and today_file.stat().st_size > 0:
        return {
            "success": True,
            "action": "already_exists",
            "path": str(today_file),
            "filename": today_file.name,
        }

    res = create_backup(kind="daily", backup_dir=target_dir)
    res["action"] = "created" if res.get("success") else "failed"
    return res


def get_backup_status(backup_dir: Optional[Path] = None) -> Dict[str, Any]:
    target_dir = backup_dir or get_backup_dir()
    enabled = is_auto_backup_enabled()

    entries: List[Dict[str, Any]] = []
    if target_dir.exists():
        for f in target_dir.iterdir():
            if f.is_file() and (DAILY_BACKUP_PATTERN.match(f.name) or MANUAL_BACKUP_PATTERN.match(f.name)):
                try:
                    stat = f.stat()
                    kind = "manual" if "manual" in f.name else "daily"
                    mtime_iso = datetime.fromtimestamp(stat.st_mtime).isoformat(timespec="seconds")
                    entries.append({
                        "filename": f.name,
                        "path": str(f),
                        "kind": kind,
                        "size_bytes": stat.st_size,
                        "size_kb": round(stat.st_size / 1024.0, 1),
                        "created_at": mtime_iso,
                        "mtime": stat.st_mtime,
                    })
                except Exception:
                    pass

    entries.sort(key=lambda x: x.get("mtime", 0), reverse=True)
    latest = entries[0] if entries else None

    # Strip internal sort key
    for e in entries:
        e.pop("mtime", None)

    return {
        "success": True,
        "enabled": enabled,
        "backup_dir": str(target_dir),
        "last_backup_at": latest["created_at"] if latest else "",
        "last_backup_file": latest["filename"] if latest else "",
        "last_backup_size_kb": latest["size_kb"] if latest else 0.0,
        "backup_count": len(entries),
        "retention_days": get_retention_days(),
        "recent_backups": entries[:15],
    }


def restore_backup(
    target_archive: Union[str, Path],
    backup_dir: Optional[Path] = None,
    app_support_dir: Optional[Path] = None,
) -> Dict[str, Any]:
    """
    Restores app settings, vault, and state files from a backup bundle (.zip).
    Accepts a filename (e.g. cadence_backup_manual_*.zip), "latest", or full path.
    Extracts safely and validates integrity before committing changes.
    """
    b_dir = backup_dir or get_backup_dir()
    target_str = str(target_archive).strip()

    if not target_str:
        return {"success": False, "error": "No backup file specified"}

    if target_str == "latest":
        status = get_backup_status(backup_dir=b_dir)
        last_file = status.get("last_backup_file")
        if not last_file:
            return {"success": False, "error": "No existing backup bundles found to restore"}
        archive_path = b_dir / last_file
    elif (b_dir / target_str).exists():
        archive_path = b_dir / target_str
    else:
        archive_path = Path(target_str).expanduser().resolve()

    if not archive_path.exists() or not archive_path.is_file():
        return {"success": False, "error": f"Backup archive not found: {archive_path}"}

    if not zipfile.is_zipfile(archive_path):
        return {"success": False, "error": f"File is not a valid zip archive: {archive_path.name}"}

    app_support = app_support_dir or Path(os.environ.get("CADENCE_APP_SUPPORT_DIR") or APP_SUPPORT_DIR)
    state_dir = app_support / "state"
    state_dir.mkdir(parents=True, exist_ok=True)
    archive_dir = state_dir / "playlist_archive"
    archive_dir.mkdir(parents=True, exist_ok=True)
    web_dir = app_support / "web"
    web_dir.mkdir(parents=True, exist_ok=True)
    data_dir = app_support / "data"
    data_dir.mkdir(parents=True, exist_ok=True)

    restored_items: List[str] = []
    manifest: Dict[str, Any] = {}

    try:
        with zipfile.ZipFile(archive_path, "r") as zf:
            namelist = zf.namelist()
            if "manifest.json" in namelist:
                try:
                    manifest = json.loads(zf.read("manifest.json").decode("utf-8"))
                except Exception as m_err:
                    log.warning("Could not parse backup manifest.json: %s", m_err)

            # Security audit: ensure no traversal paths
            for item in zf.infolist():
                fname = item.filename
                if fname.startswith(("/", "\\")) or ".." in fname:
                    return {"success": False, "error": f"Malicious path in backup bundle: {fname}"}

            for item in zf.infolist():
                fname = item.filename
                if item.is_dir() or fname == "manifest.json":
                    continue

                dest: Optional[Path] = None
                if fname.startswith("vault/"):
                    dest = state_dir / fname[6:]
                elif fname.startswith("state/playlist_archive/"):
                    dest = archive_dir / fname[23:]
                elif fname.startswith("state/"):
                    dest = state_dir / fname[6:]
                elif fname == "settings/web_settings.json":
                    dest = web_dir / "settings.json"
                elif fname.startswith("settings/"):
                    dest = app_support / fname[9:]
                elif fname.startswith("data/"):
                    dest = data_dir / fname[5:]
                elif fname.startswith("logs/"):
                    dest = Path(logger.LOG_DIR) / fname[5:]

                if dest:
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    temp_dest = dest.with_name(f".{dest.name}.tmp")
                    with zf.open(item) as src, open(temp_dest, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    temp_dest.replace(dest)
                    restored_items.append(fname)

        # Re-authenticate and unlock the newly restored vault if credentials exist
        vault_restored = any("vault/" in x for x in restored_items)
        if vault_restored:
            try:
                from core.credential_vault import vault, KeychainManager
                passphrase = KeychainManager.get_passphrase()
                if passphrase:
                    vault.unlock(passphrase, save_to_keychain=False)
                vault.purge_plaintext_credentials()
            except Exception as v_err:
                log.warning("Post-restore vault reload notice: %s", v_err)

        return {
            "success": True,
            "filename": archive_path.name,
            "path": str(archive_path),
            "restored_count": len(restored_items),
            "restored_files": restored_items,
            "manifest": manifest,
            "message": f"Successfully restored {len(restored_items)} items from {archive_path.name}",
        }
    except Exception as exc:
        log.exception("Backup restore failed: %s", exc)
        return {"success": False, "error": str(exc)}
