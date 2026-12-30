import SwiftUI

extension HelpAndSetupGuideView {
    // MARK: - Guide 8: Theme Studio & Palettes
    var themeStudioCard: some View {
        SettingsBubbleCard(
            title: "Theme Studio, Appearance & Clock Format",
            subtitle: "Customize palettes, typography scale, light/dark appearance, and time formatting.",
            icon: "paintpalette.fill",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "1", title: "Built-In, Dynamic Wallpaper & Bespoke Palettes", detail: "Pick any built-in palette, sync colors automatically from your macOS desktop wallpaper (with 4 harmony modes and optional 4% surface tint), or open the Palette Designer to customize colors for Light and Dark modes.")
                helpStepRow(number: "2", title: "Interface Density & Text Scale", detail: "Use the Studio Aa menu or Theme Studio to switch between Comfortable (default) and Compact padding, paired with 0pt–+3pt text scaling that tightens margins slightly at larger text sizes so columns stay readable without horizontal scrolling.")
                helpStepRow(number: "3", title: "Status Colors Stay Semantic", detail: "Live operational badges (green online, amber notice, red offline) never shift hue with your theme so health telemetry always stays unambiguous.")
                helpStepRow(number: "4", title: "Web Remote Parity", detail: "The Remote Web Access PWA mirrors your active desktop theme and 12h/24h clock preference automatically.")
            }
        }
    }

    // MARK: - Guide 9: Security, Vault & Backups
    var securityCard: some View {
        SettingsBubbleCard(
            title: "Security, Vault & Backups",
            subtitle: "Zero-plaintext secret storage and local key management.",
            icon: "lock.shield.fill",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "1", title: "Encrypted Credential Vault", detail: "API tokens and passwords are encrypted at rest inside vault.enc using PBKDF2-derived keys and an HMAC-SHA256 stream cipher—never written to plaintext .env files.")
                helpStepRow(number: "2", title: "macOS Keychain Auto-Unlock", detail: "Saving your master passphrase into the macOS Keychain lets background schedules and headless CLI actions unlock credentials automatically at login.")
                helpStepRow(number: "3", title: "Save Never Erases Secrets", detail: "Saving general Settings leaves stored API tokens untouched unless you explicitly clear or replace a secret field.")
            }
        }
    }

    // MARK: - Guide 10: Diagnostics & Logs
    var diagnosticsCard: some View {
        SettingsBubbleCard(
            title: "Diagnostics, Health Checks & Logs",
            subtitle: "Verify servers, run offline unit tests, and export scrubbed diagnostic bundles.",
            icon: "waveform.path.ecg.rectangle",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "1", title: "Run Health Check", detail: "Tests live reachability across Plex, Navidrome, Jellyfin, Hevy, Gemini, AudioMuse-AI, and the local SQLite library.")
                helpStepRow(number: "2", title: "Offline Unit Test Gate", detail: "Run Unit Tests executes the hermetic Python test suite against isolated temporary sandboxes—never touching your live database or credentials.")
                helpStepRow(number: "3", title: "Log Filtering & Bundles", detail: "Filter cadence.log by category ([AI], [PULSE], [SYNC], [ERRORS]) or download a clean diagnostics bundle for troubleshooting.")
            }
        }
    }

    // MARK: - Guide 11: Remote Web Access
    var remoteWebCard: some View {
        SettingsBubbleCard(
            title: "Remote Web Access & Pairing",
            subtitle: "Control Continuum from phones, tablets, or another Mac on your LAN or Tailscale.",
            icon: "iphone.and.arrow.forward",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "1", title: "Network & Pairing Key", detail: "Enable Remote Web Access, keep connections scoped to trusted LAN or Tailscale subnets, and pair devices via a 5-minute one-time code or pairing key.")
                helpStepRow(number: "2", title: "Per-Device Edit Switch", detail: "Newly paired browsers start read-only (generate, review, and push stay available while Settings, schedules, and deletes remain locked unless you enable Edit for that device).")
                helpStepRow(number: "3", title: "Optional LAN HTTPS", detail: "Turn on self-signed HTTPS in Remote Web Access when accessing over a shared LAN so browser sessions remain encrypted.")
                helpStepRow(number: "4", title: "Host Mode & Remote Mac Client", detail: "Switch a dedicated Mac to Host Mode (or deploy docker/docker-compose.yml with --daemon) for a 24/7 scheduler + Web UI + Mac Companion HTTPS server. Pair laptops in Remote Client mode using an 8-character Mac Companion code for full native macOS UX and admin control over LAN or Tailscale.")
                helpStepRow(number: "5", title: "Private LAN / VPN Only — Do Not Expose Publicly", detail: "Never port-forward port 8765 or expose Continuum (or CADENCE_HEADLESS_ADMIN=1) to the public internet. Keep access restricted to your trusted LAN or private VPN (Tailscale / WireGuard). Provided as-is under GPLv3 with no warranty or liability.")
            }
        }
    }

    // MARK: - Guide 12: Bidirectional Ratings Sync & Conflict Resolution
    var ratingsSyncCard: some View {
        SettingsBubbleCard(
            title: "Bidirectional Ratings Sync & Conflict Resolution",
            subtitle: "Keep star ratings and hearts synced safely between Plex and Navidrome.",
            icon: "arrow.triangle.swap",
            accentColor: .indigo
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "1", title: "Non-Destructive Fill-Missing Policy", detail: "Syncs star ratings (1–5★ / 2–10 scale) and Navidrome ♥ favorites across Plex and Navidrome without overwriting existing ratings when a track is only rated on one server.")
                helpStepRow(number: "2", title: "How to Resolve Conflicts", detail: "Open Settings › Music Sources & Sync › Routing & Sync Rules (or click the amber Ratings Sync Conflicts item in the menu bar right-click menu). Under Bidirectional Ratings Sync › Conflicts, click Keep Plex or Keep Nav next to any track to apply that rating to both libraries.")
                helpStepRow(number: "3", title: "Safety Guardrails", detail: "Ambiguous title matches and bulk rating clears are held back automatically so library ratings are never lost accidentally. Use Preview Changes to inspect proposed writes before applying.")
            }
        }
    }

    // MARK: - Guide 13: Notifications & Menu Bar Indicators
    var notificationsCard: some View {
        SettingsBubbleCard(
            title: "Notifications & Menu Bar Status Indicators",
            subtitle: "At-a-glance health and staged-mix indicators on the macOS menu bar icon.",
            icon: "bell.badge.fill",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "●", title: "Menu Bar Icon Colors (Idle / Green / Amber / Red)", detail: "Monochrome means idle and healthy. Green with a badge dot means a newly curated mix is staged for review. Amber indicates a warning (ratings sync conflict, Flow queued offline, or stale scrobble service). Red indicates a critical fault (main music server offline or AI provider HTTP 402 billing issue).")
                helpStepRow(number: "▸", title: "Right-Click Quick Actions", detail: "Right-click the Continuum menu bar icon to view active 🔴/🟠/🟢 status rows with tooltips and jump straight to the fix or review window.")
                helpStepRow(number: "🔔", title: "macOS Notification Center", detail: "Configure Notification Center permissions, sounds, and per-event triggers (pushed mixes, Flow, Fit, Remote Web alerts) in Settings › Notifications.")
            }
        }
    }

    // MARK: - Guide 14: Floating Mini Player & Unrated Track Nudge
    var floatingPlayerCard: some View {
        SettingsBubbleCard(
            title: "Floating Mini Player & Unrated Track Nudge",
            subtitle: "Optional non-activating playback and 1–5★ rating controls outside the popover.",
            icon: "pip.enter",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "1", title: "Off by Default (3 Modes)", detail: "Choose Off, Unrated Track Nudge, or Floating Mini Player in Settings › Notifications, the Menu Bar ⋯ menu, right-click menu, or cycle with ⇧⌘M.")
                helpStepRow(number: "2", title: "Unrated Track Nudge", detail: "Drops a non-activating rating pill under the menu bar icon when a track played for 30s+ finishes without a star rating. Auto-dismisses after 10s (pauses on hover) or right after you click a star—never stealing focus.")
                helpStepRow(number: "3", title: "Floating Mini Player", detail: "Shows a borderless, always-on-top pill (auto-shrinks to Art & Title at rest; expands on hover or click with 88pt Retina art, scrubbable progress bar with hover timestamp and time remaining, 4-button playback controls, and 1–5★ ratings). Drag anywhere to move or quick-snap to any corner, and toggle Visual Nudge to subtly pulse when a finished track has no rating.")
            }
        }
    }

    // MARK: - Guide 15: Picks & Personal Mixes
    var picksMixesCard: some View {
        SettingsBubbleCard(
            title: "Picks & Personal Mixes",
            subtitle: "Zero-LLM daily genre pills and in-place library mixes.",
            icon: "music.quarternote.3",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "1", title: "Zero-LLM Genre Picks", detail: "Inspect live rotating genre pills generated from your library with configurable Picks track counts, artist diversity rules, and optional cover-art tinting.")
                helpStepRow(number: "2", title: "Personal Mixes", detail: "Publish and refresh Rediscover, Daily Mix, On Repeat, Fresh Arrivals, and Bass & Beats directly into Plex, Navidrome, or Jellyfin on your chosen schedule.")
            }
        }
    }

    // MARK: - Guide 16: Fit Workout Soundtracks (Hevy)
    var fitWorkoutsCard: some View {
        SettingsBubbleCard(
            title: "Fit Workout Soundtracks (Hevy)",
            subtitle: "Duration-, intensity-, and genre-matched mixes for your strength routines.",
            icon: "figure.strengthtraining.traditional",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "1", title: "Routine & Duration Pacing", detail: "Connect a Hevy API key to match each routine's duration (with configurable time padding) to Plateau, Interval Wave, Pyramid Ramp, Deload Flow, Fast Relay, or DJ Beatmatch pacing.")
                helpStepRow(number: "2", title: "Target Server & Genre Steering", detail: "Override which server(s) receive `[Continuum Fit]` playlists (`FIT_PUSH_TARGETS`) and steer routines toward specific genres.")
            }
        }
    }

    // MARK: - Guide 17: Crate Digger Discovery
    var crateDiggerCard: some View {
        SettingsBubbleCard(
            title: "Crate Digger Discovery",
            subtitle: "Unearth forgotten library gems and unowned benchmark albums via your artist graph.",
            icon: "magnifyingglass.circle.fill",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "1", title: "Similar Artist Graph", detail: "Sync your artist similarity graph from Last.fm and ListenBrainz and filter recommendations by Library, Roots, Contemporaries, Next-Wave, Style, or Wish List lenses.")
                helpStepRow(number: "2", title: "Curate From Unheard Favorites", detail: "Add discovered genres or artists directly into a custom AI DJ prompt view or build a library-only rediscovery mix.")
            }
        }
    }

    // MARK: - Guide 18: Playlists & Generation Archive
    var playlistsArchiveCard: some View {
        SettingsBubbleCard(
            title: "Playlists & Generation Archive",
            subtitle: "Manage active server playlists, inspect provenance, and browse past mixes.",
            icon: "tray.full.fill",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "1", title: "Active on Server & In-Place Updates", detail: "View active `[Continuum]` playlists on Plex, Navidrome, and Jellyfin, rate published mixes, inspect acoustic/AI provenance, or batch-select `[Continuum Fit]` playlists for cleanup.")
                helpStepRow(number: "2", title: "Generation Archive & Reuse", detail: "Review historical tracklists, timestamps, and prompts cleanly isolated per push without mutating past snapshots when a recurring playlist updates in place.")
            }
        }
    }
}
