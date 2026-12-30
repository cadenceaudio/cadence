"""CLI entry points for remote web control (kept out of cli_actions.py)."""
import argparse
import sys
import json
import os

import config
import listenbrainz_fallback
import scrobble_health
from web import access_log, companion_cli, settings, tls
from web.theme_pref import _resolve_theme_dict, _theme_pref

FLAGS = ("web_server", "web_info", "web_rotate_key", "web_set", "web_access_log", "web_clear_log",
         "queue_list", "queue_park", "queue_activate", "queue_discard",
         "web_pair_code", "web_devices", "web_revoke_device", "web_revoke_all", "web_set_device_edit",
         "app_settings_get", "app_settings_set", "stage_move", "stage_add", "web_alerts", "queue_show", "registry_backfill",
         "web_tls_status", "web_tls_regenerate", "theme_pref", "genre_picks", "picks_prefs_set", "picks_publish", "picks_publish_today", "picks_refresh_pushed", "picks_status", "picks_remove",
         "personal_mixes", "personal_mix_publish", "personal_mix_publish_enabled", "personal_mix_refresh_pushed", "personal_mix_status", "personal_mix_remove",
         "artist_links", "artist_mix")


def _parser():
    parser = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    parser.add_argument("--web-server", action="store_true", help="Run the remote web control server (foreground)")
    parser.add_argument("--web-port", type=int, help="Override the remote web port for this run")
    parser.add_argument("--web-info", action="store_true", help="Show remote web settings, URL and key (JSON)")
    parser.add_argument("--web-rotate-key", action="store_true", help="Generate a new pairing key (signs out all browsers)")
    parser.add_argument("--web-set", help="JSON object of remote web settings to change")
    parser.add_argument("--web-access-log", action="store_true", help="Connection history (JSON)")
    parser.add_argument("--web-clear-log", action="store_true", help="Clear connection history")
    parser.add_argument("--web-pair-code", action="store_true", help="Create a one-time pairing code (5 minutes)")
    parser.add_argument("--web-devices", action="store_true", help="List paired devices")
    parser.add_argument("--web-revoke-device", help="Revoke one paired device by id")
    parser.add_argument("--web-revoke-all", action="store_true", help="Revoke every paired device")
    parser.add_argument("--web-set-device-edit", metavar="DEVICE_ID", help="Grant or remove Edit for one paired device (use with --can-edit)")
    parser.add_argument("--can-edit", choices=["true", "false", "1", "0"], default="false", help="Edit permission for --web-set-device-edit")
    parser.add_argument("--web-tls-status", action="store_true", help="HTTPS state: enabled, cert fingerprint and expiry (JSON)")
    parser.add_argument("--web-tls-regenerate", action="store_true", help="Create a new self-signed certificate (browsers warn again once)")
    parser.add_argument("--app-settings-get", action="store_true", help="Daily Cadence/publishing settings (allowlisted)")
    parser.add_argument("--app-settings-set", help="JSON patch of allowlisted Daily Cadence/publishing settings")
    parser.add_argument("--stage-move", metavar="RATING_KEY", help="Move a staged track (use with --to and --slot)")
    parser.add_argument("--stage-add", metavar="RATING_KEY", help="Add a library track to the staged playlist (use with --to and --slot)")
    parser.add_argument("--to", type=int, help="0-based position for --stage-move / --stage-add")
    parser.add_argument("--slot", choices=["A", "B"], help="Candidate slot for staged edits")
    parser.add_argument("--web-alerts", action="store_true", help="Recent security/job alerts (JSON); optional --alerts-since TS")
    parser.add_argument("--alerts-since", type=float, default=0.0)
    parser.add_argument("--queue-show", help="Contents of one queued playlist")
    parser.add_argument("--playlist-registry-backfill", dest="registry_backfill", action="store_true",
                        help="Register existing playlists by ID and kind (use with --dry-run to preview)")
    parser.add_argument("--dry-run", action="store_true", help="Preview only (registry backfill)")
    parser.add_argument("--queue-list", action="store_true", help="List playlists set aside in the staged queue")
    parser.add_argument("--queue-park", action="store_true", help="Set the staged playlist aside in the queue")
    parser.add_argument("--queue-activate", help="Make a queued playlist the staged one (current one is set aside)")
    parser.add_argument("--queue-discard", help="Delete a queued playlist")
    parser.add_argument("--theme-pref", action="store_true", help="Active theme tokens and clock format preference")
    parser.add_argument("--genre-picks", action="store_true", help="Cadence Picks: a few genres for right now, with tracks (JSON)")
    parser.add_argument("--picks-count", type=int, default=7, help="How many Cadence Picks (4-8)")
    parser.add_argument("--picks-refresh", action="store_true", help="Rotate to fresh Cadence Picks and reshuffle tracks")
    parser.add_argument("--picks-publish", metavar="GENRE", help="Send one Cadence Pick to a server as the single [Cadence] - Picks playlist")
    parser.add_argument("--picks-publish-today", action="store_true", help="Send today's #1 Cadence Pick to every active server (or just --picks-target)")
    parser.add_argument("--picks-refresh-pushed", action="store_true", help="Refresh existing pushed Cadence Picks playlists in place")
    parser.add_argument("--picks-status", action="store_true", help="Where a Cadence Picks playlist already exists (JSON)")
    parser.add_argument("--picks-remove", action="store_true", help="Delete the Cadence Picks playlist from --picks-target")
    parser.add_argument("--picks-genre", metavar="GENRE", help="Optional genre filter for --picks-remove")
    parser.add_argument("--personal-mixes", action="store_true", help="Build Personal Mixes previews (Rediscover, Daily Mix, On Repeat, Fresh Arrivals)")
    parser.add_argument("--personal-mix-offset", type=int, default=0, help="Weekly anchor rotation offset for Daily Mix preview")
    parser.add_argument("--personal-mix-publish", metavar="MIX_ID", help="Publish one Personal Mix to --personal-mix-target or all active servers")
    parser.add_argument("--personal-mix-publish-enabled", action="store_true", help="Publish all auto-publish enabled Personal Mixes")
    parser.add_argument("--personal-mix-refresh-pushed", action="store_true", help="Refresh existing pushed Personal Mixes in place")
    parser.add_argument("--personal-mix-status", action="store_true", help="Where Personal Mixes exist on active servers (JSON)")
    parser.add_argument("--personal-mix-remove", metavar="MIX_ID", help="Delete one Personal Mix from --personal-mix-target")
    parser.add_argument("--personal-mix-target", choices=["plex", "navidrome", "jellyfin"], default="plex")
    parser.add_argument("--artist-mix", metavar="NAME", help="Stage a mix of one artist's library tracks (no AI)")
    parser.add_argument("--artist-mix-album", help="Album to open the artist mix with")
    parser.add_argument("--artist-mix-minutes", type=int, default=60, help="Target length of the artist mix (minutes)")
    parser.add_argument("--artist-links", metavar="NAME", help="Library page links for an artist (Plex/Navidrome) as JSON")
    parser.add_argument("--picks-target", choices=["plex", "navidrome", "jellyfin"], default="plex")
    parser.add_argument("--picks-prefs-set", help="JSON {pinned:[genre], hidden:[genre]} for Cadence Picks")
    return parser


