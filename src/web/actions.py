"""Allowlisted web actions -> cli_actions.py argv. Every parameter is validated here."""
import json
import re
from web.actions_local_llm import build_local_llm_actions
from web.actions_location import build_location_actions

# kind: read (GET), write (POST, quick), job (POST, long-running, polled)
_ID = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:\-]{0,119}$")
_TARGETS = {"plex": "--push-playlist", "both": "--push-both",
            "navidrome": "--push-navidrome", "jellyfin": "--push-jellyfin"}
_MODES = {"balanced", "favorites", "discovery"}
_BRIDGES = {"off", "subtle", "balanced", "expressive", "acoustic_flow"}

class ActionError(ValueError):
    pass

def _id(p, name):
    v = str(p.get(name, "")).strip()
    if not _ID.match(v):
        raise ActionError(f"Invalid {name}")
    return v

def _int(p, name, lo, hi, default=None):
    if p.get(name) in (None, ""):
        if default is None:
            raise ActionError(f"Missing {name}")
        return default
    try:
        v = int(p[name])
    except (TypeError, ValueError):
        raise ActionError(f"Invalid {name}")
    if not lo <= v <= hi:
        raise ActionError(f"{name} must be {lo}-{hi}")
    return v

def _text(p, name, maxlen=600, required=False):
    v = str(p.get(name) or "").strip()
    if required and not v:
        raise ActionError(f"Missing {name}")
    if len(v) > maxlen:
        raise ActionError(f"{name} too long")
    return v

def _target_one(p):
    t = str(p.get("target") or "plex").lower()
    if t not in ("plex", "navidrome", "jellyfin"):
        raise ActionError("Invalid target")
    return t

def _resolve_ratings_conflict(p):
    winner = str(p.get("winner") or "").strip().lower()
    if winner not in ("plex", "navidrome"):
        raise ActionError("Invalid conflict winner")
    payload = {"winner": winner, "title": _text(p, "title", 240, True), "artist": _text(p, "artist", 240)}
    if p.get("rating_key") not in (None, ""):
        payload["rating_key"] = _id(p, "rating_key")
    if p.get("nav_id") not in (None, ""):
        payload["nav_id"] = _id(p, "nav_id")
    if p.get("plex") is not None:
        try:
            payload["plex"] = float(p["plex"])
        except (TypeError, ValueError):
            raise ActionError("Invalid plex rating")
    if p.get("navidrome_stars") is not None:
        payload["navidrome_stars"] = _int(p, "navidrome_stars", 0, 5)
    return ["--resolve-ratings-conflict=" + json.dumps(payload)]


def _slot(p):
    s = str(p.get("slot") or "").upper()
    if s and s not in ("A", "B"):
        raise ActionError("Invalid slot")
    return ["--slot=" + s] if s else []


def _target(p):
    t = str(p.get("target") or "plex").lower()
    if t not in _TARGETS:
        raise ActionError("Invalid target")
    return t


def _generate(p):
    argv = ["--generate-playlist", "--prompt=" + _text(p, "prompt", 600),
            "--duration=" + str(_int(p, "duration", 5, 600, 45))]
    mode = str(p.get("mode") or "balanced").lower()
    if mode not in _MODES:
        raise ActionError("Invalid mode")
    argv += ["--mode=" + mode]
    if p.get("preset"):
        argv += ["--preset=" + _id(p, "preset")]
    if p.get("provider"):
        prov = str(p["provider"]).lower()
        if prov not in ("gemini", "openai", "anthropic", "local", "smart_local"):
            raise ActionError("Invalid provider")
        argv += ["--provider=" + prov]
    if p.get("sonic_bridge_mode"):
        b = str(p["sonic_bridge_mode"]).lower()
        if b not in _BRIDGES:
            raise ActionError("Invalid sonic_bridge_mode")
        argv += ["--sonic-bridge-mode=" + b]
    if p.get("routine_title"):
        argv += ["--routine-title=" + _text(p, "routine_title", 120)]
    if p.get("exclude_keys"):
        keys = p["exclude_keys"]
        if isinstance(keys, list):
            keys_str = ",".join(str(_int({"k": k}, "k", 1, 10**12)) for k in keys)
        elif isinstance(keys, str):
            keys_str = ",".join(str(int(k.strip())) for k in keys.split(",") if k.strip())
        else:
            raise ActionError("Invalid exclude_keys")
        argv += ["--exclude-keys=" + keys_str]
    for key, flag in (("reroll", "--reroll"), ("single", "--single"), ("compare", "--compare-dual")):
        if p.get(key):
            argv.append(flag)
    if p.get("include_warmup") is False:
        argv.append("--no-warmup")
    return argv


