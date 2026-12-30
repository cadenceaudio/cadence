"""Bonjour / mDNS broadcaster for Cadence Host Mode (_cadence._tcp).

Publishes a lightweight, zero-secret TXT record carrying:
  - scheme (https|http)
  - host (<hostname>.local)
  - ip (<lan_ip> fallback when .local resolution fails)
  - fqdn (optional custom domain like cadence.home.internal)
  - ts (optional Tailscale MagicDNS URL for automatic LAN <-> Tailscale failover)
  - ver, os, companion=1

Uses /usr/bin/dns-sd on macOS and avahi-publish-service on Linux when available.
Degrades silently if neither tool is installed.
"""
from __future__ import annotations

import logging
import os
import platform
import re
import shutil
import socket
import subprocess
import threading
from typing import Any, Dict, List, Optional

import config
from web import settings, tls

logger = logging.getLogger("cadence.mdns")

SERVICE_TYPE = "_cadence._tcp"


def _version_string() -> str:
    try:
        with open(os.path.join(config.PROJECT_DIR, "VERSION"), "r", encoding="utf-8") as fh:
            return fh.read().strip() or "2.0.0"
    except OSError:
        return "2.0.0"


def _clean_local_hostname() -> str:
    raw = socket.gethostname().split(".")[0]
    cleaned = re.sub(r"[^A-Za-z0-9-]", "-", raw).strip("-") or "cadence"
    return f"{cleaned}.local"


def build_txt_pairs(cfg: Dict[str, Any], port: Optional[int] = None) -> List[str]:
    """Builds key=value TXT entries for Bonjour/Avahi advertisement (never contains secrets)."""
    scheme = settings.url_scheme(cfg)
    actual_port = int(port or cfg.get("port") or 8765)
    lan = settings.lan_ip()
    local_host = _clean_local_hostname()
    fqdn = str(cfg.get("public_fqdn") or "").strip().rstrip("/")
    ts_info = settings.tailscale_info()
    ts_dns = (ts_info.get("dns") or "").strip()
    ts_url = f"{scheme}://{ts_dns}:{actual_port}" if ts_dns else ""
    fp = tls.fingerprint() if cfg.get("tls") else ""
    fp_short = fp[:23] if fp else ""  # first 8 bytes (AA:BB:CC:DD:EE:FF:00:11) fits TXT nicely

    pairs = [
        f"scheme={scheme}",
        f"host={local_host}",
        f"ip={lan}",
        f"ver={_version_string()}",
        f"os={platform.system()}",
        "companion=1",
    ]
    if fqdn:
        pairs.append(f"fqdn={fqdn}")
    if ts_url:
        pairs.append(f"ts={ts_url}")
    if fp_short:
        pairs.append(f"fp={fp_short}")
    return pairs


def build_advertise_command(
    service_name: str,
    port: int,
    txt_pairs: List[str],
    dns_sd_bin: Optional[str] = None,
    avahi_bin: Optional[str] = None,
) -> Optional[List[str]]:
    """Constructs the OS-native mDNS registration command, or None if unavailable."""
    dns_sd = dns_sd_bin if dns_sd_bin is not None else ("/usr/bin/dns-sd" if os.access("/usr/bin/dns-sd", os.X_OK) else "")
    if dns_sd:
        return [dns_sd, "-R", service_name, SERVICE_TYPE, "local", str(port), *txt_pairs]

    avahi = avahi_bin if avahi_bin is not None else (shutil.which("avahi-publish-service") or "")
    if avahi:
        return [avahi, service_name, SERVICE_TYPE, str(port), *txt_pairs]

    return None


class MDNSAdvertiser:
    """Supervises the background dns-sd / avahi-publish-service registration subprocess."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._proc: Optional[subprocess.Popen] = None

    def start(self, cfg: Optional[Dict[str, Any]] = None, port: Optional[int] = None) -> bool:
        if os.environ.get("CADENCE_ENV") == "test":
            return False
        cfg = cfg or settings.load()
        actual_port = int(port or cfg.get("port") or 8765)
        name = str(cfg.get("host_name") or "").strip() or socket.gethostname().split(".")[0] or "Cadence Host"
        txt = build_txt_pairs(cfg, port=actual_port)
        cmd = build_advertise_command(name, actual_port, txt)
        if not cmd:
            logger.debug("No mDNS advertiser binary (dns-sd / avahi-publish-service) available.")
            return False

        with self._lock:
            self._stop_locked()
            try:
                self._proc = subprocess.Popen(
                    cmd,
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                )
                return True
            except OSError as exc:
                logger.debug("Failed to start mDNS advertiser: %s", exc)
                self._proc = None
                return False

    def stop(self) -> None:
        with self._lock:
            self._stop_locked()

    def _stop_locked(self) -> None:
        proc = self._proc
        self._proc = None
        if proc and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=2.0)
            except (OSError, subprocess.SubprocessError):
                try:
                    proc.kill()
                except OSError:
                    pass


advertiser = MDNSAdvertiser()
