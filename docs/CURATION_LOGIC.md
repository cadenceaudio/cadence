# Continuum Playlist Curation & Mood/Genre Labeling Architecture

This document provides a comprehensive technical reference for the playlist curation pipeline, mood and genre extraction, hierarchical tag inheritance, and algorithmic scoring engines in Continuum.

---

## 1. Catalog Ingestion & Hierarchical Tag Inheritance

A primary challenge in media server catalog management is that music tagging is frequently incomplete or fragmented:
- An artist may have genre tags on the Plex artist entity (`type=8`) but missing from tracks.
- An album (`type=9`) may define styles and moods that tracks inherit implicitly.
- Plex Media Server's bulk `/library/sections/{id}/all?type=10` endpoint strips track-level `<Mood>` and `<Style>` XML tags during serialization to save bandwidth, even when those tags exist in Plex's internal database.

### 1.1 The 3-Tier Hierarchical Tag Ingestion (`src/plex_client.py`)

Continuum resolves this via a multi-pass hierarchical inheritance model:

```mermaid
flowchart TD
    subgraph Plex["Plex Server"]
        A["Grandparent Artist type=8<br/>Genres, Moods, Styles"]
        B["Parent Album type=9<br/>Genres, Moods, Styles"]
        C["Direct Track type=10<br/>Stripped in Bulk View"]
    end
    
    subgraph Resolution["Continuum Tag Resolution"]
        D["Bulk Section Scan type=10"]
        E["Parallel Batch Metadata Fetch<br/>GET /library/metadata/keys"]
        F["Hierarchical Tag Inheritance Union"]
    end

    subgraph Cache["SQLite Catalog Cache"]
        G["tracks Table<br/>genres, moods, styles JSON"]
        H["tracks_fts FTS5 Virtual Table<br/>Full-text Search Index"]
    end

    A --> F
    B --> F
    C -->|"Bypassed via"| E
    D --> E
    E --> F
    F -->|"Fold Styles into Genres"| G
    G -->|"Triggers"| H
```

1. **Parallel Batched Metadata Fetch (`_batch_fetch_metadata_tags`)**:
   Tracks missing explicit mood data or fetched during delta syncs are queried in chunks of up to 200 `ratingKey` identifiers across 8 worker threads against `/library/metadata/{comma_separated_keys}`. This restores track-level `<Mood>` and `<Style>` tags.
2. **Hierarchy Lookup Maps (`fetch_hierarchy_tag_maps`)**:
   In-memory maps cache artist tags (`type=8`), album tags (`type=9`), and track-level mood overrides (`type=10`).
3. **Inheritance Union & Deduplication (`_extract_track_dict`)**:
   Tags are resolved in strict precedence order (Track $\rightarrow$ Album $\rightarrow$ Artist) and deduplicated while preserving order (capped at 10 tags per category):

$$
\text{Styles} = \text{Dedupe}(\text{TrackStyles} \cup \text{AlbumStyles} \cup \text{ArtistStyles})
$$

$$
\text{Genres} = \text{Dedupe}(\text{TrackGenres} \cup \text{AlbumGenres} \cup \text{AlbumStyles} \cup \text{ArtistGenres} \cup \text{ArtistStyles})
$$

$$
\text{Moods} = \text{Dedupe}(\text{TrackMoods} \cup \text{AlbumMoods} \cup \text{ArtistMoods})
$$
   *Note: Sub-genre styles (e.g. "Synthpop", "Trip Hop", "Post-Rock") are intentionally folded into `genres` so full-text search and LLM context see rich musical sub-classifications.*

### 1.2 Full-Text Indexing & Global Guardrails (`src/library_db.py`)

- **FTS5 Virtual Table**: An SQLite `tracks_fts` table indexes `title`, `artist`, `album`, `genres`, `moods`, `styles`, `studio`, `country`, and `release_format`. Synchronized via insert, update, and delete database triggers.
- **Global Genre Exclusions (`config.EXCLUDED_GENRES`)**:
  - Exclusions configured in Studio Settings (e.g., `Country`, `Rap`, `Holiday`, `Metal`) are enforced at two distinct boundaries:
    1. **SQL Layer**: Candidate queries filter out excluded tags using negative `LIKE` clauses: `NOT (genres LIKE :ex OR styles LIKE :ex)`.
    2. **Prompt Injection**: LLM system prompts explicitly receive the exclusion list under `STRICT GENRE EXCLUSIONS` to prevent hallucinating tracks or artists that cross over into prohibited genres.

### 1.3 Audio Stream Acoustic Ingestion & Behavioral Telemetry (`src/plex_client.py` & `src/library_db.py`)

Standard Plex bulk container calls strip physical audio stream analysis and behavioral skip telemetry. In Phase 1 (v2.2.0), Continuum introduced a high-throughput 200-key batched stream hydrator (`fetch_batched_stream_telemetry` and `hydrate_library_streams`):

