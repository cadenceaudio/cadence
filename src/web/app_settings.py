"""Allowlisted Daily Cadence / publishing settings editable from the web UI.

Only keys in SPEC can be read or written. Credentials, URLs, tokens and provider enable switches are
deliberately absent; they stay in the Mac app.
"""
import re

import config

_TIME = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
_BRIDGES = ("off", "subtle", "balanced", "expressive", "acoustic_flow")
_CURATION_MODES = ("balanced", "adventurous", "strict", "deep_cuts", "chronological", "bpm_climb")
_AI_PROVIDERS = ("gemini", "openai", "anthropic", "local", "both", "compare", "smart_local")
_SHOOTOUT_PARTNERS = ("", "gemini", "openai", "anthropic", "local")

# key -> (type, default, extra)   types: bool | time | int(lo, hi) | enum(options) | list(maxitems, maxlen) | text(min, max)
SPEC = {
    # Daily Pulse & Shifts
    "ENABLE_DAILY_PULSE": ("bool", "true", None),
    "DAILY_PULSE_TIME": ("time", config.DEFAULT_MORNING_TIME, None),
    "ENABLE_PULSE_AFTERNOON": ("bool", "true", None),
    "PULSE_AFTERNOON_TIME": ("time", config.DEFAULT_AFTERNOON_TIME, None),
    "ENABLE_PULSE_EVENING": ("bool", "true", None),
    "PULSE_EVENING_TIME": ("time", config.DEFAULT_EVENING_TIME, None),
    "DAILY_PULSE_DURATION": ("int", str(config.PULSE_DURATION_DEFAULT), (config.PULSE_DURATION_MIN, config.PULSE_DURATION_MAX)),
    "DAILY_PULSE_WINDOW": ("int", "5", (1, 30)),
    "DAILY_PULSE_MODEL": ("text", "default", (1, 100)),
    "DAILY_PULSE_CURATION_MODE": ("enum", "balanced", _CURATION_MODES),
    "DAILY_PULSE_METHOD": ("enum", "context_archetype", ("context_archetype", "circadian_mirror", "picks_hybrid", "sonic_drift", "bass_showcase", "rotate")),
    "ENABLE_LIVING_PULSE": ("bool", "true", None),
    "ENABLE_DAILY_PULSE_BIOMETRICS": ("bool", "true", None),
    "ENABLE_STRESS_AWARE_CURATION": ("bool", "false", None),
    "CADENCE_LIFECYCLE_MODEL": ("enum", "evergreen", ("evergreen", "evergreen_shifts", "rolling")),

    # AI Models & Shootout
    "AI_PROVIDER": ("enum", "gemini", _AI_PROVIDERS),
    "AI_MODEL": ("text", "gemini-3.5-flash", (1, 100)),
    "OPENAI_MODEL": ("text", "gpt-4o-mini", (1, 100)),
    "ANTHROPIC_MODEL": ("text", "claude-haiku-5-5", (1, 100)),
    "LOCAL_LLM_MODEL": ("text", "", (0, 120)),
    "LOCAL_LLM_TIMEOUT": ("int", "150", (30, 300)),
    "LOCAL_LLM_CANDIDATE_CAP": ("int", "120", (40, 300)),
    "LOCAL_LLM_REASONING_EFFORT": ("enum", "low", ("off", "low", "default")),
    "AI_SHOOTOUT_PARTNER": ("enum", "anthropic", _SHOOTOUT_PARTNERS),
    "DEFAULT_DUAL_COMPARE": ("bool", "true", None),
    "AI_DAILY_REQUEST_LIMIT": ("int", "250", (0, 5000)),

    # Sonic Bridges
    "SONIC_BRIDGES_ENABLED": ("bool", "true", None),
    "SONIC_BRIDGE_METHOD": ("enum", "similar", ("similar", "plex_sonic", "both", "audiomuse_path")),
    "DAILY_PULSE_BRIDGE_METHOD": ("enum", "", ("", "similar", "plex_sonic", "both", "audiomuse_path")),
    "CADENCE_FIT_BRIDGE_METHOD": ("enum", "", ("", "similar", "plex_sonic", "both", "audiomuse_path")),
    "CURATION_METHOD": ("enum", "adaptive", ("adaptive", "sonic_chain", "hyperbolic", "album_vault", "flow_instrumental", "external_radar", "bass_showcase", "rotate")),
    "CURATION_COHESION": ("enum", "balanced", ("loose", "balanced", "tight")),
    "CURATION_SONIC_MAP": ("bool", "true", None),
    "SONIC_BRIDGE_MODE": ("enum", "balanced", _BRIDGES),
    "DAILY_PULSE_BRIDGE_MODE": ("enum", "balanced", _BRIDGES),
    "CADENCE_FIT_BRIDGE_MODE": ("enum", "subtle", _BRIDGES),

    # Publishing & Targets
    "PUSH_TO_PLEX": ("bool", "true", None),
    "PUSH_TO_NAVIDROME": ("bool", "false", None),
    "PUSH_TO_JELLYFIN": ("bool", "false", None),
    "ENABLE_RATINGS_SYNC": ("bool", "true", None),
    "ENABLE_PLAYBACK_GUARD": ("bool", "true", None),
    "ENABLE_COOLDOWN_HISTORY": ("bool", "true", None),
    "ARTIST_COOLDOWN_DAYS": ("int", "21", (1, 90)),
    "COOLDOWN_BYPASS_ARTISTS": ("list", "", (50, 80)),
    "PICKS_TRACK_COUNT": ("int", "50", (25, 100)),
    "PICKS_KEEP": ("int", "1", (1, 5)),
    "ENABLE_PICKS_AUTOPUBLISH": ("bool", "false", None),
    "PICKS_REFRESH_PUSHED": ("enum", "off", ("off", "weekly", "daily")),
    "PERSONAL_MIX_TRACK_COUNT": ("int", "35", (25, 100)),
    "PERSONAL_MIX_FRESH_ORDER": ("enum", "added", ("added", "released")),
    "PERSONAL_MIX_REFRESH_PUSHED": ("enum", "off", ("off", "weekly", "daily")),
    "PERSONAL_MIX_AUTO_REDISCOVER": ("bool", "false", None),
    "PERSONAL_MIX_AUTO_DAILY_MIX": ("bool", "false", None),
    "PERSONAL_MIX_AUTO_ON_REPEAT": ("bool", "false", None),
    "PERSONAL_MIX_AUTO_FRESH_ARRIVALS": ("bool", "false", None),
    "PERSONAL_MIX_AUTO_BASS_BEATS": ("bool", "false", None),
    "AI_PLAYLIST_RETENTION_LIMIT": ("int", "20", (0, 200)),
    "EXCLUDED_GENRES": ("list", "", (30, 40)),
    "EXCLUDE_INSTRUMENTAL_VERSIONS": ("bool", "true", None),
    "ARTIST_CAP_POLICY": ("enum", "dynamic", ("dynamic", "strict", "relaxed", "unrestricted")),
    "MIN_ARTIST_SEPARATION_TRACKS": ("int", "5", (0, 8)),
    "MAX_AI_PLAYLISTS": ("int", "8", (1, 200)),

    # Athlete & Fitness
    "ATHLETE_NAME": ("text", "", (0, 100)),
    "USER_LOCATION": ("text", "", (0, 150)),
    "HEVY_ROUTINE_PLAYLISTS_LIMIT": ("int", "5", (1, 20)),
    "HEVY_DURATION_PADDING_PCT": ("int", "25", (0, 100)),
    "HEVY_AUTO_CURATE_PLAYLISTS": ("bool", "true", None),
    "CADENCE_FIT_MODEL": ("text", "default", (1, 100)),
    "CADENCE_FIT_METHOD": ("enum", "auto_routine", ("auto_routine", "plateau", "interval_wave", "pyramid_ramp", "deload_flow", "fast_relay", "rotate")),
    "CADENCE_FIT_PUSH_TARGETS": ("enum", "global", ("global", "plex", "navidrome", "jellyfin", "all")),
    "BASELINE_WAKE_TIME": ("time", "07:00", None),
    "BASELINE_BEDTIME": ("time", "23:00", None),
    "BASELINE_WORKOUT_TIME": ("enum", "flexible", ("flexible", "morning", "midday", "evening", "night")),
    "BASELINE_ENERGY_VIBE": ("enum", "balanced", ("balanced", "relaxed", "high_drive")),
}