def _has_flag(flag):
    return any(a == flag or a.startswith(flag + "=") for a in sys.argv[1:])


def _picks(args):
    if args.artist_mix:
        from dj import artist_mix
        return artist_mix.build_artist_mix(args.artist_mix, args.artist_mix_album, args.artist_mix_minutes)
    if args.artist_links:
        import artist_links
        return artist_links.artist_links(args.artist_links)
    import genre_picks
    if args.picks_status or args.picks_remove:
        import picks_publish
        return picks_publish.picks_status() if args.picks_status else picks_publish.remove_picks(args.picks_target, genre=args.picks_genre)
    if args.picks_publish:
        import picks_publish
        return picks_publish.publish_pick(args.picks_publish, args.picks_target)
    if args.picks_publish_today:
        import picks_publish
        explicit_target = _has_flag("--picks-target")
        return picks_publish.publish_today(targets=[args.picks_target] if explicit_target else None)
    if args.picks_refresh_pushed:
        import picks_publish
        explicit_target = _has_flag("--picks-target")
        return picks_publish.refresh_pushed_picks(
            targets=[args.picks_target] if explicit_target else None,
            genre=args.picks_genre,
        )
    if args.personal_mixes:
        from mixes import builders
        return builders.build_all_mixes(daily_mix_offset=args.personal_mix_offset)
    if args.personal_mix_status:
        from mixes import publish as mixes_publish
        return mixes_publish.mixes_status()
    if args.personal_mix_remove:
        from mixes import publish as mixes_publish
        return mixes_publish.remove_mix(args.personal_mix_remove, args.personal_mix_target)
    if args.personal_mix_publish:
        from mixes import publish as mixes_publish
        explicit_target = _has_flag("--personal-mix-target")
        return mixes_publish.publish_mix(args.personal_mix_publish, server=args.personal_mix_target if explicit_target else None)
    if args.personal_mix_publish_enabled:
        from mixes import publish as mixes_publish
        explicit_target = _has_flag("--personal-mix-target")
        return mixes_publish.publish_enabled(targets=[args.personal_mix_target] if explicit_target else None)
    if args.personal_mix_refresh_pushed:
        from mixes import publish as mixes_publish
        explicit_target = _has_flag("--personal-mix-target")
        return mixes_publish.refresh_pushed_mixes(targets=[args.personal_mix_target] if explicit_target else None)
    if args.picks_prefs_set:
        try:
            patch = json.loads(args.picks_prefs_set)
        except ValueError:
            return {"success": False, "error": "Invalid JSON"}
        state = genre_picks.load_state()
        for key in ("pinned", "hidden"):
            if isinstance(patch.get(key), list):
                state[key] = [str(g)[:60] for g in patch[key] if str(g).strip()][:20]
        genre_picks.save_state(state)
        if "next_continuous_genre" in patch:
            keys = patch.get("next_continuous_keys") if isinstance(patch.get("next_continuous_keys"), list) else None
            genre_picks.set_next_continuous_seed(patch.get("next_continuous_genre"), rating_keys=keys)
        seed = genre_picks.peek_next_continuous_seed()
        return {
            "success": True,
            "pinned": state.get("pinned", []),
            "hidden": state.get("hidden", []),
            "next_continuous_genre": seed["genre"] if seed else None,
        }
    out = genre_picks.build_picks(count=args.picks_count, refresh=bool(getattr(args, "picks_refresh", False)))
    state = genre_picks.load_state()
    seed = genre_picks.peek_next_continuous_seed()
    out.update({
        "pinned": state.get("pinned", []),
        "hidden": state.get("hidden", []),
        "next_continuous_genre": seed["genre"] if seed else None,
    })
    return out


