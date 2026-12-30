"""Allowlisted web actions for remote device location (24h travel override)."""
import json
import math


_ALLOWED_SOURCES = ("web", "mac_companion", "device")


def build_location_actions(_text, ActionError):
    def _set_location(p):
        try:
            lat = float(p.get("lat"))
            lon = float(p.get("lon"))
        except (TypeError, ValueError):
            raise ActionError("lat and lon must be numeric")
        if not (math.isfinite(lat) and math.isfinite(lon)):
            raise ActionError("lat and lon must be finite")
        if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
            raise ActionError("lat/lon out of range")
        tz = _text(p, "timezone", 64)
        src = str(p.get("source") or "web").strip().lower()
        if src not in _ALLOWED_SOURCES:
            src = "web"
        payload = json.dumps({
            "lat": round(lat, 2),
            "lon": round(lon, 2),
            "timezone": tz,
            "source": src,
        })
        return [f"--set-location={payload}"]

    return {
        "set_location": ("write", _set_location, 20),
        "clear_location": ("write", lambda p: ["--clear-location"], 20),
    }