- **Batched Retrieval**: Requests `/library/metadata/{rk_1,rk_2,...,rk_200}` across worker threads, fetching full `<Media><Part><Stream>` audio payloads without reading raw media files over network storage (zero I/O overhead: $<0.4\text{s}$ per 200 tracks).
- **Physical Acoustic Metrics**:
  - `loudness_lufs`: Integrated perceived loudness according to ITU-R BS.1770 (e.g. `-11.4 dB`).
  - `lra_lu`: Loudness Range (dynamic spread in LU, e.g. `6.2 LU`).
  - `peak_amplitude`: True digital peak (e.g. `0.988`).
  - `replay_gain_db`: Track volume gain offset.
  - `has_synced_lyrics`: Indicator for synchronized lyric streams (`type=4`, `codec=lrc`).
- **Negative Behavioral Telemetry**:
  - `skip_count`: Total skips logged in Plexamp / Plex clients.
  - `last_skipped_at`: Unix timestamp of the most recent skip.
- **Popularity & Catalog Telemetry**:
  - `global_rating_count`: Global listener count (MusicBrainz / Last.fm).
  - `artist_max_rating_count`: Peak listener count among the artist's tracks (used to identify obscure B-sides by famous artists).
  - `original_year`: Extracted from `originallyAvailableAt` on the parent album, bypassing remaster date skew.
  - `release_format`: Authoritative release format (`Album`, `Single`, `EP`, `Live`, `Compilation`, `Remix`, `Soundtrack`).

---

## 2. Candidate Pool Generation & Curation Modes

Rather than feeding an entire library (often 10,000–50,000+ tracks) into an LLM context window, Continuum uses a high-performance candidate selection pass in `src/library_db.py:query_candidate_pool`.

### 2.1 Multi-Stage Selection Pipeline

1. **FTS5 Keyword Pre-Pass**:
   User prompts are parsed for musical keywords, stripping common stop words. A random sample of up to 30% of the candidate quota is sourced from high-affinity FTS5 full-text keyword matches.
2. **Curation Mode Quotas**:
   The remaining candidate pool is filled using configurable curation mode distributions:
   - **Balanced Mode (Default)**:
     - 40% Heavy Rotation / High Rating (favorites and frequent plays).
     - 40% Moderate Rotation (steady catalog backbone).
     - 20% Unplayed / Deep Cuts (catalog discovery).
   - **Discovery Mode ("Deep Cuts")**:
     - 60% Unplayed (0 view count) or obscure gems.
     - 25% Low Rotation (1 play).
     - 15% Familiar anchors (preventing complete alienation).
3. **Artist Capping**:
   To prevent single-artist domination, each artist is limited to a configurable maximum count in the candidate pool (default: $\le 2$ tracks per artist).
4. **Persistent Cooldown History (`ai_dj_history.json`)**:
   Tracks played or staged in recent sessions are tracked with rolling cooldown windows (`src/dj/history.py` and `src/dj/cooldown.py`). Hard exclusions prevent repeating:
   - Specific track `rating_key`s.
   - Canonical signatures (`artist::title` normalized).
   - Artists played within `ARTIST_COOLDOWN_DAYS` (default 21, range 1–90) tracked via `artist_last_used: {artist_norm: {display, ts}}`, unless exempted in `COOLDOWN_BYPASS_ARTISTS`.

### 2.2 Algorithmic Scoring & Negative Telemetry Filtering (`src/library_db.py`)

#### 1. Era-Normalized Acoustic Energy ($E_{\text{acoustic}} \in [0.0, 1.0]$)
To prevent pre-1995 anthems (e.g. AC/DC, Queen, Led Zeppelin) from being unfairly excluded from high-energy phases due to the 1990s–2000s Loudness War, Continuum evaluates acoustic energy using a composite formulation:

$$
L_{\text{abs}} = \text{clip}\left(\frac{\text{loudness} - (-24.0)}{-5.0 - (-24.0)}, 0.0, 1.0\right)
$$

$$
C_{\text{drive}} = 1.0 - \text{clip}\left(\frac{\text{lra} - 3.0}{18.0 - 3.0}, 0.0, 1.0\right)
$$

$$
E_{\text{acoustic}} = 0.45 \cdot L_{\text{abs}} + 0.25 \cdot L_{\text{era}} + 0.30 \cdot C_{\text{drive}}
$$

Where $L_{\text{era}}$ benchmarks loudness against the track's decade median:
- Pre-1980: Target baseline $-18.0\text{ LUFS}$
- 1980–1994: Target baseline $-15.0\text{ LUFS}$
- 1995+: Target baseline $-10.5\text{ LUFS}$

#### 2. Bayesian Skip Penalty ($S_{\text{affinity}}$)
Tracks with high view counts but chronic skips are penalized through a Bayesian smoothed skip probability with recency decay:

