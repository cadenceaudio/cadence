import SwiftUI

/// Circadian Rhythm & Continuous Evolution card for Flow, extracted from
/// `DailyPulseStudioTab` to keep file sizes modular and adopt shared `StudioSpacing`.
struct CircadianEvolutionCard: View {
    @ObservedObject var state: AppStateManager
    @Environment(\.cadenceStudioSpacing) private var spacing
    @State private var isTuningExpanded: Bool = false

    private static let pacingExplanation = "Continuum evaluates your local clock, wake time, and morning biometrics to dynamically scale tempo, harmonic brightness, and loudness curves."
    private static let bridgeHelp = "Flow Sonic Bridge Mode:\n• Off: Strict LLM-only playlist without added bridges.\n• Subtle (Max 2): Bridges up to 2 widest energy gaps.\n• Balanced (Max 3): Up to 3 bilateral harmonic bridges.\n• Expressive (Max 6): Up to 6 bridge tracks across energy blocks.\n• Flow Reorder + Bridge: Resequences LLM selections along the smoothest harmonic curve, adding bridges only where gaps remain.\n\nFallback: If AudioMuse-AI is unavailable, seamlessly cascades across Plex Sonic ➔ Navidrome ➔ ListenBrainz / Last.fm ➔ Local DB Acoustic Metadata."

    var body: some View {
        VStack(alignment: .leading, spacing: spacing.innerSpacing) {
            primaryHeaderRow
            metadataStripRow

            let schedule = resolvedCircadianWindows()
            HStack(spacing: max(6, spacing.innerSpacing - 2)) {
                circadianStageBadge(time: schedule.0, label: "Morning Ignition", icon: "sunrise.fill", active: schedule.5 == 0)
                circadianStageBadge(time: schedule.1, label: "Peak Flow State", icon: "bolt.fill", active: schedule.5 == 1)
                circadianStageBadge(time: schedule.2, label: "Afternoon Momentum", icon: "sun.max.fill", active: schedule.5 == 2)
                circadianStageBadge(time: schedule.3, label: "Evening Downtempo", icon: "sunset.fill", active: schedule.5 == 3)
                circadianStageBadge(time: schedule.4, label: "Nocturnal Ambient", icon: "moon.stars.fill", active: schedule.5 == 4)
            }

            if state.livingPulseEnabled {
                CircadianScheduleRow(state: state)
            }

            Divider().opacity(0.45)

            tuningDisclosureSection

            Divider().opacity(0.6)

            automationFooterRow
        }
        .padding(spacing.cardPadding)
        .themeCard(theme: state.currentTheme)
    }

