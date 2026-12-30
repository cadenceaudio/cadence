import SwiftUI

/// Flow settings rows (duration, model, curation mode, lifecycle, sonic bridges, cleanup).
/// One Grid keeps every label, control and help text on shared left edges.
struct DailyCadenceScheduleSettingsView: View {
    @ObservedObject var state: AppStateManager
    @Binding var dailyPulseDuration: Int
    @Binding var dailyPulseModel: String
    @Binding var dailyPulseCurationMode: CurationMode
    @Binding var cadenceLifecycleModel: String
    @Binding var dailyPulseWindow: String
    @Binding var showCleanDailyConfirm: Bool
    let isCleaningDailyPlaylists: Bool
    let cleanDailyPlaylistsMessage: String
    let onCleanDailyPlaylists: (_ keepCurrent: Bool) -> Void

    @AppStorage("CadenceDailyDualShootout") private var dualManualShootout = false

    private let labelWidth: CGFloat = 140
    private let controlWidth: CGFloat = 295

    var body: some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
            durationRow
            modelRow
            dualManualRow
            curationModeRow
            dailyMethodRow
            lifecycleRow
            bridgesRow
            bridgeMethodRow
            cohesionRow
            tempoRow
            cleanupRow
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    // MARK: - Row building blocks

    private func rowLabel(_ title: String) -> some View {
        Text(title)
            .lineLimit(1)
            .frame(width: labelWidth, alignment: .leading)
    }