def _queue(args):
    from state import staging_queue as q
    try:
        if args.queue_park:
            return {"success": True, "parked": q.park()}
        if args.queue_show:
            data = q.show(args.queue_show)
            return {"success": data is not None, "playlist": data, **({} if data else {"error": "Not found"})}
        if args.queue_activate:
            qid = q.activate(args.queue_activate)
            return {"success": bool(qid), "activated": qid, **({} if qid else {"error": "Not found"})}
        if args.queue_discard:
            return {"success": q.discard(args.queue_discard)}
    except ValueError as exc:
        return {"success": False, "error": str(exc)}
    return {"success": True, "queue": q.list_queue()}


def run(argv, emit):
    """Entry from cli_actions.py: returns True when a --web-* or companion flag was handled."""
    if companion_cli.run(argv, emit):
        return True
    args, _ = _parser().parse_known_args(argv)
    if not wants(args):
        return False
    out = handle(args)
    if out:
        emit(out)
    return True


def wants(args):
    return any(getattr(args, f, None) for f in FLAGS)


def _info():
    s = settings.load()
    if not s["key"]:
        settings.ensure_key()
        s = settings.load()
    primary = settings.custom_public_url(s) or f"{settings.url_scheme(s)}://{settings.lan_ip()}:{s['port']}/"
    return {"success": True, "settings": s, "url": primary,
            "pair_url": settings.connection_url(), "icloud_path": settings.icloud_dir() + "/remote.json"}