    private var tuningDisclosureSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            Button(action: {
                withAnimation(.easeInOut(duration: 0.16)) {
                    isTuningExpanded.toggle()
                }
            }) {
                HStack(spacing: 6) {
                    Image(systemName: isTuningExpanded ? "chevron.down" : "chevron.right")
                        .font(.cadenceSystem(size: 9, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)
                    Image(systemName: "slider.horizontal.3")
                        .font(.cadenceSystem(size: 10.5, weight: .semibold))
                        .foregroundColor(state.currentTheme.actionTint)
                    Text("Tuning & Bridges")
                        .font(.cadenceSystem(size: 11, weight: .semibold))
                        .foregroundColor(.primary)
                    Spacer(minLength: 8)
                    if !isTuningExpanded {
                        Text(tuningSummaryText)
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(.cadenceSecondaryText)
                            .lineLimit(1)
                    }
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            if isTuningExpanded {
                BridgeSettingsRow(
                    mode: Binding(get: { state.dailyPulseBridgeMode }, set: { state.setDailyPulseBridgeMode($0) }),
                    methodKey: "DAILY_PULSE_BRIDGE_METHOD",
                    modeHelp: Self.bridgeHelp,
                    curationMethodDomain: .daily,
                    state: state
                )
                .padding(10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(state.currentTheme.shape(for: .nested).fill(state.currentTheme.insetFill))
                .overlay(state.currentTheme.shape(for: .nested).stroke(state.currentTheme.hairline, lineWidth: 1))
            }
        }
    }

    private var tuningSummaryText: String {
        let methodId = CurationMethodPicker.stored(.daily)
        let methodLabel = CurationMethodPicker.Domain.daily.options.first(where: { $0.id == methodId })?.label
            .components(separatedBy: " (").first ?? "Context Archetype"
        let bridgeLabel: String = {
            switch state.dailyPulseBridgeMode {
            case "off": return "Off"
            case "subtle": return "Subtle"
            case "expressive": return "Expressive"
            case "acoustic_flow": return "Flow Reorder"
            default: return "Balanced"
            }
        }()
        let cohesionRaw = (StorageManager.shared.getEnvValue(for: "COHESION_BIAS") ?? "balanced").trimmingCharacters(in: .whitespacesAndNewlines)
        let cohesionLabel = cohesionRaw.isEmpty ? "Balanced" : cohesionRaw.capitalized
        let sonicMapOn = (StorageManager.shared.getEnvValue(for: "SONIC_MAP_ENABLED") ?? "true").lowercased() != "false"
        return "\(methodLabel) · Bridges: \(bridgeLabel) · Cohesion: \(cohesionLabel)\(sonicMapOn ? " · Sonic Map" : "")"
    }

    private var primaryHeaderRow: some View {
        HStack(spacing: 8) {
            Image(systemName: "gauge.with.dots.needle.bottom.50percent")
                .font(.cadenceSystem(size: 11, weight: .bold))
                .foregroundColor(state.currentTheme.actionTint)
            Text(state.isRollingDailyLifecycle ? "CIRCADIAN RHYTHM & ROLLING SCHEDULE" : "CIRCADIAN RHYTHM & CONTINUOUS EVOLUTION")
                .font(.cadenceSystem(size: 11, weight: .bold))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)

            Spacer(minLength: 8)

            if !state.isRollingDailyLifecycle && state.livingPulseEnabled {
                HStack(spacing: 4) {
                    Circle().fill(Color.green).frame(width: 5.5, height: 5.5)
                    Text("Active: \(state.activeCircadianPhase.replacingOccurrences(of: "_", with: " ").capitalized)")
                        .font(.cadenceSystem(size: 9.5, weight: .bold))
                        .foregroundColor(.green)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
                .padding(.horizontal, 6)
                .padding(.vertical, 2.5)
                .background(Color.green.opacity(0.12))
                .cornerRadius(4)
            } else if state.isRollingDailyLifecycle {
                HStack(spacing: 4) {
                    Image(systemName: "clock.arrow.circlepath").font(.cadenceSystem(size: 9))
                    Text("Keep: \(state.dailyPulseRetentionDays)d")
                        .font(.cadenceSystem(size: 9.5, weight: .bold, design: .monospaced))
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
                .padding(.horizontal, 6)
                .padding(.vertical, 2.5)
                .background(Color.indigo.opacity(0.12))
                .foregroundColor(.indigo)
                .cornerRadius(4)
            }

            Text(state.livingPulseEnabled && !state.isRollingDailyLifecycle
                 ? CircadianScheduleRow.summary(for: state)
                 : "Scheduled at \(ClockFormat.display(state.dailyPulseTime))")
                .font(.cadenceSystem(size: 10, weight: .bold, design: .monospaced))
                .foregroundColor(state.currentTheme.actionTint)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
        }
    }

    private var metadataStripRow: some View {
        let modelLabel = (state.dailyPulseModel.isEmpty || state.dailyPulseModel == "default") ? "Default" : state.dailyPulseModel
        return FlowLayout(horizontalSpacing: 8, verticalSpacing: 4) {
            Text("Target Energy: \(currentCircadianPhaseLabel())")
                .font(.cadenceSystem(size: 10, weight: .bold))
                .foregroundColor(.cyan)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)

            Text("Model: \(modelLabel)")
                .font(.cadenceSystem(size: 9.5, weight: .semibold, design: .monospaced))
                .foregroundColor(.cadenceSecondaryText)
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(Color.secondary.opacity(0.1))
                .cornerRadius(4)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
                .help("Scheduled Flow Auto-Curator model. Change in Settings › Flow & Guardrails.")

            if let wakeStr = state.readinessWakeTime, !wakeStr.isEmpty {
                Text("Woke \(ClockFormat.display(wakeStr))")
                    .font(.cadenceSystem(size: 9.5, weight: .semibold, design: .monospaced))
                    .foregroundColor(.cadenceSecondaryText)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(Color.secondary.opacity(0.1))
                    .cornerRadius(4)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }

            HStack(spacing: 3) {
                Image(systemName: "info.circle")
                    .font(.cadenceSystem(size: 10))
                Text("Pacing logic")
                    .font(.cadenceSystem(size: 9.5))
            }
            .foregroundColor(.cadenceSecondaryText)
            .help(Self.pacingExplanation)
        }
    }

    private var automationFooterRow: some View {
        let summaryText = state.dailyPulseEnabled
            ? (state.isRollingDailyLifecycle
                ? "Enabled — Curates [Continuum] - Daily • \(TimeFormattingUtils.currentDayOfWeek()) (\(state.dailyPulseRetentionDays)-day rolling window) with offline catch-up."
                : (state.isEvergreenShiftsLifecycle
                    ? "Enabled — Maintains Morning, Afternoon & Evening Continuous playlists in-place with offline catch-up."
                    : "Enabled — Evolves [Continuum] - Flow in-place throughout the day with offline catch-up."))
            : "Disabled — Run manually on demand."

        return ViewThatFits(in: .horizontal) {
            HStack(spacing: 14) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Flow Automation")
                        .font(.cadenceSystem(size: 12, weight: .semibold))
                    Text(summaryText)
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                        .help(summaryText)
                }
                Spacer(minLength: 8)
                automationButtons
            }
            VStack(alignment: .leading, spacing: 8) {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Flow Automation")
                        .font(.cadenceSystem(size: 12, weight: .semibold))
                    Text(summaryText)
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
                HStack {
                    Spacer()
                    automationButtons
                }
            }
        }
    }