def _app_settings_update(p):
    values = p.get("values")
    if not isinstance(values, dict) or not values or len(values) > 24:
        raise ActionError("values must be an object of allowlisted settings")
    return ["--app-settings-set=" + json.dumps(values)]


def _hevy_curate(p):
    argv = ["--curate-hevy-routine=" + _id(p, "routine_id")]
    if p.get("reroll"):
        argv.append("--force-reroll")
    if p.get("trigger"):
        t = str(p.get("trigger")).strip().lower()
        if t in ("manual_curate", "reroll", "routine_update", "new_routine"):
            argv.append("--trigger=" + t)
    elif p.get("reroll"):
        argv.append("--trigger=reroll")
    else:
        argv.append("--trigger=manual_curate")
    if p.get("padding_pct") is not None:
        argv.append("--padding-pct=" + str(_int(p, "padding_pct", 0, 100)))
    if p.get("model"):
        argv.append("--model=" + _id(p, "model"))
    if p.get("sonic_bridge_mode"):
        b = str(p["sonic_bridge_mode"]).lower()
        if b not in _BRIDGES:
            raise ActionError("Invalid sonic_bridge_mode")
        argv.append("--sonic-bridge-mode=" + b)
    genre = _text(p, "genre", 120)
    if genre:
        argv.append("--genre=" + genre)
    return argv


def _genre_list(p, name):
    v = p.get(name)
    if not isinstance(v, list) or len(v) > 24:
        raise ActionError(f"{name} must be a list")
    out = []
    for g in v:
        g = str(g).strip()
        if not g or len(g) > 60 or "," in g or "\n" in g or "\r" in g:
            raise ActionError(f"Invalid genre in {name}")
        out.append(g)
    return ",".join(out)


def _fit_genres_set(p):
    argv = []
    if "selected" in p:
        argv.append("--set-fit-selected-genres=" + _genre_list(p, "selected"))
    if "excluded" in p:
        argv.append("--set-fit-excluded-genres=" + _genre_list(p, "excluded"))
    for key, flag in (("cooldown", "--set-fit-cooldown-recent-genres="), ("sticky", "--set-fit-sticky-routine-genres=")):
        if key in p:
            if not isinstance(p[key], bool):
                raise ActionError(f"{key} must be true or false")
            argv.append(flag + ("true" if p[key] else "false"))
    if not argv:
        raise ActionError("Nothing to change")
    return argv


def _daily_pulse(p):
    argv = ["--daily-pulse"]
    if p.get("stage_only", True):
        argv += ["--stage-only"]
    if p.get("duration"):
        argv += ["--duration=" + str(_int(p, "duration", 5, 600, 45))]
    if p.get("mode"):
        mode = str(p["mode"]).lower()
        if mode not in _MODES and mode not in ("strict", "deep_cuts", "chronological", "bpm_climb", "adventurous"):
            raise ActionError("Invalid mode")
        argv += ["--mode=" + mode]
    if p.get("provider"):
        prov = str(p["provider"]).lower()
        if prov not in ("gemini", "openai", "anthropic", "local", "smart_local"):
            raise ActionError("Invalid provider")
        argv += ["--provider=" + prov]
    if p.get("compare") or p.get("dual_compare"):
        argv += ["--dual-compare"]
    return argv


