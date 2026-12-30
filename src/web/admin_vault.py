"""Passphrase-gated headless admin API for editing vault credentials & host backups.

Disabled (returns HTTP 404) unless CADENCE_HEADLESS_ADMIN=1 is set in the environment.
Completely isolated from web/actions.py (which stays strictly non-secret/non-vault).
"""
from __future__ import annotations

import hmac
import json
import os
import secrets
import threading
import time
from typing import Any, Dict, List, Optional, Tuple

from core import backup_manager, env_batch
from core.credential_vault import STATE_UNLOCKED, is_secret_key, vault
from core.vault_passphrase import passphrase_source_label
from web import alerts, permissions, read_cache, warm_pool

ADMIN_TOKEN_TTL_S = 600.0
MAX_ADMIN_TOKENS = 16
MAX_ADMIN_BODY = 32768

ADMIN_SECRET_KEYS = frozenset({
    "PLEX_TOKEN",
    "NAVIDROME_PASSWORD",
    "JELLYFIN_API_KEY",
    "GEMINI_API_KEY",
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "LOCAL_LLM_API_KEY",
    "LASTFM_API_KEY",
    "LISTENBRAINZ_TOKEN",
    "KOITO_API_KEY",
    "HEVY_API_KEY",
})

ADMIN_CONFIG_KEYS = frozenset({
    "LIBRARY_SOURCE",
    "PLEX_URL",
    "NAVIDROME_URL",
    "NAVIDROME_USERNAME",
    "JELLYFIN_URL",
    "AUDIOMUSE_URL",
    "LOCAL_LLM_BASE_URL",
    "LOCAL_LLM_MODEL",
    "KOITO_URL",
    "ENABLE_PLEX",
    "ENABLE_NAVIDROME",
    "ENABLE_JELLYFIN",
    "ENABLE_AUDIOMUSE",
    "ENABLE_LOCAL_LLM",
    "ENABLE_LASTFM",
    "ENABLE_LISTENBRAINZ",
    "ENABLE_KOITO",
    "ENABLE_HEVY",
})

ADMIN_ALLOWED_KEYS = ADMIN_SECRET_KEYS | ADMIN_CONFIG_KEYS

_token_lock = threading.Lock()
_admin_tokens: Dict[str, float] = {}


def is_enabled() -> bool:
    return (os.environ.get("CADENCE_HEADLESS_ADMIN") or "").strip() == "1"


def clear_tokens() -> None:
    with _token_lock:
        _admin_tokens.clear()


def _prune_tokens_locked(now: float) -> None:
    expired = [tok for tok, exp in _admin_tokens.items() if exp <= now]
    for tok in expired:
        _admin_tokens.pop(tok, None)


def _mint_token() -> Tuple[str, int]:
    now = time.time()
    tok = secrets.token_urlsafe(32)
    with _token_lock:
        _prune_tokens_locked(now)
        while len(_admin_tokens) >= MAX_ADMIN_TOKENS:
            oldest = min(_admin_tokens.items(), key=lambda item: item[1])[0]
            _admin_tokens.pop(oldest, None)
        _admin_tokens[tok] = now + ADMIN_TOKEN_TTL_S
    return tok, int(ADMIN_TOKEN_TTL_S)


def _validate_token(tok: Optional[str]) -> Tuple[bool, int]:
    if not tok:
        return False, 0
    now = time.time()
    with _token_lock:
        _prune_tokens_locked(now)
        exp = _admin_tokens.get(tok)
        if exp is None or exp <= now:
            return False, 0
        return True, max(1, int(exp - now))


def _revoke_token(tok: Optional[str]) -> None:
    with _token_lock:
        if tok:
            _admin_tokens.pop(tok, None)
        else:
            _admin_tokens.clear()


def _read_json_body(handler: Any) -> Tuple[Optional[Dict[str, Any]], Optional[Tuple[int, Dict[str, Any]]]]:
    if "application/json" not in (handler.headers.get("Content-Type") or ""):
        handler.close_connection = True
        return None, (415, {"success": False, "error": "JSON required"})
    try:
        length = int(handler.headers.get("Content-Length") or 0)
    except ValueError:
        return None, (400, {"success": False, "error": "Invalid Content-Length"})
    if length <= 0 or length > MAX_ADMIN_BODY:
        handler.close_connection = True
        return None, (413 if length > MAX_ADMIN_BODY else 400, {"success": False, "error": "Invalid body size"})
    try:
        raw = handler.rfile.read(length)
        data = json.loads(raw or b"{}")
    except (ValueError, OSError):
        return None, (400, {"success": False, "error": "Invalid JSON"})
    if not isinstance(data, dict):
        return None, (400, {"success": False, "error": "JSON object required"})
    return data, None


def _status_payload(unlocked: bool, expires_in: int = 0) -> Dict[str, Any]:
    st = vault.status()
    vault_exists = vault.vault_path.exists()
    source = passphrase_source_label(False, False)
    payload: Dict[str, Any] = {
        "success": True,
        "enabled": True,
        "unlocked": unlocked,
        "expires_in": expires_in,
        "vault_exists": vault_exists,
        "vault_state": st.get("state"),
        "passphrase_source": source,
    }
    if unlocked:
        configured = set(st.get("configured_key_names", []))
        payload["configured_secrets"] = {k: (k in configured) for k in sorted(ADMIN_SECRET_KEYS)}
        payload["values"] = env_batch.public_vault_values(ADMIN_CONFIG_KEYS)
        bkp = backup_manager.get_backup_status()
        payload["backup"] = {
            "dir": bkp.get("backup_dir", ""),
            "last_backup_at": bkp.get("last_backup_at", ""),
            "last_backup_file": bkp.get("last_backup_file", ""),
            "last_backup_size_kb": bkp.get("last_backup_size_kb", 0.0),
            "count": bkp.get("backup_count", 0),
        }
    return payload


