# Navidrome & AudioMuse-AI Architecture & Integration Guide

This document explains how **Navidrome** and **AudioMuse-AI** interact both natively outside of Continuum and when orchestrated together within **Continuum**.

---

## 1. Executive Summary

| Environment | Primary Dynamic | Core Capabilities |
|---|---|---|
| **Outside Continuum** *(Native)* | Peer-to-peer plugin connection via the **OpenSubsonic specification**. | Provides on-demand **Instant Mix / Track Radio** and **Song Path** acoustic transitions within Navidrome Web and Subsonic mobile apps (Symfonium, Feishin, Substreamer) from a single seed track. |
| **Via Continuum** *(Orchestrated)* | **AudioMuse** is the acoustic vector co-pilot; **Navidrome** is a destination streaming server. | Continuum combines **circadian dayparts**, **local weather**, and **dual LLMs** (or offline heuristics), uses **AudioMuse** for neural harmonic transitions and sonic bridges, and dispatches the resulting soundtracks simultaneously to **Plex and Navidrome**. |

---

## 2. Native Integration (Outside Continuum)

Outside of Continuum, AudioMuse-AI and Navidrome communicate directly through Navidrome's plugin architecture and the open-source **OpenSubsonic `sonicSimilarity` extension**.

```mermaid
flowchart LR
    subgraph Storage["Shared Music Storage"]
        Files["Music files (FLAC / MP3)"]
    end

    subgraph Server["Navidrome Server (:4533)"]
        ND["Navidrome Core"]
        Plugin["AudioMuse Plugin (audiomuseai.ndp)"]
        Subsonic["OpenSubsonic API (:4533/rest)"]
        ND --- Plugin
        ND --- Subsonic
    end

    subgraph AI["AudioMuse-AI Service (:8000)"]
        AM["AudioMuse Neural Engine"]
        DB[("Vector Embeddings<br/>PostgreSQL + pgvector")]
        AM --- DB
    end

    subgraph Clients["Subsonic Players"]
        SYM["Symfonium (Android/Auto)"]
        FEI["Feishin (Desktop)"]
        SUB["Substreamer (iOS)"]
        WEB["Navidrome Web UI"]
    end

    Files --> ND
    Files --> AM
    Plugin <-->|"Local REST API"| AM
    Clients <-->|"OpenSubsonic sonicSimilarity"| Subsonic
```

### Key Technical Mechanisms

1. **Navidrome Plugin (`audiomuseai.ndp`)**:
   - Dropped into Navidrome's `/data/plugins` directory.
   - Configured with AudioMuse's API endpoint (`http://<host>:8000`) and bearer token.
   - Intercepts Subsonic similarity requests and proxies them to AudioMuse's vector search.
2. **OpenSubsonic `sonicSimilarity` Extension**:
   - Exposes standard Subsonic endpoints (`getSimilarSongs`, `getSimilarSongs2`, and `sonicSimilarity`).
   - Enables mobile clients like **Symfonium**, **Feishin**, and **Substreamer** to trigger native "Track Radio" and "Instant Mix" directly from playback controls.
3. **Song Path Transitions**:
   - In the Navidrome UI, selecting an origin track and destination track computes an acoustic shortest-path graph across vector embeddings, creating an automated progressive DJ mix between the two songs.

> [!NOTE] Native Scope Limitations
> When operating solely via the native plugin, AudioMuse functions as an **on-demand reactive radio generator**. It generates queues based on a single seed song and lacks holistic awareness of:
> - Diurnal circadian rhythms, astronomical season, and live weather conditions.
> - Structured workout routines (e.g. Hevy strength training progression curves).
> - LLM-driven musicological lineage (Crate Digger discovery of unowned peers and dormant catalog gems).

---

## 3. Orchestrated Integration (Via Continuum)

When both services are integrated into **Continuum**, Continuum assumes the role of **Master Orchestration Brain**, elevating both into an automated, proactive DJ pipeline.

```mermaid
sequenceDiagram
    autonumber
    actor User as User / Auto-Scheduler
    participant PP as Continuum (Orchestrator)
    participant CIR as Circadian & History
    participant WX as Open-Meteo (Weather)
    participant LLM as Gemini / OpenAI / Local LLM
    participant AM as AudioMuse-AI (Acoustic Vectors)
    participant PLX as Plex Media Server
    participant NAV as Navidrome (Subsonic)

    User->>PP: 8:00 AM Flow / Workout Trigger
    PP->>CIR: Resolve daypart shift & listening history
    PP->>WX: Fetch local conditions (48°F Clear Sky)
    PP->>LLM: Generate vibe arc ("Kinetic Ignition", indie electronic)
    LLM-->>PP: Returns candidate playlist track selection

    rect rgb(20, 35, 45)
        Note over PP,AM: Sonic Bridge & Flow Optimization
        PP->>AM: Query /api/similar_tracks for acoustic harmonic bridges
        AM-->>PP: Returns vector-matched transition tracks (BPM, energy, timbre)
    end

    PP->>PP: Assemble cohesive, loudness-smoothed playlist envelope

    rect rgb(30, 45, 30)
        Note over PP,NAV: Multi-Target Dispatch
        par Simultaneous Push & Mirror
            PP->>PLX: Push playlist to Plex (ratingsKey mapping)
            PP->>NAV: Push playlist to Navidrome (/rest/createPlaylist.view)
        end
    end
    PP-->>User: Soundtrack active on Plex & Navidrome players
```