def _delete_archived(p):
    val = p.get("id") or p.get("ids") or ""
    if isinstance(val, list):
        ids = [_id({"id": x}, "id") for x in val]
        return ["--delete-archived-playlists=" + ",".join(ids)]
    text = str(val).strip()
    if text.lower() == "all":
        return ["--clear-archived-playlists"]
    ids = [_id({"id": x.strip()}, "id") for x in text.split(",") if x.strip()]
    if not ids:
        raise ActionError("Missing id")
    return ["--delete-archived-playlists=" + ",".join(ids)]


def _toggle(p):
    t = str(p.get("target") or "").lower()
    state = str(p.get("state") or "").lower()
    if t not in ("plex", "navidrome", "jellyfin") or state not in ("on", "off", "status"):
        raise ActionError("Invalid toggle")
    return [f"--toggle-push-{t}", state]


def _rate_pulse_mix(p):
    rating = str(p.get("rating") or "").strip().lower()
    if rating not in ("up", "ok", "down", "clear"): raise ActionError("Invalid mix rating")
    return ["--rate-pulse-mix=" + _id(p, "entry_id"), "--mix-rating=" + rating]

def _rate_archived_playlist(p):
    rating = str(p.get("rating") or "").strip().lower()
    if rating not in ("up", "ok", "down", "clear"): raise ActionError("Invalid mix rating")
    return ["--rate-archived-playlist=" + _id(p, "archive_id"), "--mix-rating=" + rating]

def _playback_control(p):
    cmd, backend = str(p.get("command") or "").strip().lower(), str(p.get("backend") or "").strip().lower()
    if cmd not in ("play", "pause", "toggle", "next", "previous", "volume", "seek_forward", "seek_backward", "seek_to"): raise ActionError("Invalid playback command")
    if backend not in ("sonos", "plex"): raise ActionError("Invalid playback backend")
    vol = ["--control-volume=" + str(_int(p, "volume", 0, 100))] if cmd == "volume" else []
    off = ["--control-offset-ms=" + str(_int(p, "offset_ms", 0, 86_400_000))] if cmd == "seek_to" else []
    return ["--playback-control=" + cmd, "--control-backend=" + backend, "--control-target=" + _id(p, "target")] + vol + off


def _rate_active_playlist(p):
    rating = str(p.get("rating") or "").strip().lower()
    if rating not in ("up", "ok", "down", "clear"):
        raise ActionError("Invalid mix rating")
    argv = ["--rate-active-playlist=" + _id(p, "playlist_id"), "--mix-rating=" + rating]
    raw_alts = p.get("alt_ids") or []
    alts = [str(s).strip() for s in (raw_alts.split(",") if isinstance(raw_alts, str) else raw_alts) if str(s).strip()][:4]
    if any(not _ID.match(a) for a in alts):
        raise ActionError("Invalid alt_ids")
    title = _text(p, "title", 200)
    return argv + (["--alt-ids=" + ",".join(alts)] if alts else []) + (["--playlist-title=" + title] if title else [])


def _rate(p):
    try:
        rating = float(p.get("rating"))
    except (TypeError, ValueError):
        raise ActionError("Invalid rating")
    if not 0 <= rating <= 10:
        raise ActionError("rating must be 0-10")
    return ["--rate-track", str(_int(p, "rating_key", 1, 10**15)), repr(abs(rating)), "--rating-scale=10"]


def _settings_json(p):
    values = p.get("values")
    if not isinstance(values, dict) or not values or len(values) > 50:
        raise ActionError("Nothing to change")
    text = json.dumps(values)
    if len(text) > 4000:
        raise ActionError("Too much data")
    return text


def _float(p, name, lo, hi, default):
    if p.get(name) in (None, ""):
        return default
    try:
        v = float(p[name])
    except (TypeError, ValueError):
        raise ActionError(f"Invalid {name}")
    if not lo <= v <= hi:
        raise ActionError(f"{name} must be {lo}-{hi}")
    return v