    @ViewBuilder
    private var automationButtons: some View {
        HStack(spacing: 8) {
            Button(action: { state.generateDailyPulse(stageOnly: true) }) {
                HStack(spacing: 5) {
                    Image(systemName: "eye.fill")
                    Text(state.isRollingDailyLifecycle ? "Stage Daily • \(TimeFormattingUtils.currentDayOfWeek())" : "Stage \(state.dailyPulseTargetTitle())")
                        .lineLimit(1)
                }
            }
            .buttonStyle(.bordered)
            .controlSize(.regular)

            Button(action: { state.generateDailyPulse(stageOnly: false) }) {
                HStack(spacing: 5) {
                    Image(systemName: "arrow.up.circle.fill")
                    Text("Generate & Push Now")
                        .lineLimit(1)
                }
            }
            .buttonStyle(.borderedProminent)
            .tint(state.currentTheme.actionTint)
            .controlSize(.regular)
        }
        .fixedSize()
    }

    private func circadianStageBadge(time: String, label: String, icon: String, active: Bool) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 3) {
                Image(systemName: icon)
                    .font(.cadenceSystem(size: 8))
                Text(ClockFormat.convertTimes(in: time))
                    .font(.cadenceSystem(size: 8, weight: .medium, design: .monospaced))
                    .lineLimit(1)
                    .minimumScaleFactor(0.75)
            }
            .foregroundColor(active ? state.currentTheme.actionTint : .secondary)

            Text(label)
                .font(.cadenceSystem(size: 9.5, weight: active ? .bold : .medium))
                .foregroundColor(active ? .primary : .secondary)
                .lineLimit(1)
        }
        .padding(max(6, spacing.compactCardPadding - 2))
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            state.currentTheme.shape(for: .nested)
                .fill(active ? state.currentTheme.actionTint.opacity(0.16) : state.currentTheme.insetFill)
        )
        .overlay(
            state.currentTheme.shape(for: .nested)
                .stroke(active ? state.currentTheme.actionTint.opacity(0.45) : state.currentTheme.hairline, lineWidth: 1)
        )
    }

    private func resolvedCircadianWindows() -> (String, String, String, String, String, Int) {
        let hour = Calendar.current.component(.hour, from: Date())
        var wakeH = 6
        if let wakeStr = state.readinessWakeTime {
            let parts = wakeStr.split(separator: ":")
            if let first = parts.first, let h = Int(first) {
                wakeH = max(4, min(12, h))
            }
        }

        let mStart = wakeH
        let peakStart = min(18, wakeH + 2)
        let aftStart = min(18, wakeH + 5)
        let eveStart = 18
        let nightStart = 23

        let t0 = String(format: "%02d:00 - %02d:00", mStart, peakStart)
        let t1 = String(format: "%02d:00 - %02d:00", peakStart, aftStart)
        let t2 = String(format: "%02d:00 - %02d:00", aftStart, eveStart)
        let t3 = String(format: "%02d:00 - %02d:00", eveStart, nightStart)
        let t4 = String(format: "%02d:00 - %02d:00", nightStart, mStart)

        let activeIdx: Int
        if hour >= mStart && hour < peakStart { activeIdx = 0 }
        else if hour >= peakStart && hour < aftStart { activeIdx = 1 }
        else if hour >= aftStart && hour < eveStart { activeIdx = 2 }
        else if hour >= eveStart && hour < nightStart { activeIdx = 3 }
        else { activeIdx = 4 }

        return (t0, t1, t2, t3, t4, activeIdx)
    }

    private func currentCircadianPhaseLabel() -> String {
        switch resolvedCircadianWindows().5 {
        case 0: return "Morning Ignition (Uplifting & Bright)"
        case 1: return "Deep Flow State (Focus & Propulsion)"
        case 2: return "Afternoon Momentum (Driving Groove)"
        case 3: return "Evening Wind-Down (Warm & Cozy)"
        default: return "Nocturnal Ambient (Subtle & Atmospheric)"
        }
    }
}
