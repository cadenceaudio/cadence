"""Subnet allowlist, key check and failure throttling."""
import hmac
import ipaddress
import threading
import time


def parse_networks(subnets):
    nets = []
    for s in subnets or []:
        try:
            nets.append(ipaddress.ip_network(str(s).strip(), strict=False))
        except ValueError:
            continue
    return nets


def ip_allowed(ip, subnets):
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if isinstance(addr, ipaddress.IPv6Address) and addr.ipv4_mapped:
        addr = addr.ipv4_mapped
    return any(addr in n for n in parse_networks(subnets) if n.version == addr.version)


def key_ok(presented, expected):
    if not presented or not expected:
        return False
    return hmac.compare_digest(presented.encode("utf-8"), expected.encode("utf-8"))


def bearer(header_value):
    if header_value and header_value.lower().startswith("bearer "):
        return header_value[7:].strip()
    return ""


class Throttle:
    """Locks an IP out for `lockout` seconds after `limit` failures inside `window`."""

    def __init__(self, limit=8, window=60, lockout=120):
        self.limit, self.window, self.lockout = limit, window, lockout
        self._fails = {}
        self._locked = {}
        self._lock = threading.Lock()

    def blocked(self, ip, now=None):
        now = now or time.time()
        with self._lock:
            until = self._locked.get(ip, 0)
            if until > now:
                return True
            self._locked.pop(ip, None)
            return False

    def fail(self, ip, now=None):
        now = now or time.time()
        with self._lock:
            hits = [t for t in self._fails.get(ip, []) if now - t < self.window] + [now]
            self._fails[ip] = hits
            if len(hits) >= self.limit:
                self._locked[ip] = now + self.lockout
                self._fails[ip] = []
                return True
        return False

    def ok(self, ip):
        with self._lock:
            self._fails.pop(ip, None)