def _handle_unlock(handler: Any, ip: str, ts_user: str, throttle: Any) -> None:
    body, err = _read_json_body(handler)
    if err:
        return handler._json(err[0], err[1])
    passphrase = str(body.get("passphrase") or "")
    if not passphrase.strip():
        return handler._json(400, {"success": False, "error": "Passphrase is required"})

    if vault.vault_path.exists():
        if vault.status().get("state") == STATE_UNLOCKED and getattr(vault, "_passphrase", None):
            ok = hmac.compare_digest(passphrase, str(vault._passphrase))
            msg = "" if ok else "Invalid passphrase"
        else:
            ok, msg = vault.unlock(passphrase, save_to_keychain=False)
        if not ok:
            if throttle.fail(ip):
                alerts.add("login_burst", f"Repeated failed vault unlocks from {ip}", ip)
            handler._log(ip, "admin/vault/unlock", "bad_passphrase", 401, ts_user)
            return handler._json(401, {"success": False, "error": msg or "Invalid passphrase"})
    else:
        ok, msg = vault.save_credentials({}, passphrase=passphrase)
        if not ok:
            return handler._json(500, {"success": False, "error": msg or "Failed to initialize vault"})
        ok2, msg2 = vault.unlock(passphrase, save_to_keychain=False)
        if not ok2:
            return handler._json(500, {"success": False, "error": msg2 or "Failed to unlock new vault"})

    throttle.ok(ip)
    tok, ttl = _mint_token()
    alerts.add("vault_admin_unlocked", f"Headless vault admin unlocked from {ip}", ip)
    handler._log(ip, "admin/vault/unlock", "ok", 200, ts_user)
    handler._json(200, {"success": True, "admin_token": tok, "expires_in": ttl})


def _handle_save(handler: Any, ip: str, ts_user: str) -> None:
    body, err = _read_json_body(handler)
    if err:
        return handler._json(err[0], err[1])

    updates = body.get("updates") if body.get("updates") is not None else {}
    clears = body.get("clear") if body.get("clear") is not None else []
    if not isinstance(updates, dict) or not isinstance(clears, list):
        return handler._json(400, {"success": False, "error": "updates must be an object and clear a list"})

    bad_keys: List[str] = [str(k) for k in updates.keys() if str(k) not in ADMIN_ALLOWED_KEYS]
    bad_clears: List[str] = [str(k) for k in clears if str(k) not in ADMIN_ALLOWED_KEYS]
    if bad_keys or bad_clears:
        return handler._json(
            400,
            {"success": False, "error": f"Unsupported keys: {', '.join(sorted(set(bad_keys + bad_clears)))}"},
        )

    if vault.status().get("state") != STATE_UNLOCKED:
        return handler._json(401, {"success": False, "error": "Vault is locked", "code": "admin_locked"})

    payload: Dict[str, Any] = {}
    for k, v in updates.items():
        key_s = str(k)
        val_s = "" if v is None else str(v).strip()
        if is_secret_key(key_s) and not val_s:
            continue
        payload[key_s] = val_s
    clean_clears = [str(k) for k in clears if is_secret_key(str(k))]
    if clean_clears:
        payload[env_batch.CLEAR_KEY] = clean_clears

    if not payload:
        return handler._json(200, {"success": True, "saved": [], "errors": {}})

    res = env_batch.apply_batch(payload)
    read_cache.clear()
    warm_pool.shutdown_pool()
    handler._log(ip, "admin/vault/save", "ok" if res.get("success") else "error", 200 if res.get("success") else 500, ts_user)
    handler._json(
        200 if res.get("success") else 500,
        {"success": bool(res.get("success")), "saved": res.get("saved", []), "errors": res.get("errors", {})},
    )


def handle_admin(handler: Any, route: str, ip: str, ts_user: str, throttle: Any) -> None:
    if not is_enabled():
        return handler._json(404, {"success": False, "error": "Not found"})
    if not getattr(handler, "_can_edit", False):
        return handler._json(403, {"success": False, "error": permissions.READ_ONLY_MESSAGE, "code": "edit_not_allowed"})

    admin_tok = handler.headers.get("X-Cadence-Admin-Token")
    valid, expires_in = _validate_token(admin_tok)

    if route == "admin/vault/unlock" and handler.command == "POST":
        return _handle_unlock(handler, ip, ts_user, throttle)
    if route == "admin/vault/lock" and handler.command == "POST":
        _revoke_token(admin_tok)
        handler._log(ip, route, "ok", 200, ts_user)
        return handler._json(200, {"success": True})
    if route == "admin/vault/status" and handler.command == "GET":
        return handler._json(200, _status_payload(valid, expires_in))

    if not valid:
        return handler._json(401, {"success": False, "error": "Admin session locked", "code": "admin_locked"})

    if route == "admin/vault/save" and handler.command == "POST":
        return _handle_save(handler, ip, ts_user)
    if route == "admin/vault/backup-now" and handler.command == "POST":
        res = backup_manager.create_backup(kind="manual")
        handler._log(ip, route, "ok" if res.get("success") else "error", 200 if res.get("success") else 500, ts_user)
        return handler._json(200 if res.get("success") else 500, res)

    return handler._json(404, {"success": False, "error": "Unknown admin endpoint"})
