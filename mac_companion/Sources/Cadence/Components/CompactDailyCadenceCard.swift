import SwiftUI

/// Glanceable Flow card shown in Compact menu bar mode.
struct CompactDailyCadenceCard: View {
    @ObservedObject var state: AppStateManager

    private var accent: Color {
        state.currentTheme.sectionAccent(for: .dailyPulse)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 7) {
            headerRow
            contextRow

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

            generateButton
        }
        .modifier(
            RecessedBubbleWellModifier(
                theme: state.currentTheme,
                accentColor: state.currentTheme.isMonochrome ? nil : accent,
                washColor: state.currentTheme.wellWashColor
            )
        )
        .padding(.horizontal, 12)
    }

    private var headerRow: some View {
        HStack(alignment: .center, spacing: 6) {
            HStack(spacing: 5) {
                Image(systemName: "sun.horizon.fill")
                    .font(.cadenceSystem(size: 10, weight: .semibold))
                    .foregroundColor(accent)
                Text("CONTINUUM FLOW")
                    .font(.cadenceSystem(size: 9.5, weight: .bold))
                    .foregroundColor(state.currentTheme.isMonochrome ? .secondary : accent.opacity(0.92))
                    .lineLimit(1)
            }

            Text("• \(todayDayAndDateString())")
                .font(.cadenceSystem(size: 9.5, weight: .medium))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)

            Spacer()

            statusBadge

            Toggle("Auto-Push", isOn: Binding(
                get: { state.dailyPulseEnabled },
                set: { state.setDailyPulseEnabled($0) }
            ))
            .toggleStyle(.switch)
            .controlSize(.mini)
            .font(.cadenceSystem(size: 9.5, weight: .semibold))
            .tint(state.currentTheme.actionTint)
            .help("Automatically curate and push Flow at scheduled times")

            Button(action: {
                AdvancedToolsWindowController.shared.show(state: state, initialTab: 1)
            }) {
                Image(systemName: "arrow.up.forward.app")
                    .font(.cadenceSystem(size: 8.5))
                    .foregroundColor(state.currentTheme.actionTint.opacity(0.85))
                    .padding(3)
                    .background(RoundedRectangle(cornerRadius: 3.5).fill(state.currentTheme.actionTint.opacity(0.12)))
            }
            .buttonStyle(.plain)
            .help("Open Flow in Studio")
        }
    }

    @ViewBuilder
    private var statusBadge: some View {
        if state.dailyPulsePendingOfflinePush {
            HStack(spacing: 3) {
                Image(systemName: "icloud.and.arrow.up")
                    .font(.cadenceSystem(size: 9))
                Text("Queued")
                    .font(.cadenceSystem(size: 8.5, weight: .semibold))
                    .lineLimit(1)
            }
            .foregroundColor(.orange)
            .padding(.horizontal, 4)
            .padding(.vertical, 1.5)
            .background(Capsule().fill(Color.orange.opacity(0.14)))
            .help("Curated while offline — will push when connection returns")
        } else if state.dailyPulseCompletedToday {
            HStack(spacing: 3) {
                Image(systemName: "checkmark.circle.fill")
                    .font(.cadenceSystem(size: 9))
                Text("Pushed Today")
                    .font(.cadenceSystem(size: 8.5, weight: .semibold))
                    .lineLimit(1)
            }
            .foregroundColor(.green)
            .padding(.horizontal, 4)
            .padding(.vertical, 1.5)
            .background(Capsule().fill(Color.green.opacity(0.14)))
            .help("Today's Flow playlist has been pushed")
        }
    }

    @ViewBuilder
    private var contextRow: some View {
        if !state.weatherSummary.isEmpty || (state.equilibriumAvailable && !state.equilibriumSummary.isEmpty) {
            HStack(spacing: 8) {
                if !state.weatherSummary.isEmpty {
                    HStack(spacing: 4) {
                        Image(systemName: "cloud.sun.fill")
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(.cyan)
                        Text(state.weatherSummary)
                            .font(.cadenceSystem(size: 9.5, weight: .medium))
                            .foregroundColor(.primary)
                            .lineLimit(1)
                    }
                }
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
        }
    }

    private var generateButton: some View {
        Button(action: { state.generateDailyPulse() }) {
            HStack {
                if state.isGeneratingDailyPulse {
                    ProgressView().controlSize(.mini)
                    Text("Synthesizing Flow (\(state.formatDurationLabel(state.dailyPulseDuration)))...")
                        .font(.cadenceSystem(size: 10.5, weight: .semibold))
                        .lineLimit(1)
                } else {
                    Image(systemName: "sparkles")
                        .font(.cadenceSystem(size: 10))
                    let targetTitle = state.dailyPulseTargetTitle(dayName: todayDayName())
                    Text("Generate \(targetTitle) (\(state.formatDurationLabel(state.dailyPulseDuration)))")
                        .font(.cadenceSystem(size: 10.5, weight: .semibold))
                        .lineLimit(1)
                }
                Spacer()
                Image(systemName: "arrow.up.forward.circle")
                    .font(.cadenceSystem(size: 10))
            }
            .padding(.horizontal, 10)
            .padding(.vertical, 6)
            .frame(minHeight: 26)
            .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.actionTint.opacity(0.12)))
            .foregroundColor(state.currentTheme.actionTint)
        }
        .buttonStyle(.plain)
        .disabled(state.isGenerating || state.isGeneratingDailyPulse)
    }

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
}