    private func helpText(_ text: String) -> some View {
        Text(text)
            .font(.caption2)
            .foregroundColor(.cadenceSecondaryText)
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    /// Control on one grid row, its help text directly underneath in the same column.
    @ViewBuilder
    private func settingRow<Control: View>(
        _ title: String,
        help: String,
        @ViewBuilder control: () -> Control
    ) -> some View {
        GridRow {
            rowLabel(title)
            control()
                .gridColumnAlignment(.leading)
        }
        GridRow {
            Color.clear.frame(width: labelWidth, height: 0)
            helpText(help)
        }
    }

    // MARK: - Rows

    private var durationRow: some View {
        GridRow {
            rowLabel("Target Duration:")
            HStack(spacing: 10) {
                Text("15m")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize()
                Slider(
                    value: Binding(
                        get: { Double(max(15, min(480, dailyPulseDuration))) },
                        set: { dailyPulseDuration = state.snapSliderDuration($0) }
                    ),
                    in: 15...480
                )
                .tint(.orange)
                Text("8h")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize()
                durationMenu
            }
        }
    }

    private var durationMenu: some View {
        Menu {
            ForEach([15, 30, 45, 60, 75, 90, 120, 180, 240, 300, 360, 420, 480], id: \.self) { mins in
                Button(action: { dailyPulseDuration = mins }) {
                    HStack {
                        Text("\(state.formatDurationLabel(mins)) (\(mins) mins)")
                        if dailyPulseDuration == mins {
                            Image(systemName: "checkmark")
                        }
                    }
                }
            }
        } label: {
            Text("\(state.formatDurationLabel(dailyPulseDuration)) (\(dailyPulseDuration) mins)")
                .font(.cadenceSystem(size: 11.5, weight: .bold, design: .monospaced))
                .lineLimit(1)
                .fixedSize()
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(RoundedRectangle(cornerRadius: 6).fill(Color.orange.opacity(0.15)))
                .foregroundColor(.orange)
        }
        .menuStyle(.borderlessButton)
        .menuIndicator(.hidden)
        .fixedSize()
    }

    private var modelRow: some View {
        settingRow(
            "Auto-Curator Model:",
            help: "Model used for scheduled auto-curation (always single-model). Changes save immediately. The list comes from the providers you have keys for. gemini-3.5-flash is recommended for long mixes; models marked as returning few tracks can leave long mixes padded."
        ) {
            DailyPulseModelPicker(selection: $dailyPulseModel, width: controlWidth)
                .onChange(of: dailyPulseModel) { newModel in
                    state.setDailyPulseModel(newModel)
                }
        }
    }

    private var dualManualRow: some View {
        settingRow(
            "Manual Runs:",
            help: "Off (default): Generate & Push Now curates with one model and pushes one playlist. On: both models curate and stage for your review. Applies immediately."
        ) {
            Toggle("Dual A/B Shootout", isOn: $dualManualShootout)
                .toggleStyle(.switch)
                .disabled(!state.hasDualLLMCapability)
        }
    }

    private var curationModeRow: some View {
        settingRow("Curation Mode:", help: dailyPulseCurationMode.shortSubtitle) {
            Picker("", selection: $dailyPulseCurationMode) {
                ForEach(CurationMode.allCases) { mode in
                    Text(mode.displayName).tag(mode)
                }
            }
            .labelsHidden()
            .pickerStyle(.segmented)
            .frame(width: controlWidth, alignment: .leading)
        }
    }

    private var lifecycleHelpText: String {
        switch cadenceLifecycleModel.lowercased() {
        case "rolling":
            return "Creates one [Continuum] - Daily playlist per weekday and keeps the most recent days."
        case "evergreen_shifts":
            return "Maintains 3 shift playlists in-place ([Continuum] - Flow · Morning, · Afternoon, · Evening)."
        default:
            return "Mutates single [Continuum] - Flow playlist in-place. Pinned shortcuts never break."
        }
    }

    private var lifecycleRow: some View {
        settingRow(
            "Playlist Lifecycle:",
            help: lifecycleHelpText
        ) {
            HStack(spacing: 12) {
                Picker("", selection: $cadenceLifecycleModel) {
                    Text("Single Evergreen ([Continuum] - Flow)").tag("evergreen")
                    Text("Evergreen Shifts (Continuous · Morning…)").tag("evergreen_shifts")
                    Text("Rolling Daily ([Continuum] - Daily • Monday...)").tag("rolling")
                }
                .labelsHidden()
                .pickerStyle(.menu)
                .frame(width: controlWidth, alignment: .leading)
                .onChange(of: cadenceLifecycleModel) { newModel in
                    state.setCadenceLifecycleModel(newModel)
                }
                if cadenceLifecycleModel == "rolling" {
                    HStack(spacing: 4) {
                        Text("Keep:")
                        TextField("7", text: $dailyPulseWindow)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                            .frame(width: 44)
                        Text("days")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                    }
                    .fixedSize()
                }
            }
        }
    }

    private var bridgesRow: some View {
        settingRow(
            "Sonic Bridges:",
            help: "Acoustic harmonic bridging for scheduled Flow. Seamless 5-tier fallback cascade if AudioMuse-AI is unavailable."
        ) {
            Picker("", selection: Binding(
                get: { state.dailyPulseBridgeMode },
                set: { state.setDailyPulseBridgeMode($0) }
            )) {
                Text("Off").tag("off")
                Text("Subtle (Max 2)").tag("subtle")
                Text("Balanced (Max 3)").tag("balanced")
                Text("Expressive (Max 6)").tag("expressive")
                Text("Flow Reorder + Bridge").tag("acoustic_flow")
            }
            .labelsHidden()
            .pickerStyle(.menu)
            .frame(width: controlWidth, alignment: .leading)
            SonicBridgesToggle()
        }
    }

    private var bridgeMethodRow: some View {
        settingRow("Bridge Method:", help: SonicBridgeMethodPicker.explanation) {
            SonicBridgeMethodPicker(key: "DAILY_PULSE_BRIDGE_METHOD", width: controlWidth)
        }
    }

    private var dailyMethodRow: some View {
        settingRow("Daily Method:", help: CurationMethodPicker.Domain.daily.explanation) {
            HStack(spacing: 6) {
                CurationMethodPicker(domain: .daily, width: controlWidth)
                CurationMethodInfoButton(domain: .daily, state: state)
            }
        }
    }

    private var cohesionRow: some View {
        settingRow("Cohesion:", help: CohesionPicker.explanation + "\n\n" + SonicMapToggle.explanation) {
            HStack(spacing: 12) {
                CohesionPicker(width: controlWidth)
                SonicMapToggle()
            }
        }
    }

    private var tempoRow: some View {
        settingRow("Tempo & Key:", help: TempoAlignmentPicker.explanation) {
            HStack(spacing: 8) {
                TempoAlignmentPicker(width: 145)
                BpmTargetPresetPicker(width: 185)
            }
        }
    }

    private var cleanupRow: some View {
        settingRow(
            "",
            help: cleanDailyPlaylistsMessage.isEmpty
                ? "Optional: When switching between Evergreen and Rolling Daily, use this to remove leftover daily playlists from your server."
                : cleanDailyPlaylistsMessage
        ) {
            cleanupButton
        }
    }

    private var cleanupButton: some View {
        Button(action: { showCleanDailyConfirm = true }) {
            HStack(spacing: 5) {
                if isCleaningDailyPlaylists {
                    ProgressView().controlSize(.small)
                } else {
                    Image(systemName: "sparkles")
                }
                Text(isCleaningDailyPlaylists ? "Cleaning..." : "Clean Old Daily Playlists...")
                    .lineLimit(1)
            }
            .font(.caption)
        }
        .buttonStyle(.bordered)
        .controlSize(.small)
        .fixedSize()
        .disabled(isCleaningDailyPlaylists)
        .alert("Clean Old Daily Playlists?", isPresented: $showCleanDailyConfirm) {
            Button("Clean All Daily Playlists", role: .destructive) {
                onCleanDailyPlaylists(false)
            }
            Button("Keep Active & Clean Older") {
                onCleanDailyPlaylists(true)
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("When switching between Single Evergreen ([Continuum] - Flow), Evergreen Shifts ([Continuum] - Flow · Morning / · Afternoon / · Evening), and Rolling Daily ([Continuum] - Daily • Monday...), older daily playlists from the previous mode may remain on your server.\n\nCustom AI ([Continuum AI]) and Workout ([Continuum Fit]) playlists are never touched.")
        }
    }
}