CATEGORIES = {
    "ENABLE_DAILY_PULSE": "Cadence Continuous & Shifts",
    "DAILY_PULSE_TIME": "Cadence Continuous & Shifts",
    "ENABLE_PULSE_AFTERNOON": "Cadence Continuous & Shifts",
    "PULSE_AFTERNOON_TIME": "Cadence Continuous & Shifts",
    "ENABLE_PULSE_EVENING": "Cadence Continuous & Shifts",
    "PULSE_EVENING_TIME": "Cadence Continuous & Shifts",
    "DAILY_PULSE_DURATION": "Cadence Continuous & Shifts",
    "DAILY_PULSE_WINDOW": "Cadence Continuous & Shifts",
    "DAILY_PULSE_MODEL": "Cadence Continuous & Shifts",
    "DAILY_PULSE_CURATION_MODE": "Cadence Continuous & Shifts",
    "ENABLE_LIVING_PULSE": "Cadence Continuous & Shifts",
    "ENABLE_DAILY_PULSE_BIOMETRICS": "Cadence Continuous & Shifts",
    "ENABLE_STRESS_AWARE_CURATION": "Cadence Continuous & Shifts",
    "CADENCE_LIFECYCLE_MODEL": "Cadence Continuous & Shifts",

    "AI_PROVIDER": "AI Models & Shootout",
    "AI_MODEL": "AI Models & Shootout",
    "OPENAI_MODEL": "AI Models & Shootout",
    "ANTHROPIC_MODEL": "AI Models & Shootout",
    "AI_SHOOTOUT_PARTNER": "AI Models & Shootout",
    "DEFAULT_DUAL_COMPARE": "AI Models & Shootout",
    "AI_DAILY_REQUEST_LIMIT": "AI Models & Shootout",

    "SONIC_BRIDGES_ENABLED": "Sonic Bridges",
    "CURATION_METHOD": "Sonic Bridges",
    "DAILY_PULSE_METHOD": "Daily Cadence",
    "CADENCE_FIT_METHOD": "Athlete & Fitness",
    "SONIC_BRIDGE_METHOD": "Sonic Bridges",
    "DAILY_PULSE_BRIDGE_METHOD": "Sonic Bridges",
    "CADENCE_FIT_BRIDGE_METHOD": "Sonic Bridges",
    "CURATION_COHESION": "Sonic Bridges",
    "CURATION_SONIC_MAP": "Sonic Bridges",
    "SONIC_BRIDGE_MODE": "Sonic Bridges",
    "DAILY_PULSE_BRIDGE_MODE": "Sonic Bridges",
    "CADENCE_FIT_BRIDGE_MODE": "Sonic Bridges",

    "PUSH_TO_PLEX": "Publishing & Targets",
    "PUSH_TO_NAVIDROME": "Publishing & Targets",
    "PUSH_TO_JELLYFIN": "Publishing & Targets",
    "ENABLE_RATINGS_SYNC": "Publishing & Targets",
    "ENABLE_PLAYBACK_GUARD": "Publishing & Targets",
    "ENABLE_COOLDOWN_HISTORY": "Publishing & Targets",
    "ARTIST_COOLDOWN_DAYS": "Publishing & Targets",
    "COOLDOWN_BYPASS_ARTISTS": "Publishing & Targets",
    "PICKS_TRACK_COUNT": "Publishing & Targets",
    "PICKS_KEEP": "Publishing & Targets",
    "ENABLE_PICKS_AUTOPUBLISH": "Publishing & Targets",
    "PICKS_REFRESH_PUSHED": "Publishing & Targets",
    "PERSONAL_MIX_TRACK_COUNT": "Publishing & Targets",
    "PERSONAL_MIX_FRESH_ORDER": "Publishing & Targets",
    "PERSONAL_MIX_REFRESH_PUSHED": "Publishing & Targets",
    "PERSONAL_MIX_AUTO_REDISCOVER": "Publishing & Targets",
    "PERSONAL_MIX_AUTO_DAILY_MIX": "Publishing & Targets",
    "PERSONAL_MIX_AUTO_ON_REPEAT": "Publishing & Targets",
    "PERSONAL_MIX_AUTO_FRESH_ARRIVALS": "Publishing & Targets",
    "PERSONAL_MIX_AUTO_BASS_BEATS": "Publishing & Targets",
    "AI_PLAYLIST_RETENTION_LIMIT": "Publishing & Targets",
    "EXCLUDED_GENRES": "Publishing & Targets",
    "EXCLUDE_INSTRUMENTAL_VERSIONS": "Publishing & Targets",
    "ARTIST_CAP_POLICY": "Publishing & Targets",
    "MIN_ARTIST_SEPARATION_TRACKS": "Publishing & Targets",
    "MAX_AI_PLAYLISTS": "Publishing & Targets",

    "ATHLETE_NAME": "Athlete & Fitness",
    "USER_LOCATION": "Athlete & Fitness",
    "HEVY_ROUTINE_PLAYLISTS_LIMIT": "Athlete & Fitness",
    "HEVY_DURATION_PADDING_PCT": "Athlete & Fitness",
    "HEVY_AUTO_CURATE_PLAYLISTS": "Athlete & Fitness",
    "CADENCE_FIT_MODEL": "Athlete & Fitness",
    "CADENCE_FIT_PUSH_TARGETS": "Athlete & Fitness",
    "BASELINE_WAKE_TIME": "Athlete & Fitness",
    "BASELINE_BEDTIME": "Athlete & Fitness",
    "BASELINE_WORKOUT_TIME": "Athlete & Fitness",
    "BASELINE_ENERGY_VIBE": "Athlete & Fitness",
}


