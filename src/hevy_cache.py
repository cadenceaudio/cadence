"""Hevy API fetch and routine/folder/workout caches.

Split out of hevy_bridge.py; everything is re-exported from hevy_bridge (import hevy_bridge, not hevy_cache, to avoid the cycle).
Helpers are called as `hb.<name>` so patches on `hevy_bridge.<name>` keep working.
"""
from typing import Optional, Dict, Any, List
import json
import os
import time
import urllib.request

from core.atomic_io import atomic_write_text
import hevy_bridge as hb


def fetch_routines_from_api(api_key: str, timeout: float = 10.0) -> List[Dict[str, Any]]:
    """
    Fetches all programmed routines from Hevy API (/v1/routines) with automatic pagination.
    """
    routines: List[Dict[str, Any]] = []
    page = 1
    page_size = 10

    while True:
        url = f"{hb.HEVY_API_BASE}/routines?page={page}&pageSize={page_size}"
        req = urllib.request.Request(
            url,
            headers={
                "api-key": api_key,
                "Accept": "application/json",
                "User-Agent": "Cadence/1.0",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
        except Exception as e:
            hb.logger.warn(f"Hevy API page {page} fetch error: {e}")
            if page > 1:
                raise
            break

        batch = payload.get("routines", [])
        if isinstance(batch, list):
            routines.extend(batch)

        page_count = int(payload.get("page_count", 1))
        if page >= page_count or not batch:
            break
        page += 1

    hb.logger.info(f"Fetched {len(routines)} total programmed routines from Hevy API")
    return routines


def fetch_routine_folders_from_api(api_key: str, timeout: float = 10.0) -> List[Dict[str, Any]]:
    """
    Fetches all routine folders from Hevy API (/v1/routine_folders).
    """
    url = f"{hb.HEVY_API_BASE}/routine_folders"
    req = urllib.request.Request(
        url,
        headers={
            "api-key": api_key,
            "Accept": "application/json",
            "User-Agent": "Cadence/1.0",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            payload = json.loads(resp.read().decode("utf-8"))
            folders = payload.get("routine_folders", [])
            hb.logger.info(f"Fetched {len(folders)} routine folders from Hevy API")
            return folders
    except Exception as e:
        hb.logger.warn(f"Hevy API routine folders fetch error: {e}")
        return []


def fetch_workouts_from_api(api_key: str, limit: int = 50, timeout: float = 10.0) -> List[Dict[str, Any]]:
    """
    Fetches recent completed workouts from Hevy API (/v1/workouts) with pagination.
    Used to correlate routines with their last performed date and frequency.
    """
    all_workouts: List[Dict[str, Any]] = []
    page = 1
    page_size = min(10, limit)

    while len(all_workouts) < limit:
        url = f"{hb.HEVY_API_BASE}/workouts?page={page}&pageSize={page_size}"
        req = urllib.request.Request(
            url,
            headers={
                "api-key": api_key,
                "Accept": "application/json",
                "User-Agent": "Cadence/1.0",
            },
            method="GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
                batch = payload.get("workouts", [])
                if not batch:
                    break
                all_workouts.extend(batch)
                page_count = int(payload.get("page_count", 1))
                if page >= page_count:
                    break
                page += 1
        except Exception as e:
            hb.logger.warn(f"Hevy API workouts fetch error on page {page}: {e}")
            if page > 1:
                raise
            break

    hb.logger.info(f"Fetched {len(all_workouts)} recent workouts from Hevy API")
    return all_workouts


def save_workouts_cache(workouts: List[Dict[str, Any]]) -> None:
    """Saves workouts to local cache."""
    envelope = {
        "fetched_at": time.time(),
        "count": len(workouts),
        "workouts": workouts,
    }
    serialized = json.dumps(envelope, indent=2)
    for p in [hb.HEVY_WORKOUTS_CACHE_FILE]:
        try:
            atomic_write_text(p, serialized)
            hb.logger.debug(f"Saved {len(workouts)} workouts to {p}")
        except Exception:
            pass


def load_cached_workouts(max_age: Optional[float] = 1800) -> Optional[List[Dict[str, Any]]]:
    """Loads cached workouts if within max_age seconds, or stale if max_age is None."""
    for p in [hb.HEVY_WORKOUTS_CACHE_FILE]:
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict) and "workouts" in data:
                    if max_age is not None:
                        fetched_at = float(data.get("fetched_at", 0))
                        if (time.time() - fetched_at) > max_age:
                            continue
                    return data["workouts"]
            except Exception:
                pass
    return None


def get_recent_hevy_workouts(force_refresh: bool = False, limit: int = 50) -> List[Dict[str, Any]]:
    """Returns recent logged Hevy workouts from API or cache."""
    api_key = hb.get_hevy_api_key()
    if api_key and not force_refresh:
        cached = hb.load_cached_workouts(max_age=1800)
        if cached is not None:
            return cached

    if api_key:
        try:
            fetched = hb.fetch_workouts_from_api(api_key, limit=limit)
            if fetched:
                hb.save_workouts_cache(fetched)
                return fetched
        except Exception as e:
            hb.logger.warn(f"Live Hevy workouts fetch failed: {e}")

    cached = hb.load_cached_workouts(max_age=None)
    return cached or []


def save_folders_cache(folders: List[Dict[str, Any]]) -> None:
    """Saves routine folders to local cache."""
    envelope = {
        "fetched_at": time.time(),
        "count": len(folders),
        "folders": folders,
    }
    serialized = json.dumps(envelope, indent=2)
    for p in [hb.HEVY_FOLDERS_CACHE_FILE]:
        try:
            atomic_write_text(p, serialized)
            hb.logger.debug(f"Saved {len(folders)} folders to {p}")
        except Exception:
            pass


def load_cached_folders(max_age: Optional[float] = 3600) -> Optional[List[Dict[str, Any]]]:
    """Loads cached routine folders if fresh, or stale if max_age is None."""
    for p in [hb.HEVY_FOLDERS_CACHE_FILE]:
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict) and "folders" in data:
                    if max_age is not None:
                        fetched_at = float(data.get("fetched_at", 0))
                        if (time.time() - fetched_at) > max_age:
                            continue
                    return data["folders"]
            except Exception:
                pass
    return None


def get_hevy_routine_folders(force_refresh: bool = False) -> List[Dict[str, Any]]:
    """
    Returns routine folders from Hevy API or cache.
    """
    api_key = hb.get_hevy_api_key()
    if api_key and not force_refresh:
        cached = hb.load_cached_folders(max_age=3600)
        if cached:
            return cached

    if api_key:
        try:
            fetched = hb.fetch_routine_folders_from_api(api_key)
            if fetched:
                hb.save_folders_cache(fetched)
                return fetched
        except Exception as e:
            hb.logger.warn(f"Live Hevy folders fetch failed: {e}")

    cached = hb.load_cached_folders(max_age=None)
    return cached or []


def save_routines_cache(routines: List[Dict[str, Any]]) -> None:
    """Saves routines to local cache."""
    envelope = {
        "fetched_at": time.time(),
        "count": len(routines),
        "routines": routines,
    }
    serialized = json.dumps(envelope, indent=2)

    for p in [hb.HEVY_CACHE_FILE]:
        try:
            atomic_write_text(p, serialized)
            hb.logger.debug(f"Saved {len(routines)} routines to {p}")
        except Exception:
            pass


def load_cached_routines(max_age: Optional[float] = 1800) -> Optional[List[Dict[str, Any]]]:
    """Loads cached routines if within max_age seconds, or stale if max_age is None."""
    for p in [hb.HEVY_CACHE_FILE]:
        if os.path.isfile(p):
            try:
                with open(p, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, list):
                    return data
                if isinstance(data, dict) and "routines" in data:
                    if max_age is not None:
                        fetched_at = float(data.get("fetched_at", 0))
                        if (time.time() - fetched_at) > max_age:
                            continue
                    return data["routines"]
            except Exception:
                pass
    return None