### Component Roles in Continuum

| Component | Responsibility in Continuum |
|---|---|
| **AudioMuse-AI** | **Acoustic Co-Pilot & Vector Bridge**: Provides CLAP neural embeddings, acoustic feature vectors (energy, valence, danceability), and smooth sonic transitions to bridge stylistic leaps between LLM track picks. |
| **Navidrome** | **Playback & Streaming Destination**: Acts as a first-class remote music server alongside Plex. Receives curated playlists (`[Pulse Daily]`, Hevy workout mixes, AI DJ sets) via Subsonic API (`/rest/createPlaylist.view`). |
| **Continuum Core** | **Master Intelligence**: Combines weather, circadian dayparts, vibe archetypes, and LLMs (or offline heuristics), maps track identifiers across catalogs, and handles rolling playlist retention across all servers. |

---

## 4. Feature Comparison Matrix

| Capability | Standalone Navidrome + AudioMuse | Navidrome + AudioMuse via Continuum |
|---|---|---|
| **On-Demand Track Radio** | ✅ Native (Subsonic apps & Web UI) | ✅ Supported via AudioMuse queries |
| **Biometric Personalization** *(v1.1 Roadmap)* | ❌ None | 🔜 Planned for v1.1 (strictly local deterministic) |
| **Weather & Diurnal Context** | ❌ None | ✅ Full (Local skies, temp, 16 vibe archetypes) |
| **Hevy Strength Routine Sync** | ❌ None | ✅ Routine-matched BPM curves & workout change sync |
| **Dual LLM Shootout Lab (A/B)** | ❌ None | ✅ Gemini vs OpenAI with unbiased AI referee evaluation |
| **Crate Digger / Musical Lineage** | ❌ None | ✅ Unearths missing peers, historical roots, and dormant gems |
| **Simultaneous Multi-Target Push** | ❌ Tied to Navidrome only | ✅ Pushes identical playlist to Plex and Navidrome |
| **Automated 5-Day Retention Pruning** | ❌ Manual cleanup | ✅ Automated rolling cleanup across all connected servers |

---

## 5. Dual-Configured Setup Guide ("Best of Both Worlds")

Because both integrations communicate over non-exclusive HTTP REST APIs, you can run both configurations concurrently:

1. **Install Navidrome + AudioMuse-AI** using the official [Navidrome](https://www.navidrome.org/) and [AudioMuse-AI](https://github.com/NeptuneHub/AudioMuse-AI) guides (optional native plugin support enables Track Radio directly in Subsonic players).
2. **Connect Them in Continuum (`Settings → Music Sources & Sync` or Web `Vault & Backups`)**:
   - Enable **Navidrome** with your Server URL, username, and password (stored encrypted in `vault.enc`), and optionally enable **Mirror Push** if Plex is your primary server.
   - Under **Sonic & Crowd Graphs**, enable **AudioMuse-AI** with its URL (e.g. `http://YOUR_AUDIOMUSE_HOST:8000`) and optional token.
3. **The Result**:
   - Every morning at your scheduled shift (or upon waking your Mac), Continuum generates today's **Flow** mix using AudioMuse's acoustic vectors and publishes the playlist to **both Plex and Navidrome**.
   - Your daily soundtrack is immediately accessible across Plexamp, the Navidrome Web app, and third-party Subsonic players.

---

## 6. Primary Destination vs. Mirror Dispatch Logic

Continuum supports dynamic source and target routing based on which services are enabled in your encrypted Vault:

```mermaid
flowchart TD
    subgraph Trigger["Playlist Generation Trigger"]
        DP["Daily Pulse Auto-Push"]
        DJ["AI DJ Staged Push"]
        HV["Hevy Workout Sync"]
    end

    subgraph Router["Smart Target Dispatcher (retention.py)"]
        R{"Check Service Configuration"}
    end

    subgraph Targets["Music Targets"]
        PLX["Plex Media Server"]
        NAV["Navidrome Server"]
    end

    DP --> R
    DJ --> R
    HV --> R

    R -->|"ENABLE_PLEX=true"| PLX
    R -->|"ENABLE_PLEX=false & ENABLE_NAVIDROME=true<br/>Standalone Mode"| NAV
    R -->|"NAVIDROME_MIRROR_PUSH=true"| NAV
```

### Destination Routing Rules

1. **Hybrid / Mirror Mode (Plex Primary + Navidrome Mirror)**:
   - Config: `ENABLE_PLEX=true`, `ENABLE_NAVIDROME=true`, `NAVIDROME_MIRROR_PUSH=true`.
   - Behavior: Pushes to Plex server first. Simultaneously resolves tracks to Navidrome song IDs and pushes the identical playlist to Navidrome with rolling 5-day retention.
2. **Standalone Navidrome Mode (Plex Unconfigured or Disabled)**:
   - Config: `ENABLE_PLEX=false`, `ENABLE_NAVIDROME=true`.
   - Behavior: Automatically promotes Navidrome to the **exclusive primary destination**. Plex calls, tokens, and endpoints are completely bypassed. Playlists, Daily Pulse, and shootouts push cleanly directly to Navidrome.
