"""Batched, race-free settings writes (one call per Save).

Secrets go to the encrypted vault in a single locked save; non-secret keys go to the
locked env file (and are mirrored into the vault only if the vault already holds them,
so the two stores never disagree). Empty values for secret keys are ignored: a secret
is removed only through the explicit ``clear`` list.
"""
import os
from typing import Any, Dict, Iterable, Optional

import config
from core.credential_vault import STATE_UNLOCKED, is_secret_key, vault
from core.env_file import write_env_file_locked

CLEAR_KEY = "__clear__"


def apply_batch(payload: Dict[str, Any]) -> Dict[str, Any]:
    clears = [str(k) for k in (payload.get(CLEAR_KEY) or []) if is_secret_key(str(k))]
    changes = {str(k): str(v).strip() for k, v in payload.items() if k != CLEAR_KEY and v is not None}

    saved: list = []
    errors: Dict[str, str] = {}
    secret_updates: Dict[str, str] = {}
    plain_updates: Dict[str, str] = {}

    for key, val in changes.items():
        if is_secret_key(key):
            if val:  # empty secret == "untouched", never a delete
                secret_updates[key] = val
        else:
            plain_updates[key] = val
    for key in clears:
        secret_updates[key] = ""

    unlocked = vault.status().get("state") == STATE_UNLOCKED
    in_vault = set(vault.status().get("configured_key_names", [])) if unlocked else set()

    # Non-secrets: locked env file; mirror into the vault when it already stores the key.
    mirrored: Dict[str, str] = {}
    for key, val in plain_updates.items():
        try:
            write_env_file_locked(key, val, config.ENV_CANDIDATES, config.get_active_env_file())
            config._FILE_ENV[key] = val
            os.environ[key] = val
            if key in in_vault:
                mirrored[key] = val
            saved.append(key)
        except Exception as exc:  # noqa: BLE001 - reported per key
            errors[key] = str(exc)

    vault_batch = dict(secret_updates)
    vault_batch.update(mirrored)
    if vault_batch and unlocked:
        ok, msg = vault.save_credentials(vault_batch)
        for key in vault_batch:
            if ok:
                if key in secret_updates:
                    saved.append(key)
                if secret_updates.get(key) == "":
                    os.environ.pop(key, None)
                elif key in secret_updates:
                    os.environ[key] = vault_batch[key]
            else:
                errors[key] = msg
    elif secret_updates:  # vault locked/uninitialised: legacy locked env-file fallback
        for key, val in secret_updates.items():
            try:
                config.set_env_variable(key, val)
                saved.append(key)
            except Exception as exc:  # noqa: BLE001
                errors[key] = str(exc)

    return {"success": not errors, "saved": sorted(set(saved)), "errors": errors}


def public_vault_values(keys: Optional[Iterable[str]] = None) -> Dict[str, str]:
    """All non-secret settings from credentials.env overlaid with vault.enc.

    Used by `--vault-status` so Remote Client Macs receive the Host's full
    non-secret provider configuration (usernames, URLs, toggles) without ever
    exposing secret values.
    """
    out: Dict[str, str] = {}
    file_env = getattr(config, "_FILE_ENV", None) or {}
    for k, v in file_env.items():
        if v and not is_secret_key(k) and (keys is None or k in keys):
            out[k] = str(v)
    if vault.status().get("state") == STATE_UNLOCKED:
        creds = vault._credentials  # noqa: SLF001 - same package, read-only copy below
        for k, v in creds.items():
            if v and not is_secret_key(k) and (keys is None or k in keys):
                out[k] = str(v)
    return out
