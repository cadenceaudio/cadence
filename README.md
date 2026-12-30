<p align="center">
  <img src="docs/images/brand_icon.png" alt="Continuum Icon" width="84" />
</p>

<h1 align="center">Continuum</h1>

<p align="center">
  <strong>A native macOS menu-bar DJ studio, Sonos/Plex mini player &amp; library sync companion for Plex (Plexamp), Navidrome, and Jellyfin.</strong>
</p>

<p align="center">
  <a href="https://github.com/continuumapp/continuum/releases/latest"><strong>⬇ Download macOS App (.dmg)</strong></a> ·
  <a href="docs/DOCKER_DEPLOY.md"><strong>🐳 Docker Deploy Guide</strong></a> ·
  <a href="docs/FEATURE_GUIDE.md"><strong>📖 Feature &amp; Setup Guide</strong></a> ·
  <a href="https://buymeacoffee.com/fir3byrd"><strong>☕ Buy Me a Coffee</strong></a>
</p>

- **Live Sonos & Plex 1–5★ Rating:** Rate and control tracks playing on Sonos (via Plex), Plexamp, or Navidrome straight from your macOS menu bar or Floating Mini Player.
- **Bidirectional Plex ↔ Navidrome Ratings Sync:** Keep star ratings and Navidrome favorites synced both ways with safe conflict resolution.
- **Daily Soundtracks & Workout Mixes:** Auto-curate morning, afternoon, and evening mixes (weather, season, and time-of-day patterns) plus Hevy workout playlists.
- **24/7 Docker Host & Mobile Web Remote:** Run headless in Docker and control playback, ratings, and curation from any phone or browser.
- **Works With or Without Cloud AI Keys:** Run 100% offline with the built-in acoustic engine (no LLM needed), connect a local LLM (LM Studio / Ollama), or add optional cloud keys (Gemini, OpenAI, Claude).

<p align="center">
  <img src="docs/images/menubar_popover.png" alt="Continuum Menu Bar Studio (Darkroom Monochrome)" width="520" />
</p>

---

## What Continuum Actually Does

### 1. Floating Mini Player & Live Sonos / Plex 1–5★ Rating
Control and rate what's playing on **Sonos (via Plex)**, **Plexamp**, or **Navidrome** without opening a full music app:
* **Rate Sonos & Plex Tracks Instantly:** Click 1–5★ stars or press `1–5` / `0` / `Space` / `← →` right from the menu bar popover or the borderless **Floating Mini Player**—written straight back to your server in real time.
* **Unrated Track Nudge:** Optionally drops a subtle non-activating pill when a track plays 30s+ with no rating, so you never lose track of songs you loved while working.

<p align="center">
  <img src="docs/images/floating_mini_player.png" alt="Floating Mini Player rating a Sonos Plex track" width="540" />
</p>

### 2. Bidirectional Plex ↔ Navidrome Ratings Sync
If you run both **Plex** and **Navidrome** against the same music library, keeping track ratings in sync has always been painful—no other tool syncs ratings both ways between them. Continuum does:
* **Non-Destructive Fill-Missing Sync:** Syncs 1–5★ star ratings and Navidrome ♥ favorites across Plex and Navidrome without overwriting existing ratings when a track is only rated on one server.
* **Safe Conflict Resolution:** When a track has *different* ratings on Plex vs. Navidrome, Continuum holds the conflict instead of guessing—letting you preview proposed writes and click **Keep Plex** or **Keep Nav** per track.

![Bidirectional Plex and Navidrome Ratings Sync Preview & Conflict Resolver](docs/images/ratings_sync.png)

### 3. Flow: Automated Soundtracks That Adapt to Your Day
Instead of static "Daily Mix" playlists, **Flow** builds morning, afternoon, and evening soundtracks across **16 vibe archetypes** (`Kinetic Ignition`, `Analog Warmth`, `Neon Drift`, `Daylight Groove`, `Dream Drift`, and more):
* **Weather, Season & Circadian Dayparts:** Adjusts energy and mood to your local forecast (Open-Meteo), astronomical season, scheduled morning/afternoon/evening shifts, and your own time-of-day listening history (*Circadian Mirror*)—no wearables required, with automatic catch-up if your Mac was asleep or offline.
* **In-Place Updates & Retention:** Refreshes continuous playlists in place on Plex, Navidrome, and Jellyfin, or keeps a configurable rolling history window.

![Flow Living Context & Shift Timeline](docs/images/studio_daily_cadence.png)

