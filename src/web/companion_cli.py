"""CLI entry points for Cadence Host Mode, headless --daemon, and Mac Companion pairing."""
from __future__ import annotations

import argparse
import os
import platform
import socket
from typing import Any, Callable, Dict, List, Optional

import config
from core import vault_passphrase
from core.credential_vault import KeychainManager
from web import companion_devices, server, settings, tls

FLAGS = (
    "daemon",
    "pair_companion",
    "companion_devices",
    "companion_revoke",
    "companion_revoke_all",
    "host_status",
)


def _parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    p.add_argument("--daemon", action="store_true", help="Run Cadence as a 24/7 Host daemon (Web + Companion + Scheduler)")
    p.add_argument("--web-port", type=int, help="Override listen port for --daemon")
    p.add_argument("--pair-companion", "--companion-pair-code", dest="pair_companion", action="store_true",
                   help="Create a 5-minute one-time pairing code for a native Mac Companion client")
    p.add_argument("--companion-devices", action="store_true", help="List paired Mac Companion clients (JSON)")
    p.add_argument("--companion-revoke", metavar="DEVICE_ID", help="Revoke one paired Mac Companion by id")
    p.add_argument("--companion-revoke-all", action="store_true", help="Revoke all paired Mac Companions")
    p.add_argument("--host-status", action="store_true", help="Show Host Mode & Companion status (JSON)")
    return p


def _host_urls(cfg: Dict[str, Any]) -> Dict[str, Any]:
    addrs = settings.connection_addresses()
    urls: List[str] = []
    for k in ("custom", "lan", "tailscale_name", "tailscale"):
        u = (addrs.get(k) or "").rstrip("/")
        if u and u not in urls:
            urls.append(u)
    if not urls:
        scheme = settings.url_scheme(cfg)
        urls.append(f"{scheme}://{settings.lan_ip()}:{cfg.get('port', 8765)}")
    return {
        "primary_url": urls[0],
        "urls": urls,
        "tls": bool(cfg.get("tls")),
        "tls_fingerprint": (tls.status().get("fingerprint", "") if cfg.get("tls") else ""),
    }


def _host_status() -> Dict[str, Any]:
    cfg = settings.load()
    url_info = _host_urls(cfg)
    return {
        "success": True,
        "host_name": str(cfg.get("host_name") or socket.gethostname().split(".")[0] or "Cadence Host"),
        "host_os": platform.system(),
        "host_mode": bool(cfg.get("host_mode")),
        "companion_enabled": bool(cfg.get("companion_enabled") or cfg.get("host_mode")),
        "web_enabled": bool(cfg.get("enabled")),
        "port": cfg.get("port", 8765),
        "vault_unlock_source": vault_passphrase.passphrase_source_label(KeychainManager.is_available()),
        "companion_count": len(companion_devices.list_devices()),
        "app_support_dir": config.APP_SUPPORT_DIR,
        **url_info,
    }


def run(argv: List[str], emit: Callable[[Dict[str, Any]], None]) -> bool:
    """Handles companion/daemon flags. Returns True if handled."""
    args, _ = _parser().parse_known_args(argv)
    if not any(getattr(args, f, False) for f in FLAGS):
        return False

    if args.daemon:
        server.run(port=args.web_port, daemon=True)
        return True

    if args.pair_companion:
        cfg = settings.load()
        code = companion_devices.create_code()
        emit({"success": True, **code, **_host_urls(cfg),
              "host_mode": bool(cfg.get("host_mode") or cfg.get("companion_enabled"))})
        return True

    if args.companion_devices:
        emit({"success": True, "devices": companion_devices.list_devices()})
        return True

    if args.companion_revoke:
        ok = companion_devices.revoke(args.companion_revoke)
        emit({"success": ok, "devices": companion_devices.list_devices(),
              **({} if ok else {"error": "Unknown companion device id"})})
        return True

    if args.companion_revoke_all:
        n = companion_devices.revoke_all()
        emit({"success": True, "revoked": n, "devices": []})
        return True

    if args.host_status:
        emit(_host_status())
        return True

    return False
