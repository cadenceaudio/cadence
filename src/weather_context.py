#!/usr/bin/env python3
"""
Weather & Environmental Context Engine for Cadence.
Provides zero-cost, zero-token, privacy-first weather & seasonal intelligence:
  - Free Open-Meteo API (requires NO api key or account)
  - Automatic IP geolocation fallback (or user-defined city from Settings)
  - Seasonal mood & sonic preference synthesis
  - Weather-to-genre heuristic matrix
"""
import json
import math
import os
import time
import urllib.parse
import urllib.request
from datetime import datetime
from typing import Optional, Dict, Any

from config import APP_SUPPORT_STATE_DIR, CACHE_DIR, USER_LOCATION, get_config
from core.atomic_io import atomic_write_json

WEATHER_CACHE_FILE = os.path.join(CACHE_DIR, "weather_cache.json")
DEVICE_LOCATION_FILE = os.path.join(APP_SUPPORT_STATE_DIR, "device_location.json")
DEVICE_LOCATION_TTL_SECONDS = 86400

def get_astronomical_season(dt: Optional[datetime] = None, lat: Optional[float] = None) -> str:
    """Calculates season, flipping for Southern Hemisphere when lat < 0."""
    d = dt or datetime.now()
    month = d.month
    day = d.day
    if (month == 3 and day >= 20) or (month in (4, 5)) or (month == 6 and day < 21):
        season = "Spring"
    elif (month == 6 and day >= 21) or (month in (7, 8)) or (month == 9 and day < 22):
        season = "Summer"
    elif (month == 9 and day >= 22) or (month in (10, 11)) or (month == 12 and day < 21):
        season = "Autumn"
    else:
        season = "Winter"
    if lat is not None and lat < 0:
        return {"Spring": "Autumn", "Autumn": "Spring", "Summer": "Winter", "Winter": "Summer"}[season]
    return season

def detect_local_coordinates() -> Optional[Dict[str, Any]]:
    """Detects latitude, longitude, and city name via privacy-safe IP lookup."""
    try:
        req = urllib.request.Request(
            "https://ipapi.co/json/",
            headers={"User-Agent": "Cadence/1.1.0"}
        )
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            if "latitude" in data and "longitude" in data:
                return {
                    "city": data.get("city", "Local Area"),
                    "region": data.get("region", ""),
                    "country": data.get("country_name", ""),
                    "lat": float(data["latitude"]),
                    "lon": float(data["longitude"]),
                }
    except Exception:
        pass
    return None

def _validate_coords(lat: Any, lon: Any) -> tuple[float, float]:
    """Validates finite lat (-90..90) and lon (-180..180) and rounds to 2 decimals (~1.1 km)."""
    try:
        flat = float(lat)
        flon = float(lon)
    except (TypeError, ValueError):
        raise ValueError("Coordinates must be numeric.")
    if not (math.isfinite(flat) and math.isfinite(flon)):
        raise ValueError("Coordinates must be finite.")
    if not (-90.0 <= flat <= 90.0) or not (-180.0 <= flon <= 180.0):
        raise ValueError("Coordinates out of range (lat -90..90, lon -180..180).")
    return round(flat, 2), round(flon, 2)


