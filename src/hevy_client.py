#!/usr/bin/env python3
"""
Hevy API client basics for Cadence: key resolution, key storage, connection test.
Zero external dependencies (Python stdlib only).

Cadence uses its own Hevy API key only (Cadence settings, then the process
environment). It does not read keys from other apps.
"""
import json
import os
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

from config import get_config, set_env_variable
from logger import get_logger

logger = get_logger("hevy_client", category="HEVY")

HEVY_API_BASE = "https://api.hevyapp.com/v1"


def get_hevy_api_key_info() -> Dict[str, Any]:
    """
    Returns the active Hevy API key and its provenance source.
    Sources:
      - 'cadence_config': Saved in Cadence credentials.env
      - 'environment': Process env var HEVY_API_KEY
      - 'none': Not configured
    """
    pp_key = get_config("HEVY_API_KEY", "").strip()
    if pp_key:
        return {"key": pp_key, "source": "cadence_config", "configured": True}

    env_key = os.environ.get("HEVY_API_KEY", "").strip()
    if env_key:
        return {"key": env_key, "source": "environment", "configured": True}

    return {"key": "", "source": "none", "configured": False}


def get_hevy_api_key() -> str:
    """Returns the best available Hevy API key or empty string."""
    return get_hevy_api_key_info().get("key", "")


def set_hevy_api_key(key: str) -> bool:
    """Saves the Hevy API key directly to Cadence's credentials.env."""
    clean_key = key.strip()
    set_env_variable("HEVY_API_KEY", clean_key)
    logger.info(f"Updated HEVY_API_KEY in Cadence configuration (length: {len(clean_key)})")
    return True


def test_hevy_connection(api_key: Optional[str] = None) -> Dict[str, Any]:
    """Validates a Hevy API key against https://api.hevyapp.com/v1/workouts/count."""
    key_to_test = (api_key or get_hevy_api_key()).strip()
    if not key_to_test:
        return {"success": False, "error": "No Hevy API key provided or configured."}

    start = time.monotonic()
    req = urllib.request.Request(
        f"{HEVY_API_BASE}/workouts/count",
        headers={
            "api-key": key_to_test,
            "Accept": "application/json",
            "User-Agent": "Cadence/1.0",
        },
        method="GET",
    )
    try:
        with urllib.request.urlopen(req, timeout=8.0) as resp:
            latency_ms = round((time.monotonic() - start) * 1000)
            data = json.loads(resp.read().decode("utf-8"))
            workout_count = data.get("workout_count", 0)
            logger.info(f"Hevy API test successful: {workout_count} workouts ({latency_ms}ms)")
            return {
                "success": True,
                "latency_ms": latency_ms,
                "workout_count": workout_count,
                "message": f"Connected! {workout_count} logged workouts found.",
            }
    except urllib.error.HTTPError as e:
        logger.error(f"Hevy API test failed with HTTP {e.code}: {e.reason}")
        if e.code in (401, 403):
            return {"success": False, "error": "Invalid API Key (HTTP 401 Unauthorized). Check hevy.com/settings?developer"}
        return {"success": False, "error": f"Hevy API HTTP {e.code}: {e.reason}"}
    except Exception as e:
        logger.error(f"Hevy API test network error: {e}")
        return {"success": False, "error": f"Network Error: {str(e)}"}
