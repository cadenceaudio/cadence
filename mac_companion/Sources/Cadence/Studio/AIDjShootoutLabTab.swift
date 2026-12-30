import SwiftUI

public struct AIDjShootoutLabTab: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject var layoutConfig = AppLayoutConfig.shared
    @ObservedObject private var experienceStore = AppExperienceModeStore.shared
    @Environment(\.cadenceStudioSpacing) var spacing

    @State var promptText: String = ""
    @State var durationMinutes: Int = 60
    @State var selectedArchetypeId: String? = nil
    @State var selectedVibeCategory: String = "Athletic"
    @State private var subTab: Int = 0
    @State private var showingReview: Bool = false
    @State private var isHistoryExpanded: Bool = true
    @State private var historyDisplayLimit: Int = 5
    @State private var showingClearHistoryAlert: Bool = false

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: spacing.innerSpacing) {
                headerRow
                if state.isGenerating || state.isGeneratingDailyPulse {
                    CurationSynthesisBannerView(state: state) {
                        PlaylistPreviewWindowController.shared.show(state: state)
                    }
                    .transition(.opacity.combined(with: .move(edge: .top)))
                }
            }
            .padding(.horizontal, spacing.outerPadding)
            .padding(.top, spacing.outerPadding)
            .padding(.bottom, max(8, spacing.innerSpacing))

            ScrollView {
                VStack(alignment: .leading, spacing: spacing.sectionGap) {
                    if subTab == 0 {
                        // Section 1: Interactive Curation & Dual Shootout Studio
                        AIDjCurationControlsCard(
                            state: state,
                            promptText: $promptText,
                            durationMinutes: $durationMinutes,
                            selectedArchetypeId: $selectedArchetypeId
                        )

                        // Section 2: Vibe Archetypes Matrix (12 Archetypes)
                        vibeArchetypesMatrixCard
                    } else if subTab == 1 {
                        // Section 3: Sonic Journey & Depth Studio (AudioMuse-AI / Last.fm)
                        SonicJourneyStudioCard(state: state)
                    } else {
                        // Section 4: Shootout Win-Rate & Telemetry Ledger
                        shootoutTelemetryCard

                        // Section 5: Recent Shootout Decisions Feed
                        shootoutHistoryTableCard
                    }
                }
                .padding(.horizontal, spacing.outerPadding)
                .padding(.top, 4)
                .padding(.bottom, spacing.outerPadding)
            }
        }
        .onAppear {
            state.fetchShootoutHistory()
            if !experienceStore.isAdvanced && subTab == 2 {
                subTab = 0
            }
            if let selId = selectedArchetypeId,
               let preset = VibePresetData.allPresets.first(where: { $0.id == selId }) {
                selectedVibeCategory = preset.category
            }
        }
        .onChange(of: experienceStore.mode) { newMode in
            if newMode == .essentials && subTab == 2 {
                subTab = 0
            }
        }
        .alert("Clear Shootout History?", isPresented: $showingClearHistoryAlert) {
            Button("Cancel", role: .cancel) { }
            Button("Clear All", role: .destructive) {
                state.clearShootoutHistory()
            }
        } message: {
            Text("This will purge all historical shootout records and reset win-rate telemetry.")
        }
    }

    private var headerRow: some View {
        let subtitle: String = {
            switch subTab {
            case 1: return "Harmonic song-to-song paths and acoustic neighborhood discovery."
            case 2: return "Win-rate telemetry and recent dual-model curation decisions."
            default:
                return experienceStore.isAdvanced
                    ? "Prompt-driven curation, 16 vibe archetypes, and side-by-side model shootouts."
                    : "Prompt-driven curation and 16 vibe archetypes."
            }
        }()
        return VStack(spacing: 6) {
            Picker("", selection: $subTab) {
                Text("AI DJ & Vibes").tag(0)
                Text("Sonic Explorer").tag(1)
                if experienceStore.isAdvanced {
                    Text("Shootout History").tag(2)
                }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .fixedSize()

            Text(subtitle)
                .font(.caption)
                .foregroundColor(.cadenceSecondaryText)
                .multilineTextAlignment(.center)
                .fixedSize(horizontal: false, vertical: true)
        }
        .frame(maxWidth: .infinity)
    }

    // MARK: - Section 3: Shootout Win-Rate KPI Card
    private var shootoutTelemetryCard: some View {
        let t = state.shootoutTelemetry
        return VStack(alignment: .leading, spacing: 12) {
            HStack {
                Image(systemName: "chart.bar.xaxis")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(state.currentTheme.secondaryActionTint)
                Text("AI SHOOTOUT WIN-RATE & CONSENSUS TELEMETRY")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Spacer()
                Text("\(t.totalShootouts) Sessions Logged")
                    .font(.cadenceSystem(size: 10, weight: .medium, design: .monospaced))
                    .foregroundColor(.cadenceSecondaryText)
                Button(action: { state.fetchShootoutHistory() }) {
                    Image(systemName: "arrow.clockwise")
                        .font(.cadenceSystem(size: 10))
                        .foregroundColor(.cadenceSecondaryText)
                }
                .buttonStyle(.plain)
            }

            HStack(spacing: 12) {
                providerWinCards

                kpiCard(
                    title: "Both Pushed",
                    value: "\(t.bothPushed)",
                    subtitle: "\(String(format: "%.1f", t.bothPushedPct))% dual retention",
                    icon: "square.2.layers.3d.top.filled",
                    tint: .cyan
                )

                kpiCard(
                    title: "Avg Shared Picks",
                    value: "\(String(format: "%.1f", t.averageSharedPicks))",
                    subtitle: "tracks consensus / mix",
                    icon: "sparkles.rectangle.stack.fill",
                    tint: .indigo
                )

                kpiCard(
                    title: "Tracks Curated",
                    value: "\(t.totalTracksCurated)",
                    subtitle: "all-time AI volume",
                    icon: "music.note.list",
                    tint: .green
                )
            }
        }
        .padding(spacing.cardPadding)
        .themeCard(theme: state.currentTheme)
    }

    func kpiCard(title: String, value: String, subtitle: String, icon: String, tint: Color) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 4) {
                Image(systemName: icon)
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(tint)
                Text(title)
                    .font(.cadenceSystem(size: 9.5, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
            }
            Text(value)
                .font(.cadenceSystem(size: 18, weight: .bold, design: .rounded))
                .foregroundColor(.primary)
            Text(subtitle)
                .font(.cadenceSystem(size: 8.5))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 8).fill(tint.opacity(0.08)))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(tint.opacity(0.25), lineWidth: 1))
    }

    // MARK: - Section 4: Recent Shootouts History Table
    private var shootoutHistoryTableCard: some View {
        let items = state.shootoutTelemetry.recentShootouts
        let displayedItems = historyDisplayLimit > 0 ? Array(items.prefix(historyDisplayLimit)) : items

        return VStack(alignment: .leading, spacing: 10) {
            // Header with Collapse Toggle & Count Selector
            HStack(spacing: 8) {
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.2)) {
                        isHistoryExpanded.toggle()
                    }
                }) {
                    HStack(spacing: 6) {
                        Image(systemName: isHistoryExpanded ? "chevron.down" : "chevron.right")
                            .font(.cadenceSystem(size: 10, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                            .frame(width: 12)

                        Image(systemName: "clock.arrow.circlepath")
                            .font(.cadenceSystem(size: 11, weight: .bold))
                            .foregroundColor(state.currentTheme.actionTint)

                        Text("HISTORICAL SHOOTOUT DECISIONS FEED")
                            .font(.cadenceSystem(size: 11, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                    }
                }
                .buttonStyle(.plain)

                Spacer()

                if isHistoryExpanded && !items.isEmpty {
                    // Limit Selector (5, 10, 25, All) & Purge
                    Menu {
                        Button("Show 5 recent") { historyDisplayLimit = 5 }
                        Button("Show 10 recent") { historyDisplayLimit = 10 }
                        Button("Show 25 recent") { historyDisplayLimit = 25 }
                        Button("Show All (\(items.count))") { historyDisplayLimit = items.count }
                        Divider()
                        Button(role: .destructive) {
                            showingClearHistoryAlert = true
                        } label: {
                            Label("Clear Shootout History...", systemImage: "trash")
                        }
                    } label: {
                        Text(historyDisplayLimit >= items.count ? "Showing All (\(items.count))" : "Showing \(min(historyDisplayLimit, items.count)) of \(items.count)")
                            .font(.cadenceSystem(size: 10.5, weight: .medium))
                            .foregroundColor(.cadenceSecondaryText)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(state.currentTheme.cardSurface)
                            .cornerRadius(5)
                            .overlay(
                                RoundedRectangle(cornerRadius: 5)
                                    .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                            )
                    }
                    .menuStyle(.borderlessButton)
                    .fixedSize()
                } else {
                    Text("\(items.count) shootout\(items.count == 1 ? "" : "s") logged")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                }
            }

            if isHistoryExpanded {
                if items.isEmpty {
                    VStack(spacing: 6) {
                        Image(systemName: "tray")
                            .font(.cadenceSystem(size: 20))
                            .foregroundColor(.secondary.opacity(0.4))
                        Text("No shootout decisions recorded yet.")
                            .font(.cadenceSystem(size: 11))
                            .foregroundColor(.cadenceSecondaryText)
                        Text("Run a Dual Shootout and push your preferred candidate to start logging historical analytics.")
                            .font(.cadenceSystem(size: 9.5))
                            .foregroundColor(.secondary.opacity(0.8))
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 24)
                } else {
                    VStack(spacing: 6) {
                        ForEach(displayedItems) { item in
                            HistoryArchiveLink(state: state, match: state.archiveEntry(for: item)) { shootoutHistoryRow(item) }
                        }

                        if items.count > displayedItems.count {
                            HStack {
                                Spacer()
                                Button(action: {
                                    withAnimation(.easeInOut(duration: 0.2)) {
                                        historyDisplayLimit = min(historyDisplayLimit + 10, items.count)
                                    }
                                }) {
                                    HStack(spacing: 4) {
                                        Image(systemName: "ellipsis")
                                        Text("Show 10 More (\(items.count - displayedItems.count) remaining)")
                                    }
                                    .font(.cadenceSystem(size: 10, weight: .medium))
                                    .foregroundColor(state.currentTheme.actionTint)
                                    .padding(.vertical, 4)
                                    .padding(.horizontal, 10)
                                    .background(state.currentTheme.actionTint.opacity(0.08))
                                    .cornerRadius(6)
                                }
                                .buttonStyle(.plain)
                                Spacer()
                            }
                            .padding(.top, 4)
                        } else if items.count > 5 && historyDisplayLimit >= items.count {
                            HStack {
                                Spacer()
                                Button(action: {
                                    withAnimation(.easeInOut(duration: 0.2)) {
                                        historyDisplayLimit = 5
                                    }
                                }) {
                                    HStack(spacing: 4) {
                                        Image(systemName: "chevron.up")
                                        Text("Collapse to Top 5")
                                    }
                                    .font(.cadenceSystem(size: 10, weight: .medium))
                                    .foregroundColor(.cadenceSecondaryText)
                                    .padding(.vertical, 4)
                                    .padding(.horizontal, 10)
                                    .background(state.currentTheme.cardSurface)
                                    .cornerRadius(6)
                                }
                                .buttonStyle(.plain)
                                Spacer()
                            }
                            .padding(.top, 4)
                        }
                    }
                }
            }
        }
        .padding(spacing.cardPadding)
        .themeCard(theme: state.currentTheme)
    }

    private func shootoutHistoryRow(_ item: ShootoutSessionItem) -> some View {
        let isBoth = (item.decision == "BOTH")
        let winnerName = LLMProvider.label(item.winnerModel, unknown: "ChatGPT")
        let winnerLabel = isBoth ? "Both Pushed" : "\(winnerName) Won"
        let winnerTint: Color = isBoth ? .cyan : (winnerName == "Gemini" ? state.currentTheme.actionTint : (winnerName == "Claude" ? .orange : .purple))

        return HStack(spacing: 12) {
            // Timestamp
            Text(formatIsoDate(item.timestamp))
                .font(.cadenceSystem(size: 9.5, weight: .medium, design: .monospaced))
                .foregroundColor(.cadenceSecondaryText)
                .frame(width: 80, alignment: .leading)

            // Winner Badge
            HStack(spacing: 3.5) {
                Image(systemName: isBoth ? "square.2.layers.3d.top.filled" : "trophy.fill")
                    .font(.cadenceSystem(size: 8))
                Text(winnerLabel)
                    .font(.cadenceSystem(size: 9, weight: .bold))
            }
            .padding(.horizontal, 6)
            .padding(.vertical, 2.5)
            .background(winnerTint.opacity(0.18))
            .foregroundColor(winnerTint)
            .cornerRadius(4)
            .frame(width: 95, alignment: .leading)

            // Destination Targets Badge(s)
            HStack(spacing: 3) {
                ForEach(item.destinations, id: \.self) { dest in
                    HStack(spacing: 2.5) {
                        Image(systemName: destinationIcon(for: dest))
                            .font(.cadenceSystem(size: 7))
                        Text(dest)
                            .font(.cadenceSystem(size: 8, weight: .bold))
                    }
                    .padding(.horizontal, 4.5)
                    .padding(.vertical, 2)
                    .background(destinationColor(for: dest).opacity(0.16))
                    .foregroundColor(destinationColor(for: dest))
                    .cornerRadius(3.5)
                }
            }

            // Prompt & Routine
            VStack(alignment: .leading, spacing: 1) {
                Text(item.prompt)
                    .font(.cadenceSystem(size: 11, weight: .semibold))
                    .foregroundColor(.primary)
                    .lineLimit(1)
                if let r = item.routineTitle, !r.isEmpty {
                    Text("Workout: \(r)")
                        .font(.cadenceSystem(size: 9))
                        .foregroundColor(.orange)
                        .lineLimit(1)
                }
            }

            Spacer()

            // Shared Picks
            if item.sharedPicksCount > 0 {
                HStack(spacing: 2.5) {
                    Image(systemName: "sparkles")
                        .font(.cadenceSystem(size: 7))
                    Text("\(item.sharedPicksCount) shared")
                        .font(.cadenceSystem(size: 8.5, weight: .semibold))
                }
                .padding(.horizontal, 5)
                .padding(.vertical, 2)
                .background(Color.indigo.opacity(0.15))
                .foregroundColor(.indigo)
                .cornerRadius(4)
            }

            // Track count
            Text("\(item.trackCount) tracks")
                .font(.cadenceSystem(size: 9.5))
                .foregroundColor(.cadenceSecondaryText)
                .frame(width: 60, alignment: .trailing)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 7)
        .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface.opacity(0.6)))
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
        .help(item.comparisonSummary ?? "Shootout decision between \(item.candidateAModel) and \(item.candidateBModel)")
    }

    private func formatIsoDate(_ isoStr: String) -> String {
        ClockFormat.displayISO(isoStr)
    }

    private func destinationIcon(for dest: String) -> String {
        ServerKind.match(dest)?.icon ?? "play.tv.fill"
    }

    private func destinationColor(for dest: String) -> Color {
        ServerKind.match(dest)?.brandColor ?? .orange
    }
}
