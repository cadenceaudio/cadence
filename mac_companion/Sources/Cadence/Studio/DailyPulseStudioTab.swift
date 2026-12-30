import SwiftUI

public struct DailyPulseStudioTab: View {
    @ObservedObject var state: AppStateManager
    @Environment(\.cadenceStudioSpacing) private var spacing
    @State private var isHistoryExpanded: Bool = false
    @State private var historyDisplayLimit: Int = 10

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: spacing.sectionGap) {
                if state.isGeneratingDailyPulse || state.isGenerating {
                    CurationSynthesisBannerView(state: state) {
                        PlaylistPreviewWindowController.shared.show(state: state)
                    }
                    .transition(.opacity.combined(with: .move(edge: .top)))
                }

                // Section 1: Real-time Living Context Matrix
                LivingContextMatrixCard(state: state)

                // Section 2: Circadian Rhythm & Continuous Evolution
                CircadianEvolutionCard(state: state)

                // Section 2b: Learned Method Ratings & Outcome Decay
                LearnedMethodRatingsCard(state: state)

                // Section 3: Historical Daily Pulse Feed
                historicalPulseFeedCard
            }
            .padding(spacing.outerPadding)
        }
    }

    // MARK: - Section 3: Historical Daily Pulse Feed
    private var historicalPulseFeedCard: some View {
        let items = state.dailyPulseHistory
        let displayedItems = Array(items.prefix(historyDisplayLimit))

        return VStack(alignment: .leading, spacing: 12) {
            HStack {
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.18)) {
                        isHistoryExpanded.toggle()
                    }
                }) {
                    HStack(spacing: 6) {
                        Image(systemName: isHistoryExpanded ? "chevron.down" : "chevron.right")
                            .font(.cadenceSystem(size: 9, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)

                        Image(systemName: "clock.arrow.circlepath")
                            .font(.cadenceSystem(size: 11, weight: .bold))
                            .foregroundColor(state.currentTheme.actionTint)

                        Text("HISTORICAL CONTINUUM FLOW FEED")
                            .font(.cadenceSystem(size: 11, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                    }
                }
                .buttonStyle(.plain)

                Spacer()

                if isHistoryExpanded && !items.isEmpty {
                    HStack(spacing: 8) {
                        Menu {
                            Button("Show 5 recent") { historyDisplayLimit = 5 }
                            Button("Show 10 recent") { historyDisplayLimit = 10 }
                            Button("Show 25 recent") { historyDisplayLimit = 25 }
                            Button("Show All (\(items.count))") { historyDisplayLimit = items.count }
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

                        DestructiveActionButton(
                            title: "Clear",
                            iconName: "trash",
                            confirmationTitle: "Clear Flow History?",
                            confirmationMessage: "Are you sure you want to clear your entire local Flow generation history? This action cannot be undone.",
                            confirmButtonTitle: "Clear History",
                            style: .bordered,
                            size: .small,
                            action: {
                                state.clearDailyPulseHistory()
                            }
                        )
                        .help("Clear all local Flow history records")
                    }
                } else {
                    Text("\(items.count) soundtrack\(items.count == 1 ? "" : "s") logged")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                }
            }

            if isHistoryExpanded {
                if items.isEmpty {
                    VStack(spacing: 6) {
                        Image(systemName: "sun.haze")
                            .font(.cadenceSystem(size: 20))
                            .foregroundColor(.secondary.opacity(0.4))
                        Text("No Flow soundtracks recorded yet.")
                            .font(.cadenceSystem(size: 11))
                            .foregroundColor(.cadenceSecondaryText)
                        Text("Flow soundtracks will appear here automatically with circadian vitals and destination badges.")
                            .font(.cadenceSystem(size: 9.5))
                            .foregroundColor(.secondary.opacity(0.8))
                    }
                    .frame(maxWidth: .infinity)
                    .padding(.vertical, 24)
                } else {
                    VStack(spacing: 6) {
                        ForEach(displayedItems) { entry in
                            HistoryArchiveLink(state: state, match: state.archiveEntry(for: entry)) { dailyPulseHistoryRow(entry) }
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
                        }
                    }
                }
            }
        }
        .padding(spacing.cardPadding)
        .themeCard(theme: state.currentTheme)
    }

    private func dailyPulseHistoryRow(_ entry: DailyPulseHistoryEntry) -> some View {
        let durMin = entry.durationMs > 0 ? entry.durationMs / 60000 : 0
        let dateLabel = formatTimestamp(entry.timestamp)

        return HStack(spacing: 8) {
            Text(dateLabel)
                .font(.cadenceSystem(size: 9.5, weight: .semibold, design: .monospaced))
                .foregroundColor(.cadenceSecondaryText)
                .frame(width: 75, alignment: .leading)

            Text(entry.archetype)
                .font(.cadenceSystem(size: 9, weight: .bold))
                .padding(.horizontal, 5)
                .padding(.vertical, 2)
                .background(state.currentTheme.badgeFill(isSecondary: true))
                .foregroundColor(state.currentTheme.badgeText(isSecondary: true))
                .cornerRadius(4)

            HStack(spacing: 4) {
                ForEach(entry.destinations, id: \.self) { dest in
                    destinationBadge(dest)
                }
            }

            VStack(alignment: .leading, spacing: 2) {
                Text(entry.title)
                    .font(.cadenceSystem(size: 11, weight: .semibold))
                    .foregroundColor(.primary)
                    .lineLimit(1)

                let metaParts = [
                    entry.pulseMethodDisplayLabel.isEmpty ? nil : entry.pulseMethodDisplayLabel,
                    entry.weatherSummary.isEmpty ? nil : entry.weatherSummary,
                    entry.readinessSummary.isEmpty ? nil : entry.readinessSummary
                ].compactMap { $0 }

                if !metaParts.isEmpty {
                    Text(metaParts.joined(separator: " • "))
                        .font(.cadenceSystem(size: 8.5))
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                }
            }

            Spacer()

            let durLabel = durMin > 0 ? " · ~\(durMin)m" : ""
            Text("\(entry.trackCount) tracks\(durLabel)")
                .font(.cadenceSystem(size: 9.5))
                .foregroundColor(.cadenceSecondaryText)

            MixRatingButtons(state: state, selected: entry.userRating, compact: true) { rating in
                state.rateDailyPulseMix(entryId: entry.id, rating: rating)
            }
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 6)
        .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface.opacity(0.6)))
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
    }

    private func destinationBadge(_ dest: String) -> some View {
        let kind = ServerKind.match(dest)
        let color: Color = kind?.brandColor ?? .secondary
        let icon: String = kind?.icon ?? "music.note"

        return HStack(spacing: 2.5) {
            Image(systemName: icon)
                .font(.cadenceSystem(size: 6.5))
            Text(dest)
                .font(.cadenceSystem(size: 7.5, weight: .bold))
        }
        .padding(.horizontal, 4)
        .padding(.vertical, 1.5)
        .background(color.opacity(0.12))
        .foregroundColor(color)
        .cornerRadius(3)
    }

    private func formatTimestamp(_ raw: String) -> String {
        guard !raw.isEmpty else { return "--:--" }
        if raw.count >= 16 && raw.contains("T") { return ClockFormat.displayISO(raw) }
        return String(raw.prefix(11))
    }
}