def reverse_geocode(lat: float, lon: float) -> Dict[str, str]:
    """Resolves (lat, lon) to a human-readable city/region via keyless BigDataCloud API."""
    try:
        url = (
            f"https://api.bigdatacloud.net/data/reverse-geocode-client"
            f"?latitude={lat:.2f}&longitude={lon:.2f}&localityLanguage=en"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Cadence/1.1.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            city = str(
                data.get("city")
                or data.get("locality")
                or data.get("principalSubdivision")
                or ""
            ).strip()
            region = str(data.get("principalSubdivision") or "").strip()
            country = str(data.get("countryName") or "").strip()
            if city:
                return {"city": city, "region": region, "country": country}
    except Exception:
        pass
    return {"city": "Current Location", "region": "", "country": ""}


def get_device_location(now: Optional[int] = None) -> Optional[Dict[str, Any]]:
    """Returns active non-expired travel-override coordinates from state/device_location.json."""
    if not os.path.exists(DEVICE_LOCATION_FILE):
        return None
    try:
        with open(DEVICE_LOCATION_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return None
        ts = int(now if now is not None else time.time())
        expires_at = int(data.get("expires_at") or 0)
        if expires_at <= ts:
            return None
        lat, lon = _validate_coords(data.get("lat"), data.get("lon"))
        return {
            "city": str(data.get("city") or "Current Location"),
            "region": str(data.get("region") or ""),
            "country": str(data.get("country") or ""),
            "lat": lat,
            "lon": lon,
            "timezone": str(data.get("timezone") or ""),
            "device_source": str(data.get("source") or "device"),
            "updated_at": int(data.get("updated_at") or ts),
            "expires_at": expires_at,
        }
    except Exception:
        return None


def _invalidate_weather_cache() -> None:
    try:
        if os.path.exists(WEATHER_CACHE_FILE):
            os.remove(WEATHER_CACHE_FILE)
    except Exception:
        pass


def set_device_location(
    lat: Any,
    lon: Any,
    timezone: str = "",
    source: str = "device",
    ttl_seconds: int = DEVICE_LOCATION_TTL_SECONDS,
) -> Dict[str, Any]:
    """Saves a 24h travel-override location, invalidates weather cache, and returns fresh weather."""
    rlat, rlon = _validate_coords(lat, lon)
    geo = reverse_geocode(rlat, rlon)
    now = int(time.time())
    ttl = max(60, int(ttl_seconds or DEVICE_LOCATION_TTL_SECONDS))
    payload = {
        "lat": rlat,
        "lon": rlon,
        "city": geo["city"],
        "region": geo["region"],
        "country": geo["country"],
        "timezone": str(timezone or "").strip()[:64],
        "source": str(source or "device").strip()[:32],
        "updated_at": now,
        "expires_at": now + ttl,
    }
    atomic_write_json(DEVICE_LOCATION_FILE, payload)
    _invalidate_weather_cache()
    return get_current_weather(max_age_seconds=0)


def clear_device_location() -> Dict[str, Any]:
    """Clears the travel-override location, invalidates weather cache, and returns Home/IP weather."""
    try:
        if os.path.exists(DEVICE_LOCATION_FILE):
            os.remove(DEVICE_LOCATION_FILE)
    except Exception:
        pass
    _invalidate_weather_cache()
    return get_current_weather(max_age_seconds=0)


def resolve_location(city_query: Optional[str] = None) -> Optional[Dict[str, Any]]:
    """Resolves location: explicit query -> active 24h device override -> USER_LOCATION -> IP lookup."""
    explicit = (city_query or "").strip()
    if explicit:
        query = explicit
        source = "query"
    else:
        dev = get_device_location()
        if dev is not None:
            dev["location_source"] = "device"
            return dev
        query = (get_config("USER_LOCATION", USER_LOCATION) or "").strip()
        if not query:
            ip_loc = detect_local_coordinates()
            if ip_loc is not None:
                ip_loc["location_source"] = "ip"
            return ip_loc
        source = "home"

    try:
        encoded = urllib.parse.quote(query)
        url = f"https://geocoding-api.open-meteo.com/v1/search?name={encoded}&count=1&language=en&format=json"
        req = urllib.request.Request(url, headers={"User-Agent": "Cadence/1.1.0"})
        with urllib.request.urlopen(req, timeout=4) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            results = data.get("results", [])
            if results:
                r = results[0]
                return {
                    "city": r.get("name", query),
                    "region": r.get("admin1", ""),
                    "country": r.get("country", ""),
                    "lat": float(r["latitude"]),
                    "lon": float(r["longitude"]),
                    "location_source": source,
                }
    except Exception:
        pass
    ip_loc = detect_local_coordinates()
    if ip_loc is not None:
        ip_loc["location_source"] = "ip"
    return ip_loc

def decode_weather_code(code: int) -> str:
    """Translates WMO weather interpretation code into readable description."""
    if code == 0:
        return "Clear sky"
    elif code in (1, 2):
        return "Mainly clear"
    elif code == 3:
        return "Overcast"
    elif code in (45, 48):
        return "Foggy"
    elif code in (51, 53, 55, 56, 57):
        return "Drizzle"
    elif code in (61, 63, 65, 66, 67):
        return "Rainy"
    elif code in (71, 73, 75, 77, 85, 86):
        return "Snow"
    elif code in (80, 81, 82):
        return "Rain showers"
    elif code in (95, 96, 99):
        return "Thunderstorm"
    return "Cloudy"

def get_current_weather(city_query: Optional[str] = None, max_age_seconds: int = 1800, daypart: Optional[str] = None) -> Dict[str, Any]:
    """Returns temperature, weather description, season, and sonic vibe hints."""
    now = int(time.time())
    h = datetime.now().hour
    dp = str(daypart).strip().lower().replace("pre_morning", "morning") if daypart else ("morning" if h < 12 else ("afternoon" if h < 17 else ("evening" if h < 21 else "night")))

    def _make_vibe(season_name: str, tf: int, cond_name: str) -> str:
        s_low = season_name.lower()
        c_low = cond_name.lower()
        if tf < 45:
            return f"Chilly {s_low} {dp} ({tf}°F, {c_low}) inviting warm analog warmth, rich vocals, and cozy textures"
        if tf > 75:
            return f"Warm and sunny {s_low} {dp} ({tf}°F, {c_low}) favoring uplifting grooves, vibrant rhythms, and infectious energy"
        if "rain" in c_low or "drizzle" in c_low:
            return f"Rainy {s_low} {dp} ({tf}°F) setting an introspective, atmospheric flow with jazz, lo-fi, and warm post-rock"
        return f"Crisp, clear {s_low} {dp} ({tf}°F, {c_low}) inspiring a balanced, melodic, and engaging sonic journey"

    active_dev = None if (city_query or "").strip() else get_device_location(now=now)
    home_loc = (get_config("USER_LOCATION", USER_LOCATION) or "").strip()

    if max_age_seconds > 0 and os.path.exists(WEATHER_CACHE_FILE):
        try:
            with open(WEATHER_CACHE_FILE, "r", encoding="utf-8") as f:
                cached = json.load(f)
                cached_src = cached.get("location_source", "")
                device_matches = (
                    (active_dev is not None and cached_src == "device" and cached.get("city") == active_dev.get("city"))
                    or (active_dev is None and cached_src != "device")
                )
                home_matches = (cached_src != "home") or (cached.get("home_location", "") == home_loc)
                if now - cached.get("fetched_at", 0) < max_age_seconds and device_matches and home_matches:
                    res = dict(cached)
                    res["vibe_hint"] = _make_vibe(res.get("season", "Season"), int(res.get("temp_f", 65)), res.get("condition", "Clear"))
                    return res
        except Exception:
            pass

    loc = resolve_location(city_query)
    season = get_astronomical_season(lat=loc["lat"] if loc else None)

    if not loc:
        return {
            "available": False,
            "status": "missing",
            "city": "Unknown",
            "temp_f": None,
            "temp_c": None,
            "condition": None,
            "season": season,
            "astronomical_season": season,
            "location_source": "missing",
            "device_location_active": False,
            "location_expires_at": None,
            "home_location": home_loc,
            "vibe_hint": "",
            "fetched_at": now,
        }

    try:
        url = (
            f"https://api.open-meteo.com/v1/forecast?"
            f"latitude={loc['lat']}&longitude={loc['lon']}&current=temperature_2m,weather_code,is_day"
            f"&temperature_unit=fahrenheit"
        )
        req = urllib.request.Request(url, headers={"User-Agent": "Cadence/1.1.0"})
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            current = data.get("current", {})
            temp_f = round(current.get("temperature_2m", 65))
            temp_c = round((temp_f - 32) * 5 / 9)
            code = current.get("weather_code", 0)
            cond = decode_weather_code(code)

            loc_src = loc.get("location_source", "ip")
            result = {
                "available": True,
                "status": "live",
                "city": loc["city"],
                "region": loc.get("region", ""),
                "country": loc.get("country", ""),
                "temp_f": temp_f,
                "temp_c": temp_c,
                "condition": cond,
                "season": season,
                "astronomical_season": season,
                "location_source": loc_src,
                "device_location_active": loc_src == "device",
                "location_expires_at": loc.get("expires_at"),
                "home_location": home_loc,
                "vibe_hint": _make_vibe(season, temp_f, cond),
                "fetched_at": now,
            }

            atomic_write_json(WEATHER_CACHE_FILE, result)

            return result
    except Exception:
        # Check if cache is fresh enough (< 3 hours = 10800s) to use as stale fallback
        if os.path.exists(WEATHER_CACHE_FILE):
            try:
                with open(WEATHER_CACHE_FILE, "r", encoding="utf-8") as f:
                    cached = json.load(f)
                    if now - cached.get("fetched_at", 0) < 10800 and cached.get("temp_f") is not None:
                        res = dict(cached)
                        res["status"] = "stale"
                        res["available"] = True
                        res["vibe_hint"] = _make_vibe(res.get("season", season), int(res["temp_f"]), res.get("condition", "Clear"))
                        return res
            except Exception:
                pass
        return {
            "available": False,
            "status": "missing",
            "city": loc.get("city", "Local"),
            "temp_f": None,
            "temp_c": None,
            "condition": None,
            "season": season,
            "vibe_hint": "",
            "fetched_at": now,
        }

get_weather_context = get_current_weather

if __name__ == "__main__":
    w = get_current_weather()
    print("Weather context:", json.dumps(w, indent=2))
