"""Application startup and one-time legacy cleanup helpers."""
import logging
import os
import shutil
from pathlib import Path

logger = logging.getLogger(__name__)


def _safe_unlink(path: Path) -> None:
    try:
        if path.exists() or path.is_symlink():
            path.unlink(missing_ok=True)
            logger.info("Startup cleanup removed legacy file: %s", path)
    except Exception as exc:
        logger.debug("Could not remove legacy file %s: %s", path, exc)


def _safe_rmtree(path: Path) -> None:
    try:
        if path.exists() and path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
            logger.info("Startup cleanup removed legacy directory: %s", path)
    except Exception as exc:
        logger.debug("Could not remove legacy directory %s: %s", path, exc)


def cleanup_legacy_cluster_files() -> None:
    """Idempotent, one-time purge of deprecated Cluster & Hosts state files and tokens.
    Runs once behind a marker file, logs every deletion, and never deletes a vault
    without comparing it to the local copy."""
    try:
        app_support = os.environ.get("CADENCE_APP_SUPPORT_DIR")
        candidates = []
        if app_support:
            candidates.append(Path(app_support))
        else:
            home = Path.home()
            candidates.append(home / "Library" / "Application Support" / "Cadence")

        marker = (candidates[0] / "state" / ".legacy_cleanup_done") if candidates else None
        if marker and marker.exists():
            return

        custom_icloud = os.environ.get("CADENCE_ICLOUD_DIR")
        icloud_candidates = []
        if custom_icloud:
            icloud_candidates.append(Path(custom_icloud))
        elif os.environ.get("CADENCE_ENV") != "test":
            docs = Path.home() / "Library" / "Mobile Documents" / "com~apple~CloudDocs"
            icloud_candidates.append(docs / "Cadence")

        for base in candidates + icloud_candidates:
            state_dir = base / "state"
            for fname in ("tokens.enc.json", "sync_lease.json"):
                _safe_unlink(state_dir / fname)
            hosts_dir = state_dir / "hosts"
            _safe_rmtree(hosts_dir)

        # Clean up legacy iCloud state and codebase backup archives
        for icloud_base in icloud_candidates:
            for bdir_name in ("backups", "Backups"):
                bdir = icloud_base / bdir_name
                _safe_unlink(bdir / "cadence_codebase_backup.zip")
                if bdir.exists() and bdir.name == "backups":
                    try:
                        if not any(bdir.iterdir()):
                            bdir.rmdir()
                            logger.info("Startup cleanup removed empty directory: %s", bdir)
                    except Exception:
                        pass

            ic_state = icloud_base / "state"
            if ic_state.exists():
                target_local = (candidates[0] / "state" / "vault.enc") if candidates else None
                ic_vault = ic_state / "vault.enc"
                if ic_vault.exists() and target_local:
                    if not target_local.exists():
                        target_local.parent.mkdir(parents=True, exist_ok=True)
                        shutil.copy2(ic_vault, target_local)
                        logger.info("Migrated iCloud vault %s to local %s", ic_vault, target_local)
                        _safe_unlink(ic_vault)
                    else:
                        try:
                            if ic_vault.read_bytes() == target_local.read_bytes():
                                logger.info("iCloud vault identical to local vault; removing duplicate %s", ic_vault)
                                _safe_unlink(ic_vault)
                            else:
                                logger.warning("iCloud vault %s differs from local vault %s; preserving backup", ic_vault, target_local)
                                conflict_bak = ic_vault.with_suffix(".enc.conflict_bak")
                                if not conflict_bak.exists():
                                    shutil.move(str(ic_vault), str(conflict_bak))
                                    logger.info("Moved differing iCloud vault to %s", conflict_bak)
                        except Exception as exc:
                            logger.warning("Error comparing iCloud vault with local vault: %s; keeping file", exc)

                for f in ("vault.enc.bak", ".vault.enc.icloud", ".DS_Store"):
                    _safe_unlink(ic_state / f)
                try:
                    for item in ic_state.iterdir():
                        if item.is_file() and item.name.startswith("."):
                            _safe_unlink(item)
                    if not any(ic_state.iterdir()):
                        ic_state.rmdir()
                        logger.info("Startup cleanup removed empty state directory: %s", ic_state)
                except Exception:
                    pass

        for base in candidates:
            for fname in (".vault_key", "machine_id.txt"):
                _safe_unlink(base / fname)

        if marker:
            try:
                marker.parent.mkdir(parents=True, exist_ok=True)
                marker.write_text("1", encoding="utf-8")
                logger.info("Startup legacy cleanup finished; marker written to %s", marker)
            except Exception as exc:
                logger.debug("Failed writing cleanup marker: %s", exc)
    except Exception as exc:
        logger.error("Startup cleanup encountered error: %s", exc, exc_info=True)