def _choice(p, name, options, default):
    v = str(p.get(name) or default).lower()
    if v not in options:
        raise ActionError(f"Invalid {name}")
    return v


def _song_path(p):
    argv = ["--generate-song-path", "--journey-style=" + _choice(p, "style", {"direct_blend", "genre_crossover", "shared_roots"}, "direct_blend"),
            "--journey-steps=" + str(_int(p, "steps", 3, 40, 10)), "--ancestry-dive=" + repr(abs(_float(p, "ancestry", 0.0, 0.95, 0.3)))]
    for field, flag in (("start_key", "--start-key"), ("end_key", "--end-key")):
        if p.get(field):
            argv += [f"{flag}={_int(p, field, 1, 10**15)}"]
    for field, flag in (("start_mood", "--start-mood"), ("end_mood", "--end-mood")):
        if p.get(field):
            argv += [f"{flag}={_text(p, field, 60)}"]
    if not any(a.startswith(("--start-key=", "--start-mood=")) for a in argv):
        raise ActionError("Choose a starting track or mood")
    return argv


def _sonic_depth(p):
    return ["--generate-sonic-depth", "--seed-key=" + str(_int(p, "seed_key", 1, 10**15)),
            "--depth-mode=" + _choice(p, "mode", {"classic_roots", "close_match", "deep_cuts"}, "close_match"),
            "--depth-limit=" + str(_int(p, "limit", 5, 60, 15)), "--radial-spread=" + repr(abs(_float(p, "spread", 0.0, 1.0, 0.5)))]


def _discover(p):
    argv = ["--discover-artists", "--unowned-count=" + str(_int(p, "unowned", 1, 40, 16)),
            "--dormant-count=" + str(_int(p, "dormant", 0, 20, 6))]
    if p.get("style_lens"):
        argv += ["--style-lens=" + _text(p, "style_lens", 60)]
    if p.get("lineage"):
        argv += ["--lineage-focus=" + _choice(p, "lineage", {"all", "roots", "contemporaries", "scions"}, "all")]
    if p.get("append"):
        argv.append("--append-discoveries")
    return argv


def _slim_taste(res):
    tp = res.get("taste_profile")
    if isinstance(tp, dict):
        for k in ("owned_artists_manifest", "owned_artists_tokens"):
            tp.pop(k, None)
        for k in ("active_artists_sample", "dormant_candidates_sample", "top_missing_neighbors"):
            if isinstance(tp.get(k), list):
                tp[k] = tp[k][:20]
    return res


def _set_staged_bridges(p):
    state = str(p.get("state") or p.get("bridges") or "").lower()
    if state not in ("on", "off"):
        raise ActionError("bridges must be on or off")
    return [f"--set-staged-bridges={state}"] + _slot(p)


def _slim_status(res):
    """Strips machine IDs, account names, client IDs, vault details and athlete identity from status payloads.
    Server base URLs and the weather place name are kept: clients are paired devices on the LAN (optionally TLS)."""
    if isinstance(res, dict):
        for k in (
            "navidrome_user", "jellyfin_user",
            "web_url", "machine_identifier", "home_users", "oura_client_id"
        ):
            res.pop(k, None)
        if isinstance(res.get("athlete_profile"), dict):
            ap = res["athlete_profile"]
            res["athlete_profile"] = {
                "configured": bool(ap.get("athlete_name") or ap.get("user_location")),
                "baseline_wake_time": ap.get("baseline_wake_time", "07:00"),
                "baseline_bedtime": ap.get("baseline_bedtime", "23:00"),
                "baseline_workout_time": ap.get("baseline_workout_time", "flexible"),
                "baseline_energy_vibe": ap.get("baseline_energy_vibe", "balanced"),
            }
        if isinstance(res.get("vault"), dict):
            v = res["vault"]
            res["vault"] = {
                "state": v.get("state", "locked"),
                "is_unlocked": v.get("state") == "unlocked",
                "has_backup": bool(v.get("has_backup")),
                "configured_keys_count": len(v.get("configured_key_names") or []),
            }
    return res


