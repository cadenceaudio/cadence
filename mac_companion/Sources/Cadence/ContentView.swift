import SwiftUI

struct ContentView: View {
    @EnvironmentObject var state: AppStateManager
    @ObservedObject private var layoutConfig = AppLayoutConfig.shared
    @State private var isPromptExpanded: Bool = false
    @State private var selectedVibeCategory: String = "Athletic"
    @AppStorage("telemetrySourceFilter") private var telemetrySourceFilter: String = "both"
    @State private var showFirstRunSheet: Bool = false

    private var allVibes: [VibePresetData] { VibePresetData.allPresets }

    var body: some View {
        VStack(spacing: 0) {
            // Header Bar
            PopoverHeaderBar(state: state)

            Divider()

            if state.isGenerating || state.isGeneratingDailyPulse {
                CurationSynthesisBannerView(state: state) {
                    PlaylistPreviewWindowController.shared.show(state: state)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .transition(.opacity.combined(with: .move(edge: .top)))
            }

            ScrollView(.vertical, showsIndicators: true) {
                VStack(spacing: 10) {
                    // Push Confirmation Banner (Dismissible Toast)
                    if let conf = state.pushConfirmation {
                        VStack(alignment: .leading, spacing: 6) {
                            HStack(alignment: .center, spacing: 7) {
                                Image(systemName: "checkmark.seal.fill")
                                    .foregroundColor(.green)
                                    .font(.cadenceSystem(size: 14))

                                VStack(alignment: .leading, spacing: 2) {
                                    HStack(spacing: 5) {
                                        Text("Pushed to \(conf.destinationSummary)")
                                            .font(.cadenceSystem(size: 11, weight: .bold))
                                            .foregroundColor(.primary)

                                        PushDestinationBadges(destinations: conf.destinations)
                                    }

                                    Text("\"\(conf.title)\" • \(conf.trackCount) tracks")
                                        .font(.cadenceSystem(size: 10))
                                        .foregroundColor(.cadenceSecondaryText)
                                        .lineLimit(1)
                                }

                                Spacer()

                                Button(action: {
                                    withAnimation {
                                        state.pushConfirmation = nil
                                    }
                                }) {
                                    Image(systemName: "xmark")
                                        .font(.cadenceSystem(size: 9, weight: .semibold))
                                        .foregroundColor(.cadenceSecondaryText)
                                        .padding(4)
                                }
                                .buttonStyle(.plain)
                            }

                            PushOpenLinksRow(state: state, destinations: conf.destinations)
                        }
                        .padding(9)
                        .background(RoundedRectangle(cornerRadius: 8).fill(Color.green.opacity(0.10)))
                        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.green.opacity(0.3), lineWidth: 1))
                        .padding(.horizontal, 12)
                        .transition(.move(edge: .top).combined(with: .opacity))
                    }

                    // Onboarding Card (Plex Server Connection)
                    if state.enablePlex && !state.plexConfigured {
                        VStack(alignment: .leading, spacing: 8) {
                            HStack {
                                Image(systemName: "exclamationmark.triangle.fill")
                                    .foregroundColor(.orange)
                                Text("Plex Server Offline or Not Configured")
                                    .font(.cadenceSubheadline)
                                    .fontWeight(.bold)
                            }
                            Text("Continuum needs your Plex Media Server URL and access token to index your music library and generate playlists.")
                                .font(.cadenceCaption)
                                .foregroundColor(.cadenceSecondaryText)

                            HStack {
                                Spacer()
                                Button("Open Settings & Connect") {
                                    AdvancedToolsWindowController.shared.show(state: state, initialSection: .sources)
                                }
                                .buttonStyle(.borderedProminent)
                                .tint(.orange)
                                .controlSize(.small)
                            }
                        }
                        .padding(10)
                        .background(RoundedRectangle(cornerRadius: 8).fill(Color.orange.opacity(0.12)))
                        .padding(.horizontal, 12)
                    }

                    // Staged AI / Smart Playlist Ready Banner
                    if let pending = state.pendingPlaylist {
                        VStack(alignment: .leading, spacing: 6) {
                            HStack {
                                Circle().fill(pending.alternativeModel != nil ? Color.purple : (pending.title.contains("[Smart]") ? Color.cyan : Color.green)).frame(width: 8, height: 8)
                                Text(pending.alternativeModel != nil ? "AI A/B SHOOTOUT READY" : (pending.title.contains("[Smart]") ? "SMART PLAYLIST READY" : "AI PLAYLIST READY"))
                                    .font(.cadenceSystem(size: 9.5, weight: .bold))
                                    .foregroundColor(pending.alternativeModel != nil ? .purple : (pending.title.contains("[Smart]") ? .cyan : .green))
                                Spacer()
                                Text("\(pending.trackCount) tracks • \(String(format: "%.0f", pending.durationMinutes))m (Target: \(pending.targetDurationMinutes)m)")
                                    .font(.cadenceCaption2)
                                    .foregroundColor(.cadenceSecondaryText)

                                Button(action: {
                                    withAnimation {
                                        state.clearPendingPlaylist()
                                    }
                                }) {
                                    Image(systemName: "xmark.circle.fill")
                                        .font(.cadenceSystem(size: 11))
                                        .foregroundColor(.cadenceSecondaryText)
                                }
                                .buttonStyle(.plain)
                                .help("Clear / dismiss staged playlist")
                            }
                            Text(pending.title)
                                .font(.cadenceSubheadline)
                                .fontWeight(.bold)

                            HStack(spacing: 6) {
                                Button(pending.alternativeModel != nil ? "Review & Compare" : "Review & Edit") {
                                    state.activeStudioTab = 4
                                    state.playlistsStudioSegment = 0
                                    AdvancedToolsWindowController.shared.show(state: state, initialTab: 4)
                                }
                                .buttonStyle(.bordered)
                                .tint(state.currentTheme.buttonBorderTint)
                                .controlSize(.small)

                                let hasDual = pending.alternativeModel != nil && !pending.alternativeTracks.isEmpty
                                let activeModel = LLMProvider.label(pending.model)
                                let singlePushLabel = state.pushButtonLabel(candidateModel: hasDual ? activeModel : nil)

                                Button(singlePushLabel) {
                                    state.pushPendingPlaylist()
                                }
                                .buttonStyle(.borderedProminent)
                                .tint(state.currentTheme.actionTint)
                                .controlSize(.small)

                                if pending.alternativeModel != nil && !pending.alternativeTracks.isEmpty {
                                    Button("Push Both") {
                                        state.pushBothPlaylists()
                                    }
                                    .buttonStyle(.bordered)
                                    .tint(state.currentTheme.buttonBorderTint)
                                    .controlSize(.small)
                                    .disabled(state.isPushing)
                                    .help("Push both Candidate A and Candidate B to Plex")
                                }

                                Spacer()

                                Button(action: {
                                    state.regeneratePendingPlaylist()
                                }) {
                                    HStack(spacing: 3) {
                                        if state.isGenerating {
                                            ProgressView().controlSize(.mini)
                                        } else {
                                            Image(systemName: "arrow.triangle.2.circlepath")
                                        }
                                        Text("Re-roll")
                                    }
                                    .font(.cadenceSystem(size: 10))
                                }
                                .buttonStyle(.bordered)
                                .tint(state.currentTheme.buttonBorderTint)
                                .controlSize(.small)
                                .disabled(state.isGenerating)
                                .help("Regenerate mix with fresh track selections")

                                DestructiveActionButton(
                                    title: "",
                                    iconName: "trash",
                                    confirmationTitle: "Discard Staged Playlist?",
                                    confirmationMessage: "Are you sure you want to discard this staged playlist? This will remove the pending tracks from staging.",
                                    confirmButtonTitle: "Discard Playlist",
                                    style: .iconOnly,
                                    size: .small,
                                    action: {
                                        withAnimation {
                                            state.clearPendingPlaylist()
                                        }
                                    }
                                )
                                .help("Discard and clear staged playlist")
                            }
                        }
                        .padding(10)
                        .themeCard(theme: state.currentTheme)
                        .padding(.horizontal, 12)
                    }

                    // Now Playing (Plex / Sonos & Navidrome) — hidden when idle
                    NowPlayingRatingCard(state: state)

                    // Menu Bar Layout: Compact companion vs Full Section Organizer
                    if layoutConfig.displayMode == .compact {
                        CompactDailyCadenceCard(state: state)
                        CompactVibePicksCard(state: state)
                        CompactStudioLauncherBar(state: state)
                    } else {
                        ForEach(layoutConfig.order) { section in
                            if layoutConfig.visibleSections.contains(section) {
                                sectionCardView(for: section)
                            }
                        }
                    }
                }
                .padding(.vertical, 8)
                .id("popover-content-scale-\(state.textScale.rawValue)-\(state.textWeight.rawValue)")
            }
            .frame(maxHeight: .infinity)

            Divider()

            // Status Footer Bar
            StatusFooterBarView(state: state)
        }
        .frame(width: state.popoverWidth, height: state.popoverHeight)
        .frame(minWidth: 440, maxWidth: 800, minHeight: 340, maxHeight: 1000)
        .preferredColorScheme(state.appAppearanceMode.colorScheme)
        .environment(\.cadenceTextScale, state.textScale)
        .background(
            ZStack {
                state.currentTheme.canvasSurface
                state.currentTheme.cardBackgroundOverlay.opacity(0.4)
            }
        )
        .onAppear {
            state.refreshStatus()
            NowPlayingStore.shared.beginObserving(repoPath: state.repoPath)
            if !UserDefaults.standard.bool(forKey: "CadenceHasCompletedOnboarding") {
                showFirstRunSheet = true
            }
        }
        .onDisappear { NowPlayingStore.shared.endObserving() }
        .sheet(isPresented: $showFirstRunSheet) {
            FirstRunOnboardingSheet(state: state) {
                showFirstRunSheet = false
                state.refreshStatus()
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: NSApplication.didBecomeActiveNotification)) { _ in
            if !state.isGenerating && !state.isSyncing {
                state.refreshStatusIfStale(minInterval: 20.0)
            }
        }
    }

    // MARK: - Modular Collapsible Section Cards

    @ViewBuilder
    private func sectionCardView(for section: CadenceSection) -> some View {
        let isExpanded = layoutConfig.runtimeExpanded.contains(section)
        switch section {
        case .dailyPulse:
            dailyPulseSectionCard(isExpanded: isExpanded)
        case .quickVibes:
            EmptyView() // Presets merged into unified AI Mood & Vibe Studio
        case .moodStudio:
            moodStudioSectionCard(isExpanded: isExpanded)
        case .telemetry:
            telemetrySectionCard(isExpanded: isExpanded)
        case .managedPlaylists:
            managedPlaylistsSectionCard(isExpanded: isExpanded)
        }
    }

    // 1. Daily Pulse Card
    @ViewBuilder
    private func dailyPulseSectionCard(isExpanded: Bool) -> some View {
        let accent = state.currentTheme.sectionAccent(for: .dailyPulse)
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .center, spacing: 6) {
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.16)) {
                        layoutConfig.toggleRuntimeExpanded(.dailyPulse)
                    }
                }) {
                    HStack(spacing: 5) {
                        Image(systemName: "sun.horizon.fill")
                            .font(.cadenceSystem(size: 10, weight: .semibold))
                            .foregroundColor(accent)
                        Text("CONTINUUM FLOW")
                            .font(.cadenceSystem(size: 9.5, weight: .bold))
                            .foregroundColor(state.currentTheme.isMonochrome ? .secondary : accent.opacity(0.92))
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)

                Text("• \(todayDayAndDateString())")
                    .font(.cadenceSystem(size: 9.5, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)

                Spacer()

                // Pop out to Daily Pulse Studio Window
                Button(action: {
                    AdvancedToolsWindowController.shared.show(state: state, initialTab: 1)
                }) {
                    Image(systemName: "arrow.up.forward.app")
                        .font(.cadenceSystem(size: 8.5))
                        .foregroundColor(state.currentTheme.actionTint.opacity(0.85))
                        .padding(2.5)
                        .background(RoundedRectangle(cornerRadius: 3.5).fill(state.currentTheme.actionTint.opacity(0.12)))
                }
                .buttonStyle(.plain)
                .help("Open Flow & Context Studio in Studio & Tools window")

                // Pushed Today / Queued Status Badge (Visible when collapsed)
                if state.dailyPulsePendingOfflinePush {
                    HStack(spacing: 3) {
                        Image(systemName: "icloud.and.arrow.up")
                            .font(.cadenceSystem(size: 9))
                        Text("Queued")
                            .font(.cadenceSystem(size: 8.5, weight: .semibold))
                    }
                    .foregroundColor(.orange)
                    .padding(.horizontal, 4)
                    .padding(.vertical, 1.5)
                    .background(Capsule().fill(Color.orange.opacity(0.14)))
                    .help("Curated while offline — will push automatically as soon as connection is restored")
                } else if state.dailyPulseCompletedToday {
                    HStack(spacing: 3) {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.cadenceSystem(size: 9))
                        Text("Pushed Today")
                            .font(.cadenceSystem(size: 8.5, weight: .semibold))
                    }
                    .foregroundColor(.green)
                    .padding(.horizontal, 4)
                    .padding(.vertical, 1.5)
                    .background(Capsule().fill(Color.green.opacity(0.14)))
                    .help("Today's Flow playlist has been pushed to your active music library")
                }

                Toggle("Auto-Push", isOn: Binding(
                    get: { state.dailyPulseEnabled },
                    set: { state.setDailyPulseEnabled($0) }
                ))
                .toggleStyle(.switch)
                .controlSize(.mini)
                .font(.cadenceSystem(size: 9.5, weight: .semibold))
                .tint(state.currentTheme.actionTint)
                .help("Automatically curate and push your Flow at the scheduled time (and auto-catch-up when waking from sleep or reconnecting online)")

                Button(action: {
                    withAnimation(.easeInOut(duration: 0.16)) {
                        layoutConfig.toggleRuntimeExpanded(.dailyPulse)
                    }
                }) {
                    Image(systemName: isExpanded ? "chevron.down" : "chevron.right")
                        .font(.cadenceSystem(size: 8.5, weight: .semibold))
                        .foregroundColor(.secondary.opacity(0.7))
                        .padding(2)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }

            if isExpanded {
                dailyPulseBodyView
                    .transition(
                        .asymmetric(
                            insertion: .opacity.animation(.easeOut(duration: 0.15)),
                            removal: .identity
                        )
                    )
            }
        }
        .modifier(RecessedBubbleWellModifier(theme: state.currentTheme, accentColor: state.currentTheme.isMonochrome ? nil : accent, washColor: state.currentTheme.wellWashColor))
        .padding(.horizontal, 12)
    }

    private var dailyPulseBodyView: some View {
        VStack(alignment: .leading, spacing: 6) {
            // Weather & Biometric readout
            HStack(spacing: 8) {
                WeatherLocationPill(state: state)

                if state.equilibriumAvailable && !state.equilibriumSummary.isEmpty {
                    HStack(spacing: 3) {
                        Circle().fill(Color.green).frame(width: 5, height: 5)
                        Text(state.equilibriumSummary)
                            .font(.cadenceSystem(size: 9.5, weight: .medium))
                            .foregroundColor(.green)
                            .lineLimit(1)
                    }
                }

                Spacer()
            }

            // Unified Duration Control (Option A: Smooth 15m-8h Slider + Clickable Preset Badge) & Auto-Curate Time Controls
            VStack(spacing: 6) {
                HStack(spacing: 6) {
                    Image(systemName: "hourglass")
                        .font(.cadenceSystem(size: 8.5))
                        .foregroundColor(.cadenceSecondaryText)
                    Text("Duration:")
                        .font(.cadenceSystem(size: 9))
                        .foregroundColor(.cadenceSecondaryText)

                    Menu {
                        Group {
                            ForEach([15, 30, 45, 60, 75, 90], id: \.self) { mins in
                                Button(action: {
                                    state.dailyPulseDuration = mins
                                    state.setDailyPulseDuration(mins)
                                }) {
                                    HStack {
                                        Text("\(mins) mins")
                                        if state.dailyPulseDuration == mins {
                                            Image(systemName: "checkmark")
                                        }
                                    }
                                }
                            }
                        }
                        Divider()
                        Group {
                            ForEach([120, 150, 180, 240, 300, 360, 420, 480], id: \.self) { mins in
                                Button(action: {
                                    state.dailyPulseDuration = mins
                                    state.setDailyPulseDuration(mins)
                                }) {
                                    HStack {
                                        Text(state.formatDurationLabel(mins))
                                        if state.dailyPulseDuration == mins {
                                            Image(systemName: "checkmark")
                                        }
                                    }
                                }
                            }
                        }
                    } label: {
                        Text(state.formatDurationLabel(state.dailyPulseDuration))
                            .font(.cadenceSystem(size: 9.5, weight: .bold, design: .monospaced))
                            .foregroundColor(state.currentTheme.primaryAccent)
                            .padding(.horizontal, 4.5)
                            .padding(.vertical, 1.5)
                            .background(RoundedRectangle(cornerRadius: 4).fill(state.currentTheme.primaryAccent.opacity(0.11)))
                    }
                    .menuStyle(.borderlessButton)
                    .menuIndicator(.hidden)
                    .fixedSize()
                    .help("Click to jump to a preset duration, or drag the slider (15m to 8h)")

                    Slider(
                        value: Binding(
                            get: { Double(max(15, min(480, state.dailyPulseDuration))) },
                            set: { newVal in
                                state.dailyPulseDuration = state.snapSliderDuration(newVal)
                            }
                        ),
                        in: 15...480,
                        onEditingChanged: { editing in
                            if !editing {
                                state.setDailyPulseDuration(state.dailyPulseDuration)
                            }
                        }
                    )
                    .controlSize(.mini)
                    .tint(state.currentTheme.actionTint)

                    Text("8h max")
                        .font(.cadenceSystem(size: 8))
                        .foregroundColor(.secondary.opacity(0.75))
                        .help("Slider range: 15m to 8h max")
                }

                HStack(spacing: 8) {
                    if state.dailyPulseEnabled {
                        HStack(spacing: 3) {
                            Image(systemName: "alarm")
                                .font(.cadenceSystem(size: 8.5))
                                .foregroundColor(.cadenceSecondaryText)
                            Text("Auto-Curate At:")
                                .font(.cadenceSystem(size: 9))
                                .foregroundColor(.cadenceSecondaryText)
                            Picker("", selection: Binding(
                                get: { state.dailyPulseTime },
                                set: { state.setDailyPulseTime($0) }
                            )) {
                                ForEach(dailyPulseScheduleOptions, id: \.value) { opt in
                                    Text(opt.label).tag(opt.value)
                                }
                            }
                            .pickerStyle(.menu)
                            .controlSize(.mini)
                            .frame(width: 84)
                        }
                        .help("Scheduled daily auto-curate & push time. Automatically catches up on wake/reconnect if Mac was asleep or offline.")
                    }

                    Spacer()

                    Menu {
                        Picker("Flow Curation", selection: Binding(
                            get: { state.dailyPulseCurationMode },
                            set: { state.setDailyPulseCurationMode($0) }
                        )) {
                            ForEach(CurationMode.allCases) { mode in
                                Text(mode.displayName).tag(mode)
                            }
                        }
                        .pickerStyle(.inline)
                        .labelsHidden()
                    } label: {
                        HStack(spacing: 3) {
                            Image(systemName: state.dailyPulseCurationMode.iconName)
                                .font(.cadenceSystem(size: 7.5, weight: .semibold))
                            Text(state.dailyPulseCurationMode.displayName)
                                .font(.cadenceSystem(size: 8.5, weight: .medium))
                        }
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(
                            Capsule().fill(
                                (state.dailyPulseCurationMode == .discovery ? Color.cyan : Color.orange).opacity(0.15)
                            )
                        )
                        .foregroundColor(state.dailyPulseCurationMode == .discovery ? .cyan : .orange)
                    }
                    .menuStyle(.borderlessButton)
                    .menuIndicator(.hidden)
                    .fixedSize()
                    .help("Flow Curation Mode: \(state.dailyPulseCurationMode.shortSubtitle)")

                    MenuBarMethodChip(state: state)

                    Text(state.isRollingDailyLifecycle
                        ? "Rolling \(state.dailyPulseRetentionDays)-Day"
                        : (state.isEvergreenShiftsLifecycle ? "3 Shifts • In-Place" : "Continuous • In-Place"))
                        .font(.cadenceSystem(size: 8.5))
                        .foregroundColor(.cadenceSecondaryText)
                }

                if state.dailyPulseEnabled && state.livingPulseEnabled && !state.isRollingDailyLifecycle {
                    HStack(spacing: 5) {
                        Image(systemName: "calendar.day.timeline.left")
                            .font(.cadenceSystem(size: 8.5))
                            .foregroundColor(.cadenceSecondaryText)
                        Text("Shifts:")
                            .font(.cadenceSystem(size: 9))
                            .foregroundColor(.cadenceSecondaryText)
                        CircadianScheduleRow(state: state, compact: true)
                    }
                }
            }

            // Action button
            Button(action: {
                state.generateDailyPulse()
            }) {
                HStack {
                    if state.isGeneratingDailyPulse {
                        ProgressView().controlSize(.mini)
                        Text("Synthesizing Dual A/B Shootout (\(state.formatDurationLabel(state.dailyPulseDuration)))...")
                            .font(.cadenceSystem(size: 10.5, weight: .semibold))
                    } else {
                        Image(systemName: "sparkles")
                            .font(.cadenceSystem(size: 10))
                        let targetTitle = state.dailyPulseTargetTitle(dayName: todayDayName())
                        Text("Generate \(targetTitle) (\(state.formatDurationLabel(state.dailyPulseDuration)))")
                            .font(.cadenceSystem(size: 10.5, weight: .semibold))
                    }
                    Spacer()
                    Image(systemName: "arrow.up.forward.circle")
                        .font(.cadenceSystem(size: 10))
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 6)
                .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.actionTint.opacity(0.12)))
                .foregroundColor(state.currentTheme.actionTint)
            }
            .buttonStyle(.plain)
            .disabled(state.isGenerating || state.isGeneratingDailyPulse)
        }
    }

    // 2. Quick Vibe Presets Card (Merged into unified AI Mood & Vibe Studio)
    @ViewBuilder
    private func quickVibesSectionCard(isExpanded: Bool) -> some View {
        EmptyView()
    }

    // 3. AI Mood & Hevy Studio Card
    @ViewBuilder
    private func moodStudioSectionCard(isExpanded: Bool) -> some View {
        let accent = state.currentTheme.sectionAccent(for: .moodStudio)
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.16)) {
                        layoutConfig.toggleRuntimeExpanded(.moodStudio)
                    }
                }) {
                    HStack(spacing: 5) {
                        Image(systemName: "wand.and.stars")
                            .font(.cadenceSystem(size: 10, weight: .semibold))
                            .foregroundColor(accent)
                        Text(state.aiConfigured ? "AI MOOD & VIBE STUDIO" : "SMART MOOD & VIBE STUDIO (LOCAL)")
                            .font(.cadenceSystem(size: 9, weight: .bold))
                            .foregroundColor(state.currentTheme.isMonochrome ? .secondary : accent.opacity(0.92))
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)

                if state.configuredLLMNames.count >= 2 {
                    Menu {
                        ForEach(LLMProvider.all, id: \.tag) { p in
                            Button(action: { state.setProvider(p.tag) }) {
                                HStack {
                                    Text(p.name)
                                    if state.aiProvider == p.tag && !state.compareDualLLMs {
                                        Image(systemName: "checkmark")
                                    }
                                }
                            }
                        }
                        Divider()
                        Button(action: { state.setProvider("both") }) {
                            HStack {
                                Label("Dual A/B Shootout", systemImage: "arrow.left.arrow.right")
                                if state.shouldUseDualShootout {
                                    Image(systemName: "checkmark")
                                }
                            }
                        }
                        Divider()
                        Button(action: { state.setProvider("smart_local") }) {
                            HStack {
                                Label("Local Sonic DJ (Offline)", systemImage: "opticaldisc")
                                if state.aiProvider == "smart_local" {
                                    Image(systemName: "checkmark")
                                }
                            }
                        }
                    } label: {
                        HStack(spacing: 3) {
                            if state.shouldUseDualShootout {
                                Image(systemName: "arrow.left.arrow.right")
                                    .font(.cadenceSystem(size: 7.5))
                                Text("Dual A/B")
                                    .font(.cadenceSystem(size: 8, weight: .semibold))
                                    .foregroundColor(.cyan)
                            } else if state.aiProvider == "openai" || state.aiProvider == "anthropic" {
                                Image(systemName: "cpu")
                                    .font(.cadenceSystem(size: 7.5))
                                Text(LLMProvider.label(state.aiProvider))
                                    .font(.cadenceSystem(size: 8, weight: .semibold))
                            } else if state.aiProvider == "smart_local" {
                                Image(systemName: "opticaldisc")
                                    .font(.cadenceSystem(size: 7.5))
                                Text("Local")
                                    .font(.cadenceSystem(size: 8, weight: .semibold))
                            } else {
                                Image(systemName: "sparkles")
                                    .font(.cadenceSystem(size: 7.5))
                                Text("Gemini")
                                    .font(.cadenceSystem(size: 8, weight: .semibold))
                            }
                        }
                        .padding(.horizontal, 5)
                        .padding(.vertical, 1.5)
                        .background(RoundedRectangle(cornerRadius: 3).fill(state.currentTheme.actionTint.opacity(0.15)))
                        .foregroundColor(state.currentTheme.actionTint)
                    }
                    .menuStyle(.borderlessButton)
                    .menuIndicator(.hidden)
                    .fixedSize()
                    .help("Switch AI engine or compare both in parallel")
                } else {
                    HStack(spacing: 3) {
                        Image(systemName: state.aiConfigured ? (state.aiProvider == "gemini" ? "sparkles" : "cpu") : "opticaldisc")
                            .font(.cadenceSystem(size: 7.5))
                        Text(state.aiConfigured ? LLMProvider.label(state.aiProvider) : "Local Sonic")
                            .font(.cadenceSystem(size: 8, weight: .semibold))
                    }
                    .padding(.horizontal, 4)
                    .padding(.vertical, 1)
                    .background(RoundedRectangle(cornerRadius: 3).fill(state.aiConfigured ? state.currentTheme.actionTint.opacity(0.12) : Color.cyan.opacity(0.12)))
                    .foregroundColor(state.aiConfigured ? state.currentTheme.actionTint : .cyan)
                }

                if state.aiConfigured {
                    Button(action: {
                        AdvancedToolsWindowController.shared.show(state: state, initialSection: .aiCurators)
                    }) {
                        HStack(spacing: 3) {
                            Image(systemName: state.aiUsage.limitReached ? "exclamationmark.triangle.fill" : "gauge.with.dots.needle.bottom.50percent")
                                .font(.cadenceSystem(size: 7.5))
                            Text(state.aiDailyRequestLimit > 0
                                 ? "\(state.aiUsage.todayRequests)/\(state.aiDailyRequestLimit)"
                                 : "\(state.aiUsage.todayRequests) reqs")
                                .font(.cadenceSystem(size: 8, weight: .medium, design: .monospaced))
                        }
                        .padding(.horizontal, 4.5)
                        .padding(.vertical, 1.5)
                        .background(RoundedRectangle(cornerRadius: 3).fill((state.aiUsage.limitReached ? Color.orange : Color.secondary).opacity(0.12)))
                        .foregroundColor(state.aiUsage.limitReached ? .orange : .secondary)
                    }
                    .buttonStyle(.plain)
                    .help("Today's Cloud LLM Requests: \(state.aiUsage.todayRequests) (\(state.aiUsage.todayTokens) tokens). Click to view full LLM Usage, Rate Limits & Guardrails in Studio Settings.")
                }

                Spacer()

                // Pop out to Studio Lab Window
                Button(action: {
                    AdvancedToolsWindowController.shared.show(state: state, initialTab: 0)
                }) {
                    Image(systemName: "arrow.up.forward.app")
                        .font(.cadenceSystem(size: 8.5))
                        .foregroundColor(state.currentTheme.actionTint.opacity(0.85))
                        .padding(2.5)
                        .background(RoundedRectangle(cornerRadius: 3.5).fill(state.currentTheme.actionTint.opacity(0.12)))
                }
                .buttonStyle(.plain)
                .help("Open AI DJ & Shootout Lab in Studio & Tools window")

                // 1-Click Vibe View Style Toggle Button
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.16)) {
                        let nextStyle: VibePresetViewStyle = (layoutConfig.vibeViewStyle == .matrix4x3) ? .segmentedTabs : .matrix4x3
                        layoutConfig.setVibeViewStyle(nextStyle)
                    }
                }) {
                    Image(systemName: layoutConfig.vibeViewStyle.iconName)
                        .font(.cadenceSystem(size: 8.5))
                        .foregroundColor(state.currentTheme.actionTint.opacity(0.85))
                        .padding(2.5)
                        .background(RoundedRectangle(cornerRadius: 3.5).fill(state.currentTheme.actionTint.opacity(0.12)))
                }
                .buttonStyle(.plain)
                .help("Switch Vibe Preset Layout: Currently \(layoutConfig.vibeViewStyle.displayName). Click to toggle between 4×4 Matrix and Category Tabs.")

                Button(action: {
                    withAnimation(.easeInOut(duration: 0.16)) {
                        layoutConfig.toggleRuntimeExpanded(.moodStudio)
                    }
                }) {
                    Image(systemName: isExpanded ? "chevron.down" : "chevron.right")
                        .font(.cadenceSystem(size: 8.5, weight: .semibold))
                        .foregroundColor(.secondary.opacity(0.7))
                        .padding(2)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }

            if isExpanded {
                moodStudioBodyView
                    .transition(
                        .asymmetric(
                            insertion: .opacity.animation(.easeOut(duration: 0.15)),
                            removal: .identity
                        )
                    )
            }
        }
        .modifier(RecessedBubbleWellModifier(theme: state.currentTheme, accentColor: state.currentTheme.isMonochrome ? nil : accent, washColor: state.currentTheme.wellWashColor))
        .padding(.horizontal, 12)
    }

    private var moodStudioBodyView: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                if state.equilibriumAvailable && !state.equilibriumSummary.isEmpty {
                    Button(action: {
                        if !state.customPromptText.contains("Athlete Recovery:") {
                            let sep = state.customPromptText.isEmpty ? "" : " | "
                            state.customPromptText += "\(sep)Athlete Recovery: \(state.equilibriumSummary)"
                            withAnimation { isPromptExpanded = true }
                        }
                    }) {
                        HStack(spacing: 3) {
                            Circle()
                                .fill(state.equilibriumReadiness == "high" ? Color.green : (state.equilibriumReadiness == "recovery" ? Color.orange : Color.blue))
                                .frame(width: 5.5, height: 5.5)
                            Text("Sync Vitals")
                                .font(.cadenceSystem(size: 8, weight: .semibold))
                        }
                        .padding(.horizontal, 4)
                        .padding(.vertical, 1.5)
                        .background(RoundedRectangle(cornerRadius: 3).fill(Color.green.opacity(0.12)))
                        .foregroundColor(state.equilibriumReadiness == "high" ? .green : .secondary)
                    }
                    .buttonStyle(.plain)
                    .help("Inject living Apple Health / Equilibrium recovery vitals: \(state.equilibriumSummary)")
                }

                Spacer()

                Button(action: {
                    withAnimation {
                        isPromptExpanded.toggle()
                    }
                }) {
                    HStack(spacing: 2) {
                        Image(systemName: isPromptExpanded ? "chevron.up" : "chevron.down")
                            .font(.cadenceSystem(size: 7.5))
                        Text(isPromptExpanded ? "Collapse" : "Expand")
                            .font(.cadenceSystem(size: 8.5, weight: .medium))
                    }
                    .foregroundColor(state.currentTheme.actionTint)
                }
                .buttonStyle(.plain)
                .help(isPromptExpanded ? "Collapse prompt view" : "Expand full multi-line prompt editor")
            }

            if isPromptExpanded {
                VStack(alignment: .leading, spacing: 4) {
                    TextEditor(text: $state.customPromptText)
                        .font(.cadenceSystem(size: 11))
                        .frame(minHeight: 52, maxHeight: 85)
                        .padding(4)
                        .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface))
                        .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))

                    HStack {
                        if let rTitle = state.selectedRoutineTitle {
                            let cleanR = rTitle.replacingOccurrences(of: #"^\[[^\]]+\]\s*"#, with: "", options: .regularExpression)
                            HStack(spacing: 3) {
                                Image(systemName: "dumbbell.fill")
                                    .font(.cadenceSystem(size: 8))
                                Text(cleanR)
                                    .font(.cadenceSystem(size: 8.5, weight: .medium))
                                    .lineLimit(1)
                                Button(action: {
                                    state.selectedRoutineTitle = nil
                                }) {
                                    Image(systemName: "xmark.circle.fill")
                                        .font(.cadenceSystem(size: 8.5))
                                }
                                .buttonStyle(.plain)
                            }
                            .padding(.horizontal, 5)
                            .padding(.vertical, 2)
                            .background(RoundedRectangle(cornerRadius: 4).fill(state.currentTheme.actionTint.opacity(0.14)))
                            .foregroundColor(state.currentTheme.actionTint)
                        }

                        Spacer()

                        if !state.customPromptText.isEmpty || state.selectedRoutineTitle != nil || state.selectedVibeKey != nil {
                            Button("Clear All") {
                                state.customPromptText = ""
                                state.selectedRoutineTitle = nil
                                state.selectedVibeKey = nil
                            }
                            .font(.cadenceSystem(size: 9))
                            .buttonStyle(.plain)
                            .foregroundColor(.cadenceSecondaryText)
                        }
                    }
                }
            } else {
                HStack(spacing: 6) {
                    let studioPlaceholder: String = {
                        if let rTitle = state.selectedRoutineTitle {
                            let cleanR = rTitle.replacingOccurrences(of: #"^\[[^\]]+\]\s*"#, with: "", options: .regularExpression)
                            if let selId = state.selectedVibeKey, let selVibe = allVibes.first(where: { $0.id == selId }) {
                                return "Optional modifier for \(cleanR) + \(selVibe.name)..."
                            }
                            return "Optional modifier for \(cleanR) (e.g. 90s grunge, synth)..."
                        }
                        if let selId = state.selectedVibeKey, let selVibe = allVibes.first(where: { $0.id == selId }) {
                            return "Optional modifier for \(selVibe.name) (e.g. 80s new wave, instrumental)..."
                        }
                        return state.aiConfigured ? "Optional modifier or custom prompt (e.g. 90s upbeat hip-hop...)" : "e.g. 90s rock workout, chill electronic..."
                    }()

                    TextField(
                        studioPlaceholder,
                        text: $state.customPromptText
                    )
                    .textFieldStyle(NeutralRoundedTextFieldStyle())
                    .onSubmit {
                        triggerStudioCuration()
                    }

                    if !state.customPromptText.isEmpty {
                        Button(action: {
                            state.customPromptText = ""
                        }) {
                            Image(systemName: "xmark.circle.fill")
                                .font(.cadenceSystem(size: 11))
                                .foregroundColor(.secondary.opacity(0.75))
                        }
                        .buttonStyle(.plain)
                        .help("Clear custom prompt")
                    }
                }
            }

            // Symmetrical 4x4 Vibe Archetypes Grid (Click-to-Select + Active Inspector Bar)
            unifiedVibeArchetypesGrid

            // Unified Duration Control (Option A: Smooth Slider up to 8h + Clickable Preset Badge) & Warm-up Toggle
            HStack(spacing: 6) {
                Image(systemName: "hourglass")
                    .font(.cadenceSystem(size: 8.5))
                    .foregroundColor(.cadenceSecondaryText)
                Text("Duration:")
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(.cadenceSecondaryText)

                Menu {
                    Group {
                        ForEach([10, 15, 20, 30, 45, 60, 75, 90], id: \.self) { mins in
                            Button(action: {
                                state.targetDurationMinutes = mins
                            }) {
                                HStack {
                                    Text("\(mins) mins")
                                    if state.targetDurationMinutes == mins {
                                        Image(systemName: "checkmark")
                                    }
                                }
                            }
                        }
                    }
                    Divider()
                    Group {
                        ForEach([120, 150, 180, 240, 300, 360, 420, 480], id: \.self) { mins in
                            Button(action: {
                                state.targetDurationMinutes = mins
                            }) {
                                HStack {
                                    Text(state.formatDurationLabel(mins))
                                    if state.targetDurationMinutes == mins {
                                        Image(systemName: "checkmark")
                                    }
                                }
                            }
                        }
                    }
                } label: {
                    Text(state.formatDurationLabel(state.targetDurationMinutes))
                        .font(.cadenceSystem(size: 9.5, weight: .bold, design: .monospaced))
                        .foregroundColor(state.currentTheme.primaryAccent)
                        .padding(.horizontal, 4.5)
                        .padding(.vertical, 1.5)
                        .background(RoundedRectangle(cornerRadius: 4).fill(state.currentTheme.primaryAccent.opacity(0.11)))
                }
                .menuStyle(.borderlessButton)
                .menuIndicator(.hidden)
                .fixedSize()
                .help("Click to jump to a preset duration, or drag the slider (10m to 8h)")

                Slider(
                    value: Binding(
                        get: { Double(max(15, min(480, state.targetDurationMinutes))) },
                        set: { newVal in
                            state.targetDurationMinutes = state.snapSliderDuration(newVal)
                        }
                    ),
                    in: 15...480
                )
                .controlSize(.mini)
                .tint(state.currentTheme.actionTint)

                Text("8h")
                    .font(.cadenceSystem(size: 8))
                    .foregroundColor(.secondary.opacity(0.75))

                Divider()
                    .frame(height: 11)
                    .padding(.horizontal, 1)

                Toggle("Warm-up", isOn: $state.includeWarmup)
                    .toggleStyle(.switch)
                    .controlSize(.mini)
                    .font(.cadenceSystem(size: 9.5))
                    .fixedSize()
                    .help(state.includeWarmup ? "Include progressive warmup phase" : "Skip warmup: start immediately at peak intensity")
            }

            HStack(spacing: 6) {
                Text("Curation:")
                    .font(.cadenceCaption2)
                    .foregroundColor(.cadenceSecondaryText)

                Picker("", selection: $state.curationMode) {
                    ForEach(CurationMode.allCases) { mode in
                        Text(mode.displayName).tag(mode)
                    }
                }
                .pickerStyle(.segmented)
                .controlSize(.mini)
                .help(state.curationMode.shortSubtitle)
            }

            // Equilibrium & Hevy Routine Matcher (Strictly omitted if Hevy is not configured)
            if state.hevyConfigured && !state.hevyRoutines.isEmpty {
                Divider()
                    .opacity(0.5)
                    .padding(.vertical, 2)

                VStack(alignment: .leading, spacing: 5) {
                    HStack {
                        Image(systemName: "figure.strengthtraining.traditional")
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(state.currentTheme.actionTint)
                        Text("MATCH HEVY ROUTINE")
                            .font(.cadenceSystem(size: 9, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                        if state.equilibriumAvailable {
                            Text("• BIO-SYNC")
                                .font(.cadenceSystem(size: 7.5, weight: .bold))
                                .foregroundColor(.green)
                                .padding(.horizontal, 4)
                                .padding(.vertical, 1)
                                .background(Color.green.opacity(0.12))
                                .cornerRadius(3)
                        }
                        Spacer()
                        if state.selectedRoutineTitle != nil {
                            Button("Clear Routine") {
                                state.selectedRoutineTitle = nil
                            }
                            .font(.cadenceSystem(size: 8.5, weight: .medium))
                            .buttonStyle(.plain)
                            .foregroundColor(state.currentTheme.actionTint)
                        } else {
                            Text("\(state.hevyRoutines.count) routines")
                                .font(.cadenceSystem(size: 8.5))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                    }

                    Menu {
                        let changedRoutines = state.hevyRoutines.filter { $0.syncStatus == "changed" }
                        let syncedRoutines = state.hevyRoutines.filter { $0.syncStatus == "synced" }
                        let newRoutines = state.hevyRoutines.filter { $0.syncStatus != "changed" && $0.syncStatus != "synced" }

                        if !changedRoutines.isEmpty {
                            Section("ROUTINE CHANGED (NEEDS RE-CURATION)") {
                                ForEach(changedRoutines.sorted { $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending }) { r in
                                    Button(action: {
                                        selectHevyRoutine(r)
                                    }) {
                                        Label("[CHANGED] \(r.title) (\(r.durationMinutes)m)", systemImage: "exclamationmark.triangle.fill")
                                    }
                                }
                            }
                        }

                        if !syncedRoutines.isEmpty {
                            Section("SYNCED PLAYLISTS (ON PLEX)") {
                                ForEach(syncedRoutines.sorted { $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending }) { r in
                                    Button(action: {
                                        selectHevyRoutine(r)
                                    }) {
                                        Label("[SYNCED] \(r.title) (\(r.durationMinutes)m)", systemImage: "checkmark.circle.fill")
                                    }
                                }
                            }
                        }

                        if !newRoutines.isEmpty {
                            Section("AVAILABLE HEVY ROUTINES (NEW)") {
                                ForEach(newRoutines.sorted { $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending }) { r in
                                    Button(action: {
                                        selectHevyRoutine(r)
                                    }) {
                                        Label("\(r.title) (\(r.durationMinutes)m) • \(r.muscleSummary)", systemImage: "plus.circle")
                                    }
                                }
                            }
                        }
                    } label: {
                        HStack {
                            Image(systemName: "dumbbell.fill")
                                .font(.cadenceSystem(size: 10))
                                .foregroundColor(state.currentTheme.actionTint)
                            Text(state.selectedRoutineTitle ?? "Select a Programmed Hevy Routine...")
                                .font(.cadenceSystem(size: 10.5))
                                .foregroundColor(.primary)
                                .lineLimit(1)
                            Spacer()
                            if let sel = state.hevyRoutines.first(where: { $0.title == state.selectedRoutineTitle }) {
                                if sel.syncStatus == "changed" {
                                    HStack(spacing: 3) {
                                        Image(systemName: "exclamationmark.triangle.fill")
                                            .font(.cadenceSystem(size: 7.5))
                                        Text("Changed")
                                            .font(.cadenceSystem(size: 8, weight: .bold))
                                    }
                                    .padding(.horizontal, 4.5)
                                    .padding(.vertical, 1.5)
                                    .background(Color.orange.opacity(0.18))
                                    .foregroundColor(.orange)
                                    .cornerRadius(3.5)
                                } else if sel.syncStatus == "synced" {
                                    HStack(spacing: 3) {
                                        Image(systemName: "checkmark.circle.fill")
                                            .font(.cadenceSystem(size: 7.5))
                                        Text("Synced")
                                            .font(.cadenceSystem(size: 8, weight: .bold))
                                    }
                                    .padding(.horizontal, 4.5)
                                    .padding(.vertical, 1.5)
                                    .background(Color.green.opacity(0.18))
                                    .foregroundColor(.green)
                                    .cornerRadius(3.5)
                                } else {
                                    HStack(spacing: 3) {
                                        Image(systemName: "plus.circle")
                                            .font(.cadenceSystem(size: 7.5))
                                        Text("New")
                                            .font(.cadenceSystem(size: 8, weight: .bold))
                                    }
                                    .padding(.horizontal, 4.5)
                                    .padding(.vertical, 1.5)
                                    .background(Color.blue.opacity(0.18))
                                    .foregroundColor(.blue)
                                    .cornerRadius(3.5)
                                }
                            }
                            Image(systemName: "chevron.up.chevron.down")
                                .font(.cadenceSystem(size: 8.5))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 5.5)
                        .background(RoundedRectangle(cornerRadius: 7, style: .continuous).fill(state.currentTheme.cardSurface))
                        .overlay(RoundedRectangle(cornerRadius: 7, style: .continuous).strokeBorder(state.currentTheme.cardBorder(isSelected: false), lineWidth: 0.75))
                    }
                    .menuStyle(.borderlessButton)
                    .menuIndicator(.hidden)

                    if let sel = state.hevyRoutines.first(where: { $0.title == state.selectedRoutineTitle }) {
                        HStack(spacing: 4) {
                            Image(systemName: "info.circle")
                                .font(.cadenceSystem(size: 7.5))
                                .foregroundColor(.cadenceSecondaryText)
                            let vitalsText = (state.equilibriumAvailable && !state.equilibriumReadiness.isEmpty) ? " • Oura \(state.equilibriumReadiness.capitalized)" : ""
                            Text("Focus: \(sel.muscleSummary) • \(sel.exercises.count) exercises\(vitalsText)")
                                .font(.cadenceSystem(size: 8, weight: .medium))
                                .foregroundColor(.cadenceSecondaryText)
                                .lineLimit(1)
                                .truncationMode(.tail)
                            Spacer()
                            if let vk = state.selectedVibeKey, !vk.isEmpty, let vName = (sel.recommendedVibeName ?? (allVibes.first(where: { $0.id == vk })?.name)) {
                                HStack(spacing: 2.5) {
                                    Image(systemName: "sparkles")
                                        .font(.cadenceSystem(size: 7))
                                    Text("Vibe: \(vName)")
                                        .font(.cadenceSystem(size: 7.5, weight: .semibold))
                                }
                                .padding(.horizontal, 4.5)
                                .padding(.vertical, 1.5)
                                .background(state.currentTheme.actionTint.opacity(0.14))
                                .foregroundColor(state.currentTheme.actionTint)
                                .cornerRadius(3.5)
                                .help("Auto-paired vibe archetype for this routine")
                            }
                        }
                        .padding(.horizontal, 4)
                        .padding(.top, 1)
                    }

                    if let sel = state.hevyRoutines.first(where: { $0.title == state.selectedRoutineTitle }), sel.syncStatus == "changed" {
                        HStack(spacing: 6) {
                            Image(systemName: "exclamationmark.triangle.fill")
                                .font(.cadenceSystem(size: 9))
                                .foregroundColor(.orange)
                            Text("Routine modified in Hevy since playlist creation.")
                                .font(.cadenceSystem(size: 9, weight: .medium))
                                .foregroundColor(.orange)
                            Spacer()
                            Button(action: {
                                let finalPrompt = state.composeRoutinePrompt(routine: sel, userModifier: state.customPromptText)
                                state.targetDurationMinutes = max(10, min(480, sel.durationMinutes))
                                state.generatePlaylist(
                                    prompt: finalPrompt,
                                    duration: state.targetDurationMinutes,
                                    routineTitle: sel.title,
                                    preset: state.selectedVibeKey
                                )
                            }) {
                                Text("Re-curate Now")
                                    .font(.cadenceSystem(size: 8.5, weight: .bold))
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 2)
                                    .background(Color.orange.opacity(0.18))
                                    .foregroundColor(.orange)
                                    .cornerRadius(4)
                            }
                            .buttonStyle(.plain)
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 4)
                        .background(RoundedRectangle(cornerRadius: 6).fill(Color.orange.opacity(0.08)))
                    } else if let sel = state.hevyRoutines.first(where: { $0.title == state.selectedRoutineTitle }), sel.syncStatus == "synced" {
                        HStack(spacing: 5) {
                            Image(systemName: "checkmark.circle.fill")
                                .font(.cadenceSystem(size: 9))
                                .foregroundColor(.green)
                            Text("Playlist on Plex is synced with routine.")
                                .font(.cadenceSystem(size: 9, weight: .regular))
                                .foregroundColor(.cadenceSecondaryText)
                            Spacer()
                        }
                        .padding(.horizontal, 4)
                    }
                }
            }

            // Unified Primary Studio Submit Action Button
            studioPrimarySubmitButton
        }
    }

    // 4. Library Telemetry Card
    private var resolvedTelemetryMode: String {
        if state.mainServer == .jellyfin { return "jellyfin" }
        if state.enablePlex && state.enableNavidrome {
            if ["both", "plex", "navidrome"].contains(telemetrySourceFilter) {
                return telemetrySourceFilter
            }
            return "both"
        } else if state.enableNavidrome {
            return "navidrome"
        } else {
            return "plex"
        }
    }

    @ViewBuilder
    private func telemetryFilterPill(id: String, label: String, dotColor: Color?) -> some View {
        let isSelected = (resolvedTelemetryMode == id)
        Button(action: {
            withAnimation(.easeInOut(duration: 0.14)) {
                telemetrySourceFilter = id
            }
        }) {
            HStack(spacing: 3.5) {
                if let dot = dotColor {
                    Circle()
                        .fill(state.currentTheme.isMonochrome ? .secondary : dot)
                        .frame(width: 4.5, height: 4.5)
                }
                Text(label)
                    .font(.cadenceSystem(size: 8, weight: isSelected ? .bold : .medium))
                    .foregroundColor(isSelected ? .primary : .secondary.opacity(0.8))
            }
            .padding(.horizontal, 6)
            .padding(.vertical, 2.5)
            .background(
                Capsule()
                    .fill(isSelected ? Color.primary.opacity(0.14) : Color.clear)
            )
            .overlay(
                Capsule()
                    .strokeBorder(isSelected ? Color.primary.opacity(0.22) : Color.clear, lineWidth: 0.6)
            )
            .contentShape(Capsule())
        }
        .buttonStyle(.plain)
    }

    @ViewBuilder
    private func telemetrySectionCard(isExpanded: Bool) -> some View {
        let accent = state.currentTheme.sectionAccent(for: .telemetry)
        VStack(alignment: .leading, spacing: 7) {
            HStack(spacing: 5) {
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.16)) {
                        layoutConfig.toggleRuntimeExpanded(.telemetry)
                    }
                }) {
                    HStack(spacing: 5) {
                        Image(systemName: "chart.bar.xaxis")
                            .font(.cadenceSystem(size: 9.5, weight: .semibold))
                            .foregroundColor(accent)
                        Text("LIBRARY TELEMETRY")
                            .font(.cadenceSystem(size: 9, weight: .bold))
                            .foregroundColor(state.currentTheme.isMonochrome ? .secondary : accent.opacity(0.92))
                    }
                    .contentShape(Rectangle())
                }
                .buttonStyle(.plain)

                Spacer()

                if state.enablePlex && state.enableNavidrome {
                    HStack(spacing: 2) {
                        telemetryFilterPill(id: "both", label: "Plex + Navidrome", dotColor: nil)
                        telemetryFilterPill(id: "plex", label: "Plex", dotColor: .orange)
                        telemetryFilterPill(id: "navidrome", label: "Navidrome", dotColor: .cyan)
                    }
                    .padding(1.5)
                    .background(Capsule().fill(Color.cadenceInsetWell(darkAlpha: 0.22)))
                    .overlay(Capsule().strokeBorder(Color.primary.opacity(0.08), lineWidth: 0.5))
                } else {
                    HStack(spacing: 4) {
                        Circle()
                            .fill(
                                state.currentTheme.isMonochrome
                                    ? Color.secondary
                                    : (ServerKind(rawValue: resolvedTelemetryMode) == .jellyfin ? ServerKind.jellyfin.brandColor : (resolvedTelemetryMode == "navidrome" ? Color.cyan : Color.orange))
                            )
                            .frame(width: 5, height: 5)
                        Text("\((ServerKind(rawValue: resolvedTelemetryMode) ?? .plex).displayName) Catalog")
                        .font(.cadenceSystem(size: 8.5, weight: .medium))
                        .foregroundColor(.secondary.opacity(0.85))
                    }
                }

                Button(action: {
                    withAnimation(.easeInOut(duration: 0.16)) {
                        layoutConfig.toggleRuntimeExpanded(.telemetry)
                    }
                }) {
                    Image(systemName: isExpanded ? "chevron.down" : "chevron.right")
                        .font(.cadenceSystem(size: 8.5, weight: .semibold))
                        .foregroundColor(.secondary.opacity(0.7))
                        .padding(2)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
            }

            if isExpanded {
                telemetryBodyView
                    .transition(
                        .asymmetric(
                            insertion: .opacity.animation(.easeOut(duration: 0.15)),
                            removal: .identity
                        )
                    )
            }
        }
        .modifier(RecessedBubbleWellModifier(theme: state.currentTheme, accentColor: state.currentTheme.isMonochrome ? nil : accent, washColor: state.currentTheme.wellWashColor))
        .padding(.horizontal, 12)
    }

    private var telemetryBodyView: some View {
        let mode = resolvedTelemetryMode
        let pStats = state.plexLibraryStats.totalTracks > 0 ? state.plexLibraryStats : state.libraryStats
        let nStats = state.navidromeLibraryStats

        return Group {
            if mode == "both" {
                VStack(spacing: 6) {
                    // Row 1: Catalog Scope (Plex + Navidrome Side-by-Side)
                    HStack(spacing: 6) {
                        TelemetryDualMiniCard(
                            title: "Tracks",
                            plexValue: "\(pStats.totalTracks.formatted())",
                            navidromeValue: "\(nStats.totalTracks.formatted())",
                            icon: "music.note",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : state.currentTheme.secondaryAccent,
                            isMonochrome: state.currentTheme.isMonochrome
                        )
                        .help("Plex: \(pStats.totalTracks.formatted()) tracks (\(pStats.ratedTracks.formatted()) ★ rated) • Navidrome: \(nStats.totalTracks.formatted()) tracks (\(nStats.ratedTracks.formatted()) ★ rated, \(nStats.starredTracks.formatted()) ♥ starred)")

                        TelemetryDualMiniCard(
                            title: "Albums",
                            plexValue: "\(pStats.totalAlbums.formatted())",
                            navidromeValue: "\(nStats.totalAlbums.formatted())",
                            icon: "square.stack",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : state.currentTheme.secondaryAccent,
                            isMonochrome: state.currentTheme.isMonochrome
                        )
                        .help("Plex: \(pStats.totalAlbums.formatted()) albums • Navidrome: \(nStats.totalAlbums.formatted()) albums (\(state.navidromeStats.totalFolders.formatted()) folders)")

                        TelemetryDualMiniCard(
                            title: "Artists",
                            plexValue: "\(pStats.totalArtists.formatted())",
                            navidromeValue: "\(nStats.totalArtists.formatted())",
                            icon: "person.2",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : state.currentTheme.secondaryAccent,
                            isMonochrome: state.currentTheme.isMonochrome
                        )
                        .help("Plex: \(pStats.totalArtists.formatted()) album artists • Navidrome: \(nStats.totalArtists.formatted()) track/album artists")
                    }

                    // Row 2: Metadata & Sonic Coverage (Plex + Navidrome Side-by-Side)
                    HStack(spacing: 6) {
                        TelemetryDualMiniCard(
                            title: "Track Genres",
                            plexValue: "\(Int(round(pStats.trackGenreCoveragePct)))%",
                            navidromeValue: "\(Int(round(nStats.trackGenreCoveragePct)))%",
                            icon: "guitars",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : .cyan,
                            isMonochrome: state.currentTheme.isMonochrome
                        )
                        .help("Plex: \(pStats.genreTracks.formatted())/\(pStats.totalTracks.formatted()) tracks (\(String(format: "%.1f%%", pStats.trackGenreCoveragePct))) • Navidrome: \(nStats.genreTracks.formatted())/\(nStats.totalTracks.formatted()) tracks (\(String(format: "%.1f%%", nStats.trackGenreCoveragePct)))")

                        TelemetryDualMiniCard(
                            title: "Album Genres",
                            plexValue: "\(Int(round(pStats.albumGenreCoveragePct)))%",
                            navidromeValue: "\(Int(round(nStats.albumGenreCoveragePct)))%",
                            icon: "opticaldisc",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : .purple,
                            isMonochrome: state.currentTheme.isMonochrome
                        )
                        .help("Plex: \(pStats.genreAlbums.formatted())/\(pStats.totalAlbums.formatted()) albums (\(String(format: "%.1f%%", pStats.albumGenreCoveragePct))) • Navidrome: \(nStats.genreAlbums.formatted())/\(nStats.totalAlbums.formatted()) albums (\(String(format: "%.1f%%", nStats.albumGenreCoveragePct)))")

                        TelemetryDualMiniCard(
                            title: "Sonic",
                            plexValue: "\(Int(round(pStats.sonicCoveragePct)))%",
                            navidromeValue: "\(Int(round(nStats.sonicCoveragePct)))%",
                            icon: "waveform",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : state.currentTheme.primaryAccent,
                            isMonochrome: state.currentTheme.isMonochrome
                        )
                        .help("Plex Neural Sonic: \(pStats.sonicTracks.formatted()) tracks (\(String(format: "%.1f%%", pStats.sonicCoveragePct))) • Navidrome OpenSubsonic / AudioMuse-AI: \(nStats.sonicTracks.formatted()) tracks (\(String(format: "%.1f%%", nStats.sonicCoveragePct)))")
                    }
                }
            } else {
                let activeStats = (mode == "navidrome") ? nStats : (mode == "plex" ? pStats : state.libraryStats)
                let sourceLabel = (ServerKind(rawValue: mode) ?? .plex).displayName
                VStack(spacing: 6) {
                    // Row 1: Catalog Scope
                    HStack(spacing: 6) {
                        TelemetryMiniCard(
                            title: "Tracks",
                            value: "\(activeStats.totalTracks.formatted())",
                            icon: "music.note",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : state.currentTheme.secondaryAccent
                        )
                        .help(
                            mode == "navidrome"
                                ? "\(activeStats.totalTracks.formatted()) indexed tracks on Navidrome • Rated: \(activeStats.ratedTracks.formatted()) ★ • Starred: \(activeStats.starredTracks.formatted()) ♥"
                                : "\(activeStats.totalTracks.formatted()) total indexed tracks across your \(sourceLabel) catalog"
                        )

                        TelemetryMiniCard(
                            title: "Albums",
                            value: "\(activeStats.totalAlbums > 0 ? activeStats.totalAlbums.formatted() : "\(activeStats.totalAlbums)")",
                            icon: "square.stack",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : state.currentTheme.secondaryAccent
                        )
                        .help("\(activeStats.totalAlbums.formatted()) total indexed albums on \(sourceLabel)")

                        TelemetryMiniCard(
                            title: "Artists",
                            value: "\(activeStats.totalArtists.formatted())",
                            icon: "person.2",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : state.currentTheme.secondaryAccent
                        )
                        .help("\(activeStats.totalArtists.formatted()) distinct artists on \(sourceLabel)")
                    }

                    // Row 2: Metadata & Sonic Coverage
                    HStack(spacing: 6) {
                        TelemetryMiniCard(
                            title: "Track Genres",
                            value: "\(Int(round(activeStats.trackGenreCoveragePct)))%",
                            icon: "guitars",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : .cyan
                        )
                        .help("\(activeStats.genreTracks.formatted()) of \(activeStats.totalTracks.formatted()) tracks have resolved genres (\(String(format: "%.1f%%", activeStats.trackGenreCoveragePct)))")

                        TelemetryMiniCard(
                            title: "Album Genres",
                            value: "\(Int(round(activeStats.albumGenreCoveragePct)))%",
                            icon: "opticaldisc",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : .purple
                        )
                        .help("\(activeStats.genreAlbums.formatted()) of \(activeStats.totalAlbums.formatted()) albums have resolved genres (\(String(format: "%.1f%%", activeStats.albumGenreCoveragePct)))")

                        TelemetryMiniCard(
                            title: "Sonic",
                            value: "\(Int(round(activeStats.sonicCoveragePct)))%",
                            icon: "waveform",
                            accentColor: state.currentTheme.isMonochrome ? .secondary : state.currentTheme.primaryAccent
                        )
                        .help(
                            mode == "navidrome"
                                ? "\(activeStats.sonicTracks.formatted()) tracks analyzed via AudioMuse-AI OpenSubsonic Sonic Agent (\(String(format: "%.1f%%", activeStats.sonicCoveragePct)))" + (activeStats.bpmTracks > 0 ? " • BPM: \(activeStats.bpmTracks.formatted()) (\(String(format: "%.1f%%", activeStats.bpmCoveragePct)))" : "")
                                : "\(activeStats.sonicTracks.formatted()) tracks have Plex neural sonic analysis (\(String(format: "%.1f%%", activeStats.sonicCoveragePct))) • Loudness: \(activeStats.loudnessTracks.formatted()) (\(String(format: "%.1f%%", activeStats.loudnessCoveragePct)))" + (activeStats.bpmTracks > 0 ? " • BPM: \(activeStats.bpmTracks.formatted()) (\(String(format: "%.1f%%", activeStats.bpmCoveragePct)))" : "") + " • Skipped: \(activeStats.skippedTracks.formatted()) tracks"
                        )
                    }
                }
            }
        }
    }

    // 5. Managed Playlists Roster Card
    @ViewBuilder
    private func managedPlaylistsSectionCard(isExpanded: Bool) -> some View {
        let accent = state.currentTheme.sectionAccent(for: .managedPlaylists)
        if !state.activeAIPlaylists.isEmpty || state.playlistsLoadError != nil {
            VStack(alignment: .leading, spacing: 7) {
                HStack(spacing: 5) {
                    Button(action: {
                        withAnimation(.easeInOut(duration: 0.16)) {
                            layoutConfig.toggleRuntimeExpanded(.managedPlaylists)
                        }
                    }) {
                        HStack(spacing: 5) {
                            Image(systemName: "music.note.list")
                                .font(.cadenceSystem(size: 9.5, weight: .semibold))
                                .foregroundColor(accent)
                            Text("MANAGED PLAYLISTS (\(state.activeAIPlaylists.count))")
                                .font(.cadenceSystem(size: 9, weight: .bold))
                                .foregroundColor(state.currentTheme.isMonochrome ? .secondary : accent.opacity(0.92))
                        }
                        .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)

                    Spacer()

                    if let err = state.playlistsLoadError {
                        HStack(spacing: 4) {
                            Image(systemName: "exclamationmark.triangle.fill")
                                .font(.cadenceSystem(size: 8.5))
                                .foregroundColor(.orange)
                            Button("Retry") {
                                state.fetchActivePlaylists()
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.mini)
                        }
                        .help(err)
                    } else {
                        Button("Manage on \(state.activeSourceDisplayName)") {
                            state.openInBrowser()
                        }
                        .buttonStyle(.plain)
                        .font(.cadenceSystem(size: 8.5, weight: .medium))
                        .foregroundColor(state.currentTheme.actionTint)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                    }

                    Button(action: {
                        withAnimation(.easeInOut(duration: 0.16)) {
                            layoutConfig.toggleRuntimeExpanded(.managedPlaylists)
                        }
                    }) {
                        Image(systemName: isExpanded ? "chevron.down" : "chevron.right")
                            .font(.cadenceSystem(size: 8.5, weight: .semibold))
                            .foregroundColor(.secondary.opacity(0.7))
                            .padding(2)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                }

                if isExpanded {
                    if let err = state.playlistsLoadError, state.activeAIPlaylists.isEmpty {
                        HStack(spacing: 6) {
                            Image(systemName: "exclamationmark.triangle.fill")
                                .foregroundColor(.orange)
                                .font(.cadenceSystem(size: 10))
                            Text(err)
                                .font(.cadenceSystem(size: 9.5))
                                .foregroundColor(.cadenceSecondaryText)
                                .lineLimit(2)
                            Spacer()
                            Button("Retry") {
                                state.fetchActivePlaylists()
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.mini)
                        }
                        .padding(.vertical, 4)
                    } else {
                        managedPlaylistsBodyView
                            .transition(
                                .asymmetric(
                                    insertion: .opacity.animation(.easeOut(duration: 0.15)),
                                    removal: .identity
                                )
                            )
                    }
                }
            }
            .modifier(RecessedBubbleWellModifier(theme: state.currentTheme, accentColor: state.currentTheme.isMonochrome ? nil : accent, washColor: state.currentTheme.wellWashColor))
            .padding(.horizontal, 12)
        }
    }

    private var managedPlaylistsBodyView: some View {
        VStack(spacing: 6) {
            ForEach(state.activeAIPlaylists) { pl in
                DisclosureGroup {
                    VStack(alignment: .leading, spacing: 6) {
                        if !pl.summary.isEmpty {
                            Text(formatSubduedSummary(pl.summary))
                                .font(.cadenceSystem(size: 9.5))
                                .foregroundColor(.cadenceSecondaryText)
                                .padding(.vertical, 2)
                        }

                        let cachedTracks = state.playlistTracksCache[pl.ratingKey] ?? []
                        let isLoadingTracks = state.loadingPlaylistTracks.contains(pl.ratingKey)

                        if isLoadingTracks && cachedTracks.isEmpty {
                            HStack(spacing: 5) {
                                ProgressView().controlSize(.mini)
                                Text("Loading tracklist...")
                                    .font(.cadenceSystem(size: 9.5))
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                            .padding(.vertical, 2)
                        } else if !cachedTracks.isEmpty {
                            VStack(alignment: .leading, spacing: 3) {
                                ForEach(Array(cachedTracks.prefix(3).enumerated()), id: \.element.id) { idx, trk in
                                    HStack(spacing: 6) {
                                        Text("\(idx + 1)")
                                            .font(.cadenceSystem(size: 9, weight: .bold))
                                            .foregroundColor(.cadenceSecondaryText)
                                            .frame(width: 14, alignment: .leading)

                                        VStack(alignment: .leading, spacing: 1) {
                                            HStack(spacing: 4) {
                                                Text(trk.title)
                                                    .font(.cadenceSystem(size: 10, weight: .semibold))
                                                    .lineLimit(1)

                                                if let ratingStr = trk.formattedRating {
                                                    HStack(spacing: 1.5) {
                                                        Image(systemName: "star.fill")
                                                            .font(.cadenceSystem(size: 6.5))
                                                        Text(ratingStr)
                                                            .font(.cadenceSystem(size: 7.5, weight: .bold))
                                                    }
                                                    .padding(.horizontal, 3)
                                                    .padding(.vertical, 0.5)
                                                    .background(Color.yellow.opacity(0.18))
                                                    .foregroundColor(Color.orange)
                                                    .cornerRadius(3)
                                                }

                                                if trk.isSonicBridge {
                                                    Text("SONIC BRIDGE")
                                                        .font(.cadenceSystem(size: 6.5, weight: .bold))
                                                        .padding(.horizontal, 3)
                                                        .padding(.vertical, 0.5)
                                                        .background(Color.purple.opacity(0.18))
                                                        .foregroundColor(.purple)
                                                        .cornerRadius(3)
                                                }
                                            }

                                            Text(trk.artist)
                                                .font(.cadenceSystem(size: 8.5))
                                                .foregroundColor(.cadenceSecondaryText)
                                                .lineLimit(1)
                                        }

                                        Spacer()

                                        let durS = trk.durationMs / 1000
                                        Text("\(durS / 60):\(String(format: "%02d", durS % 60))")
                                            .font(.cadenceSystem(size: 8.5))
                                            .foregroundColor(.cadenceSecondaryText)
                                    }
                                    .padding(3)
                                    .background(RoundedRectangle(cornerRadius: 4).fill(Color.primary.opacity(0.03)))
                                }

                                Button(action: {
                                    PlaylistInspectorWindowController.shared.show(playlist: pl, tracks: cachedTracks, state: state)
                                }) {
                                    HStack(spacing: 4) {
                                        Image(systemName: "list.bullet.rectangle.portrait")
                                        Text("Inspect Full Tracklist (\(pl.trackCount) tracks) →")
                                    }
                                    .font(.cadenceSystem(size: 9.5, weight: .semibold))
                                    .foregroundColor(state.currentTheme.actionTint)
                                }
                                .buttonStyle(.plain)
                                .padding(.top, 2)
                            }
                        } else {
                            Button(action: {
                                PlaylistInspectorWindowController.shared.show(playlist: pl, tracks: [], state: state)
                            }) {
                                HStack(spacing: 4) {
                                    Image(systemName: "list.bullet.rectangle.portrait")
                                    Text("Inspect Full Tracklist (\(pl.trackCount) tracks) →")
                                }
                                .font(.cadenceSystem(size: 9.5, weight: .semibold))
                                .foregroundColor(state.currentTheme.actionTint)
                            }
                            .buttonStyle(.plain)
                        }

                        HStack(spacing: 8) {
                            Button(action: {
                                state.openInBrowser(pl.webUrl)
                            }) {
                                HStack(spacing: 4) {
                                    Image(systemName: "safari.fill")
                                    Text("Open in Browser")
                                }
                                .font(.cadenceSystem(size: 10))
                            }
                            .buttonStyle(.bordered)
                            .tint(state.currentTheme.buttonBorderTint)
                            .controlSize(.mini)

                            Spacer()

                            DestructiveActionButton(
                                title: "Delete",
                                iconName: "trash",
                                confirmationTitle: "Delete Playlist?",
                                confirmationMessage: "Are you sure you want to delete '\(pl.title)'? This will permanently remove the playlist from your music server. This cannot be undone.",
                                confirmButtonTitle: "Delete",
                                style: .borderless,
                                size: .mini,
                                action: {
                                    state.deletePlaylist(ratingKey: pl.ratingKey)
                                }
                            )
                        }
                    }
                    .padding(.top, 4)
                    .onAppear {
                        state.stagingService.fetchPlaylistTracks(ratingKey: pl.ratingKey, title: pl.title)
                    }
                } label: {
                    HStack {
                        VStack(alignment: .leading, spacing: 1) {
                            Text(pl.title)
                                .font(.cadenceSystem(size: 11, weight: .semibold))
                                .lineLimit(1)
                            Text("\(pl.trackCount) tracks • \(Int(Double(pl.durationMs) / 60000.0))m")
                                .font(.cadenceSystem(size: 9.5))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Spacer()
                    }
                }
                .padding(8)
                .background(RoundedRectangle(cornerRadius: 7, style: .continuous).fill(state.currentTheme.cardSurface))
                .overlay(RoundedRectangle(cornerRadius: 7, style: .continuous).strokeBorder(state.currentTheme.cardBorder(isSelected: false), lineWidth: 0.75))
            }
        }
    }

    // MARK: - Date Helpers

    private var dailyPulseScheduleOptions: [(value: String, label: String)] { ClockFormat.scheduleChoices() }

    private func todayDayName() -> String {
        let formatter = DateFormatter()
        formatter.dateFormat = "EEEE"
        return formatter.string(from: Date())
    }

    private func todayDayAndDateString() -> String {
        let formatter = DateFormatter()
        formatter.dateFormat = "EEEE • MMM d"
        return formatter.string(from: Date())
    }

    private func selectHevyRoutine(_ r: HevyRoutineItem) {
        state.selectedRoutineTitle = r.title
        state.targetDurationMinutes = max(10, min(480, r.durationMinutes))

        // Feature 4: Auto-Vibe Pairing Recommendation
        let recKey = r.recommendedVibeKey ?? inferVibeKey(for: r)
        state.selectedVibeKey = recKey
    }

    private func inferVibeKey(for r: HevyRoutineItem) -> String {
        let t = r.title.lowercased()
        let m = r.muscleSummary.lowercased()
        let ex = r.exercises.joined(separator: " ").lowercased()
        let combined = "\(t) \(m) \(ex)"

        if combined.contains("deload") || combined.contains("recovery") || combined.contains("mobility") || combined.contains("stretch") {
            return "low_tide_recovery"
        }
        if combined.contains("cardio") || combined.contains("spin") || combined.contains("peloton") || combined.contains("run") || combined.contains("bike") || combined.contains("hiit") {
            return "cadence_tempo"
        }
        if combined.contains("core") || combined.contains("abs") || combined.contains("conditioning") || combined.contains("ignition") {
            return "kinetic_ignition"
        }
        if combined.contains("heavy") || combined.contains("iron") || combined.contains("barbell") || combined.contains("strength") || combined.contains("power") || combined.contains("squat") || combined.contains("deadlift") {
            return "heavy_iron"
        }
        if combined.contains("cable") || combined.contains("curl") || combined.contains("arms") || combined.contains("isolation") || combined.contains("hypertrophy") {
            return "flow_state_focus"
        }
        return "heavy_iron"
    }

    // MARK: - Vibe Archetypes Presentation (Option A: 4×4 Matrix vs Option B: Category Tabs)

    private var vibesForCurrentCategory: [VibePresetData] {
        let filtered = VibePresetData.allPresets.filter { $0.category == selectedVibeCategory }
        return filtered.isEmpty ? VibePresetData.allPresets.filter { $0.category == "Athletic" } : filtered
    }

    private var unifiedVibeArchetypesGrid: some View {
        Group {
            if layoutConfig.vibeViewStyle == .segmentedTabs {
                vibeSegmentedTabsView
            } else {
                vibeMatrix4x3View
            }
        }
        .padding(.vertical, 2)
    }

    // Option A: 4x4 Unified Matrix with Active Inspector Bar below
    private var vibeMatrix4x3View: some View {
        VStack(alignment: .leading, spacing: 7) {
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 6), count: 4), spacing: 6) {
                ForEach(allVibes) { item in
                    vibeArchetypeButton(item)
                }
            }

            if let selId = state.selectedVibeKey, let selVibe = allVibes.first(where: { $0.id == selId }) {
                activeVibeInspectorBar(selVibe)
                    .transition(.opacity.combined(with: .move(edge: .top)))
            }
        }
    }

    // Option B: 4-Segment Category Filter Tabs showing 3 rich cards with inline descriptions
    private var vibeSegmentedTabsView: some View {
        VStack(alignment: .leading, spacing: 6) {
            // Category Tabs Bar
            HStack(spacing: 4) {
                ForEach(["Athletic", "Atmospheric", "Cognitive", "Restorative"], id: \.self) { cat in
                    let isTabActive = selectedVibeCategory == cat
                    let hasSelectedPresetInCat = allVibes.contains { $0.category == cat && $0.id == state.selectedVibeKey }

                    Button(action: {
                        withAnimation(.easeInOut(duration: 0.14)) {
                            selectedVibeCategory = cat
                        }
                    }) {
                        HStack(spacing: 3.5) {
                            if hasSelectedPresetInCat {
                                Circle()
                                    .fill(state.currentTheme.actionTint)
                                    .frame(width: 4.5, height: 4.5)
                            }
                            Text(cat)
                                .font(.cadenceSystem(size: 8.5, weight: isTabActive ? .bold : .medium))
                                .lineLimit(1)
                        }
                        .frame(maxWidth: .infinity)
                        .padding(.vertical, 3.5)
                        .background(
                            RoundedRectangle(cornerRadius: 5, style: .continuous)
                                .fill(isTabActive ? state.currentTheme.actionTint.opacity(0.18) : Color.primary.opacity(0.04))
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: 5, style: .continuous)
                                .strokeBorder(isTabActive ? state.currentTheme.actionTint.opacity(0.4) : Color.clear, lineWidth: 0.75)
                        )
                        .foregroundColor(isTabActive ? state.currentTheme.actionTint : .secondary)
                    }
                    .buttonStyle(.plain)
                }
            }

            // 4 Rich Cards (2x2) for Selected Category
            LazyVGrid(columns: Array(repeating: GridItem(.flexible(), spacing: 6), count: 2), spacing: 6) {
                ForEach(vibesForCurrentCategory) { item in
                    vibeRichCardButton(item)
                }
            }
        }
    }

    @ViewBuilder
    private func vibeRichCardButton(_ item: VibePresetData) -> some View {
        let isSelected = state.selectedVibeKey == item.id
        let tint = state.currentTheme.actionTint

        Button(action: {
            withAnimation(.easeInOut(duration: 0.14)) {
                if state.selectedVibeKey == item.id {
                    state.selectedVibeKey = nil
                } else {
                    state.selectedVibeKey = item.id
                }
            }
        }) {
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 4) {
                    Image(systemName: item.icon)
                        .font(.cadenceSystem(size: 10, weight: isSelected ? .bold : .semibold))
                        .foregroundColor(isSelected ? tint : tint.opacity(0.85))
                        .frame(width: 13)
                    Text(item.name)
                        .font(.cadenceSystem(size: 10, weight: isSelected ? .bold : .semibold))
                        .foregroundColor(isSelected ? tint : .primary)
                        .lineLimit(1)
                        .minimumScaleFactor(0.85)
                    Spacer(minLength: 0)
                }

                Text(item.pacing)
                    .font(.cadenceSystem(size: 8.5, weight: .medium))
                    .foregroundColor(isSelected ? tint.opacity(0.9) : .secondary)
                    .lineLimit(2)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(6.5)
            .frame(maxWidth: .infinity, minHeight: state.textScale.scaledDimension(48, incrementPerStep: 6), alignment: .topLeading)
            .background(
                RoundedRectangle(cornerRadius: 7, style: .continuous)
                    .fill(isSelected ? tint.opacity(0.18) : state.currentTheme.cardSurface)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 7, style: .continuous)
                    .strokeBorder(
                        isSelected ? tint : Color.primary.opacity(0.08),
                        lineWidth: isSelected ? 1.5 : 0.75
                    )
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(state.isGenerating)
        .help("\(item.name) (\(item.category))\n\nPacing & Texture:\n\(item.pacing)\n\nBest For:\n\(item.context)")
    }

    @ViewBuilder
    private func vibeArchetypeButton(_ item: VibePresetData) -> some View {
        let isSelected = state.selectedVibeKey == item.id
        let tint = state.currentTheme.actionTint

        Button(action: {
            withAnimation(.easeInOut(duration: 0.14)) {
                if state.selectedVibeKey == item.id {
                    state.selectedVibeKey = nil
                } else {
                    state.selectedVibeKey = item.id
                }
            }
        }) {
            HStack(spacing: 5) {
                Image(systemName: item.icon)
                    .font(.cadenceSystem(size: 10, weight: isSelected ? .bold : .semibold))
                    .foregroundColor(isSelected ? tint : tint.opacity(0.85))
                    .frame(width: 14)

                Text(item.name)
                    .font(.cadenceSystem(size: 9.5, weight: isSelected ? .bold : .semibold))
                    .foregroundColor(isSelected ? tint : .primary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.82)
                    .truncationMode(.tail)

                Spacer(minLength: 0)
            }
            .padding(.horizontal, 7)
            .padding(.vertical, 6.5)
            .frame(maxWidth: .infinity, minHeight: state.textScale.scaledDimension(30, incrementPerStep: 4), alignment: .leading)
            .background(
                RoundedRectangle(cornerRadius: 7, style: .continuous)
                    .fill(isSelected ? tint.opacity(0.18) : state.currentTheme.cardSurface)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 7, style: .continuous)
                    .strokeBorder(
                        isSelected ? tint : Color.primary.opacity(0.08),
                        lineWidth: isSelected ? 1.5 : 0.75
                    )
            )
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .disabled(state.isGenerating)
        .help("\(item.name) (\(item.category))\n\nPacing & Texture:\n\(item.pacing)\n\nBest For:\n\(item.context)")
    }

    @ViewBuilder
    private func activeVibeInspectorBar(_ item: VibePresetData) -> some View {
        let tint = state.currentTheme.actionTint
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 5) {
                Image(systemName: item.icon)
                    .font(.cadenceSystem(size: 9.5, weight: .bold))
                    .foregroundColor(tint)
                Text(item.name.uppercased())
                    .font(.cadenceSystem(size: 8.5, weight: .bold))
                    .tracking(0.4)
                    .foregroundColor(tint)
                Text("• \(item.category.uppercased())")
                    .font(.cadenceSystem(size: 7.5, weight: .semibold))
                    .foregroundColor(.cadenceSecondaryText)
                    .padding(.horizontal, 4.5)
                    .padding(.vertical, 1)
                    .background(Capsule().fill(Color.primary.opacity(0.06)))

                Spacer()

                Button(action: {
                    withAnimation(.easeInOut(duration: 0.14)) {
                        state.selectedVibeKey = nil
                    }
                }) {
                    Image(systemName: "xmark.circle.fill")
                        .font(.cadenceSystem(size: 10))
                        .foregroundColor(.secondary.opacity(0.8))
                }
                .buttonStyle(.plain)
                .help("Deselect \(item.name)")
            }

            Text(item.pacing)
                .font(.cadenceSystem(size: 9, weight: .medium))
                .foregroundColor(.primary)
                .fixedSize(horizontal: false, vertical: true)

            Text("Best for: \(item.context)")
                .font(.cadenceSystem(size: 8.5))
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(.horizontal, 9)
        .padding(.vertical, 6.5)
        .background(
            RoundedRectangle(cornerRadius: 7, style: .continuous)
                .fill(tint.opacity(0.08))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 7, style: .continuous)
                .strokeBorder(tint.opacity(0.28), lineWidth: 0.75)
        )
    }

    private var canSubmitStudioCuration: Bool {
        let hasPrompt = !state.customPromptText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        return !state.isGenerating && (state.selectedVibeKey != nil || hasPrompt || state.selectedRoutineTitle != nil)
    }

    private func triggerStudioCuration() {
        guard canSubmitStudioCuration else { return }
        var promptToSend = state.customPromptText
        if let rTitle = state.selectedRoutineTitle,
           let sel = state.hevyRoutines.first(where: { $0.title == rTitle }) {
            promptToSend = state.composeRoutinePrompt(routine: sel, userModifier: state.customPromptText)
        }
        state.generatePlaylist(
            prompt: promptToSend,
            duration: state.targetDurationMinutes,
            routineTitle: state.selectedRoutineTitle,
            preset: state.selectedVibeKey
        )
    }

    private var studioSubmitButtonTitle: String {
        let durLabel = state.formatDurationLabel(state.targetDurationMinutes)
        if state.isGenerating {
            return "Curating Studio Mix (\(durLabel))..."
        }
        let hasPrompt = !state.customPromptText.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        if let rTitle = state.selectedRoutineTitle {
            let cleanR = rTitle.replacingOccurrences(of: #"^\[[^\]]+\]\s*"#, with: "", options: .regularExpression)
            if let selId = state.selectedVibeKey, let selVibe = allVibes.first(where: { $0.id == selId }) {
                return "Curate \(cleanR) (\(selVibe.name) • \(durLabel))"
            }
            if hasPrompt {
                return "Curate \(cleanR) + Custom (\(durLabel))"
            }
            return "Curate \(cleanR) Mix (\(durLabel))"
        }
        if let selId = state.selectedVibeKey, let selVibe = allVibes.first(where: { $0.id == selId }) {
            if hasPrompt {
                return "Curate \(selVibe.name) + Custom Prompt (\(durLabel))"
            } else {
                return "Curate \(selVibe.name) Mix (\(durLabel))"
            }
        }
        if hasPrompt {
            return state.aiConfigured ? "Curate Custom AI Mix (\(durLabel))" : "Curate Custom Smart Mix (\(durLabel))"
        }
        return "Select a Vibe Preset or Enter Prompt (\(durLabel))"
    }

    @ViewBuilder
    private var studioPrimarySubmitButton: some View {
        let tint = state.currentTheme.actionTint
        let isEnabled = canSubmitStudioCuration

        Button(action: {
            triggerStudioCuration()
        }) {
            HStack(spacing: 6) {
                if state.isGenerating {
                    ProgressView().controlSize(.mini)
                } else {
                    Image(systemName: state.aiConfigured ? "sparkles" : "wand.and.stars")
                        .font(.cadenceSystem(size: 10, weight: .semibold))
                }
                Text(studioSubmitButtonTitle)
                    .font(.cadenceSystem(size: 10.5, weight: .semibold))
                    .lineLimit(1)
                    .truncationMode(.tail)
                Spacer()
                Image(systemName: "arrow.up.forward.circle.fill")
                    .font(.cadenceSystem(size: 11))
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 6.5)
            .background(
                RoundedRectangle(cornerRadius: 7, style: .continuous)
                    .fill(isEnabled ? tint.opacity(0.18) : Color.primary.opacity(0.05))
            )
            .overlay(
                RoundedRectangle(cornerRadius: 7, style: .continuous)
                    .strokeBorder(isEnabled ? tint.opacity(0.45) : Color.primary.opacity(0.08), lineWidth: 0.85)
            )
            .foregroundColor(isEnabled ? tint : .secondary.opacity(0.65))
        }
        .buttonStyle(.plain)
        .disabled(!isEnabled)
    }
}