class SettingError(ValueError):
    pass


def _read(key):
    typ, default, extra = SPEC[key]
    raw = (config.get_config(key, default) or default).strip()
    if typ == "bool":
        return raw.lower() in ("true", "1", "yes")
    if typ == "int":
        try:
            return int(raw)
        except ValueError:
            return int(default)
    if typ == "list":
        return [g.strip() for g in raw.split(",") if g.strip()]
    if typ == "enum":
        return raw.lower() if raw.lower() in extra else default
    if typ == "text":
        return raw
    return raw


def get_all():
    return {k: _read(k) for k in SPEC}


def get_spec():
    out = []
    for k, (typ, default, extra) in SPEC.items():
        out.append({
            "key": k,
            "type": typ,
            "default": default,
            "extra": list(extra) if isinstance(extra, (list, tuple)) else extra,
            "category": CATEGORIES.get(k, "General"),
            "label": k.replace("_", " ").title(),
        })
    return out


def _clean(key, value):
    typ, _, extra = SPEC[key]
    if typ == "bool":
        if not isinstance(value, bool):
            raise SettingError(f"{key} must be true or false")
        return "true" if value else "false"
    if typ == "time":
        if not isinstance(value, str) or not _TIME.match(value):
            raise SettingError(f"{key} must be HH:MM")
        return value
    if typ == "int":
        if isinstance(value, bool) or not isinstance(value, int) or not extra[0] <= value <= extra[1]:
            raise SettingError(f"{key} must be {extra[0]}-{extra[1]}")
        return str(value)
    if typ == "enum":
        if value not in extra:
            raise SettingError(f"{key} must be one of {', '.join(extra)}")
        return value
    if typ == "text":
        if not isinstance(value, str):
            raise SettingError(f"{key} must be a string")
        v = value.strip()
        lo, hi = extra if extra else (0, 255)
        if not lo <= len(v) <= hi:
            raise SettingError(f"{key} length must be {lo}-{hi}")
        return v
    if typ == "list":
        if not isinstance(value, list) or len(value) > extra[0]:
            raise SettingError(f"{key} must be a list of at most {extra[0]}")
        items = []
        for item in value:
            item = str(item).strip().lower()
            if not item or len(item) > extra[1] or re.search(r"[,\n\r=#]", item):
                raise SettingError(f"{key} has an invalid entry")
            items.append(item)
        return ",".join(dict.fromkeys(items))
    raise SettingError("Unsupported setting")


def apply(patch):
    """Validates the whole patch first, then writes only the keys that changed. Returns changed key names."""
    if not isinstance(patch, dict) or len(patch) > len(SPEC):
        raise SettingError("Invalid settings")
    unknown = [k for k in patch if k not in SPEC]
    if unknown:
        raise SettingError("Unknown setting: " + unknown[0])
    cleaned = {k: _clean(k, v) for k, v in patch.items()}
    current = get_all()
    changed = []
    for key, text in cleaned.items():
        if _clean_current(key, current[key]) != text:
            config.set_env_variable(key, text)
            changed.append(key)
    if changed:
        config.reload_config()
    return changed


def _clean_current(key, value):
    typ = SPEC[key][0]
    if typ == "bool":
        return "true" if value else "false"
    if typ == "list":
        return ",".join(value)
    return str(value)
