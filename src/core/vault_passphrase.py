"""Cross-platform vault passphrase resolution for macOS and headless Linux/Docker hosts.

Precedence:
  1. macOS Keychain (handled by KeychainManager when /usr/bin/security is present)
  2. CADENCE_VAULT_PASSPHRASE_FILE (e.g. Docker secret /run/secrets/cadence_vault_passphrase or 0600 file)
  3. CADENCE_VAULT_PASSPHRASE environment variable
"""
from __future__ import annotations

import logging
import os
import stat
from typing import Optional

logger = logging.getLogger("cadence.vault_passphrase")

ENV_PASSPHRASE_FILE = "CADENCE_VAULT_PASSPHRASE_FILE"
ENV_PASSPHRASE = "CADENCE_VAULT_PASSPHRASE"


def get_headless_passphrase() -> Optional[str]:
    """Reads a vault master passphrase from a secret file or environment variable.

    Intended as a fallback when macOS Keychain is unavailable (Linux/Docker)
    or does not have an entry. Returns None if neither source is configured.
    """
    path = (os.environ.get(ENV_PASSPHRASE_FILE) or "").strip()
    if path:
        try:
            st = os.stat(path)
            if os.name == "posix" and (st.st_mode & (stat.S_IRWXG | stat.S_IRWXO)):
                logger.warning(
                    "Vault passphrase file %s is readable by group/other; recommend chmod 600.",
                    path,
                )
            with open(path, "r", encoding="utf-8") as fh:
                raw = fh.read().splitlines()
                if raw:
                    pw = raw[0].strip("\r\n")
                    if pw:
                        return pw
        except OSError as exc:
            logger.warning("Could not read %s (%s): %s", ENV_PASSPHRASE_FILE, path, exc)

    env_pw = os.environ.get(ENV_PASSPHRASE, "")
    if env_pw:
        pw = env_pw.strip("\r\n")
        if pw:
            return pw

    return None


def passphrase_source_label(keychain_available: bool, has_keychain_entry: bool = False) -> str:
    """Human-readable label describing how the host unlocks vault.enc (never exposes secrets)."""
    if keychain_available and has_keychain_entry:
        return "macos_keychain"
    if (os.environ.get(ENV_PASSPHRASE_FILE) or "").strip():
        return "passphrase_file"
    if os.environ.get(ENV_PASSPHRASE):
        return "environment"
    return "macos_keychain" if keychain_available else "unconfigured"
