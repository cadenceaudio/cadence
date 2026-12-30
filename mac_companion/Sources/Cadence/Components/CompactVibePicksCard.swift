import SwiftUI

/// Dynamic history-ranked 2×2 Quick Vibes grid shown in Compact menu bar mode.
struct CompactVibePicksCard: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var historyStore = VibePresetHistoryStore.shared

    private let durationChoices = [30, 45, 60, 90, 120]
    private let columns = [GridItem(.flexible(), spacing: 8), GridItem(.flexible(), spacing: 8)]

    private var accent: Color {
        state.currentTheme.sectionAccent(for: .moodStudio)
    }

    var body: some View {
        let _ = historyStore.revision
        let rec = historyStore.recommendedPresets(limit: 4, readinessSummary: state.equilibriumSummary)

        VStack(alignment: .leading, spacing: 8) {
            headerRow(hasHistory: rec.hasHistory)

            LazyVGrid(columns: columns, spacing: 7) {
                ForEach(rec.presets) { item in
                    vibeTile(item)
                }
            }
        }
        .modifier(
            RecessedBubbleWellModifier(
                theme: state.currentTheme,
                accentColor: state.currentTheme.isMonochrome ? nil : accent,
                washColor: state.currentTheme.wellWashColor
            )
        )
        .padding(.horizontal, 12)
        .onAppear {
            historyStore.seedFromHistoryIfNeeded()
        }
    }

    private func headerRow(hasHistory: Bool) -> some View {
        HStack(spacing: 6) {
            Image(systemName: "sparkles")
                .font(.cadenceSystem(size: 10, weight: .semibold))
                .foregroundColor(accent)
            Text("QUICK VIBES")
                .font(.cadenceSystem(size: 9.5, weight: .bold))
                .foregroundColor(state.currentTheme.isMonochrome ? .secondary : accent.opacity(0.92))
                .lineLimit(1)

            Text(hasHistory ? "From History" : "For Now")
                .font(.cadenceSystem(size: 8, weight: .semibold))
                .foregroundColor(.cadenceSecondaryText)
                .padding(.horizontal, 5)
                .padding(.vertical, 1.5)
                .background(Capsule().fill(Color.primary.opacity(0.08)))
                .lineLimit(1)
                .help(hasHistory
                    ? "Ranked from your recent generations, Flow history, and time of day"
                    : "Ranked for the current time of day and readiness")

            Spacer()

            Menu {
                ForEach(durationChoices, id: \.self) { mins in
                    Button(action: { state.targetDurationMinutes = mins }) {
                        HStack {
                            Text(state.formatDurationLabel(mins))
                            if state.targetDurationMinutes == mins {
                                Image(systemName: "checkmark")
                            }
                        }
                    }
                }
            } label: {
                Text(state.formatDurationLabel(state.targetDurationMinutes))
                    .font(.cadenceSystem(size: 9, weight: .bold, design: .monospaced))
                    .foregroundColor(state.currentTheme.primaryAccent)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(RoundedRectangle(cornerRadius: 4).fill(state.currentTheme.primaryAccent.opacity(0.12)))
            }
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .fixedSize()
            .help("Quick Vibe playlist duration")

            Button(action: {
                AdvancedToolsWindowController.shared.show(state: state, initialTab: 0)
            }) {
                Text("All 12")
                    .font(.cadenceSystem(size: 9, weight: .semibold))
                    .foregroundColor(state.currentTheme.actionTint)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(RoundedRectangle(cornerRadius: 4).fill(state.currentTheme.actionTint.opacity(0.12)))
                    .lineLimit(1)
            }
            .buttonStyle(.plain)
            .help("Open AI DJ & Shootout Studio for all 16 vibes and custom prompts")
        }
    }

    private func vibeTile(_ item: RankedVibePreset) -> some View {
        let preset = item.preset
        let isBusy = state.isGenerating || state.isGeneratingDailyPulse
        return Button(action: {
            state.selectedVibeKey = preset.id
            state.generatePlaylist(
                prompt: "",
                duration: state.targetDurationMinutes,
                preset: preset.id,
                useSelectedRoutine: false
            )
        }) {
            VStack(alignment: .leading, spacing: 3) {
                HStack(spacing: 5) {
                    Image(systemName: preset.icon)
                        .font(.cadenceSystem(size: 10, weight: .semibold))
                        .foregroundColor(state.currentTheme.isMonochrome ? .primary : accent)
                    Text(preset.name)
                        .font(.cadenceSystem(size: 10.5, weight: .semibold))
                        .foregroundColor(.primary)
                        .lineLimit(1)
                    Spacer(minLength: 2)
                    Text(item.badge)
                        .font(.cadenceSystem(size: 7.5, weight: .semibold))
                        .foregroundColor(.cadenceSecondaryText)
                        .padding(.horizontal, 4)
                        .padding(.vertical, 1)
                        .background(Capsule().fill(Color.primary.opacity(0.08)))
                        .lineLimit(1)
                }

                Text(preset.pacing)
                    .font(.cadenceSystem(size: 8.5))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .truncationMode(.tail)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 6)
            .frame(maxWidth: .infinity, minHeight: 38, alignment: .leading)
            .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface))
            .overlay(
                RoundedRectangle(cornerRadius: 6)
                    .strokeBorder(state.currentTheme.cardBorder(isSelected: false), lineWidth: 0.75)
            )
        }
        .buttonStyle(.plain)
        .disabled(isBusy)
        .opacity(isBusy ? 0.6 : 1.0)
        .help("\(preset.name) — \(preset.pacing) (\(item.reasonTooltip))")
    }
}