$$
P_{\text{skip}} = \frac{\text{skip count}}{\text{view count} + \text{skip count} + 2.0}
$$

$$
R_{\text{skip}} = 1.0 + 0.5 \cdot \exp\left(-\frac{\Delta t_{\text{days since skip}}}{43.28}\right) \quad (\text{half-life: 30 days})
$$

$$
S_{\text{affinity}} = \ln(1 + \text{view count}) + 0.8 \cdot \text{rating} - 3.5 \cdot (P_{\text{skip}} \cdot R_{\text{skip}})
$$

- **Quarantine Exclusion**: Any track with `skip_count >= 3`, `skip_count > 1.5 * view_count`, and skipped within the last 90 days is strictly quarantined from all candidate pools.

---

## 3. AI DJ Orchestration & Energy Arcs (`src/dj/`)

Continuum transforms the filtered candidate pool into a token-efficient ASCII catalog:
```text
ratingKey | Artist - Title (Year) | Genres | Moods | DurationSec
```

### 3.1 Prompt Archetypes: Workout vs. Lifestyle

The engine analyzes the prompt and routine context (`src/dj/prompts.py:is_workout_prompt`):

```mermaid
flowchart TD
    P["User Prompt / Routine"] --> W{"Is Workout?"}
    
    W -->|"Yes"| WO["Workout Energy Arc"]
    WO --> W1["Warmup 10%: Upbeat Ignition Groove"]
    W1 --> W2["Peak 90%: Sustained Working Drive to End"]
    W2 --> W3["Strict Rule: Zero Premature Cooldown"]
    
    W -->|"No"| LS["Lifestyle Energy Arc"]
    LS --> L1["Intro: Thematic Setup"]
    L1 --> L2["Flow: Continuous Immersion / Hypnotic Focus"]
    L2 --> L3["Discovery: Exploratory Texture"]
    L3 --> L4["Outro: Satisfying Musical Resolution"]
```

#### Workout Arc Constraints
- **Ignition + Sustained Working Drive**: Warmup covers the first 1–2 tracks (~10%). The remaining 85–90% of tracks stay in the `peak` phase.
- **Zero Premature Cooldown**: Standard LLMs tend to insert soft cooldown songs at the end of every workout playlist. Continuum's prompt rules strictly prohibit premature cooldown drops, maintaining peak energy through the final track.
- **Pacing Modifiers**: Recognizes keywords like `superset` (continuous rhythmic momentum, minimal ambient intros) and `deload` (controlled, uplifting groove without harsh dissonance).

#### Lifestyle & Focus Arc Constraints
- **Continuous Flow-State (Coding / Focus)**: Flat, hypnotic tempo continuity avoiding jarring dynamics or abrupt rhythm changes.
- **Warm Downtempo (Chill / Evening)**: Relaxing, atmospheric progression with cozy acoustic resonance.
- **Natural Thematic Arc (General Listening)**: Dynamic progression through intro, groove core, discovery, and warm resolution.

### 3.2 Structured Output Schema & Track Hydration

Generative models (Gemini and OpenAI) respond using strict JSON schemas (`get_response_schema`):
- `playlist_title`: Prefixed descriptive title (e.g. `[AI] High-Octane Surge`).
- `dj_rationale`: 2–3 sentences detailing tempo progression and vibe.
- `target_phases`: Ordered array of `{phase_name, rating_key, reason}`.

**Hydration & Safety Safeguards (`src/dj/candidates.py`)**:
- All returned `rating_key`s are matched against the local catalog lookup map; any hallucinated key not in the candidate pool is rejected.
- **Duration Backfill**: If the LLM returns fewer tracks than required by the target duration slider, `backfill_duration_gap()` injects high-affinity candidates matching the target phase and genre texture until the target duration ($\pm 3$ minutes) is satisfied.

### 3.3 Sonic Waveform Transition Chaining (`src/dj/sonic_bridge.py`)

When Plex Media Server has Sonic Analysis enabled (`has_sonic = 1`):
1. Continuum queries Plex's neural sonic endpoint: `/library/metadata/{rating_key}/similar`.
2. It constructs an acoustic distance matrix between consecutive track candidates.
3. Tracks are re-ordered within their phase bucket to minimize acoustic distance, creating seamless DJ transitions without jarring tonal shifts.

### 3.4 Dual-LLM Shootout & Impartial Judge (`src/dj/judge.py`)

When both Gemini and OpenAI API keys are provided:
1. `ThreadPoolExecutor` dispatches prompts to both models simultaneously (~2.5s execution).
2. Both candidate tracklists are staged into `pending_playlist.json`.
3. An impartial judge evaluation scores both sets across:
   - **Energy Arc Compliance**: Did the model avoid premature cooldowns?
   - **Catalog Diversity**: Unique artists and genre variety.
   - **Thematic Cohesion**: Alignment with prompt keywords, weather, and biometrics.
   - **Duration Accuracy**: Closeness to the requested playback duration.
