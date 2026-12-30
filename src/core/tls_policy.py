"""Shared TLS policy for self-hosted and LAN services.

Standard library only. Self-hosted integrations (Plex, Navidrome, Jellyfin,
Koito, custom ListenBrainz/Multi-Scrobbler mirrors, AudioMuse-AI, Ollama,
and Equilibrium Bridge) frequently sit behind local reverse proxies such as
Caddy `tls internal` or use self-signed LAN certificates. Public SaaS APIs
always keep strict certificate verification.
"""

from __future__ import annotations

import ipaddress
import ssl
import urllib.parse
import urllib.request
from typing import Any, Optional

_LAN_IP_NETWORKS = (
    ipaddress.ip_network("127.0.0.0/8"),
    ipaddress.ip_network("::1/128"),
    ipaddress.ip_network("10.0.0.0/8"),
    ipaddress.ip_network("172.16.0.0/12"),
    ipaddress.ip_network("192.168.0.0/16"),
    ipaddress.ip_network("100.64.0.0/10"),
    ipaddress.ip_network("169.254.0.0/16"),
    ipaddress.ip_network("fe80::/10"),
    ipaddress.ip_network("fc00::/7"),
)

_PRIVATE_HOST_SUFFIXES = (
    ".localhost",
    ".local",
    ".internal",
    ".lan",
    ".home",
    ".home.arpa",
    ".localdomain",
    ".intranet",
    ".private",
    ".ts.net",
)

_PUBLIC_API_HOSTS = frozenset({
    "api.listenbrainz.org",
    "labs.api.listenbrainz.org",
    "plex.tv",
    "app.plex.tv",
    "ws.audioscrobbler.com",
    "api.ouraring.com",
    "api.prod.whoop.com",
    "api.hevyapp.com",
    "api.openai.com",
    "api.anthropic.com",
    "generativelanguage.googleapis.com",
    "musicbrainz.org",
})


def is_local_or_lan_host(host: Optional[str]) -> bool:
    """True for localhost, private/internal DNS suffixes, and RFC1918/LAN/Tailscale IPs."""
    raw = str(host or "").strip().strip("[]").rstrip(".").lower()
    if not raw:
        return False
    raw = raw.split("%", 1)[0]
    if raw == "localhost" or raw.endswith(_PRIVATE_HOST_SUFFIXES) or ("." not in raw and ":" not in raw):
        return True
    try:
        ip = ipaddress.ip_address(raw)
    except ValueError:
        return False
    return ip.is_loopback or any(ip in net for net in _LAN_IP_NETWORKS)


def unverified_ssl_context() -> ssl.SSLContext:
    """Returns an SSLContext that ignores self-signed or private-CA certificate errors."""
    ctx = ssl.create_default_context()
    ctx.check_hostname = False
    ctx.verify_mode = ssl.CERT_NONE
    return ctx


def ssl_context_for_url(url: str, *, allow_self_signed: bool = False) -> Optional[ssl.SSLContext]:
    """Returns an unverified SSLContext for HTTPS requests to self-hosted or LAN/internal URLs."""
    parsed = urllib.parse.urlsplit(str(url or "").strip())
    if parsed.scheme.lower() != "https":
        return None
    host = (parsed.hostname or "").strip().rstrip(".").lower()
    if host in _PUBLIC_API_HOSTS:
        return None
    if allow_self_signed or is_local_or_lan_host(host):
        return unverified_ssl_context()
    return None


def urlopen(req: Any, *, timeout: Optional[float] = None, allow_self_signed: bool = False):
    """Calls urllib.request.urlopen, attaching an unverified SSLContext when appropriate."""
    target_url = req.full_url if hasattr(req, "full_url") else str(req)
    ctx = ssl_context_for_url(target_url, allow_self_signed=allow_self_signed)
    kwargs: dict[str, Any] = {}
    if timeout is not None:
        kwargs["timeout"] = timeout
    if ctx is not None:
        kwargs["context"] = ctx
    return urllib.request.urlopen(req, **kwargs)
