import SwiftUI

/// Section 5: Help & Setup Guide
/// Comprehensive architectural overview and step-by-step guides for Continuum integrations.
public struct HelpAndSetupGuideView: View {
    @ObservedObject var state: AppStateManager
    private let scrollTo: HelpTopic?
    @State private var filterText: String = ""

    public init(state: AppStateManager, scrollTo: HelpTopic? = nil) {
        self.state = state
        self.scrollTo = scrollTo
    }

    private var matchingTopics: [HelpTopic] {
        let tokens = filterText.lowercased().split(separator: " ").map(String.init)
        guard !tokens.isEmpty else { return HelpTopic.allCases }
        return HelpTopic.allCases.filter { topic in
            let hay = (topic.title + " " + topic.searchKeywords).lowercased()
            return tokens.allSatisfy { hay.contains($0) }
        }
    }

    private func shows(_ topic: HelpTopic) -> Bool {
        matchingTopics.contains(topic)
    }

    public var body: some View {
        ScrollViewReader { proxy in
            VStack(spacing: 0) {
                helpFilterBar(proxy: proxy)
                Divider().opacity(0.4)
                ScrollView { guideCards }
            }
            .onAppear {
                guard let topic = scrollTo else { return }
                filterText = ""
                DispatchQueue.main.async { proxy.scrollTo(topic, anchor: .top) }
            }
            .onChange(of: scrollTo) { newTopic in
                guard let topic = newTopic else { return }
                filterText = ""
                DispatchQueue.main.async {
                    withAnimation { proxy.scrollTo(topic, anchor: .top) }
                }
            }
        }
    }