def _devices(args):
    from web import devices
    if args.web_pair_code:
        c = devices.create_code()
        addrs = settings.connection_addresses()
        plain = c["code"].replace("-", "")
        links = {k: f"{v}#code={plain}" for k, v in addrs.items() if v and k != "tailscale_name"}
        return {"success": True, **c, "pair_urls": links}
    if args.web_revoke_device:
        return {"success": devices.revoke(args.web_revoke_device)}
    if args.web_set_device_edit:
        can_edit = str(args.can_edit).lower() in ("true", "1")
        return {"success": devices.set_device_edit(args.web_set_device_edit, can_edit),
                "device_id": args.web_set_device_edit, "can_edit": can_edit}
    if args.web_revoke_all:
        devices.revoke_all()
        return {"success": True}
    return {"success": True, "devices": devices.list_devices()}


def _app_settings(args):
    from web import app_settings
    changed = []
    if args.app_settings_set:
        try:
            changed = app_settings.apply(json.loads(args.app_settings_set))
        except (ValueError, app_settings.SettingError) as exc:
            return {"success": False, "error": str(exc)}
    return {"success": True, "settings": app_settings.get_all(), "spec": app_settings.get_spec(), "changed": changed}


def _stage_edit(args):
    from state import staged_edit
    try:
        if args.stage_move:
            env = staged_edit.move_track(int(args.stage_move), args.to if args.to is not None else 0, args.slot)
        else:
            env = staged_edit.add_track(int(args.stage_add), args.to, args.slot)
        return {"success": True, "playlist": env.to_wire_dict()}
    except (ValueError, OSError) as exc:  # EditError is a ValueError
        return {"success": False, "error": str(exc)}


def _registry_backfill(args):
    import json as _json
    import config
    import navidrome_client
    import plex_client
    from core import playlist_classes, playlist_registry
    known = {}
    try:
        with open(os.path.join(config.APP_SUPPORT_STATE_DIR, "daily_pulse_history.json"), "r", encoding="utf-8") as f:
            for e in _json.load(f):
                k = playlist_classes.classify(e.get("title", ""))
                if e.get("playlist_id") and k:
                    known[f"plex:{e['playlist_id']}"] = (k, "daily_pulse")
    except (OSError, ValueError):
        pass
    try:
        with open(os.path.join(config.APP_SUPPORT_STATE_DIR, "hevy_routine_playlists.json"), "r", encoding="utf-8") as f:
            for e in _json.load(f).values():
                if isinstance(e, dict) and e.get("plex_rating_key"):
                    known[f"plex:{e['plex_rating_key']}"] = ("managed", "hevy")
    except (OSError, ValueError, AttributeError):
        pass
    servers = {}
    px = plex_client.get_ai_playlists()
    servers["plex"] = px.get("playlists", []) if px.get("success") else []
    nv = navidrome_client.get_navidrome_playlists()
    servers["navidrome"] = nv.get("playlists", []) if nv.get("success") else []
    return {"success": True, "dry_run": bool(args.dry_run), **playlist_registry.backfill(servers, known, dry_run=args.dry_run)}