4. The user inspects both in the SwiftUI preview window and selects the winner with 1 click.

---

## 4. Local Smart Sonic DJ (Offline Algorithmic Heuristics)

When running offline, without cloud API keys, or when the daily cloud token cap is reached, `src/smart_dj.py` provides an algorithmic curation engine.

### 4.1 Archetype Intent Parser

Prompts are matched against structured archetype dictionaries:

| Archetype Key | Display Name | Trigger Keywords | Target Moods & Genres |
| :--- | :--- | :--- | :--- |
| `hiit_peak` | Peak Intervals | hiit, interval, sprint, intense, surge, fast | Energetic, Fierce, Visceral / Electronic, Rock, Metal, Drum & Bass |
| `endurance_tempo` | Endurance & Tempo | tempo, run, cardio, cycling, steady, upbeat | Upbeat, Confident, Driving / Dance, Pop, Indie, Synthpop |
| `strength_power` | Heavy Strength | lift, lifting, weights, strength, heavy, gym | Aggressive, Gritty, Defiant / Hard Rock, Metal, Industrial, Rap |
| `focus_chill` | Focus & Chill | focus, coding, study, chill, ambient, relax | Calm, Hypnotic, Atmospheric / Ambient, Lo-Fi, Jazz, Post-Rock |

### 4.2 Scoring Formulae

Each candidate track is evaluated with two scores:

#### Affinity Score ($A \in [0.0, 1.0]$)

$$
A = w_r \cdot R_{\text{norm}} + w_v \cdot V_{\text{norm}} + w_t \cdot \min(1.0, 0.5 \cdot M_t) + w_j \cdot \text{Jitter}
$$

- $R_{\text{norm}}$: Normalized user star rating ($\frac{\text{rating}}{10}$).
- $V_{\text{norm}}$: Log-normalized play count ($\frac{\ln(\text{plays} + 1)}{\ln(25)}$). In Discovery mode, inverted to heavily reward unplayed ($0$ plays) tracks.
- $M_t$: Number of tag matches between prompt keywords and track `genres ∪ moods ∪ styles`.
- Jitter: Small pseudo-random variance preventing deterministic repetition.

#### Energy Score ($E \in [0.05, 0.95]$)

$$
E = 0.50 + 0.15 \cdot N_{\text{high}} - 0.18 \cdot N_{\text{low}} + \Delta_{\text{duration}}
$$
- $N_{\text{high}}$: Matches against `HIGH_ENERGY_TAGS` (`energetic`, `aggressive`, `driving`, `upbeat`, `fierce`, `electronic`, `rock`, etc.).
- $N_{\text{low}}$: Matches against `LOW_ENERGY_TAGS` (`calm`, `ambient`, `peaceful`, `soothing`, `chill`, `acoustic`, `downtempo`, etc.).
- $\Delta_{\text{duration}}$: $+0.05$ for punchy tracks ($160\text{s} - 260\text{s}$), $-0.10$ for tracks $> 480\text{s}$.

Tracks are partitioned into Warmup ($E \in [0.40, 0.60]$), Peak ($E \ge 0.60$), and Cooldown ($E \le 0.40$), then sequenced through sonic similarity chaining.

---

## 5. Flow: Environmental & Circadian Synthesis & Vibe Archetypes (`src/pulse/`)

The Flow subsystem automates a daily rolling soundtrack harmonized with local environment, workout routines, and circadian rhythms:

```mermaid
flowchart TD
    W["Open-Meteo API<br/>Temp, Conditions, Season"] --> C["Vibe Archetype Classifier"]
    E["Workout & Listening History<br/>Hevy Routines, Circadian Play Patterns"] --> C
    D["Circadian Weekday Personality<br/>Monday -> Sunday"] --> C
    
    C -->|"Synthesizes into 1 of 12 Presets"| A["Vibe Archetype<br/>e.g. Analog Warmth, Kinetic Ignition"]
    A --> P["Structured Prompt Construction<br/>Title: Pulse Daily Archetype • Day"]
    P --> DJ["AI DJ / Smart DJ Engine"]
    DJ --> S["Neural Sonic Smoothing<br/>Loudness Delta <= 3.5 dB"]
    S --> R["Weekday Retention & Overwrite Engine"]
    R --> PMS["Plexamp / Navidrome Push"]
```

### 5.1 Context-to-Vibe Archetype Taxonomy (12 Presets)

Rather than assuming every morning soundtrack is gym-focused, Daily Pulse synthesizes environment and vitals into 12 distinct archetypes:

