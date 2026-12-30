#!/usr/bin/env python3
"""
CLI Actions & Non-Interactive JSON IPC Bridge for Cadence macOS Menu Bar App.
Emits clean, deterministic JSON objects and drains pipes safely.
"""
import argparse
import json
import os
import re
import sys
import time
import traceback

# Ensure src modules are discoverable
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "src"))

import config
import plex_client
import library_db
import ai_dj
import readiness
import hevy_bridge
import weather_context
import daily_pulse
import logger
from web import cli as web_cli
from commands import (
    cli_settings,
    cli_status,
    cli_toggles,
    cli_plex_ai,
    cli_loudness,
    cli_pulse_oura_hevy,
    cli_whoop,
    cli_integrations,
    cli_staging,
    cli_push,
    cli_push_both, cli_args_extra,
    cli_playlists,
    cli_playlisty,
    cli_art,
    cli_discovery,
    cli_secrets,
)  # noqa: E402
from core.startup import cleanup_legacy_cluster_files  # noqa: E402

def emit_json(data):
    print(json.dumps(data), flush=True)

def _run():
    cleanup_legacy_cluster_files()
    parser = argparse.ArgumentParser(description="Cadence IPC Bridge")
    parser.add_argument("--status", action="store_true", help="System & library telemetry status")
    parser.add_argument("--provider-summary", action="store_true", help="Fetch provider data highlights and active usage")
    parser.add_argument("--test-plex", action="store_true", help="Test Plex server connection")
    parser.add_argument("--url", help="Override Server URL for testing/saving")
    parser.add_argument("--token", help="Override Token for testing/saving")
    parser.add_argument("--plex-pin-start", action="store_true", help="Start Plex OAuth PIN login")
    parser.add_argument("--plex-pin-poll", type=int, help="Poll Plex OAuth PIN by ID")
    parser.add_argument("--discover-servers", help="Discover servers for given Plex auth token")
    parser.add_argument("--home-users", action="store_true", help="List users in Plex Home")
    parser.add_argument("--switch-user", help="Switch to user UUID")
    parser.add_argument("--pin", help="User PIN for protected profile")
    parser.add_argument("--music-sections", action="store_true", help="List music library sections")
    parser.add_argument("--test-ai", action="store_true", help="Test AI API connection")
    parser.add_argument("--key", help="Override Gemini, OpenAI or Anthropic API Key for testing/saving")
    parser.add_argument("--model", help="Override Model for testing/saving")
    parser.add_argument("--provider", help="AI provider: gemini, openai or anthropic")
    parser.add_argument("--sync-library", action="store_true", help="Sync Plex tracks to SQLite")
    parser.add_argument("--hydrate-loudness", action="store_true", help="Measure track loudness for Volume Matching")
    parser.add_argument("--loudness-seconds", type=float, default=600, help="Time budget for --hydrate-loudness")
    parser.add_argument("--generate-playlist", action="store_true", help="Generate AI playlist")
    parser.add_argument("--prompt", default="", help="Prompt text")
    parser.add_argument("--preset", "--vibe", help="Optional Vibe Archetype (e.g. cadence_tempo, analog_warmth, flow_state_focus)")
    parser.add_argument("--routine-title", help="Optional Hevy routine title for playlist naming")
    parser.add_argument("--duration", type=int, default=45, help="Duration in minutes")
    parser.add_argument("--mode", default="balanced", help="Curation mode: balanced, favorites, discovery (or legacy hybrid/pure_ai)")
    parser.add_argument(
        "--sonic-bridge-mode",
        type=str,
        default=None,
        choices=["off", "subtle", "balanced", "expressive", "acoustic_flow"],
        help="Sonic bridge insertion mode: off (0), subtle (max 2), balanced (max 3), expressive (max 6), acoustic_flow (flow reorder + bridge)",
    )
    parser.add_argument("--no-warmup", action="store_true", help="Skip warm-up phase and start at peak intensity")
    parser.add_argument("--reroll", action="store_true", help="Re-roll current draft avoiding previous tracks/artists")
    parser.add_argument("--exclude-signatures", help="JSON array or comma-separated canonical signatures to exclude")
    parser.add_argument("--exclude-keys", help="JSON array or comma-separated ratingKeys to exclude")
    parser.add_argument("--compare-dual", action="store_true", help="Curate Gemini and ChatGPT in parallel for comparison")
    parser.add_argument("--single", action="store_true", help="Force single LLM provider curation, bypassing dual comparison default")
    parser.add_argument("--test-hevy", action="store_true", help="Test Hevy API connection")
    parser.add_argument("--hevy-status", action="store_true", help="Check Hevy integration status")
    parser.add_argument("--test-oura", action="store_true", help="Test Oura Ring v2 Cloud API token")
    parser.add_argument("--oura-token", help="Override Oura Personal Access Token for testing/saving")
    parser.add_argument("--sync-oura", action="store_true", help="Sync Oura Cloud v2 telemetry (readiness, sleep, resilience)")
    parser.add_argument("--get-oura-auth-url", action="store_true", help="Generate Oura OAuth2 authorization URL")
    parser.add_argument("--exchange-oura-code", type=str, default=None, help="Exchange Oura OAuth2 authorization code for tokens")
    parser.add_argument("--oura-client-id", type=str, default=None, help="Oura OAuth2 Client ID")
    parser.add_argument("--oura-client-secret", type=str, default=None, help="Oura OAuth2 Client Secret")
    parser.add_argument("--test-whoop", action="store_true", help="Test WHOOP 4.0 OAuth2 connection")
    parser.add_argument("--sync-whoop", action="store_true", help="Sync WHOOP 4.0 telemetry (recovery, strain, sleep, vitals)")
    parser.add_argument("--whoop-token", help="Override WHOOP access token for testing")
    parser.add_argument("--get-whoop-auth-url", action="store_true", help="Generate WHOOP OAuth2 authorization URL")
    parser.add_argument("--exchange-whoop-code", type=str, default=None, help="Exchange WHOOP OAuth2 code for tokens")
    parser.add_argument("--whoop-client-id", type=str, default=None, help="WHOOP OAuth2 Client ID")
    parser.add_argument("--whoop-client-secret", type=str, default=None, help="WHOOP OAuth2 Client Secret")
    parser.add_argument("--whoop-redirect-uri", type=str, default=None, help="WHOOP OAuth2 Redirect URI")
    parser.add_argument("--health", action="store_true", help="Run comprehensive live provider health checks")
    parser.add_argument("--diagnostics", action="store_true", help="Run full system diagnostics and health checks")
    parser.add_argument("--test-audiomuse", action="store_true", help="Test connectivity, auth, and sonic similarity with AudioMuse-AI")
    parser.add_argument("--audiomuse-status", action="store_true", help="Fetch AudioMuse-AI scan progress, task status, and analysis coverage")
    parser.add_argument("--audiomuse-summary", action="store_true", help="Fetch AudioMuse-AI dashboard summary and CLAP catalog metrics")
    parser.add_argument("--run-tests", action="store_true", help="Run full automated unit test suite")
    parser.add_argument("--force-refresh", action="store_true", help="Force live API refresh for routines")
    parser.add_argument("--list-hevy-routines", action="store_true", help="List Hevy workout routines")
    parser.add_argument("--delete-routine-playlist", type=str, metavar="ROUTINE_ID", help="Delete a Hevy routine playlist across all configured libraries and unlink.")
    parser.add_argument("--playlist-id", type=str, default=None, help="Optional playlist ID to delete.")
    parser.add_argument("--playlist-title", type=str, default=None, help="Optional playlist title to delete.")
    parser.add_argument("--force-full-sync", action="store_true", help="Force full library re-sync ignoring watermark")
    parser.add_argument("--daily-pulse", action="store_true", help="Generate today's [Pulse Daily] playlist based on health & weather")
    cli_args_extra.add_extra_args(parser)
    parser.add_argument("--daily-pulse-check", action="store_true", help="Check if scheduled Daily Pulse or offline queued push is due and run if needed")
    parser.add_argument("--daily-pulse-history", action="store_true", help="Fetch rolling history of pushed Daily Pulse soundtracks")
    parser.add_argument("--clear-daily-pulse-history", action="store_true", help="Clear all entries from the Daily Pulse rolling history feed")
    parser.add_argument("--reconcile-daily-pulse", action="store_true", help="Reconcile and prune any same-day duplicate Daily Pulse playlists")
    parser.add_argument("--dual-compare", action="store_true", help="Run dual A/B comparison with unbiased Gemini judge")
    parser.add_argument("--force-retry", action="store_true", help="Bypass retry cooldown when waking from sleep or reconnecting to network")
    parser.add_argument("--stage-only", action="store_true", help="Stage daily pulse playlist without pushing immediately to Plex")
    parser.add_argument("--weather-status", action="store_true", help="Check local weather context")
    parser.add_argument("--pending-playlist", action="store_true", help="Read staged playlist")
    parser.add_argument("--clear-pending", action="store_true", help="Clear staged playlist")
    parser.add_argument("--swap-pending", action="store_true", help="Atomically swap active candidate between Slot A and Slot B")
    parser.add_argument("--remove-staged-track", metavar="RATING_KEY", help="Remove a track from staged playlist by ratingKey")
    parser.add_argument("--set-staged-bridges", choices=["on", "off"], help="Include or exclude sonic bridges in the staged playlist")
    parser.add_argument("--swap-staged-track", metavar="RATING_KEY", help="Swap a track in staged playlist with next best sonic candidate")
    parser.add_argument("--slot", choices=["A", "B", "a", "b"], default=None, help="Candidate slot (A or B) for staged track modifications")
    parser.add_argument("--rate-track", nargs=2, metavar=("RATING_KEY", "RATING"), help="Rate a track on Plex and update SQLite library")
    parser.add_argument("--rating-scale", choices=["auto", "10", "5"], default="auto", help="Input rating scale for --rate-track")
    parser.add_argument("--now-playing", action="store_true", help="List active Plex/Sonos and Navidrome now-playing tracks")
    parser.add_argument("--push-playlist", action="store_true", help="Push staged playlist to Plex or active source")
    parser.add_argument("--push-both", action="store_true", help="Push both Candidate A and Candidate B playlists to Plex or active source")
    parser.add_argument("--push-navidrome", action="store_true", help="Push staged playlist directly to Navidrome / Subsonic")
    parser.add_argument("--test-navidrome", action="store_true", help="Test Navidrome / Subsonic server connection and auth")
    parser.add_argument("--navidrome-url", help="Override Navidrome URL for testing")
    parser.add_argument("--navidrome-user", help="Override Navidrome username for testing")
    parser.add_argument("--navidrome-password", help="Override Navidrome password for testing")
    parser.add_argument("--sync-ratings", action="store_true", help="Synchronize missing track ratings bidirectionally between Plex and Navidrome")
    parser.add_argument("--dry-run", action="store_true", help="Dry-run preview without committing rating modifications")
    parser.add_argument("--resolve-ratings-conflict", help="JSON payload resolving a Plex <-> Navidrome rating conflict")
    parser.add_argument("--toggle-ratings-sync", choices=["on", "off", "status"], help="Enable or disable bidirectional ratings sync toggle")
    parser.add_argument("--toggle-push-plex", choices=["on", "off", "status"], help="Enable or disable publishing playlists to Plex")
    parser.add_argument("--toggle-push-navidrome", choices=["on", "off", "status"], help="Enable or disable publishing playlists to Navidrome")
    cli_settings.register_args(parser)
    parser.add_argument("--test-lastfm", action="store_true", help="Test connectivity, API key, and user profile with Last.fm")
    parser.add_argument("--lastfm-api-key", type=str, default=None, help="Explicit Last.fm API Key to test or use")
    parser.add_argument("--lastfm-username", type=str, default=None, help="Explicit Last.fm Username to test or query")
    parser.add_argument("--sync-lastfm-similarity", action="store_true", help="Sync collaborative artist similarity graph from Last.fm into SQLite")
    parser.add_argument("--lastfm-recent", action="store_true", help="Fetch recent Last.fm scrobbles with provenance classification")
    parser.add_argument("--test-listenbrainz", action="store_true", help="Test connectivity, user token, and public profile with ListenBrainz")
    parser.add_argument("--test-listenbrainz-backup", action="store_true", help="Test connectivity against backup ListenBrainz / Koito mirror")
    parser.add_argument("--listenbrainz-username", type=str, default=None, help="Explicit ListenBrainz Username to test or query")
    parser.add_argument("--listenbrainz-token", type=str, default=None, help="Explicit ListenBrainz User Token to test or use")
    parser.add_argument("--listenbrainz-server-url", type=str, default=None, help="Explicit Primary ListenBrainz server URL")
    parser.add_argument("--listenbrainz-backup-url", type=str, default=None, help="Explicit Backup ListenBrainz / Koito URL")
    parser.add_argument("--listenbrainz-backup-username", type=str, default=None, help="Explicit Backup server username")
    parser.add_argument("--listenbrainz-backup-token", type=str, default=None, help="Explicit Backup server token / API key")
    parser.add_argument("--listenbrainz-recent", action="store_true", help="Fetch recent ListenBrainz listens with MBID metadata")
    parser.add_argument("--clear-scrobble-cache", "--clear-scrobble-data", dest="clear_scrobble_cache", action="store_true", help="Clear external scrobble telemetry and reset scrobble cache")
    parser.add_argument("--sync-play-ledger", action="store_true", help="Run throttled catch-up sync of Plex/ListenBrainz/Last.fm play history")
    cli_art.register_args(parser)
    cli_secrets.register_args(parser)
    args = parser.parse_args()
    cli_secrets.apply(args)

    if cli_art.handle(args):
        return

    if cli_settings.handle(args):
        return

    # 1. Status Telemetry
    if args.status and cli_status.run_status(args):
        return

    if args.health and cli_status.run_health(args):
        return

    if args.provider_summary and cli_status.run_provider_summary(args):
        return

    if args.test_navidrome and cli_toggles.run_test_navidrome(args):
        return

    # Toggle Bidirectional Ratings Sync
    if args.toggle_ratings_sync and cli_toggles.run_toggle_ratings_sync(args):
        return

    # Toggle Push to Plex
    if args.toggle_push_plex and cli_toggles.run_toggle_push_plex(args):
        return

    # Toggle Push to Navidrome
    if args.toggle_push_navidrome and cli_toggles.run_toggle_push_navidrome(args):
        return

    # Set Rolling Daily Pulse Retention Days
    if args.set_retention_days is not None and cli_toggles.run_set_retention_days(args):
        return

    # Set Rolling Non-Daily AI Playlist Retention Limit
    if args.set_ai_playlist_retention is not None and cli_toggles.run_set_ai_playlist_retention(args):
        return

    # Prune Non-Daily AI Playlists
    if args.prune_ai_playlists and cli_toggles.run_prune_ai_playlists(args):
        return

    # Execute Bidirectional Ratings Sync (Plex <-> Navidrome)
    if args.sync_ratings and cli_toggles.run_sync_ratings(args):
        return

    if args.resolve_ratings_conflict and cli_toggles.run_resolve_ratings_conflict(args):
        return

    # 2. Test Plex Connection
    if args.test_plex and cli_plex_ai.run_test_plex(args):
        return

    # 3. Plex OAuth PIN Start
    if args.plex_pin_start and cli_plex_ai.run_plex_pin_start(args):
        return

    # 4. Plex OAuth PIN Poll
    if args.plex_pin_poll and cli_plex_ai.run_plex_pin_poll(args):
        return

    # 5. Discover Servers
    if args.discover_servers and cli_plex_ai.run_discover_servers(args):
        return

    # 5B. Plex Home Users
    if args.home_users and cli_plex_ai.run_home_users(args):
        return

    # 5C. Switch Home User
    if args.switch_user and cli_plex_ai.run_switch_user(args):
        return

    # 6. Music Sections
    if args.music_sections and cli_plex_ai.run_music_sections(args):
        return

    # 7. Test AI Connection
    if args.test_ai and cli_plex_ai.run_test_ai(args):
        return

    # 8. Sync Library (Incremental with Watermark support for Plex or Navidrome)
    if args.sync_library and cli_plex_ai.run_sync_library(args):
        return

    if args.hydrate_loudness and cli_loudness.run_hydrate_loudness(args):
        return

    # 9. Generate AI Playlist
    if args.generate_playlist and cli_plex_ai.run_generate_playlist(args):
        return

    if args.weather_status and cli_plex_ai.run_weather_status(args):
        return

    if args.daily_pulse and cli_pulse_oura_hevy.run_daily_pulse(args):
        return

    if cli_args_extra.dispatch(args):
        return
    if args.daily_pulse_check and cli_pulse_oura_hevy.run_daily_pulse_check(args):
        return

    if args.daily_pulse_history and cli_pulse_oura_hevy.run_daily_pulse_history(args):
        return

    if args.clear_daily_pulse_history and cli_pulse_oura_hevy.run_clear_daily_pulse_history(args):
        return

    if args.reconcile_daily_pulse and cli_pulse_oura_hevy.run_reconcile_daily_pulse(args):
        return

    if args.clean_daily_playlists and cli_pulse_oura_hevy.run_clean_daily_playlists(args):
        return

    # 9B. Hevy, Oura & WHOOP Biometric Provider Actions
    if args.test_oura and cli_pulse_oura_hevy.run_test_oura(args):
        return
    if args.sync_oura and cli_pulse_oura_hevy.run_sync_oura(args):
        return
    if args.get_oura_auth_url and cli_pulse_oura_hevy.run_get_oura_auth_url(args):
        return
    if args.exchange_oura_code is not None and cli_pulse_oura_hevy.run_exchange_oura_code(args):
        return
    if args.test_whoop and cli_whoop.run_test_whoop(args):
        return
    if args.sync_whoop and cli_whoop.run_sync_whoop(args):
        return
    if args.get_whoop_auth_url and cli_whoop.run_get_whoop_auth_url(args):
        return
    if args.exchange_whoop_code is not None and cli_whoop.run_exchange_whoop_code(args):
        return
    if args.test_hevy and cli_pulse_oura_hevy.run_test_hevy(args):
        return
    if args.hevy_status and cli_pulse_oura_hevy.run_hevy_status(args):
        return
    if args.list_hevy_routines and cli_pulse_oura_hevy.run_list_hevy_routines(args):
        return
    if args.delete_routine_playlist and cli_pulse_oura_hevy.run_delete_routine_playlist(args):
        return

    # 9C. Diagnostics & Troubleshooting
    if args.diagnostics and cli_integrations.run_diagnostics(args):
        return

    if args.test_audiomuse and cli_integrations.run_test_audiomuse(args):
        return

    if args.audiomuse_status and cli_integrations.run_audiomuse_status(args):
        return

    if args.audiomuse_summary and cli_integrations.run_audiomuse_summary(args):
        return

    if args.generate_song_path and cli_integrations.run_generate_song_path(args):
        return

    if args.generate_sonic_depth and cli_integrations.run_generate_sonic_depth(args):
        return

    if args.search_library_tracks and cli_integrations.run_search_library_tracks(args):
        return

    # 9C2. Last.fm Intelligence & Collaborative Graph
    if args.test_lastfm and cli_integrations.run_test_lastfm(args):
        return

    if args.sync_lastfm_similarity and cli_integrations.run_sync_lastfm_similarity(args):
        return

    if args.lastfm_recent and cli_integrations.run_lastfm_recent(args):
        return

    # 9C3. ListenBrainz Open Telemetry & MBID Grounding
    if (args.test_listenbrainz or args.test_listenbrainz_backup) and cli_integrations.run_test_listenbrainz(args):
        return

    if args.listenbrainz_recent and cli_integrations.run_listenbrainz_recent(args):
        return

    if args.clear_scrobble_cache and cli_integrations.run_clear_scrobble_cache(args):
        return
    if args.sync_play_ledger and cli_integrations.run_sync_play_ledger(args): return

    # 9D. Automated Unit Test Runner
    if args.run_tests and cli_integrations.run_run_tests(args):
        return

    # 10. Pending Playlist
    if args.pending_playlist and cli_staging.run_pending_playlist(args):
        return

    # 10B. Clear Pending Playlist
    if args.clear_pending and cli_staging.run_clear_pending(args):
        return

    # 10C. Swap Pending Playlist Slot
    if args.swap_pending and cli_staging.run_swap_pending(args):
        return

    if args.set_staged_bridges and cli_staging.run_set_staged_bridges(args):
        return

    # 10D. Remove Staged Track
    if args.remove_staged_track and cli_staging.run_remove_staged_track(args):
        return

    # 10E. Swap Staged Track
    if args.swap_staged_track and cli_staging.run_swap_staged_track(args):
        return

    # 10F. Rate Track (Plex + Navidrome + SQLite Sync)
    if args.rate_track and cli_staging.run_rate_track(args): return
    if args.now_playing and cli_staging.run_now_playing(args): return

    # 11. Push Playlist (Plex and/or Navidrome)
    if args.push_playlist and cli_push.run_push_playlist(args):
        return

    # 11B2. Explicit Push Staged Playlist to Navidrome
    if args.push_navidrome and cli_push.run_push_navidrome(args):
        return

    # 11C. Push Both Playlists (Candidate A + Candidate B)
    if args.push_both and cli_push_both.run_push_both(args):
        return

    # 12. List Active [AI] Playlists
    if args.list_playlists and cli_playlists.run_list_playlists(args):
        return

    # 12A2. List & Re-push Generation Archives
    if args.list_archived_playlists and cli_playlists.run_list_archived_playlists(args):
        return

    if args.repush_archived_playlist and cli_playlists.run_repush_archived_playlist(args):
        return

    if args.delete_archived_playlists and cli_playlists.run_delete_archived_playlists(args):
        return

    if args.clear_archived_playlists and cli_playlists.run_clear_archived_playlists(args):
        return

    if args.export_m3u_staged is not None and cli_playlists.run_export_m3u_staged(args):
        return

    if args.export_m3u_archive and cli_playlists.run_export_m3u_archive(args):
        return

    if args.send_playlisty_staged and cli_playlisty.run_send_playlisty_staged(args):
        return

    if args.send_playlisty_archive and cli_playlisty.run_send_playlisty_archive(args):
        return

    # 12B. AI Shootout Telemetry & Win-Rate History
    if args.shootout_history and cli_playlists.run_shootout_history(args):
        return

    if args.clear_shootout_history and cli_playlists.run_clear_shootout_history(args):
        return

    # 13. Delete Playlist (Multi-Server Graceful Deletion)
    if args.delete_playlist and cli_playlists.run_delete_playlist(args):
        return

    # 13B. Bulk Delete Playlists (Multi-Server Batch Deletion)
    if args.delete_playlists_json and cli_playlists.run_delete_playlists_json(args):
        return

    # 14. Playlist Tracks & Generation Metadata
    if args.playlist_tracks and cli_playlists.run_playlist_tracks(args):
        return

    # 15. Crate Digger & Catalog Horizon Actions
    if args.sync_artist_graph and cli_discovery.run_sync_artist_graph(args):
        return

    if args.taste_profile and cli_discovery.run_taste_profile(args):
        return

    if args.last_discoveries and cli_discovery.run_last_discoveries(args):
        return

    if args.discover_artists and cli_discovery.run_discover_artists(args):
        return

    if args.wishlist and cli_discovery.run_wishlist(args):
        return

    if args.wishlist_add and cli_discovery.run_wishlist_add(args):
        return

    if args.wishlist_remove and cli_discovery.run_wishlist_remove(args):
        return

    if args.wishlist_dismiss and cli_discovery.run_wishlist_dismiss(args):
        return

    if args.wishlist_clear_acquired and cli_discovery.run_wishlist_clear_acquired(args):
        return

    if args.wishlist_export and cli_discovery.run_wishlist_export(args):
        return

    emit_json({"success": False, "error": "No command specified. Use --help for usage."})

def main():
    try:
        _run()
    except Exception as exc:
        trace = traceback.format_exc()
        sys.stderr.write(trace)
        lines = [line.strip() for line in trace.strip().splitlines() if line.strip()]
        last_line = lines[-1] if lines else str(exc)
        emit_json({
            "success": False,
            "error": f"Internal CLI Fault: {last_line}",
            "traceback": trace,
        })
        sys.exit(1)

if __name__ == "__main__":
    web_cli.run(sys.argv[1:], emit_json) or main()