def _tls(args):
    if args.web_tls_regenerate:
        try:
            tls.ensure_cert(force=True)
        except tls.TlsError as exc:
            return {"success": False, "error": str(exc), **tls.status()}
        if settings.load()["icloud_mirror"]:
            settings.write_icloud_pointer()
    return {"success": True, **tls.status()}


def handle(args):
    if (args.artist_mix or args.artist_links or args.genre_picks or args.picks_prefs_set
            or args.picks_publish or args.picks_publish_today or args.picks_refresh_pushed
            or args.picks_status or args.picks_remove or args.personal_mixes
            or args.personal_mix_publish or args.personal_mix_publish_enabled
            or args.personal_mix_refresh_pushed
            or args.personal_mix_status or args.personal_mix_remove):
        return _picks(args)
    if args.theme_pref:
        return _theme_pref()
    if args.registry_backfill:
        return _registry_backfill(args)
    if args.web_tls_status or args.web_tls_regenerate:
        return _tls(args)
    if args.web_alerts:
        from web import alerts
        return {"success": True, "alerts": alerts.read(args.alerts_since), "kinds": alerts.KINDS,
                "muted": settings.load().get("muted_alerts", []),
                "scrobble_health": scrobble_health.current_status(),
                "listenbrainz_provenance": listenbrainz_fallback.get_provenance()}
    if args.stage_move or args.stage_add:
        return _stage_edit(args)
    if args.app_settings_get or args.app_settings_set:
        return _app_settings(args)
    if args.web_pair_code or args.web_devices or args.web_revoke_device or args.web_revoke_all or args.web_set_device_edit:
        return _devices(args)
    if args.queue_list or args.queue_park or args.queue_activate or args.queue_discard or args.queue_show:
        return _queue(args)
    if args.web_server:
        from web import server
        server.run(args.web_port)
        return {}
    if args.web_rotate_key:
        new, err = settings.rotate_key_safely()
        if not new:
            return {**_info(), "success": False, "error": "Key not changed: could not save it to iCloud Drive (" + err + ")."}
        from web import alerts, devices
        devices.revoke_all()
        alerts.add("key_rotated", "The pairing key was changed; paired devices were signed out")
        return {**_info(), **settings.sync_icloud()}
    if args.web_set:
        try:
            patch = json.loads(args.web_set)
        except ValueError:
            return {"success": False, "error": "Invalid JSON"}
        s = settings.load()
        old_tls = bool(s.get("tls"))
        fqdn_changed = "public_fqdn" in patch and str(patch.get("public_fqdn") or "").strip() != str(s.get("public_fqdn") or "").strip()
        host_name_changed = "host_name" in patch and str(patch.get("host_name") or "").strip() != str(s.get("host_name") or "").strip()
        identity_changed = fqdn_changed or host_name_changed
        for k, v in patch.items():
            if k in settings.DEFAULTS and k != "key":
                if k == "muted_alerts":
                    from web import alerts
                    v = [x for x in v if x in alerts.KINDS] if isinstance(v, list) else []
                s[k] = v
        settings.save(s)
        if patch.get("tls") is True or (identity_changed and s.get("tls")):
            try:
                tls.ensure_cert(force=identity_changed)
            except tls.TlsError as exc:
                s["tls"] = old_tls
                settings.save(s)
                return {**_info(), "success": False, "error": f"HTTPS not enabled: {exc}"}
        if s["icloud_mirror"]:
            settings.write_icloud_pointer()
        return _info()
    if args.web_access_log:
        rows = access_log.read(500)
        return {"success": True, "entries": rows, "devices": access_log.devices()}
    if args.web_clear_log:
        access_log.clear()
        return {"success": True}
    res = _info()
    if res["settings"]["icloud_mirror"]:
        settings.write_icloud_pointer()
    return res
