"""Newer CLI flags kept out of cli_actions.py (file-size ratchet): registration and dispatch."""
import config
from commands import cli_bpm, cli_jellyfin, cli_local_llm, cli_navidrome, cli_playlists, cli_playlisty, cli_plex_ai, cli_pulse_oura_hevy, cli_push, cli_remote_helpers, cli_settings, cli_staging
cli_equilibrium = None
try:
    from commands import cli_equilibrium
except ImportError:
    pass
from commands.cli_common import emit_json
from core import playlist_title_migration
from dj import active_playlist_ratings
from dj.icloud_playlist_retention import (
    get_icloud_playlists_max_age_days,
    get_icloud_playlists_max_count,
    get_icloud_playlists_scope,
    prune_icloud_playlists,
)
import playback_control


def add_extra_args(parser):
    parser.add_argument("--skip-next-shift", action="store_true", help="Skip the next scheduled Daily Cadence shift today (with --dry-run: only report it)")
    parser.add_argument("--bridge-compare", action="store_true", help="Read-only: compare Similar Tracks and AudioMuse Song Path bridges for the staged (or newest archived) playlist")
    parser.add_argument("--test-jellyfin", action="store_true", help="Test the Jellyfin server connection, API key and user")
    parser.add_argument("--jellyfin-url", help="Jellyfin server URL (saved when used with --test-jellyfin)")
    parser.add_argument("--jellyfin-api-key", help="Jellyfin API key (saved when used with --test-jellyfin)")
    parser.add_argument("--jellyfin-user", help="Jellyfin user to act as (saved when used with --test-jellyfin)")
    parser.add_argument("--sync-jellyfin", action="store_true", help="Sync the Jellyfin library into its local cache (works when Jellyfin is not the main server; add --force-full-sync for a full re-sync)")
    parser.add_argument("--sync-navidrome", action="store_true", help="Sync the Navidrome library into its local cache (works when Navidrome is not the main server; add --force-full-sync for a full re-sync)")
    parser.add_argument("--sync-plex", action="store_true", help="Sync the Plex library into its local cache (works when Plex is not the main server; add --force-full-sync for a full re-sync)")
    parser.add_argument("--toggle-push-jellyfin", choices=["on", "off", "status"], help="Enable or disable publishing playlists to Jellyfin")
    parser.add_argument("--push-jellyfin", action="store_true", help="Push staged playlist directly to Jellyfin")
    parser.add_argument("--benchmark-model", type=str, default=None, metavar="MODEL_ID", help="Run a stage-only 60m benchmark on a single LLM model and cache its verdict")
    parser.add_argument("--benchmark-local-library", action="store_true", help="Sequentially load, benchmark, and unload all downloaded LM Studio models, then restore originals")
    parser.add_argument("--only-untested", action="store_true", help="When used with --benchmark-local-library, skip models already benchmarked")
    parser.add_argument("--install-playlisty-shortcuts", action="store_true", help="Build and sign the Playlisty Shortcuts")
    parser.add_argument("--playlisty-mode", choices=["plif_preview", "shortcut_background", "icloud_inbox"], help="Override handoff mode for Playlisty send")
    parser.add_argument("--toggle-playlisty", choices=["on", "off", "status"], help="Enable or disable Playlisty integration")
    parser.add_argument("--set-playlisty-mode", choices=["plif_preview", "shortcut_background", "icloud_inbox"], help="Set default Playlisty handoff mode")
    parser.add_argument("--set-playlisty-shortcut", metavar="NAME", help="Set the Playlisty shortcut name")
    parser.add_argument("--toggle-auto-export-icloud", choices=["on", "off", "status"], help="Toggle auto-exporting published mixes to shared iCloud inbox")
    parser.add_argument("--set-icloud-playlist-retention", action="store_true", help="Update iCloud Drive playlist auto-export scope and retention limits")
    parser.add_argument("--icloud-scope", choices=["all", "daily_and_ai", "continuous_only"], default=None, help="Auto-export scope for iCloud Drive/Cadence/Playlists")
    parser.add_argument("--icloud-max-count", type=int, default=None, help="Maximum playlists to keep per iCloud Playlists folder (0 = unlimited)")
    parser.add_argument("--icloud-max-age-days", type=int, default=None, help="Maximum age in days for iCloud Playlists files (0 = unlimited)")
    parser.add_argument("--prune-icloud-playlists", action="store_true", help="Prune old/excess playlist files in iCloud Drive/Cadence/Playlists (use with --dry-run to preview)")
    parser.add_argument("--process-playlisty-inbox", action="store_true", help="Process pending mixes in iCloud Drive/Cadence/Playlists/inbox/ via Playlisty")
    parser.add_argument("--generate-song-path", action="store_true", help="Generate a harmonic Song Path or Shared Roots Journey")
    parser.add_argument("--generate-sonic-depth", action="store_true", help="Generate a Sonic Depth mix (Classic Roots, Close Match, Deep Cuts)")
    parser.add_argument("--search-library-tracks", action="store_true", help="Search library tracks for instant autocomplete")
    parser.add_argument("--start-key", type=int, default=None, help="Start track rating key for Song Path")
    parser.add_argument("--end-key", type=int, default=None, help="End track rating key for Song Path")
    parser.add_argument("--start-mood", type=str, default=None, help="Start mood for Song Path")
    parser.add_argument("--end-mood", type=str, default=None, help="End mood for Song Path")
    parser.add_argument("--journey-style", type=str, default="direct_blend", choices=["direct_blend", "genre_crossover", "shared_roots"], help="Transition style for Song Path")
    parser.add_argument("--journey-steps", type=int, default=10, help="Number of steps in Song Path Journey")
    parser.add_argument("--ancestry-dive", type=float, default=0.3, help="Roots depth / ancestry dive (0.0 to 0.95)")
    parser.add_argument("--seed-key", type=int, default=None, help="Seed track rating key for Sonic Depth mix")
    parser.add_argument("--depth-mode", type=str, default="close_match", choices=["classic_roots", "close_match", "deep_cuts"], help="Depth exploration mode")
    parser.add_argument("--depth-limit", type=int, default=15, help="Number of tracks for Sonic Depth mix")
    parser.add_argument("--radial-spread", type=float, default=0.5, help="Radial exploration spread (0.0 to 1.0)")
    parser.add_argument("--query", type=str, default="", help="Query string for library track search")
    parser.add_argument("--set-retention-days", type=int, help="Set rolling daily playlist retention keep count in days")
    parser.add_argument("--set-ai-playlist-retention", type=int, help="Set rolling non-daily AI playlist retention limit (default: 20, 0 = unlimited)")
    parser.add_argument("--prune-ai-playlists", action="store_true", help="Execute rolling retention pruning for non-daily [Cadence AI] & [Cadence Fit] playlists")
    parser.add_argument("--clean-daily-playlists", action="store_true", help="Clean old or legacy daily/continuous playlists across Plex and Navidrome")
    parser.add_argument("--keep-current", action="store_true", help="When cleaning daily playlists, preserve today's active playlist matching CADENCE_LIFECYCLE_MODEL")
    parser.add_argument("--list-playlists", action="store_true", help="List active [AI] playlists on Plex or Navidrome")
    parser.add_argument("--list-archived-playlists", action="store_true", help="List recent generation archive playlists")
    parser.add_argument("--repush-archived-playlist", metavar="ARCHIVE_ID", help="Re-push an archived playlist back to active servers")
    parser.add_argument("--title-override", help="Optional custom title override when re-pushing an archived playlist")
    parser.add_argument("--delete-archived-playlists", help="Comma-separated or JSON list of archive IDs to delete from generation archive")
    parser.add_argument("--clear-archived-playlists", action="store_true", help="Clear all archived generation playlists")
    parser.add_argument("--playlist-tracks", help="Fetch tracks and generation metadata for a playlist by ratingKey or ID")
    parser.add_argument("--delete-playlist", help="Delete playlist by ratingKey or Navidrome playlist ID")
    parser.add_argument("--delete-playlists-json", help="Bulk delete playlists across active servers by JSON array of items [{'rating_key': '...', 'title': '...'}]")
    parser.add_argument("--export-m3u-staged", nargs="?", const="", metavar="OUT", help="Export staged playlist to M3U8")
    parser.add_argument("--archive-and-clear", action="store_true", help="Archive and clear staged playlist on export")
    parser.add_argument("--export-m3u-archive", metavar="ARCHIVE_ID", help="Export archived playlist by ID to M3U8")
    parser.add_argument("--output-path", help="Target output filepath for exported M3U8")
    parser.add_argument("--send-playlisty-staged", action="store_true", help="Send staged playlist to Apple Music via the Playlisty Shortcut")
    parser.add_argument("--send-playlisty-archive", metavar="ARCHIVE_ID", help="Send archived playlist to Apple Music via the Playlisty Shortcut")
    parser.add_argument("--discover-artists", action="store_true", help="Discover unowned artists and dormant library gems with Crate Digger")
    parser.add_argument("--last-discoveries", action="store_true", help="Retrieve the last generated Crate Digger discoveries from cache")
    parser.add_argument("--taste-profile", action="store_true", help="Analyze library taste profile, style clusters, and missing neighbors")
    parser.add_argument("--style-lens", help="Optional style lens/cluster for discovery (e.g. 'Chillwave', 'Synth-Pop', 'All')")
    parser.add_argument("--lineage-focus", help="Lineage focus: 'all', 'roots', 'contemporaries', 'scions'")
    parser.add_argument("--unowned-count", type=int, default=16, help="Number of unowned artists to discover")
    parser.add_argument("--dormant-count", type=int, default=6, help="Number of dormant library artists to highlight")
    parser.add_argument("--append-discoveries", action="store_true", help="Merge newly discovered artists into the cached Crate Digger session instead of replacing it")
    parser.add_argument("--sync-artist-graph", action="store_true", help="Harvest Plex Similar tags and album critic ratings")
    parser.add_argument("--wishlist", action="store_true", help="List bookmarked wish list artists")
    parser.add_argument("--wishlist-add", help="JSON string or name of artist to bookmark to wish list")
    parser.add_argument("--wishlist-remove", help="Name of artist to remove from wish list")
    parser.add_argument("--wishlist-dismiss", help="Name of artist to dismiss/blacklist from future recommendations")
    parser.add_argument("--wishlist-clear-acquired", action="store_true", help="Remove wish list artists now in the library")
    parser.add_argument("--wishlist-export", action="store_true", help="Export wish list as Markdown text")
    parser.add_argument("--shootout-history", action="store_true", help="Get AI shootout decisions, win-rates, and telemetry history")
    parser.add_argument("--clear-shootout-history", action="store_true", help="Clear all historical AI shootout decisions")
    parser.add_argument("--force-reroll", action="store_true", help="Force re-roll of an existing Hevy routine playlist")
    parser.add_argument("--rate-pulse-mix", metavar="ENTRY_ID", help="Rate a Daily Cadence history mix (up, ok, down, or clear)")
    parser.add_argument("--rate-archived-playlist", metavar="ARCHIVE_ID", help="Rate a Generation Archive playlist (up, ok, down, or clear)")
    parser.add_argument("--rate-active-playlist", metavar="PLAYLIST_ID", help="Rate an Active on Server playlist (up, ok, down, or clear)")
    parser.add_argument("--alt-ids", default="", help="Comma-separated alternate server IDs for --rate-active-playlist")
    parser.add_argument("--mix-rating", choices=["up", "ok", "down", "clear"], default="ok", help="Rating value for --rate-pulse-mix, --rate-archived-playlist, or --rate-active-playlist")
    parser.add_argument("--set-location", type=str, default=None, help="JSON {lat, lon, timezone, source} for 24h travel weather override")
    parser.add_argument("--clear-location", action="store_true", help="Clear 24h travel location override and return to Home/IP")
    parser.add_argument("--mix-ratings-summary", action="store_true", help="Fetch cumulative method ratings and 30-day decayed rotation scores")
    parser.add_argument("--clear-mix-ratings", "--reset-mix-ratings", dest="clear_mix_ratings", action="store_true", help="Reset learned mix ratings and outcome weights")
    parser.add_argument("--discover-equilibrium", action="store_true", help="Discover Equilibrium instances advertised on LAN via mDNS")
    parser.add_argument("--test-equilibrium-bridge", action="store_true", help="Test Equilibrium Bridge connection (local, iCloud, or LAN HTTP)")
    parser.add_argument("--sync-equilibrium-bridge", action="store_true", help="Force refresh Equilibrium Bridge snapshot/LAN telemetry")
    parser.add_argument("--equilibrium-url", type=str, default=None, help="Override Equilibrium LAN Bridge URL for test/sync")
    parser.add_argument("--equilibrium-token", type=str, default=None, help="Override Equilibrium LAN Bridge token for test/sync")
    parser.add_argument("--equilibrium-mode", choices=["auto", "local", "lan"], default=None, help="Override Equilibrium Bridge transport mode")
    parser.add_argument("--normalize-playlist-titles", action="store_true", help="Rename existing Cadence playlists in place to Navibeat-safe titles (use with --dry-run to preview)")
    parser.add_argument("--playback-control", choices=["play", "pause", "toggle", "next", "previous", "volume", "seek_forward", "seek_backward", "seek_to"], help="Control an active Sonos or Plex Companion player")
    parser.add_argument("--control-backend", choices=["sonos", "plex"], help="Playback control backend")
    parser.add_argument("--control-target", type=str, help="Playback target (Sonos coordinator IP or Plex client identifier)")
    parser.add_argument("--control-volume", type=int, default=None, help="Target volume 0-100 for --playback-control=volume")
    parser.add_argument("--control-offset-ms", type=int, default=None, help="Target offset in milliseconds for --playback-control=seek_to")
    parser.add_argument("--hydrate-bpm", action="store_true", help="Sync BPM and Camelot keys from AudioMuse-AI and Navidrome into the active SQLite catalog")
    parser.add_argument("--bpm-status", action="store_true", help="Report BPM and Camelot key coverage plus Deezer fallback health")
    parser.add_argument("--deezer-budget-seconds", type=float, default=0.0, help="Optional bounded seconds budget for on-demand Deezer BPM fallback")
    parser.add_argument("--export-format", choices=["m3u8", "plif"], default="m3u8", help="Format for --export-m3u-staged / --export-m3u-archive")
    parser.add_argument("--host-logs", action="store_true", help="Return recent lines from the active cadence.log (for Remote Clients)")
    parser.add_argument("--log-lines", type=int, default=400, help="Maximum lines for --host-logs")
    parser.add_argument("--scan-readiness", action="store_true", help="Scan the active readiness CSV folder and return source freshness")
    parser.add_argument("--nl-search", type=str, default=None, metavar="QUERY", help="Ask My Library natural-language search (Local LLM only)")
    parser.add_argument("--nl-limit", type=int, default=40, help="Max tracks for --nl-search")
    parser.add_argument("--refine-staged", type=str, default=None, metavar="INSTRUCTION", help="Refine staged playlist via Local LLM")
    parser.add_argument("--refine-seam-index", type=int, default=None, help="Optional 0-based transition seam index for --refine-staged")
    parser.add_argument("--undo-refine-staged", action="store_true", help="Undo the last Local LLM staged playlist refinement")
    parser.add_argument("--weekly-digest", action="store_true", help="Generate or return cached 7-day listening & curation digest")
    parser.add_argument("--digest-days", type=int, default=7, help="Lookback days for --weekly-digest")
    parser.add_argument("--force-digest", action="store_true", help="Bypass 24h cache for --weekly-digest")