### 4. AI DJ & Zero-Key Acoustic Engine
Describe any mood, era, or activity in plain English—or pick an archetype—and Continuum curates a flow-ordered playlist from **your own library**:
* **Use Cloud AI, Local LLMs, or Zero Keys:** Works with **Google Gemini**, **OpenAI**, **Anthropic Claude**, **Local LLMs (LM Studio / Ollama)**, or the 100% offline **Zero-Key Smart DJ / DJ Beatmatch** engine.
* **Loudness, BPM & Camelot Flow:** Analyzes `LUFS` loudness and `LRA` dynamics to prevent jarring volume jumps (`≤ 3.5 dB`), hydrates BPM and Camelot keys (AudioMuse-AI, Navidrome tags, optional Deezer fallback), and sequences tracks for smooth transitions.
* **5-Tier Sonic Bridges:** Automatically inserts harmonic transition tracks across **AudioMuse-AI → Plex Sonic → Navidrome → ListenBrainz / Last.fm → Local SQLite Acoustics**.

![AI DJ Studio & 16 Vibe Archetypes](docs/images/studio_ai_dj.png)

### 5. Fit (Hevy Workout Playlists)
Connect **Hevy** to automatically generate workout mixes matched to your programmed routines, exercise focus, and session duration (with configurable warm-up/cooldown pacing and per-routine genre steering).

![Fit Hevy Workout Routines](docs/images/studio_cadence_fit.png)

### 6. Crate Digger, Picks & Theme Studio
* **Crate Digger & Picks:** Maps your library against Last.fm / ListenBrainz artist graphs to surface overlooked library gems (*Dust Off Library*) and unowned albums (*Beyond Library*), alongside rotating genre spotlights and **Bayesian Skip Quarantine**.
* **Theme Studio:** Built-in palettes (including **Darkroom Monochrome** shown above) plus dynamic macOS desktop wallpaper color extraction.
* **Encrypted Credential Vault:** All API keys, server tokens, and passwords are encrypted at rest in `vault.enc` (AES + PBKDF2)—never stored in plaintext config files.

<p align="center">
  <img src="docs/images/studio_crate_digger.png" alt="Crate Digger Discovery" width="49%" />
  <img src="docs/images/theme_presets.png" alt="Theme Studio" width="49%" />
</p>

### 7. Docker Host, Web Studio & Mobile `#remote`
Run Continuum 24/7 in Docker (`python:3.12-slim`, zero pip dependencies) and control playback, ratings, curation, and passphrase-gated vault settings from any browser or phone. See [`docs/DOCKER_DEPLOY.md`](docs/DOCKER_DEPLOY.md) for the 5-minute setup & self-test guide.

<p align="center">
  <img src="docs/images/web_studio.png" alt="Continuum Web Studio" width="72%" />
  <img src="docs/images/web_remote_mobile.png" alt="Mobile Remote Controller" width="25%" />
</p>

---

## Requirements & Optional Companion Tools