| Category | Archetype Name | Acoustic Character | Typical Context Triggers |
| :--- | :--- | :--- | :--- |
| **Athletic** | **Continuum Tempo** | Constant 160–175 SPM groove, synthwave, drum & bass | Cardio/running routine, peak physical readiness |
| **Athletic** | **Heavy Iron** | Aggressive rock, industrial, heavy bass, high density | High recovery tier, strength routine scheduled today |
| **Athletic** | **Kinetic Ignition** | Driving electronic, energetic indie rock, crisp rhythm | High HRV readiness, sunny morning, pending workout |
| **Atmospheric** | **Analog Warmth** | Vinyl crackle, warm mid-bass, acoustic guitars, indie folk | Crisp autumn/winter mornings, moderate recovery, cozy vibe |
| **Atmospheric** | **Golden Hour** | Sun-drenched indie, warm synthwave, nostalgic groove | Late afternoon, clear sunny skies, Friday anticipation |
| **Atmospheric** | **Late Night Chill** | Downtempo, trip hop, lo-fi beats, gentle sub-bass | Evening curation, winding down, post-sunset sessions |
| **Cognitive** | **Ambient Horizon** | Drone, neoclassical, ambient textures, wide stereo field | Early mornings, low cognitive load, contemplative weather |
| **Cognitive** | **Deep Synthesis** | Hypnotic IDM, ambient electronic, continuous modular synth | Immersive programming, writing, deep focus flow |
| **Cognitive** | **Flow-State Focus** | Hypnotic, progressive electronic, post-rock, minimal percussion | Overcast/rainy weather, elevated HRV, mid-week mornings |
| **Restorative** | **Low-Tide Recovery** | Gentle acoustic, soothing downtempo, soft resonance | Low HRV, elevated RHR, short sleep (<6h), post-illness |
| **Restorative** | **Morning Momentum** | Uplifting melodies, gentle rising drive, optimistic | Clear skies, fresh starts, energizing optimism |
| **Restorative** | **Quiet Sanctuary** | Soulful folk, orchestral textures, comforting acoustic | Reflective mornings, introspective, spiritual warmth |

> [!NOTE]
> **Symmetrical 4x3 Grid & Alphabetical Ordering**: Both in documentation and in the macOS menu bar UI, the 12 archetypes are structured into 4 distinct categories with exactly 3 presets each (4x3 = 12 total), ordered alphabetically within each category. This eliminates uneven, jagged rows.
> *(Catalog discovery is handled seamlessly via the dedicated "Deep Cuts" curation toggle rather than taking up an uneven preset slot).*
>
> **Zero Weekday Names in Archetypes**: To prevent repetitive or conflicting playlist titles (e.g. `[Pulse Daily] Sunday Sanctuary • Sunday` or `[Pulse Daily] Sunday Sanctuary • Tuesday`), archetypes strictly omit days of the week from their naming schema.

### 5.2 Vibe Preset UI Hover Info & Inspector Icons (`(i)`)
Because esoteric mood names can feel abstract, every Vibe preset button in the macOS companion features:
- **Hover Info Box**: Hovering over any preset chip displays an instant tooltip detailing its **Acoustic Pacing & Texture** (e.g. *"Hypnotic, deep electronic, post-rock, minimal percussion"*) and **Typical Context / Best For** (e.g. *"Overcast mornings, deep concentration, elevated HRV"*).
- **Inspector Info Icon (`(i)`)**: A dedicated subtle info icon allows users to click or hover to view the complete acoustic breakdown without accidentally triggering a playlist generation.

### 5.3 Dynamic Title Formatting
Daily playlists feature their selected vibe archetype as a prominent label:

`[Pulse Daily] {Archetype} • {DayName}`

*Examples*: `[Pulse Daily] Analog Warmth • Tuesday`, `[Pulse Daily] Quiet Sanctuary • Sunday`.

### 5.4 Weekday Retention & Safe Auto-Replacement Rules (`src/pulse/retention.py`)
To prevent library bloat while ensuring same-day runs never duplicate, the retention engine implements a weekday-aware matcher:
1. **Rolling 5-Day Window**:
   All playlists matching `title.startswith("[Pulse Daily]")` created more than 5 days ago are automatically pruned from both Plex and Navidrome.
2. **Weekday Same-Day Replacement**:
   When pushing today's playlist, existing playlists are inspected:
   ```python
   is_same_day = (
       pl_title.startswith("[Pulse Daily]") and (
           pl_title == target_title or 
           pl_title.endswith(f"• {day_name}") or 
           pl_title.endswith(f" {day_name}")
       )
   )
   ```
   If a match is found, the existing playlist is updated in-place (or overwritten), guaranteeing that even if today's vibe archetype changed from *Kinetic Ignition* to *Analog Warmth*, only one playlist exists for Tuesday.

---

## 6. Hevy Workout Routine Sync & Change Detection (`src/hevy_bridge.py`)

Continuum connects with the Hevy Strength API to harmonize music with workout splits:

