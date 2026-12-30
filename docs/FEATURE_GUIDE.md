<!-- Auto-generated from mac_companion/Sources/Cadence/Settings/HelpAndSetupGuideView*.swift by scripts/generate_feature_guide.py -->
# Continuum Feature & Setup Guide

This reference mirrors Continuum's built-in **Help & Setup Guide** (`Settings › Help & Setup Guide`) and is refreshed automatically whenever the app is built.

## Contents

- **[1. Architecture & Media Libraries](#1-architecture--media-libraries)**
  - [How Music Services & Intelligence Graphs Interoperate](#how-music-services--intelligence-graphs-interoperate)
  - [Playlists & Generation Archive](#playlists--generation-archive)
- **[2. Playback, Track Rating & Ratings Sync](#2-playback-track-rating--ratings-sync)**
  - [Floating Mini Player & Unrated Track Nudge](#floating-mini-player--unrated-track-nudge)
  - [Bidirectional Ratings Sync & Conflict Resolution](#bidirectional-ratings-sync--conflict-resolution)
  - [Notifications & Menu Bar Status Indicators](#notifications--menu-bar-status-indicators)
- **[3. Automated Soundtracks & Studio Workflows](#3-automated-soundtracks--studio-workflows)**
  - [Flow Auto-Push & Sleep / Offline Resilience](#flow-auto-push--sleep--offline-resilience)
  - [Flow Vibe Archetypes & Rolling Retention](#flow-vibe-archetypes--rolling-retention)
  - [Picks & Personal Mixes](#picks--personal-mixes)
  - [Fit Workout Soundtracks (Hevy)](#fit-workout-soundtracks-hevy)
  - [Crate Digger Discovery](#crate-digger-discovery)
- **[4. Curation Engines & Acoustic Science](#4-curation-engines--acoustic-science)**
  - [AI Curators, Local LLMs & Zero-Key Fallback](#ai-curators-local-llms--zero-key-fallback)
  - [Curation Methods & Strategies](#curation-methods--strategies)
  - [Acoustic Loudness (LUFS) & Bayesian Skip Filtering](#acoustic-loudness-lufs--bayesian-skip-filtering)
- **[5. Remote Web, Docker & Security](#5-remote-web-docker--security)**
  - [Remote Web Access & Pairing](#remote-web-access--pairing)
  - [Security, Vault & Backups](#security-vault--backups)
- **[6. Customization, Export & Reference](#6-customization-export--reference)**
  - [Theme Studio, Appearance & Clock Format](#theme-studio-appearance--clock-format)
  - [Apple Music, Playlisty & Native M3U8 Export](#apple-music-playlisty--native-m3u8-export)
  - [Diagnostics, Health Checks & Logs](#diagnostics-health-checks--logs)
  - [Keyboard Shortcuts & Quick Actions](#keyboard-shortcuts--quick-actions)

---

## 1. Architecture & Media Libraries

### How Music Services & Intelligence Graphs Interoperate

*Understanding Required Libraries vs. Optional Neural & Cultural Graphs in Continuum.*

![Continuum Menu Bar Studio](images/menubar_popover.png)

#### Primary Music Library (Pick At Least 1)
Continuum curates playable music from your own tracks. Choose Plex Media Server (local FLAC/MP3 files with Track/Album tags), Navidrome (Subsonic server streaming), or Jellyfin. Enable up to two servers at once: one is the main server that Continuum curates from, and playlists can be published to both.

#### Acoustic Smoothing, Sonic Bridges & 5-Tier Fallback Cascade
Continuum features 5 configurable Sonic Bridge Modes (Off, Subtle, Balanced, Expressive, and Flow Reorder + Bridge). If AudioMuse-AI is enabled, it dynamically searches neural CLAP vectors to bridge widest energy transitions or resequence whole playlists for harmonic flow. If AudioMuse-AI is unreachable or disabled, Continuum automatically cascades across 5 fallback tiers: Plex Sonic ➔ Navidrome Subsonic ➔ ListenBrainz / Last.fm ➔ Local SQLite Acoustic Metadata (LUFS, BPM & Genre). Bridges are always theme-guarded and filtered to 90s–330s duration. With AudioMuse-AI on, you can also set Bridge Method to AudioMuse Song Path: it asks AudioMuse for a short route between the two songs around a gap (1 to 2 tracks, kept to the genres of either neighbor) and falls back to the standard search when no path fits.

#### Cultural & Crowd Graphs: Last.fm & ListenBrainz
Last.fm taps into global co-scrobbles to discover sound-alike artists and syncs your personal loved tracks. ListenBrainz provides open crowd graphs and canonical MusicBrainz IDs (MBIDs) without API rate limits. Both feed into the Crate Digger and Discovery Lens engines.

#### Koito & Self-Hosted ListenBrainz Mirrors (Primary or Backup)
Switch Primary Mode to Custom / Koito to use Koito or a self-hosted ListenBrainz server directly as your primary source (no listenbrainz.org account required), or expand Backup Mirror for automatic failover on primary errors or stale listens. Each server host is cached separately. Self-hosted mirrors supply listening history and top artists; collaborative filtering and MBID feedback remain exclusive to official ListenBrainz.

### Playlists & Generation Archive

*Manage active server playlists, inspect provenance, and browse past mixes.*

![Playlists and Generation Archive](images/studio_playlists_archive.png)

#### Active on Server & In-Place Updates
View active `[Continuum]` playlists on Plex, Navidrome, and Jellyfin, rate published mixes, inspect acoustic/AI provenance, or batch-select `[Continuum Fit]` playlists for cleanup.

#### Generation Archive & Reuse
Review historical tracklists, timestamps, and prompts cleanly isolated per push without mutating past snapshots when a recurring playlist updates in place.

---

## 2. Playback, Track Rating & Ratings Sync

### Floating Mini Player & Unrated Track Nudge

*Optional non-activating playback and 1–5★ rating controls outside the popover.*

![Floating Mini Player for Sonos and Plex](images/floating_mini_player.png)

#### Off by Default (3 Modes)
Choose Off, Unrated Track Nudge, or Floating Mini Player in Settings › Notifications, the Menu Bar ⋯ menu, right-click menu, or cycle with ⇧⌘M.

#### Unrated Track Nudge
Drops a non-activating rating pill under the menu bar icon when a track played for 30s+ finishes without a star rating. Auto-dismisses after 10s (pauses on hover) or right after you click a star—never stealing focus.

#### Floating Mini Player
Shows a borderless, always-on-top pill (auto-shrinks to Art & Title at rest; expands on hover or click with 88pt Retina art, scrubbable progress bar with hover timestamp and time remaining, 4-button playback controls, and 1–5★ ratings). Drag anywhere to move or quick-snap to any corner, and toggle Visual Nudge to subtly pulse when a finished track has no rating.

### Bidirectional Ratings Sync & Conflict Resolution

*Keep star ratings and hearts synced safely between Plex and Navidrome.*

![Bidirectional Plex and Navidrome Ratings Sync](images/ratings_sync.png)

#### Non-Destructive Fill-Missing Policy
Syncs star ratings (1–5★ / 2–10 scale) and Navidrome ♥ favorites across Plex and Navidrome without overwriting existing ratings when a track is only rated on one server.

#### How to Resolve Conflicts
Open Settings › Music Sources & Sync › Routing & Sync Rules (or click the amber Ratings Sync Conflicts item in the menu bar right-click menu). Under Bidirectional Ratings Sync › Conflicts, click Keep Plex or Keep Nav next to any track to apply that rating to both libraries.

#### Safety Guardrails
Ambiguous title matches and bulk rating clears are held back automatically so library ratings are never lost accidentally. Use Preview Changes to inspect proposed writes before applying.

### Notifications & Menu Bar Status Indicators

*At-a-glance health and staged-mix indicators on the macOS menu bar icon.*

#### Menu Bar Icon Colors (Idle / Green / Amber / Red)
Monochrome means idle and healthy. Green with a badge dot means a newly curated mix is staged for review. Amber indicates a warning (ratings sync conflict, Flow queued offline, or stale scrobble service). Red indicates a critical fault (main music server offline or AI provider HTTP 402 billing issue).

#### Right-Click Quick Actions
Right-click the Continuum menu bar icon to view active 🔴/🟠/🟢 status rows with tooltips and jump straight to the fix or review window.

#### macOS Notification Center
Configure Notification Center permissions, sounds, and per-event triggers (pushed mixes, Flow, Fit, Remote Web alerts) in Settings › Notifications.

---

## 3. Automated Soundtracks & Studio Workflows

### Flow Auto-Push & Sleep / Offline Resilience

*How your rolling soundtrack stays fresh even when your laptop is closed or offline.*

![Flow Living Context & Shift Timeline](images/studio_daily_cadence.png)

#### Custom Target Duration & Schedule Time
Use the 'Auto-Push' switch, 'Target:' duration menu (15m to 3h), and 'At:' schedule picker right on the Flow card in the menu bar popover.

#### Automatic Wake-from-Sleep Catch-Up
If your Mac is asleep at scheduled time (e.g. 7:00 AM), Continuum detects macOS wake notifications and immediately curates and pushes today's soundtrack as soon as your Mac wakes.

#### Offline Queue & Auto-Push on Reconnect
If curated while offline or when your server is unreachable, it is queued locally and pushed automatically via NWPathMonitor the moment connectivity returns.

#### Rate Today & Mix Feedback
Use the Rate Today pill in the Studio header, inline Up / OK / Down controls on Flow history rows, or the rating buttons (and right-click menu) inside Playlists & Archive › Active on Server and Generation Archive to rate a mix. Ratings on Flow mixes stay synced and steer Daily Rotate toward the methods you prefer at each time of day.

### Flow Vibe Archetypes & Rolling Retention

*How morning environment and vitals synthesize into 16 distinctive vibe presets.*

#### 16 Curated Presets
Athletic (Continuum Tempo, Heavy Iron, Kinetic Ignition, Steady Stride), Atmospheric (Analog Warmth, Golden Hour, Late Night Chill, Neon Drift), Cognitive (Ambient Horizon, Daylight Groove, Deep Synthesis, Flow-State Focus), and Restorative (Dream Drift, Low-Tide Recovery, Morning Momentum, Quiet Sanctuary).

#### Rolling Pruning
Keeps your configured retention window (default 5 days) and overwrites today's playlist cleanly upon re-roll.

### Picks & Personal Mixes

*Zero-LLM daily genre pills and in-place library mixes.*

![Picks and Personal Mixes](images/studio_cadence_picks.png)

#### Zero-LLM Genre Picks
Inspect live rotating genre pills generated from your library with configurable Picks track counts, artist diversity rules, and optional cover-art tinting.

#### Personal Mixes
Publish and refresh Rediscover, Daily Mix, On Repeat, Fresh Arrivals, and Bass & Beats directly into Plex, Navidrome, or Jellyfin on your chosen schedule.

### Fit Workout Soundtracks (Hevy)

*Duration-, intensity-, and genre-matched mixes for your strength routines.*

![Fit Hevy Workout Playlists](images/studio_cadence_fit.png)

#### Routine & Duration Pacing
Connect a Hevy API key to match each routine's duration (with configurable time padding) to Plateau, Interval Wave, Pyramid Ramp, Deload Flow, Fast Relay, or DJ Beatmatch pacing.

#### Target Server & Genre Steering
Override which server(s) receive `[Continuum Fit]` playlists (`FIT_PUSH_TARGETS`) and steer routines toward specific genres.

### Crate Digger Discovery

*Unearth forgotten library gems and unowned benchmark albums via your artist graph.*

![Crate Digger Discovery Engine](images/studio_crate_digger.png)

#### Similar Artist Graph
Sync your artist similarity graph from Last.fm and ListenBrainz and filter recommendations by Library, Roots, Contemporaries, Next-Wave, Style, or Wish List lenses.

#### Curate From Unheard Favorites
Add discovered genres or artists directly into a custom AI DJ prompt view or build a library-only rediscovery mix.

---

## 4. Curation Engines & Acoustic Science

### AI Curators, Local LLMs & Zero-Key Fallback

*Zero-lock-in intelligence: offline Smart DJ, Local LLMs, or cloud Dual Shootout comparison.*

![AI DJ Studio & Vibe Archetypes](images/studio_ai_dj.png)

#### Zero-Key Offline Smart DJ & Local LLMs (LM Studio / Ollama)
Works 100% offline with zero API keys using LUFS loudness, BPM, Camelot harmonic flow, and AudioMuse-AI or local acoustic embeddings. Optionally enable Local LLM (LM Studio, Ollama, or any OpenAI-compatible LAN endpoint) for prompt-driven curation, natural-language library queries, and zero-cost Dual Shootout comparison.

#### Google Gemini (Recommended Fast/Low-Cost Tier)
Create an API key at https://aistudio.google.com/app/apikey. Gemini 3.5 Flash Lite and 3.8 Flash curate candidate pools in ~1.5 seconds with an available Google AI Studio free tier.

#### OpenAI ChatGPT & Anthropic Claude (Optional Providers)
Optionally add an OpenAI API key (platform.openai.com) or Anthropic Claude key (console.anthropic.com) as your primary engine or Dual Shootout partner. Any single provider works independently.

#### Dual A/B Shootout (Any Two Providers)
When two or more providers are enabled (including Local LLM / LM Studio), 'Dual Shootout' runs your default engine and one partner (choose it under Shootout Partner) in parallel, so at most two are queried. 'Automatic' pairs your default with the next enabled provider (Gemini, then ChatGPT, then Claude, then Local LLM). If one arm is offline or times out, the shootout delivers the surviving mix instead of erroring out.

#### Choosing a Provider: Read Your Own Numbers
The comparison table in AI Curators is measured from your usage over the last 30 days: average estimated cost per call, average response time, and how often you pushed each provider's mix in a Dual Shootout. Dashes fill in as you use each provider. It is not a quality benchmark, so run a few shootouts and let your own picks decide. To keep costs down, run Local LLM / Gemini Flash Lite as default and save Dual Shootout for big sessions.

### Curation Methods & Strategies

*Choose how AI DJ, Flow, and Fit mine signals and shape playlist flow.*

#### AI DJ Curation Methods
• Adaptive (Default): The all-rounder—blends your favorites, listening history, and prompt mood.
• Sonic Chain: Starts with a few great songs and chains sound-alike tracks one by one for radio-style flow.
• Deep Dynamics: Connects favorites to overlooked gems in your library that share a similar feel and rich sound.
• Album Vault: Skips greatest-hits compilations to spotlight full album cuts and critic-acclaimed records.
• Instrumental Flow: Favors vocal-free, relaxed tracks—ideal for deep focus, reading, or studying.
• External Radar: Brings in ListenBrainz picks, artist connections, and what you usually play at this hour.
• Bass Showcase: Spotlights sub-bass extension, mid-bass punch, bass texture, and wide dynamic headroom.
• DJ Beatmatch: Instant offline BPM corridor and Camelot harmonic flow without cloud AI latency.
• AI Rotate: Automatically cycles through AI curation methods from mix to mix without repeating back-to-back.

#### Flow Methods
• Context Archetype (Default): Matches music to your sleep and recovery, local weather, workouts, and weekday.
• Circadian Mirror: Mirrors the artists and moods you naturally play around this hour (falls back cleanly if history is thin).
• Picks Hybrid: Starts with your top Continuum Pick genre for today and adjusts energy to how recovered you feel.
• Sonic Drift: Starts from a recent favorite song and drifts smoothly into similar-sounding tracks.
• Bass Showcase: Curates a low-end headphone showcase across sub-bass, punch, bass texture, and warm grooves.
• Daily Rotate: Automatically switches between methods day by day so daily mixes never feel repetitive.

#### Fit Workout Methods
• Auto Routine (Default): Automatically picks the best pacing from your Hevy routine, today's activity, and your recovery score.
• Plateau: Keeps a steady, locked-in tempo from warm-up through the final set.
• Interval Wave: Alternates intense bursts with active-recovery grooves—great for circuits, HIIT, and cardio.
• Pyramid Ramp: Starts easy, builds steadily toward your hardest sets, and eases back down at the end.
• Deload Flow: Keeps energy smooth and easy on the ears for mobility work or recovery days.
• Fast Relay: Builds an instant workout mix straight from your library without waiting on cloud AI.
• DJ Beatmatch: Instant offline BPM corridor and Camelot harmonic flow without cloud AI latency.
• Auto Rotate: Cycles Plateau, Interval Wave, and Pyramid Ramp across sessions (switches to Deload Flow if you need rest).

#### Personal Mixes (Inside Picks)
• Rediscover: Loved or frequent tracks you haven't played in months, automatically relaxing the age window if your library is newer.
• Daily Mix: An anchor artist plus two closest neighbors, rotating weekly across your top 20 artists.
• On Repeat: Your true 30-day play velocity instead of lifetime play counts.
• Fresh Arrivals: Recent library additions or new releases, sorting unheard tracks first.
• All Personal Mixes update in place on Plex, Navidrome, and Jellyfin, with optional per-mix auto-publish.

### Acoustic Loudness (LUFS) & Bayesian Skip Filtering

*How broadcast loudness and negative skip telemetry ensure optimal pacing.*

#### ITU-R BS.1770 Broadcast Loudness
Reads track loudness in LUFS and dynamic range in LRA. Era-normalized scoring prevents pre-1995 classics from being excluded due to modern loudness war mastering.

#### Bayesian Skip Penalties
Tracks with high plays but frequent skips are penalized via Bayesian probability. Tracks with ≥3 skips exceeding 1.5x play count in 90 days are quarantined.

#### Multi-Source BPM & Camelot Key Hydration
Hydrates tempo and Camelot harmonic keys in precedence order: AudioMuse-AI -> Navidrome file tags -> isolated Deezer Public API fallback (lazy on shortlisted candidates with circuit-breaker protection). Zero-LLM DJ Beatmatch and Tempo Alignment (Off / Auto / Strict across 6 BPM corridors) blend BPM & Camelot smoothness with Sonic Graph similarity, and fall back to Sonic & Energy flow when BPM coverage is under 30% or LLMs are offline.

---

## 5. Remote Web, Docker & Security

### Remote Web Access & Pairing

*Control Continuum from phones, tablets, or another Mac on your LAN or Tailscale.*

![Continuum Web Studio](images/web_studio.png)

![Continuum Mobile Remote Controller](images/web_remote_mobile.png)

#### Network & Pairing Key
Enable Remote Web Access, keep connections scoped to trusted LAN or Tailscale subnets, and pair devices via a 5-minute one-time code or pairing key.

#### Per-Device Edit Switch
Newly paired browsers start read-only (generate, review, and push stay available while Settings, schedules, and deletes remain locked unless you enable Edit for that device).

#### Optional LAN HTTPS
Turn on self-signed HTTPS in Remote Web Access when accessing over a shared LAN so browser sessions remain encrypted.

#### Host Mode & Remote Mac Client
Switch a dedicated Mac to Host Mode (or deploy docker/docker-compose.yml with --daemon) for a 24/7 scheduler + Web UI + Mac Companion HTTPS server. Pair laptops in Remote Client mode using an 8-character Mac Companion code for full native macOS UX and admin control over LAN or Tailscale.

#### Private LAN / VPN Only — Do Not Expose Publicly
Never port-forward port 8765 or expose Continuum (or CADENCE_HEADLESS_ADMIN=1) to the public internet. Keep access restricted to your trusted LAN or private VPN (Tailscale / WireGuard). Provided as-is under GPLv3 with no warranty or liability.

### Security, Vault & Backups

*Zero-plaintext secret storage and local key management.*

#### Encrypted Credential Vault
API tokens and passwords are encrypted at rest inside vault.enc using PBKDF2-derived keys and an HMAC-SHA256 stream cipher—never written to plaintext .env files.

#### macOS Keychain Auto-Unlock
Saving your master passphrase into the macOS Keychain lets background schedules and headless CLI actions unlock credentials automatically at login.

#### Save Never Erases Secrets
Saving general Settings leaves stored API tokens untouched unless you explicitly clear or replace a secret field.

---

## 6. Customization, Export & Reference

### Theme Studio, Appearance & Clock Format

*Customize palettes, typography scale, light/dark appearance, and time formatting.*

![Darkroom Monochrome Theme Studio](images/theme_presets.png)

#### Built-In, Dynamic Wallpaper & Bespoke Palettes
Pick any built-in palette, sync colors automatically from your macOS desktop wallpaper (with 4 harmony modes and optional 4% surface tint), or open the Palette Designer to customize colors for Light and Dark modes.

#### Interface Density & Text Scale
Use the Studio Aa menu or Theme Studio to switch between Comfortable (default) and Compact padding, paired with 0pt–+3pt text scaling that tightens margins slightly at larger text sizes so columns stay readable without horizontal scrolling.

#### Status Colors Stay Semantic
Live operational badges (green online, amber notice, red offline) never shift hue with your theme so health telemetry always stays unambiguous.

#### Web Remote Parity
The Remote Web Access PWA mirrors your active desktop theme and 12h/24h clock preference automatically.

### Apple Music, Playlisty & Native M3U8 Export

*Send curated playlists to Apple Music or export offline .m3u8 / .plif files.*

#### Recommended: Interactive .plif Preview (Mac)
Keep Default Handoff Action set to 'Open .plif in Playlisty (Interactive Preview)'. Clicking 'Send to Playlisty' opens the mix directly in Playlisty for Apple Music with zero Siri Shortcuts or macOS privacy popups, preserving playlist title, album tags, and description.

#### Optional: Send / Save to All & iPhone/iPad Import
Enable 'Auto-export Daily Continuous & published mixes to iCloud Drive' to keep iCloud Drive/Cadence/Playlists/latest/ up to date (with configurable Auto-Export Scope, Keep cap, and Max Age auto-pruning).
• On iPhone/iPad: Open Files › iCloud Drive › Cadence › Playlists › latest and share `[Continuum] - Flow.plif` to Playlisty (iOS Playlisty also supports Replace Mode to update the playlist in place), or attach an iOS Shortcuts Automation (App 'Music' Is Opened or Time of Day → File `[Continuum] - Flow.m3u8` → Run 'Continuum to Apple Music').

#### Optional: Signed Siri Shortcuts
In Settings › Music Sources & Sync › Apple Music & Playlisty Handoff, click 'Install Signed Shortcuts…' to generate and Apple-sign 'Continuum to Apple Music' into iCloud Drive for iOS/CLI workflows.

#### Standard M3U8 Playlists
Download standard Extended M3U8 playlists (via 'Export .m3u8' or ⌘E) to import directly into Apple Music / iTunes library (File › Library › Import Playlist), VLC, or portable media players without local path dependencies.

### Diagnostics, Health Checks & Logs

*Verify servers, run offline unit tests, and export scrubbed diagnostic bundles.*

#### Run Health Check
Tests live reachability across Plex, Navidrome, Jellyfin, Hevy, Gemini, AudioMuse-AI, and the local SQLite library.

#### Offline Unit Test Gate
Run Unit Tests executes the hermetic Python test suite against isolated temporary sandboxes—never touching your live database or credentials.

#### Log Filtering & Bundles
Filter cadence.log by category ([AI], [PULSE], [SYNC], [ERRORS]) or download a clean diagnostics bundle for troubleshooting.

### Keyboard Shortcuts & Quick Actions

*Active across Studio and Review windows.*

| Shortcut | Action | Details |
|---|---|---|
| `⌘,` | **Open Studio & Tools** | Opens the main Studio Hub. |
| `⇧⌘M` | **Cycle Mini Player Mode** | Cycles Floating Mini Player & Unrated Track Nudge between Off, Unrated Track Nudge, and Floating Mini Player. |
| `Space` | **Play / Pause Active Track** | Toggles playback when a Continuum window is focused and no text field is active. |
| `1–5 / 0` | **Quick-Rate Active Track** | Rates the playing track 1–5★ (pressing the current star or 0 clears the rating) whenever no text field is active. |
| `← / →` | **Previous / Next Track** | Skips tracks with ← / → in the Menu Bar Popover or Floating Mini Player, or ⌘← / ⌘→ from Studio. |
| `⌘#` | **Switch Studio Tabs (⌘1–⌘7)** | Jumps directly across top-level Studio tabs in left-to-right order (AI DJ, Flow, Fit, Picks, Crate Digger, Playlists & Archive, Settings). |
| `⌘↩` | **Push Active Playlist** | Publishes the currently selected staged playlist to active destinations. |
| `⌘R` | **Re-roll Mix** | Regenerates the staged playlist with fresh track selections. |
| `⌘⌫` | **Discard Mix** | Discards the staged mix and closes Review. |
| `⌘1 / ⌘2` | **Select Candidate A or B** | Switches between Candidate A and Candidate B in Dual Shootout. |
| `⌘B` | **Push Both Candidates** | Publishes both mixes with distinct model suffixes. |
| `⌘F` | **Focus Search** | Focuses routine filter search in Hevy Workouts. |