def _annotate_kind(res):
    """Adds the registry kind (continuous / daily / managed) to each listed playlist for the UI chip."""
    return res  # kind is now added by --list-playlists itself (Plex and Navidrome)


SLIM = {"taste_profile": _slim_taste, "playlists": _annotate_kind, "status": _slim_status}


def slim(name, result):
    return SLIM[name](result) if name in SLIM else result


# name -> (kind, builder, timeout_seconds)
ACTIONS = {
    "status":           ("read",  lambda p: ["--status"], 60),
    "pending":          ("read",  lambda p: ["--pending-playlist"], 30),
    "playlists":        ("read",  lambda p: ["--list-playlists"], 60),
    "archived":         ("read",  lambda p: ["--list-archived-playlists"], 30),
    "playlist_tracks":  ("read",  lambda p: ["--playlist-tracks=" + _id(p, "id")] + (["--playlist-title=" + _text(p, "title", 200)] if p.get("title") else []), 60),
    "pulse_history":    ("read",  lambda p: ["--daily-pulse-history"], 30),
    "rate_pulse_mix":   ("write", _rate_pulse_mix, 30),
    "rate_archived_playlist": ("write", _rate_archived_playlist, 30),
    "rate_active_playlist": ("write", _rate_active_playlist, 30),
    "mix_ratings_summary": ("read", lambda p: ["--mix-ratings-summary"], 30),
    "reset_mix_ratings": ("write", lambda p: ["--clear-mix-ratings"], 30),
    "ai_usage":         ("read",  lambda p: ["--ai-usage"], 30),
    "search_tracks":    ("read",  lambda p: ["--search-library-tracks", "--query=" + _text(p, "query", 120, True)], 30),

    "app_settings":     ("read",  lambda p: ["--app-settings-get"], 30),
    "app_settings_update": ("write", _app_settings_update, 30),
    "models_catalog":   ("read",  lambda p: ["--list-models"] + (["--refresh-models"] if p.get("refresh") else []), 30),
    "benchmark_model":  ("write", lambda p: ["--benchmark-model=" + _id(p, "model")], 360),
    "benchmark_local_library": ("job", lambda p: ["--benchmark-local-library"] + (["--only-untested"] if p.get("only_untested") else []), 1800),
    "set_staged_bridges": ("write", _set_staged_bridges, 30),
    "clear_daily_pulse_history": ("write", lambda p: ["--clear-daily-pulse-history"], 30),
    "theme_pref":       ("read",  lambda p: ["--theme-pref"], 30),
    "genre_picks":      ("read",  lambda p: ["--genre-picks", "--picks-count=" + str(_int(p, "count", 4, 8, 7))] + (["--picks-refresh"] if p.get("refresh") else []), 60),
    "picks_publish":    ("write", lambda p: ["--picks-publish=" + _text(p, "genre", 60, True),
                                             "--picks-target=" + _target_one(p)], 120),
    "artist_mix":       ("write", lambda p: ["--artist-mix=" + _text(p, "artist", 200, True),
                                             "--artist-mix-minutes=" + str(_int(p, "minutes", 10, 240, 60))]
                                            + (["--artist-mix-album=" + _text(p, "album", 300)] if p.get("album") else []), 60),
    "artist_links":     ("read",  lambda p: ["--artist-links=" + _text(p, "name", 200, True)], 30),
    "picks_status":     ("read",  lambda p: ["--picks-status"], 60),
    "picks_publish_today": ("write", lambda p: ["--picks-publish-today"] + (["--picks-target=" + _target_one(p)] if p.get("target") else []), 120),
    "picks_refresh_pushed": ("write", lambda p: ["--picks-refresh-pushed"] + (["--picks-target=" + _target_one(p)] if p.get("target") else []), 120),
    "picks_remove":     ("write", lambda p: ["--picks-remove", "--picks-target=" + _target_one(p)] + (["--picks-genre=" + _text(p, "genre", 60)] if p.get("genre") else []), 120),
    "personal_mixes":   ("read",  lambda p: ["--personal-mixes", "--personal-mix-offset=" + str(_int(p, "offset", 0, 50, 0))], 60),
    "personal_mix_status": ("read", lambda p: ["--personal-mix-status"], 60),
    "personal_mix_publish": ("write", lambda p: ["--personal-mix-publish=" + _id(p, "mix_id")]
                                              + (["--personal-mix-target=" + _target_one(p)] if p.get("target") else []), 120),
    "personal_mix_publish_enabled": ("write", lambda p: ["--personal-mix-publish-enabled"]
                                                      + (["--personal-mix-target=" + _target_one(p)] if p.get("target") else []), 120),
    "personal_mix_refresh_pushed": ("write", lambda p: ["--personal-mix-refresh-pushed"]
                                                     + (["--personal-mix-target=" + _target_one(p)] if p.get("target") else []), 120),
    "personal_mix_remove": ("write", lambda p: ["--personal-mix-remove=" + _id(p, "mix_id"), "--personal-mix-target=" + _target_one(p)], 120),
    "picks_prefs":      ("write", lambda p: ["--picks-prefs-set=" + json.dumps({
        **{k: [_text({"v": g}, "v", 60) for g in (p.get(k) or [])][:20] for k in ("pinned", "hidden") if isinstance(p.get(k), list)},
        **({"next_continuous_genre": (_text(p, "next_continuous_genre", 60) or None)} if "next_continuous_genre" in p else {}),
        **({"next_continuous_keys": [_text({"v": k}, "v", 60) for k in (p.get("next_continuous_keys") or []) if str(k).strip()][:150]} if isinstance(p.get("next_continuous_keys"), list) else {}),
    })], 30),
    "move_track":       ("write", lambda p: ["--stage-move=" + str(_int(p, "rating_key", 1, 10**15)),
                                             "--to=" + str(_int(p, "to", 0, 500))] + _slot(p), 30),
    "add_track":        ("write", lambda p: ["--stage-add=" + str(_int(p, "rating_key", 1, 10**15))]
                                            + (["--to=" + str(_int(p, "to", 0, 500))] if p.get("to") not in (None, "") else []) + _slot(p), 30),
    "shootout_history": ("read",  lambda p: ["--shootout-history"], 30),
    "queue_show":       ("read",  lambda p: ["--queue-show=" + _id(p, "id")], 30),
    "queue":            ("read",  lambda p: ["--queue-list"], 30),
    "queue_park":       ("write", lambda p: ["--queue-park"], 30),
    "queue_activate":   ("write", lambda p: ["--queue-activate=" + _id(p, "id")], 30),
    "queue_discard":    ("write", lambda p: ["--queue-discard=" + _id(p, "id")], 30),
    "clear_pending":    ("write", lambda p: ["--clear-pending"], 30),
    "swap_pending":     ("write", lambda p: ["--swap-pending"], 30),
    "remove_track":     ("write", lambda p: ["--remove-staged-track=" + str(_int(p, "rating_key", 1, 10**15))] + _slot(p), 60),
    "swap_track":       ("write", lambda p: ["--swap-staged-track=" + str(_int(p, "rating_key", 1, 10**15))] + _slot(p), 120),
    "rate_track":       ("write", _rate, 60),
    "now_playing":      ("read",  lambda p: ["--now-playing"], 20),
    "playback_control": ("write", _playback_control, 15),
    "toggle_push":      ("write", _toggle, 30),
    "delete_playlist":  ("write", lambda p: ["--delete-playlist=" + _id(p, "id")]
                                            + (["--playlist-title=" + _text(p, "title", 200)] if str(p.get("title") or "").strip() else []), 120),

    "wishlist":         ("read",  lambda p: ["--wishlist"], 30),
    "last_discoveries": ("read",  lambda p: ["--last-discoveries"], 30),
    "taste_profile":    ("read",  lambda p: ["--taste-profile"], 120),
    "fit_genres":       ("read",  lambda p: ["--get-fit-genre-settings"], 30),
    "fit_genres_set":   ("write", _fit_genres_set, 30),
    "fit_routine_clear": ("write", lambda p: ["--clear-fit-routine-genre=" + _id(p, "routine_id")], 30),
    "fit_routine_suggestions": ("read", lambda p: ["--get-fit-routine-suggestions=" + _id(p, "routine_id")], 60),
    "hevy_routines":    ("read",  lambda p: ["--list-hevy-routines"], 60),
    "wishlist_add":     ("write", lambda p: ["--wishlist-add=" + json.dumps({"artist_name": _text(p, "artist_name", 120, True)})], 30),
    "wishlist_remove":  ("write", lambda p: ["--wishlist-remove=" + _text(p, "artist_name", 120, True)], 30),
    "wishlist_dismiss": ("write", lambda p: ["--wishlist-dismiss=" + _text(p, "artist_name", 120, True)], 30),
    "wishlist_clear_acquired": ("write", lambda p: ["--wishlist-clear-acquired"], 30),
    "ratings_resolve_conflict": ("write", _resolve_ratings_conflict, 60),

    "song_path":        ("job",   _song_path, 900),
    "sonic_depth":      ("job",   _sonic_depth, 900),
    "discover":         ("job",   _discover, 900),
    "hevy_curate":      ("job",   _hevy_curate, 900),
    "hevy_sync":        ("job",   lambda p: ["--sync-hevy-playlists"], 900),
    "library_sync":     ("job",   lambda p: ["--sync-library"] + (["--force-full-sync"] if p.get("full") else []), 3600),
    "navidrome_sync":   ("job",   lambda p: ["--sync-navidrome"] + (["--force-full-sync"] if p.get("full") else []), 3600),
    "ratings_sync":     ("job",   lambda p: ["--sync-ratings"] + (["--dry-run"] if p.get("dry_run") else []), 900),
    "generate":         ("job",   _generate, 900),
    "push":             ("job",   lambda p: [_TARGETS[_target(p)]], 600),
    "daily_pulse":      ("job",   _daily_pulse, 900),
    "daily_pulse_check":("write", lambda p: ["--daily-pulse-check"] + (["--force-retry"] if p.get("force_retry") else []), 60),
    "skip_next_shift":  ("write", lambda p: ["--skip-next-shift"] + (["--dry-run"] if p.get("dry_run") else []), 30),
    "delete_archived":  ("write", _delete_archived, 30),
    "bridge_compare":   ("read",  lambda p: ["--bridge-compare"], 30),
    "wishlist_export":  ("read",  lambda p: ["--wishlist-export"], 30),
    "jellyfin_sync":    ("job",   lambda p: ["--sync-jellyfin"] + (["--force-full-sync"] if p.get("full") else []), 3600),
    "oura_sync":        ("job",   lambda p: ["--sync-oura"], 300),
    "whoop_sync":       ("job",   lambda p: ["--sync-whoop"], 300),
    "artist_graph_sync":("job",   lambda p: ["--sync-artist-graph"], 1800),
    "repush_archived":  ("job",   lambda p: ["--repush-archived-playlist=" + _id(p, "id")] + (["--title-override=" + _text(p, "title", 120)] if p.get("title") else []), 600),
}
ACTIONS.update({**build_local_llm_actions(_text, _int), **build_location_actions(_text, ActionError)})
def build(name, params):
    if name not in ACTIONS:
        raise ActionError("Unknown action")
    kind, builder, timeout = ACTIONS[name]
    return kind, builder(params or {}), timeout