```mermaid
sequenceDiagram
    participant UI as macOS Menu Companion
    participant Bridge as Hevy Bridge
    participant API as Hevy Cloud API
    participant Archive as Playlist Archive

    UI->>Bridge: fetch_routines_with_sync_status()
    Bridge->>API: GET /v1/routines
    Bridge->>Archive: Read pushed_at timestamps
    loop For each Routine
        alt Routine updated_at > Playlist pushed_at
            Bridge-->>UI: Tag [Routine Changed]
        else Playlist exists and up to date
            Bridge-->>UI: Tag [Synced]
        else No Playlist found
            Bridge-->>UI: Tag [New]
        end
    end
    UI-->>UI: Render Color-Coded Badges & Re-curate Diffs
```

- **Timestamp Comparison**: Checks routine `updated_at` (UTC) against the matching playlist's `pushed_at` timestamp.
- **Visual Badges in macOS Companion**:
  - `[Synced]` (Green): Playlist matches the routine's current exercises.
  - `[Routine Changed]` (Amber): Exercises, sets, or durations were modified since playlist generation.
  - `[New]` (Gray): No playlist has been curated for this routine yet.
- **On-Demand Re-Curation Workflow**: Clicking a changed routine displays a non-disruptive diff summary and allows 1-click re-curation without silent accidental overwrites.
- **Conditional Interface Gating**: If Hevy is not configured (missing `HEVY_API_KEY` or 0 routines returned), the routine matcher sub-section is strictly omitted from the UI to keep the interface minimal.
- **Zero-Emoji Clean Typography**: Adheres strictly to native Apple design standards using SF Symbols rather than Unicode emoji characters.

---

## 7. Dual A/B Shootout & "Default to Dual A/B" Engine Controls

Continuum supports parallel multi-LLM curation comparing Google Gemini against OpenAI ChatGPT.

### 7.1 Architecture of `shouldUseDualShootout` (`AuthCoordinator.swift:35-39`)

```swift
public var shouldUseDualShootout: Bool {
    guard hasDualLLMCapability else { return false } // Both Gemini & OpenAI keys must be set
    if aiProvider == "smart_local" { return false }
    return defaultDualCompare || compareDualLLMs || aiProvider == "both" || aiProvider == "compare"
}
```

Disabling the global **"Default to Dual A/B Shootout"** toggle in Settings is simply a user preference for **single-model speed and API quota preservation**—the user never loses the ability to execute Dual Shootouts on demand.

### 7.2 Behavioral Breakdown

1. **When "Default to Dual A/B Shootout" is ON**:
   - Acts as a global shortcut.
   - Any manual curation action (Vibe preset pill submit, custom text prompt, Hevy routine curation, or manual Daily Pulse generation) automatically requests both Gemini and ChatGPT simultaneously in parallel.
   - Both drafts are staged in memory with an impartial Gemini Judge comparison analysis.
2. **When "Default to Dual A/B Shootout" is OFF**:
   - Curation uses **only the configured Primary AI Engine** (e.g., Google Gemini alone or OpenAI ChatGPT alone).
   - Reduces token usage by ~50% and delivers faster single-model turnarounds.
   - The user can still trigger a Dual Shootout for any individual run with **1 click** by selecting `"Dual Shootout (Gemini vs ChatGPT)"` in the AI Engine menu on the AI Mood & Vibe Studio card header.
3. **When Does "Push Both" Appear?**:
   - The **"Push Both"** button in the staged review banner and the Review Window appears **only when a Dual A/B Shootout was actually run for that staged draft**.
   - When a Dual Shootout was run: Both Candidate A and Candidate B exist in memory, allowing the user to inspect both, swap between them, push one, or click **"Push Both"** to push both versions with distinct model suffixes (e.g. `[Pulse AI] Heavy Iron (Gemini)` and `[Pulse AI] Heavy Iron (ChatGPT)`).
   - When a single-model curation was run (because Default A/B is OFF and provider is Gemini or ChatGPT): Only one draft was generated, so "Push Both" is hidden and only standard "Push to Plex" buttons are shown.
4. **Background Scheduled Daily Pulse is ALWAYS Single-Model**:
   - Even when "Default to Dual A/B Shootout" is turned ON, scheduled automated Daily Pulses (e.g., auto-curating at 7:00 AM while the Mac is asleep or on wake) intentionally run **single-model** to conserve API quota and avoid polluting the user's Plex library with duplicate daily mixes. Dual A/B Shootouts run strictly during manual user-initiated actions.

### 7.3 Summary Matrix

| Setting State | Studio / Vibe Action | What Runs | "Push Both" Available? |
| :--- | :--- | :--- | :--- |
| **Default A/B: ON** | Click Submit / Vibe | Both Gemini + ChatGPT in parallel | **Yes** (in Staged Banner & Review Window) |
| **Default A/B: OFF** | Click Submit / Vibe | Primary engine only (Gemini or ChatGPT) | **No** (only 1 playlist was generated) |
| **Default A/B: OFF** | Select "Dual Shootout" in Studio header, then Submit | Both Gemini + ChatGPT in parallel | **Yes** |