def dispatch(args):
    """True when one of the flags above was handled."""
    if getattr(args, "install_playlisty_shortcuts", False):
        return cli_playlisty.run_install_playlisty_shortcuts(args)
    if getattr(args, "process_playlisty_inbox", False):
        return cli_playlisty.run_process_playlisty_inbox(args)
    if getattr(args, "toggle_playlisty", None):
        val = args.toggle_playlisty
        if val in ("on", "off"):
            is_on = (val == "on")
            config.set_env_variable("ENABLE_PLAYLISTY", "true" if is_on else "false")
            config.ENABLE_PLAYLISTY = is_on
            emit_json({"success": True, "enable_playlisty": is_on})
        else:
            emit_json({"success": True, "enable_playlisty": config.get_config("ENABLE_PLAYLISTY", "false").lower() in ("true", "1", "yes")})
        return True
    if getattr(args, "set_playlisty_mode", None):
        mode = args.set_playlisty_mode
        config.set_env_variable("PLAYLISTY_HANDOFF_MODE", mode)
        config.PLAYLISTY_HANDOFF_MODE = mode
        emit_json({"success": True, "playlisty_handoff_mode": mode})
        return True
    if getattr(args, "set_playlisty_shortcut", None):
        name = args.set_playlisty_shortcut.strip()
        config.set_env_variable("PLAYLISTY_SHORTCUT_NAME", name)
        config.PLAYLISTY_SHORTCUT_NAME = name
        emit_json({"success": True, "playlisty_shortcut_name": name})
        return True
    if getattr(args, "toggle_auto_export_icloud", None):
        val = args.toggle_auto_export_icloud
        if val in ("on", "off"):
            is_on = (val == "on")
            config.set_env_variable("AUTO_EXPORT_ICLOUD_PLAYLISTS", "true" if is_on else "false")
            config.AUTO_EXPORT_ICLOUD_PLAYLISTS = is_on
            emit_json({"success": True, "auto_export_icloud_playlists": is_on})
        else:
            emit_json({"success": True, "auto_export_icloud_playlists": config.get_config("AUTO_EXPORT_ICLOUD_PLAYLISTS", "false").lower() in ("true", "1", "yes")})
        return True
    if getattr(args, "benchmark_model", None):
        return cli_settings.run_benchmark_model(args)
    if getattr(args, "benchmark_local_library", False):
        return cli_settings.run_benchmark_local_library(args)
    if getattr(args, "rate_pulse_mix", None):
        return cli_pulse_oura_hevy.run_rate_pulse_mix(args)
    if getattr(args, "rate_archived_playlist", None):
        return cli_playlists.run_rate_archived_playlist(args)
    if getattr(args, "rate_active_playlist", None):
        alt_ids = [s.strip() for s in str(getattr(args, "alt_ids", "") or "").split(",") if s.strip()]
        emit_json(active_playlist_ratings.rate_active_playlist(
            args.rate_active_playlist,
            getattr(args, "mix_rating", "ok"),
            alt_ids=alt_ids,
            title=getattr(args, "playlist_title", "") or "",
        ))
        return True
    if getattr(args, "mix_ratings_summary", False):
        return cli_pulse_oura_hevy.run_mix_ratings_summary(args)
    if getattr(args, "clear_mix_ratings", False):
        return cli_pulse_oura_hevy.run_reset_mix_ratings(args)
    if args.skip_next_shift:
        return cli_pulse_oura_hevy.run_skip_next_shift(args)
    if args.bridge_compare:
        return cli_staging.run_bridge_compare(args)
    if args.test_jellyfin:
        return cli_jellyfin.run_test_jellyfin(args)
    if args.sync_jellyfin:
        return cli_jellyfin.run_sync_jellyfin(args)
    if args.sync_navidrome:
        return cli_navidrome.run_sync_navidrome(args)
    if getattr(args, "sync_plex", False):
        return cli_plex_ai.run_sync_plex(args)
    if args.toggle_push_jellyfin:
        return cli_jellyfin.run_toggle_push_jellyfin(args)
    if getattr(args, "push_jellyfin", False):
        return cli_push.run_push_jellyfin(args)
    if cli_equilibrium is not None and getattr(args, "discover_equilibrium", False):
        return cli_equilibrium.run_discover_equilibrium(args)
    if cli_equilibrium is not None and getattr(args, "test_equilibrium_bridge", False):
        return cli_equilibrium.run_test_equilibrium_bridge(args)
    if cli_equilibrium is not None and getattr(args, "sync_equilibrium_bridge", False):
        return cli_equilibrium.run_sync_equilibrium_bridge(args)
    if getattr(args, "normalize_playlist_titles", False):
        emit_json(playlist_title_migration.normalize_server_playlists(dry_run=bool(getattr(args, "dry_run", False))))
        return True
    if getattr(args, "playback_control", None):
        emit_json(playback_control.control_playback(
            args.playback_control,
            getattr(args, "control_backend", "") or "",
            getattr(args, "control_target", "") or "",
            volume=getattr(args, "control_volume", None),
            offset_ms=getattr(args, "control_offset_ms", None),
        ))
        return True
    if getattr(args, "hydrate_bpm", False):
        return cli_bpm.run_hydrate_bpm(args)
    if getattr(args, "bpm_status", False):
        return cli_bpm.run_bpm_status(args)
    if getattr(args, "host_logs", False):
        emit_json(cli_remote_helpers.host_logs_payload(getattr(args, "log_lines", 400)))
        return True
    if getattr(args, "scan_readiness", False):
        emit_json(cli_remote_helpers.scan_readiness_payload())
        return True
    if getattr(args, "nl_search", None):
        return cli_local_llm.run_nl_search(args)
    if getattr(args, "refine_staged", None):
        return cli_local_llm.run_refine_staged(args)
    if getattr(args, "undo_refine_staged", False):
        return cli_local_llm.run_undo_refine_staged(args)
    if getattr(args, "weekly_digest", False):
        return cli_local_llm.run_weekly_digest(args)
    if getattr(args, "set_icloud_playlist_retention", False):
        if getattr(args, "icloud_scope", None) is not None:
            config.set_env_variable("ICLOUD_PLAYLISTS_SCOPE", str(args.icloud_scope))
        if getattr(args, "icloud_max_count", None) is not None:
            config.set_env_variable("ICLOUD_PLAYLISTS_MAX_COUNT", str(max(0, int(args.icloud_max_count))))
        if getattr(args, "icloud_max_age_days", None) is not None:
            config.set_env_variable("ICLOUD_PLAYLISTS_MAX_AGE_DAYS", str(max(0, int(args.icloud_max_age_days))))
        emit_json({
            "success": True,
            "icloud_playlists_scope": get_icloud_playlists_scope(),
            "icloud_playlists_max_count": get_icloud_playlists_max_count(),
            "icloud_playlists_max_age_days": get_icloud_playlists_max_age_days(),
        })
        return True
    if getattr(args, "set_location", None) is not None:
        return cli_plex_ai.run_set_location(args)
    if getattr(args, "clear_location", False):
        return cli_plex_ai.run_clear_location(args)
    if getattr(args, "prune_icloud_playlists", False):
        emit_json(prune_icloud_playlists(dry_run=bool(getattr(args, "dry_run", False))))
        return True
    return False