struct TelemetryMiniCard: View {
    let title: String
    let value: String
    let icon: String
    var accentColor: Color = .secondary

    @EnvironmentObject var state: AppStateManager

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 4) {
                Image(systemName: icon)
                    .font(.cadenceSystem(size: 8.5))
                    .foregroundColor(accentColor)
                Text(title)
                    .font(.cadenceSystem(size: 8.5, weight: .semibold))
                    .foregroundColor(.cadenceSecondaryText)
            }
            Text(value)
                .font(.cadenceSystem(size: 13, weight: .bold))
        }
        .padding(8)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 7, style: .continuous).fill(state.currentTheme.cardSurface))
        .overlay(RoundedRectangle(cornerRadius: 7, style: .continuous).strokeBorder(state.currentTheme.cardBorder(isSelected: false), lineWidth: 0.75))
    }
}

struct TelemetryDualMiniCard: View {
    @EnvironmentObject var state: AppStateManager
    let title: String
    let plexValue: String
    let navidromeValue: String
    let icon: String
    var accentColor: Color = .secondary
    var isMonochrome: Bool = false

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 4) {
                Image(systemName: icon)
                    .font(.cadenceSystem(size: 8.5))
                    .foregroundColor(accentColor)
                Text(title)
                    .font(.cadenceSystem(size: 8.5, weight: .semibold))
                    .foregroundColor(.cadenceSecondaryText)
            }
            HStack(spacing: 5) {
                HStack(spacing: 2.5) {
                    Text("PLEX")
                        .font(.cadenceSystem(size: 6, weight: .heavy))
                        .padding(.horizontal, 3)
                        .padding(.vertical, 1)
                        .background(Capsule().fill((isMonochrome ? Color.secondary : Color.orange).opacity(0.18)))
                        .foregroundColor(isMonochrome ? .secondary : .orange)
                    Text(plexValue)
                        .font(.cadenceSystem(size: 11, weight: .bold))
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)
                }

                Spacer(minLength: 2)

                HStack(spacing: 2.5) {
                    Text("NAVI")
                        .font(.cadenceSystem(size: 6, weight: .heavy))
                        .padding(.horizontal, 3)
                        .padding(.vertical, 1)
                        .background(Capsule().fill((isMonochrome ? Color.secondary : Color.cyan).opacity(0.18)))
                        .foregroundColor(isMonochrome ? .secondary : .cyan)
                    Text(navidromeValue)
                        .font(.cadenceSystem(size: 11, weight: .bold))
                        .lineLimit(1)
                        .minimumScaleFactor(0.75)
                }
            }
        }
        .padding(8)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 7, style: .continuous).fill(state.currentTheme.cardSurface))
        .overlay(RoundedRectangle(cornerRadius: 7, style: .continuous).strokeBorder(state.currentTheme.cardBorder(isSelected: false), lineWidth: 0.75))
    }
}