---

## 8. Multi-Destination Dispatch & Target Routing Architecture (`src/pulse/retention.py`)

Continuum decouples the curation and AI DJ engine from playback servers. Once an envelope is staged, the smart dispatcher resolves targets according to service availability and user settings:

```mermaid
flowchart TD
    subgraph Input["Staged Playlist Envelope"]
        PL[Staged Tracklist + Metadata]
    end

    subgraph Router["Target Dispatch Router (retention.py)"]
        Chk{"Check ENABLE_PLEX & LIBRARY_SOURCE"}
    end

    subgraph Primary["Primary Destination"]
        PLX["Plex Media Server<br/>(ratingsKey batch)"]
        NAV["Navidrome Server<br/>(Subsonic search3 ID map)"]
    end

    subgraph Mirrors["Simultaneous Mirrors"]
        NAVM["Navidrome Mirror<br/>(NAVIDROME_MIRROR_PUSH=true)"]
    end

    Input --> Router
    Router -->|"ENABLE_PLEX=true"| PLX
    Router -->|"ENABLE_PLEX=false & ENABLE_NAVIDROME=true"| NAV

    PLX -.->|"Parallel Mirror"| NAVM
```

### 8.1 Primary vs. Mirror Modes

1. **Plex Primary + Navidrome Mirror (Default Hybrid)**:
   - Configuration: `ENABLE_PLEX=true`, `ENABLE_NAVIDROME=true`, `NAVIDROME_MIRROR_PUSH=true`.
   - Behavior: Plex receives the playlist immediately. The Subsonic client resolves tracks via `/rest/search3.view` against Navidrome's library (leveraging local cached URI lookups in `navidrome_uri_cache.json`) and creates the mirror playlist in Navidrome.
2. **Standalone Navidrome Mode (Plex Unconfigured or Disabled)**:
   - Configuration: `ENABLE_PLEX=false`, `ENABLE_NAVIDROME=true` (or when Plex tokens/host are unset).
   - Behavior: Continuum dynamically promotes Navidrome to the **exclusive primary target**. All Plex network calls, ratingKey dependencies, and server checks are completely bypassed. Playlists and Daily Pulse soundtracks push cleanly directly to Navidrome (`/rest/createPlaylist.view`).
3. **Rolling 5-Day Retention Pruning**:
   - The rolling 5-day retention policy operates across both targets. When a new daily pulse is pushed, `prune_rolling_daily_playlists` cleans up Plex, and `prune_navidrome_daily_playlists` queries Navidrome playlists via `/rest/getPlaylists.view`, sorts `[Pulse Daily]` playlists chronologically by creation timestamp, and prunes older entries via `/rest/deletePlaylist.view`.

### 8.2 Standardized Playlist Naming & Archive Lifecycle

1. **Space-Hyphen-Space Format (`[Tag] - Playlist Name`)**:
   - Invariant: `[Pulse Daily] - {Archetype} • {DayName}`, `[Pulse AI] - {Title}`, `[Pulse Hevy] - {RoutineTitle}`, `[Pulse Smart] - {Title}`.
   - Purpose: Enables Subsonic clients (such as Navibeat) to cleanly split and nest playlists into folders using `-` without bracket truncation or ugly rendering.
   - Strict Bracket Cleanliness: Inside `[...]`, characters must be strictly alphanumeric + spaces. Zero dashes or punctuation inside brackets to prevent breaking folder splitting. Future strength providers extend this pattern cleanly (e.g. `[Pulse Peloton]`).
2. **Generation Archive Auto-Pruning ($N=50$) & Server Re-Push**:
   - Every pushed playlist is persisted in `~/Library/Application Support/Cadence/playlist_archive/` with full track-by-track provenance, acoustic phases, reasons, and ratings.
   - Auto-prunes older envelopes on each push down to the last 50 entries.
   - The companion app enables 1-click **"Re-push to Server"** to republish any archived playlist across connected servers.
3. **Multi-Server Routine Playlist Deletion & Snapshot Unlinking**:
   - Deleting a workout playlist deletes across Plex and Navidrome in parallel and clears local routine linkage.
   - If a playlist was renamed or removed remotely, deletion reports remote absence gracefully and cleanly unlinks local state.

---

## 9. Cohesive Curation: Sonic Map, Neighbourhoods & Flow (`src/dj/`)

The AI chooses *which* tracks fit a prompt, but a playlist only feels curated when neighbouring tracks sound alike. Measured on a 48k-track library, tag-filtered random shortlists produced mixes whose adjacent tracks were each other's nearest audio neighbours in only 2-9% of pairs. The pipeline below fixes that for every AI curation (manual prompts, Quick Vibes, workouts, Daily Pulse) while keeping deliberate surprises.