- **Platform:** macOS 13+ (Apple Silicon) for the native app, or Docker Engine + Compose v2 for headless host mode.
- **Music Server (Required — pick at least 1):**
  - [**Plex Media Server**](https://www.plex.tv/media-server-downloads/) (+ [Plexamp](https://www.plex.tv/plexamp/)) — *Continuum setup:* Server URL + Plex Token in **Settings → Music Sources & Sync**.
  - [**Navidrome**](https://www.navidrome.org/) ([GitHub](https://github.com/navidrome/navidrome)) — *Continuum setup:* Server URL + username/password (Subsonic API) in **Settings → Music Sources & Sync**.
  - [**Jellyfin**](https://jellyfin.org/) ([GitHub](https://github.com/jellyfin/jellyfin)) — *Continuum setup:* Server URL + API key in **Settings → Music Sources & Sync**.
- **Optional Audio, Playback & Discovery Tools** *(install via each project's own docs; Continuum only needs the connection details below)*:
  - [**AudioMuse-AI**](https://github.com/NeptuneHub/AudioMuse-AI) — optional neural CLAP sonic bridges & Song Path transitions. *Continuum setup:* enable AudioMuse-AI and enter its URL (e.g. `http://<host>:8000`) + optional token in **Settings → Music Sources & Sync → Sonic & Crowd Graphs**.
  - **Sonos** (playing Plex on the same LAN) — auto-discovered via local SSDP/UPnP for live 1–5★ rating & playback controls; no extra software required.
  - [**Last.fm**](https://www.last.fm/api/account/create) — optional artist similarity & loved-track sync. *Continuum setup:* API key + username.
  - [**ListenBrainz**](https://listenbrainz.org/) ([GitHub](https://github.com/metabrainz/listenbrainz-server)) or self-hosted [**Koito**](https://github.com/gabehf/koito) — optional crowd graphs & listening history. *Continuum setup:* username/token (or custom Koito URL).
  - [**Hevy**](https://www.hevyapp.com/) (Hevy Pro) — optional workout routine sync for **Fit**. *Continuum setup:* Hevy API key in **Settings → Fit**.
- **Optional AI Curators** *(100% optional — the Zero-Key offline acoustic engine works out of the box)*:
  - **Local LLMs:** [**LM Studio**](https://lmstudio.ai/) or [**Ollama**](https://ollama.com/) — *Continuum setup:* OpenAI-compatible base URL (e.g. `http://localhost:1234/v1` or `http://localhost:11434/v1`) + model ID in **Settings → AI Curators → Local LLM**.
  - **Cloud LLMs:** [**Google AI Studio (Gemini)**](https://aistudio.google.com/app/apikey), [**OpenAI**](https://platform.openai.com/api-keys), or [**Anthropic Claude**](https://console.anthropic.com/) — *Continuum setup:* paste your API key in **Settings → AI Curators** (encrypted in `vault.enc`).
- **Built-in (no account needed):** Weather uses [Open-Meteo](https://open-meteo.com/) automatically.

---

## Quick Start

### 1. Prebuilt macOS App (Recommended)
1. Download the latest `Continuum-<version>-arm64.dmg` from [**GitHub Releases**](https://github.com/continuumapp/continuum/releases/latest) and drag **Continuum.app** into **Applications**.
2. Because the app is ad-hoc signed, clear macOS download quarantine once before opening:
   ```bash
   xattr -dr com.apple.quarantine /Applications/Continuum.app
   ```
3. Launch Continuum—the **Setup Wizard** opens automatically. For offline curation with no API keys, choose **Zero-Key Smart DJ** or point **Local LLM** at LM Studio / Ollama.

### 2. Build from Source (macOS)
```bash
cd mac_companion
./build_app.sh --public   # builds Continuum.app, runs tests, and launches in the menu bar
```

### 3. Docker Host + Web UI
Follow [**`docs/DOCKER_DEPLOY.md`**](docs/DOCKER_DEPLOY.md) to spin up `docker/docker-compose.yml` with persistent `/data`, `/backups`, and browser-based vault admin (`CADENCE_HEADLESS_ADMIN=1`).

> [!CAUTION]
> **Private LAN / VPN Only — Do Not Expose to the Public Internet:** Continuum's Web UI, Remote Companion API, and Headless Vault Admin are designed strictly for trusted home networks and private VPNs (such as Tailscale or WireGuard). **Never** port-forward port `8765`, expose `CADENCE_HEADLESS_ADMIN=1` publicly, or place Continuum behind an unauthenticated public reverse proxy/tunnel. Continuum is provided **"as-is"** under GPLv3 with no warranty or liability for unauthorized access or data loss if exposed publicly.

---

## Documentation

* [**Feature & Setup Guide (`docs/FEATURE_GUIDE.md`)**](docs/FEATURE_GUIDE.md) — Complete, auto-synced guide to every feature, curation method, shortcut, and setting (generated directly from Continuum's built-in Help).
* [`docs/DOCKER_DEPLOY.md`](docs/DOCKER_DEPLOY.md) — 5-minute Docker deployment & self-test checklist.
* [`docs/CURATION_LOGIC.md`](docs/CURATION_LOGIC.md) — Scoring formulas, energy arcs, sonic neighborhoods, and prompt schemas.
* [`docs/NAVIDROME_AUDIOMUSE_ARCHITECTURE.md`](docs/NAVIDROME_AUDIOMUSE_ARCHITECTURE.md) — Navidrome (Subsonic) and AudioMuse-AI ecosystem architecture.
* [`SECURITY.md`](SECURITY.md) — Local-first security model and vulnerability reporting.
* [`LICENSE`](LICENSE) — GNU General Public License v3.0.

---

## License, Terms & Attribution

* **License:** Continuum is free, open-source software licensed under the [GNU General Public License v3.0 (GPLv3)](LICENSE). Voluntary donations via [Buy Me a Coffee](https://buymeacoffee.com/fir3byrd) are always appreciated and never gate features.
* **No Warranty / No Liability:** Continuum is provided **"as-is"**, without warranty of any kind (GPLv3 Sections 15–16). You are solely responsible for securing your host, network, backups, and credentials; the author assumes no liability for any damages or unauthorized access resulting from misconfiguration or public internet exposure.
* **Bring Your Own Keys:** You provide your own media server, AI provider, and optional Hevy credentials. Continuum is for music curation only and does not provide medical or fitness advice.
* **Attribution:** Weather data is provided by [Open-Meteo](https://open-meteo.com/) (CC BY-NC 4.0, non-commercial use); optional reverse geocoding uses BigDataCloud.
* **Non-Affiliation:** Continuum is an independent open-source project and is not affiliated with, endorsed by, or sponsored by Plex, Navidrome, Jellyfin, Sonos, AudioMuse-AI, Hevy, Last.fm, ListenBrainz, Apple, Google, OpenAI, or Anthropic.