    private func helpFilterBar(proxy: ScrollViewProxy) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Image(systemName: "magnifyingglass")
                    .foregroundColor(.cadenceSecondaryText)
                TextField("Filter help topics & guides (e.g. ratings, conflict, bridge, oura)...", text: $filterText)
                    .textFieldStyle(.plain)
                if !filterText.isEmpty {
                    Button(action: { filterText = "" }) {
                        Image(systemName: "xmark.circle.fill")
                            .foregroundColor(.cadenceSecondaryText)
                    }
                    .buttonStyle(.plain)
                    .help("Clear help filter")
                }
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 6)
            .background(state.currentTheme.insetFill)
            .themeCorner(.control, theme: state.currentTheme)

            ScrollView(.horizontal, showsIndicators: false) {
                HStack(spacing: 6) {
                    ForEach(matchingTopics, id: \.self) { topic in
                        Button(topic.title) {
                            withAnimation { proxy.scrollTo(topic, anchor: .top) }
                        }
                        .buttonStyle(.bordered)
                        .tint(state.currentTheme.buttonBorderTint)
                        .controlSize(.mini)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                    }
                }
            }
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 10)
        .background(state.currentTheme.canvasSurface)
    }

    private var guideCards: some View {
            VStack(alignment: .leading, spacing: 16) {
                if matchingTopics.isEmpty {
                    VStack(alignment: .leading, spacing: 8) {
                        Text("No help topics match “\(filterText)”.")
                            .font(.callout.weight(.semibold))
                        Button("Show All Topics") { filterText = "" }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                    }
                    .padding(16)
                }

                if shows(.ecosystem) { ecosystemInteroperabilityCard.id(HelpTopic.ecosystem) }
                if shows(.playlistsArchive) { playlistsArchiveCard.id(HelpTopic.playlistsArchive) }
                if shows(.floatingPlayer) { floatingPlayerCard.id(HelpTopic.floatingPlayer) }
                if shows(.ratingsSync) { ratingsSyncCard.id(HelpTopic.ratingsSync) }
                if shows(.notifications) { notificationsCard.id(HelpTopic.notifications) }
                if shows(.dailyPulse) { dailyPulseResilienceCard.id(HelpTopic.dailyPulse) }
                if shows(.vibe) { vibeArchetypesCard.id(HelpTopic.vibe) }
                if shows(.picksMixes) { picksMixesCard.id(HelpTopic.picksMixes) }
                if shows(.fitWorkouts) { fitWorkoutsCard.id(HelpTopic.fitWorkouts) }
                if shows(.crateDigger) { crateDiggerCard.id(HelpTopic.crateDigger) }
                if shows(.aiCurators) { aiCuratorsCard.id(HelpTopic.aiCurators) }
                if shows(.curationMethods) { curationMethodsCard.id(HelpTopic.curationMethods) }
                if shows(.acoustic) { acousticLoudnessCard.id(HelpTopic.acoustic) }
                if shows(.biometrics) { biometricsCard.id(HelpTopic.biometrics) }
                if shows(.remoteWeb) { remoteWebCard.id(HelpTopic.remoteWeb) }
                if shows(.security) { securityCard.id(HelpTopic.security) }
                if shows(.themeStudio) { themeStudioCard.id(HelpTopic.themeStudio) }
                if shows(.appleMusic) { appleMusicCard.id(HelpTopic.appleMusic) }
                if shows(.diagnostics) { diagnosticsCard.id(HelpTopic.diagnostics) }
                if shows(.shortcuts) { keyboardShortcutsCard.id(HelpTopic.shortcuts) }
            }
            .padding(20)
    }

    // MARK: - Featured: Ecosystem Interoperability Guide
    private var ecosystemInteroperabilityCard: some View {
        SettingsBubbleCard(
            title: "How Music Services & Intelligence Graphs Interoperate",
            subtitle: "Understanding Required Libraries vs. Optional Neural & Cultural Graphs in Continuum.",
            icon: "network.badge.shield.half.filled",
            accentColor: .indigo
        ) {
            VStack(alignment: .leading, spacing: 12) {
                // Crucial Rule Banner
                HStack(alignment: .top, spacing: 8) {
                    Image(systemName: "checkmark.seal.fill")
                        .foregroundColor(.green)
                        .font(.cadenceSystem(size: 13))
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Core Architectural Invariant")
                            .font(.cadenceSystem(size: 11.5, weight: .bold))
                            .foregroundColor(.green)
                        Text("Only ONE music catalog is required (Plex, Navidrome, or Jellyfin). All neural & cultural intelligence layers (Plex Sonic, AudioMuse-AI, Last.fm, ListenBrainz) are 100% optional — missing any or all of them NEVER prevents playlist curation.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                    }
                }
                .padding(10)
                .background(RoundedRectangle(cornerRadius: 8).fill(Color.green.opacity(0.12)))

                helpStepRow(
                    number: "1",
                    title: "Primary Music Library (Pick At Least 1)",
                    detail: "Continuum curates playable music from your own tracks. Choose Plex Media Server (local FLAC/MP3 files with Track/Album tags), Navidrome (Subsonic server streaming), or Jellyfin. Enable up to two servers at once: one is the main server that Continuum curates from, and playlists can be published to both."
                )

                helpStepRow(
                    number: "2",
                    title: "Acoustic Smoothing, Sonic Bridges & 5-Tier Fallback Cascade",
                    detail: "Continuum features 5 configurable Sonic Bridge Modes (Off, Subtle, Balanced, Expressive, and Flow Reorder + Bridge). If AudioMuse-AI is enabled, it dynamically searches neural CLAP vectors to bridge widest energy transitions or resequence whole playlists for harmonic flow. If AudioMuse-AI is unreachable or disabled, Continuum automatically cascades across 5 fallback tiers: Plex Sonic ➔ Navidrome Subsonic ➔ ListenBrainz / Last.fm ➔ Local SQLite Acoustic Metadata (LUFS, BPM & Genre). Bridges are always theme-guarded and filtered to 90s–330s duration. With AudioMuse-AI on, you can also set Bridge Method to AudioMuse Song Path: it asks AudioMuse for a short route between the two songs around a gap (1 to 2 tracks, kept to the genres of either neighbor) and falls back to the standard search when no path fits."
                )

                helpStepRow(
                    number: "3",
                    title: "Cultural & Crowd Graphs: Last.fm & ListenBrainz",
                    detail: "Last.fm taps into global co-scrobbles to discover sound-alike artists and syncs your personal loved tracks. ListenBrainz provides open crowd graphs and canonical MusicBrainz IDs (MBIDs) without API rate limits. Both feed into the Crate Digger and Discovery Lens engines."
                )

                helpStepRow(
                    number: "4",
                    title: "Koito & Self-Hosted ListenBrainz Mirrors (Primary or Backup)",
                    detail: "Switch Primary Mode to Custom / Koito to use Koito or a self-hosted ListenBrainz server directly as your primary source (no listenbrainz.org account required), or expand Backup Mirror for automatic failover on primary errors or stale listens. Each server host is cached separately. Self-hosted mirrors supply listening history and top artists; collaborative filtering and MBID feedback remain exclusive to official ListenBrainz."
                )
            }
        }
    }

    // MARK: - Guide 1: Daily Pulse Resilience
    private var dailyPulseResilienceCard: some View {
        SettingsBubbleCard(
            title: "Flow Auto-Push & Sleep / Offline Resilience",
            subtitle: "How your rolling soundtrack stays fresh even when your laptop is closed or offline.",
            icon: "sun.haze.fill",
            accentColor: .orange
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(
                    number: "A",
                    title: "Custom Target Duration & Schedule Time",
                    detail: "Use the 'Auto-Push' switch, 'Target:' duration menu (15m to 3h), and 'At:' schedule picker right on the Flow card in the menu bar popover."
                )
                helpStepRow(
                    number: "B",
                    title: "Automatic Wake-from-Sleep Catch-Up",
                    detail: "If your Mac is asleep at scheduled time (e.g. 7:00 AM), Continuum detects macOS wake notifications and immediately curates and pushes today's soundtrack as soon as your Mac wakes."
                )
                helpStepRow(
                    number: "C",
                    title: "Offline Queue & Auto-Push on Reconnect",
                    detail: "If curated while offline or when your server is unreachable, it is queued locally and pushed automatically via NWPathMonitor the moment connectivity returns."
                )
                helpStepRow(
                    number: "D",
                    title: "Rate Today & Mix Feedback",
                    detail: "Use the Rate Today pill in the Studio header, inline Up / OK / Down controls on Flow history rows, or the rating buttons (and right-click menu) inside Playlists & Archive › Active on Server and Generation Archive to rate a mix. Ratings on Flow mixes stay synced and steer Daily Rotate toward the methods you prefer at each time of day."
                )
            }
        }
    }

    // MARK: - Guide 2: AI Curators
    private var aiCuratorsCard: some View {
        SettingsBubbleCard(
            title: "AI Curators, Local LLMs & Zero-Key Fallback",
            subtitle: "Zero-lock-in intelligence: offline Smart DJ, Local LLMs, or cloud Dual Shootout comparison.",
            icon: "sparkles",
            accentColor: .cyan
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(
                    number: "1",
                    title: "Zero-Key Offline Smart DJ & Local LLMs (LM Studio / Ollama)",
                    detail: "Works 100% offline with zero API keys using LUFS loudness, BPM, Camelot harmonic flow, and AudioMuse-AI or local acoustic embeddings. Optionally enable Local LLM (LM Studio, Ollama, or any OpenAI-compatible LAN endpoint) for prompt-driven curation, natural-language library queries, and zero-cost Dual Shootout comparison."
                )
                helpStepRow(
                    number: "2",
                    title: "Google Gemini (Recommended Fast/Low-Cost Tier)",
                    detail: "Create an API key at https://aistudio.google.com/app/apikey. Gemini 3.5 Flash Lite and 3.8 Flash curate candidate pools in ~1.5 seconds with an available Google AI Studio free tier."
                )
                helpStepRow(
                    number: "3",
                    title: "OpenAI ChatGPT & Anthropic Claude (Optional Providers)",
                    detail: "Optionally add an OpenAI API key (platform.openai.com) or Anthropic Claude key (console.anthropic.com) as your primary engine or Dual Shootout partner. Any single provider works independently."
                )
                helpStepRow(
                    number: "4",
                    title: "Dual A/B Shootout (Any Two Providers)",
                    detail: "When two or more providers are enabled (including Local LLM / LM Studio), 'Dual Shootout' runs your default engine and one partner (choose it under Shootout Partner) in parallel, so at most two are queried. 'Automatic' pairs your default with the next enabled provider (Gemini, then ChatGPT, then Claude, then Local LLM). If one arm is offline or times out, the shootout delivers the surviving mix instead of erroring out."
                )
                helpStepRow(
                    number: "5",
                    title: "Choosing a Provider: Read Your Own Numbers",
                    detail: "The comparison table in AI Curators is measured from your usage over the last 30 days: average estimated cost per call, average response time, and how often you pushed each provider's mix in a Dual Shootout. Dashes fill in as you use each provider. It is not a quality benchmark, so run a few shootouts and let your own picks decide. To keep costs down, run Local LLM / Gemini Flash Lite as default and save Dual Shootout for big sessions."
                )
            }
        }
    }

    // MARK: - Guide 3: Biometrics
    private var biometricsCard: some View {
        SettingsBubbleCard(
            title: "Apple Health, Oura Ring & Equilibrium Integration",
            subtitle: "How living autonomic recovery, sleep scores, and Hevy strength routines inform mixes without privacy compromises.",
            icon: "waveform.path.ecg",
            accentColor: .green
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(
                    number: "A",
                    title: "100% Standalone by Default",
                    detail: "Continuum never requires Equilibrium, Apple Health, or an Oura Ring. If Equilibrium is not installed, Continuum runs using time-of-day, local weather, and sonic analysis heuristics."
                )
                helpStepRow(
                    number: "B",
                    title: "Zero Health Permissions Needed",
                    detail: "Continuum never connects directly to HealthKit. Instead, Equilibrium acts as an air-gapped aggregator, generating flat digests (CURRENT_TRAINING_CONTEXT.md and oura_telemetry.json) that Continuum reads locally."
                )
                helpStepRow(
                    number: "C",
                    title: "Fit: Multi-Platform Workout & Recovery",
                    detail: "Fit unifies workout pacing across Hevy strength routines, Apple Health, Oura Ring recovery vitals, and future fitness integrations under a single multi-phase workout curator."
                )
                helpStepRow(
                    number: "D",
                    title: "Readiness Files (CSV)",
                    detail: "Point Continuum at a folder (iCloud Drive, Dropbox, Google Drive or local) holding files named readiness.<source>.csv, for example readiness.equilibrium.csv. Equilibrium writes one automatically; an Apple Shortcut or any script can write others."
                )
                helpStepRow(
                    number: "E",
                    title: "Source Priority & Fallbacks",
                    detail: "Sources are ranked in the order shown in Settings (use the arrows to reorder). Continuum uses the highest-ranked source that has a row from today or yesterday; lower sources are fallbacks. The status badge shows which source is active."
                )
                helpStepRow(
                    number: "F",
                    title: "Equilibrium Bridge (Local, iCloud & LAN HTTPS/mDNS)",
                    detail: "Optionally enable Equilibrium Bridge in Settings › Fitness & Biometrics to sync readiness, sleep/wake window, HRV/RHR baselines, cross-platform workouts (Hevy, Peloton, Apple Health, Oura, WHOOP), and daily training intent. In Equilibrium: open Equilibrium Studio › Settings › Cloud & Developer › Continuum Bridge (LAN Sync) → turn on Enable Continuum Bridge (LAN Sync) (shows a green Running badge) → click Copy Token (and enable Allow home Wi-Fi subnet if connecting over local Wi-Fi while Equilibrium's Remote Web is Tailscale-only) → paste into Continuum's Pairing Token field and click Save / Test Connection. Auto mode checks Local and iCloud snapshots first and falls back to LAN only when missing, older than 1 hour, or from a prior day. Muscle-recovery analytics remain in Equilibrium."
                )
                helpStepRow(
                    number: "G",
                    title: "Privacy",
                    detail: "Raw readiness, HRV, RHR, sleep, and temperature numbers stay on your Mac for Settings telemetry and deterministic rules — only fixed non-numeric energy and pacing phrases are ever sent to an AI model."
                )
            }
        }
    }

    // MARK: - Guide 4: Acoustic Loudness
    private var acousticLoudnessCard: some View {
        SettingsBubbleCard(
            title: "Acoustic Loudness (LUFS) & Bayesian Skip Filtering",
            subtitle: "How broadcast loudness and negative skip telemetry ensure optimal pacing.",
            icon: "speaker.wave.3.fill",
            accentColor: .purple
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(
                    number: "A",
                    title: "ITU-R BS.1770 Broadcast Loudness",
                    detail: "Reads track loudness in LUFS and dynamic range in LRA. Era-normalized scoring prevents pre-1995 classics from being excluded due to modern loudness war mastering."
                )
                helpStepRow(
                    number: "B",
                    title: "Bayesian Skip Penalties",
                    detail: "Tracks with high plays but frequent skips are penalized via Bayesian probability. Tracks with ≥3 skips exceeding 1.5x play count in 90 days are quarantined."
                )
                helpStepRow(
                    number: "C",
                    title: "Multi-Source BPM & Camelot Key Hydration",
                    detail: "Hydrates tempo and Camelot harmonic keys in precedence order: AudioMuse-AI -> Navidrome file tags -> isolated Deezer Public API fallback (lazy on shortlisted candidates with circuit-breaker protection). Zero-LLM DJ Beatmatch and Tempo Alignment (Off / Auto / Strict across 6 BPM corridors) blend BPM & Camelot smoothness with Sonic Graph similarity, and fall back to Sonic & Energy flow when BPM coverage is under 30% or LLMs are offline."
                )
            }
        }
    }

    // MARK: - Guide 5: Vibe Archetypes
    private var vibeArchetypesCard: some View {
        SettingsBubbleCard(
            title: "Flow Vibe Archetypes & Rolling Retention",
            subtitle: "How morning environment and vitals synthesize into 16 distinctive vibe presets.",
            icon: "sparkles.tv.fill",
            accentColor: .blue
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(
                    number: "A",
                    title: "16 Curated Presets",
                    detail: "Athletic (Continuum Tempo, Heavy Iron, Kinetic Ignition, Steady Stride), Atmospheric (Analog Warmth, Golden Hour, Late Night Chill, Neon Drift), Cognitive (Ambient Horizon, Daylight Groove, Deep Synthesis, Flow-State Focus), and Restorative (Dream Drift, Low-Tide Recovery, Morning Momentum, Quiet Sanctuary)."
                )
                helpStepRow(
                    number: "B",
                    title: "Rolling Pruning",
                    detail: "Keeps your configured retention window (default 5 days) and overwrites today's playlist cleanly upon re-roll."
                )
            }
        }
    }

    // MARK: - Guide 6: Apple Music & Playlisty Handoff
    private var appleMusicCard: some View {
        SettingsBubbleCard(
            title: "Apple Music, Playlisty & Native M3U8 Export",
            subtitle: "Send curated playlists to Apple Music or export offline .m3u8 / .plif files.",
            icon: "music.note.list",
            accentColor: .pink
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(
                    number: "1",
                    title: "Recommended: Interactive .plif Preview (Mac)",
                    detail: "Keep Default Handoff Action set to 'Open .plif in Playlisty (Interactive Preview)'. Clicking 'Send to Playlisty' opens the mix directly in Playlisty for Apple Music with zero Siri Shortcuts or macOS privacy popups, preserving playlist title, album tags, and description."
                )
                helpStepRow(
                    number: "2",
                    title: "Optional: Send / Save to All & iPhone/iPad Import",
                    detail: "Enable 'Auto-export Daily Continuous & published mixes to iCloud Drive' to keep iCloud Drive/Cadence/Playlists/latest/ up to date (with configurable Auto-Export Scope, Keep cap, and Max Age auto-pruning).\n• On iPhone/iPad: Open Files › iCloud Drive › Cadence › Playlists › latest and share `[Continuum] - Flow.plif` to Playlisty (iOS Playlisty also supports Replace Mode to update the playlist in place), or attach an iOS Shortcuts Automation (App 'Music' Is Opened or Time of Day → File `[Continuum] - Flow.m3u8` → Run 'Continuum to Apple Music')."
                )
                helpStepRow(
                    number: "3",
                    title: "Optional: Signed Siri Shortcuts",
                    detail: "In Settings › Music Sources & Sync › Apple Music & Playlisty Handoff, click 'Install Signed Shortcuts…' to generate and Apple-sign 'Continuum to Apple Music' into iCloud Drive for iOS/CLI workflows."
                )
                helpStepRow(
                    number: "4",
                    title: "Standard M3U8 Playlists",
                    detail: "Download standard Extended M3U8 playlists (via 'Export .m3u8' or ⌘E) to import directly into Apple Music / iTunes library (File › Library › Import Playlist), VLC, or portable media players without local path dependencies."
                )
            }
        }
    }

    // MARK: - Guide 7: Keyboard Shortcuts
    private var keyboardShortcutsCard: some View {
        SettingsBubbleCard(
            title: "Keyboard Shortcuts & Quick Actions",
            subtitle: "Active across Studio and Review windows.",
            icon: "keyboard.fill",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 8) {
                helpStepRow(number: "⌘,", title: "Open Studio & Tools", detail: "Opens the main Studio Hub.")
                helpStepRow(number: "⇧⌘M", title: "Cycle Mini Player Mode", detail: "Cycles Floating Mini Player & Unrated Track Nudge between Off, Unrated Track Nudge, and Floating Mini Player.")
                helpStepRow(number: "Space", title: "Play / Pause Active Track", detail: "Toggles playback when a Continuum window is focused and no text field is active.")
                helpStepRow(number: "1–5 / 0", title: "Quick-Rate Active Track", detail: "Rates the playing track 1–5★ (pressing the current star or 0 clears the rating) whenever no text field is active.")
                helpStepRow(number: "← / →", title: "Previous / Next Track", detail: "Skips tracks with ← / → in the Menu Bar Popover or Floating Mini Player, or ⌘← / ⌘→ from Studio.")
                helpStepRow(number: "⌘#", title: "Switch Studio Tabs (⌘1–⌘7)", detail: "Jumps directly across top-level Studio tabs in left-to-right order (AI DJ, Flow, Fit, Picks, Crate Digger, Playlists & Archive, Settings).")
                helpStepRow(number: "⌘↩", title: "Push Active Playlist", detail: "Publishes the currently selected staged playlist to active destinations.")
                helpStepRow(number: "⌘R", title: "Re-roll Mix", detail: "Regenerates the staged playlist with fresh track selections.")
                helpStepRow(number: "⌘⌫", title: "Discard Mix", detail: "Discards the staged mix and closes Review.")
                helpStepRow(number: "⌘1 / ⌘2", title: "Select Candidate A or B", detail: "Switches between Candidate A and Candidate B in Dual Shootout.")
                helpStepRow(number: "⌘B", title: "Push Both Candidates", detail: "Publishes both mixes with distinct model suffixes.")
                helpStepRow(number: "⌘F", title: "Focus Search", detail: "Focuses routine filter search in Hevy Workouts.")
            }
        }
    }

    func helpStepRow(number: String, title: String, detail: String) -> some View {
        HStack(alignment: .top, spacing: 10) {
            Text(number)
                .font(.cadenceSystem(size: 10, weight: .bold, design: .rounded))
                .foregroundColor(state.currentTheme.actionTintForeground)
                .frame(width: 18, height: 18)
                .background(Circle().fill(state.currentTheme.actionTint.opacity(0.85)))
                .padding(.top, 1)

            VStack(alignment: .leading, spacing: 2) {
                Text(title)
                    .font(.cadenceSystem(size: 12, weight: .semibold))
                    .foregroundColor(.primary)
                Text(detail)
                    .font(.cadenceSystem(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }
}