### 9.1 Pipeline (`src/dj/engine.py` call sites; logic in the modules named)
1. **Cohesion plan** (`cohesion.py`): classifies the request (`pulse`, `manual`, `workout`, or `keyword`/gimmick prompts, which pass through untouched) and sets the strength from the **Cohesion** setting (`CURATION_COHESION` = loose / balanced / tight). Balanced draws a shortlist of about 9x the tracks wanted (min 200), keeps 15% exploratory wildcards (Deep Cuts / Discovery add 10 points), and uses 4 movements.
2. **Fit ranking** (`pool_rank.py`): scores the candidate pool by mood, style, real energy (the flat 0.5 placeholder is "unknown"), era and recent-listening terms. Archetype mood sets are applied, opposed moods penalised, library-wide tags such as `Pop/Rock` ignored, and listening terms that clash with the day's energy (club/dance on a restorative day) dropped (`pool_plan.compatible_terms`).
3. **Sonic neighbourhoods** (`neighborhoods.py`): picks about 10 best-fit seed tracks from different artists (favourites preferred, spread apart), expands each through the sonic graph, keeps neighbours that fit the theme (mood decides; cooldown, excluded genres and artist caps honoured) and presents them as `MOVEMENT` sections listed from the seed outward, plus a `WILDCARDS` section. With no usable sonic map it falls back to tag clusters (`movements.py`: farthest-first seeds, nearest-seed assignment, ordered by energy for the daypart; workouts get energy-ordered sections).
4. **AI pick**: the prompt asks for short runs (3-6 tracks) from each movement in order, at most two sub-genre families per movement, no opposite moods side by side, and to describe the playlist by the tracks actually chosen. Models follow section order closely (order score 0.88-0.98); model choice made no measurable difference to flow.
5. **Local flow** (`flow_order.py`): reorders inside each movement (nearest neighbour plus 2-opt, opener and bridges fixed, phase blocks never crossed, same-artist spacing honoured), swaps the worst-fitting picks for closer shortlist tracks (discovery-phase picks exempt), and orders top-up tracks as a spaced nearest-neighbour chain instead of rank order. Generation-only: the review window's bridge toggle never reorders.
6. **Flow line and provenance**: every curation records a *Flow* module (and Daily Pulse shows it in *Why This Mix*): smooth-transition count, average step, style families, era span, share of neighbouring tracks that are sonic neighbours, and the two roughest transitions. A *Sonic Map* module records the source tier, seeds and cache use.

### 9.2 The sonic graph (`sonic_graph.py`)
Neighbours of any library track come from whatever the setup offers, best first:

| Source | Used when | Signal |
|---|---|---|
| Plex sonic analysis (`/library/metadata/{id}/nearest`) | Plex libraries | real audio distance |
| AudioMuse-AI (`/api/similar_tracks`) | Navidrome / Jellyfin installs; cross-check on Plex | audio vectors (ranked list; ids mapped through `server_ids`) |
| Last.fm similar tracks | no Plex/AudioMuse available | crowd graph matched to the library |
| Local artist-similarity table | extra / fallback | similar artists' tracks |
| Tags | last resort | genre, mood, era, loudness, real energy (`flow_order.pair_distance`) |

When Plex and AudioMuse both answer, a neighbour both agree on ranks first (distance reduced); one suggested by only one of the two is marked unconfirmed (distance increased). Results are cached in SQLite (30 days; empty answers 10 minutes) so a mix costs a few dozen lookups. AudioMuse reachability is checked at most every two minutes so an offline server never stalls a mix. Source tiers, best to basic: Plex + AudioMuse (cross-checked) > Plex or AudioMuse alone > Last.fm crowd graph + tags > tags only. The **Sonic Map** switch (`CURATION_SONIC_MAP`, default on) turns the neighbourhood shortlist off.

### 9.3 Measured results and limits
- Adjacent picks that are each other's top-300 Plex neighbours: 2-9% with tag shortlists, 40-62% with neighbourhoods (top-25: 0-2% to 8-21%). Cost: about 15-25 s extra per Flow on a cold cache.
- The tag-based step score gets *worse* (about 0.55 to 0.65) because tags do not measure audio; judge flow by sonic adjacency and by ear.
- Track-count undershoot by small models (flash-lite and gpt-4.1/4o returned 11-38 of ~48 tracks) is handled by the top-up chain, but prefer a full-size model for long mixes.
- Neighbourhoods are star-shaped around their seeds, so not every pair inside an AI-picked run is close; chaining them by blended distance did not help. A possible next step is AI-picked anchors with app-grown runs between them.
- The Plex lookup previously called a non-existent `/similar` endpoint (404), so Plex Sonic bridging returned nothing until v1.10.0.

---

## 10. Related Architectural Specifications

- [Navidrome & AudioMuse-AI Architecture & Integration Guide](NAVIDROME_AUDIOMUSE_ARCHITECTURE.md)

