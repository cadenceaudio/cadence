import SwiftUI

/// Interactive AI DJ prompt, duration popover, inline pipeline controls, and Curate / Shootout actions.
/// Extracted from `AIDjShootoutLabTab` to reduce vertical sprawl and adopt shared `StudioSpacing`.
struct AIDjCurationControlsCard: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var experienceStore = AppExperienceModeStore.shared
    @Binding var promptText: String
    @Binding var durationMinutes: Int
    @Binding var selectedArchetypeId: String?

    @Environment(\.cadenceStudioSpacing) private var spacing
    @State private var selectedCurationMode: CurationMode = .balanced
    @State private var includeWarmup: Bool = true
    @State private var showDurationPopover: Bool = false
    @State private var showSoundTempoPopover: Bool = false

    private let durationPresets: [Int] = [30, 60, 90, 120, 180, 360]

    var body: some View {
        VStack(alignment: .leading, spacing: spacing.innerSpacing) {
            headerRow
            promptAndActionsBand
            Divider().opacity(0.45)
            consolidatedControlsBar
        }
        .padding(spacing.cardPadding)
        .themeCard(theme: state.currentTheme)
    }

    private var headerRow: some View {
        HStack(spacing: 8) {
            Image(systemName: "sparkles")
                .font(.cadenceSystem(size: 13, weight: .bold))
                .foregroundColor(state.currentTheme.actionTint)
            Text(experienceStore.isAdvanced ? "AI DJ CURATION STUDIO & DUAL SHOOTOUT LAB" : "AI DJ CURATION STUDIO")
                .font(.cadenceSystem(size: 11, weight: .bold))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
            Spacer()
            if state.isGenerating {
                HStack(spacing: 5) {
                    ProgressView().controlSize(.mini)
                    Text("Curating Session...")
                        .font(.cadenceSystem(size: 10, weight: .semibold))
                        .foregroundColor(state.currentTheme.actionTint)
                }
            }
        }
    }

    private var promptAndActionsBand: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 10) {
                promptField
                curateButtons
            }
            VStack(alignment: .leading, spacing: 8) {
                promptField
                HStack {
                    Spacer()
                    curateButtons
                }
            }
        }
    }

    private var promptField: some View {
        HStack(spacing: 8) {
            Image(systemName: "quote.bubble.fill")
                .font(.cadenceSystem(size: 12))
                .foregroundColor(.cadenceSecondaryText)
            TextField(
                "Describe your vibe, workout phase, or music intent (e.g. 'Heavy deadlifts & industrial synthwave')...",
                text: $promptText
            )
            .textFieldStyle(.plain)
            .font(.cadenceSystem(size: 12.5))
            if !promptText.isEmpty {
                Button(action: { promptText = "" }) {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundColor(.cadenceSecondaryText)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 8)
        .frame(minWidth: 260, maxWidth: .infinity, alignment: .leading)
        .background(state.currentTheme.shape(for: .nested).fill(state.currentTheme.insetFill))
        .overlay(state.currentTheme.shape(for: .nested).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
    }

    private var consolidatedControlsBar: some View {
        let bridgeControls = SonicBridgeModeControls(state: state)
        return FlowLayout(horizontalSpacing: 10, verticalSpacing: 6, rowAlignment: .center) {
            durationPopoverButton

            Toggle("Warm-up", isOn: $includeWarmup)
                .font(.cadenceSystem(size: 11))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .fixedSize()
                .help("Include Warm-up Phase")

            if experienceStore.isAdvanced {
                bridgeControls.bridgesControl
                bridgeControls.bridgeMethodControl
                bridgeControls.curationMethodControl
            } else {
                soundAndTempoPopoverButton(bridgeControls: bridgeControls)
            }

            Picker("", selection: $selectedCurationMode) {
                ForEach(CurationMode.allCases) { mode in
                    Text(mode.displayName).tag(mode)
                }
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .fixedSize()
        }
        .controlSize(.small)
    }

    private func soundAndTempoPopoverButton(bridgeControls: SonicBridgeModeControls) -> some View {
        Button(action: { showSoundTempoPopover.toggle() }) {
            HStack(spacing: 5) {
                Image(systemName: "waveform.path")
                    .font(.cadenceSystem(size: 10.5))
                    .foregroundColor(state.currentTheme.actionTint)
                Text("Sound & Tempo")
                    .font(.cadenceSystem(size: 11, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)
            }
        }
        .buttonStyle(.bordered)
        .tint(state.currentTheme.buttonBorderTint)
        .controlSize(.small)
        .fixedSize()
        .help("Configure Sonic Bridges, Bridge Method, and Curation Method")
        .popover(isPresented: $showSoundTempoPopover, arrowEdge: .bottom) {
            VStack(alignment: .leading, spacing: 10) {
                Text("Sound & Tempo Tuning")
                    .font(.cadenceSystem(size: 11.5, weight: .semibold))
                bridgeControls.bridgesControl
                bridgeControls.bridgeMethodControl
                bridgeControls.curationMethodControl
            }
            .padding(12)
            .frame(minWidth: 260)
        }
    }

    private var durationPopoverButton: some View {
        Button(action: { showDurationPopover.toggle() }) {
            HStack(spacing: 5) {
                Image(systemName: "clock")
                    .font(.cadenceSystem(size: 10.5))
                    .foregroundColor(state.currentTheme.actionTint)
                Text("Duration:")
                    .font(.cadenceSystem(size: 11, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)
                Text("\(durationMinutes)m")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(state.currentTheme.actionTint)
            }
        }
        .buttonStyle(.bordered)
        .tint(state.currentTheme.buttonBorderTint)
        .controlSize(.small)
        .fixedSize()
        .help("Adjust Target Duration (\(durationMinutes) min)")
        .popover(isPresented: $showDurationPopover, arrowEdge: .bottom) {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text("Target Duration:")
                        .font(.cadenceSystem(size: 11.5, weight: .semibold))
                    Spacer()
                    Text("\(durationMinutes) min")
                        .font(.cadenceSystem(size: 12, weight: .bold))
                        .foregroundColor(state.currentTheme.actionTint)
                }

                Slider(
                    value: Binding(
                        get: { Double(durationMinutes) },
                        set: { durationMinutes = Int(round($0 / 5.0) * 5.0) }
                    ),
                    in: 15...360
                )
                .tint(state.currentTheme.actionTint)

                HStack(spacing: 6) {
                    ForEach(durationPresets, id: \.self) { preset in
                        Button(action: { durationMinutes = preset }) {
                            Text("\(preset)m")
                                .font(.cadenceSystem(size: 10.5, weight: durationMinutes == preset ? .bold : .medium))
                                .lineLimit(1)
                                .fixedSize()
                                .padding(.horizontal, 7)
                                .padding(.vertical, 4)
                                .background(durationMinutes == preset ? state.currentTheme.actionTint.opacity(0.2) : Color.primary.opacity(0.06))
                                .foregroundColor(durationMinutes == preset ? state.currentTheme.actionTint : .secondary)
                                .cornerRadius(5)
                        }
                        .buttonStyle(.plain)
                    }
                }
            }
            .padding(12)
            .frame(minWidth: 340)
        }
    }

    @ViewBuilder
    private var curateButtons: some View {
        HStack(spacing: 8) {
            if state.hasDualLLMCapability && experienceStore.isAdvanced {
                let isCuratingThisSingle = state.isGenerating && !state.isCuratingDual
                let isCuratingDual = state.isGenerating && state.isCuratingDual

                Button(action: {
                    let prompt = promptText.isEmpty ? (selectedArchetypeId ?? "Dynamic Session") : promptText
                    state.generatePlaylist(
                        prompt: prompt,
                        duration: durationMinutes,
                        preset: selectedArchetypeId,
                        isReroll: false,
                        forceSingle: true
                    ) {
                        PlaylistPreviewWindowController.shared.show(state: state)
                    }
                }) {
                    HStack(spacing: 5) {
                        Image(systemName: "waveform")
                        Text(isCuratingThisSingle ? "Curating (\(state.aiProvider.capitalized))..." : "Curate Single (\(state.aiProvider.capitalized))")
                            .lineLimit(1)
                    }
                }
                .buttonStyle(.bordered)
                .tint(state.currentTheme.buttonBorderTint)
                .controlSize(.regular)
                .disabled(state.isGenerating)

                Button(action: {
                    let prompt = promptText.isEmpty ? (selectedArchetypeId ?? "Dual Shootout Session") : promptText
                    state.generatePlaylist(
                        prompt: prompt,
                        duration: durationMinutes,
                        preset: selectedArchetypeId,
                        isReroll: false,
                        forceDual: true
                    ) {
                        PlaylistPreviewWindowController.shared.show(state: state)
                    }
                }) {
                    HStack(spacing: 6) {
                        Image(systemName: "sparkles")
                        Text(isCuratingDual ? "Curating Both..." : "Dual A/B Shootout")
                            .lineLimit(1)
                    }
                }
                .buttonStyle(.borderedProminent)
                .tint(state.currentTheme.actionTint)
                .controlSize(.regular)
                .disabled(state.isGenerating)
            } else {
                let provName = state.aiProvider.isEmpty ? "AI" : state.aiProvider.capitalized
                Button(action: {
                    let prompt = promptText.isEmpty ? (selectedArchetypeId ?? "Dynamic Session") : promptText
                    state.generatePlaylist(
                        prompt: prompt,
                        duration: durationMinutes,
                        preset: selectedArchetypeId,
                        isReroll: false,
                        forceSingle: true
                    ) {
                        PlaylistPreviewWindowController.shared.show(state: state)
                    }
                }) {
                    HStack(spacing: 6) {
                        Image(systemName: "waveform")
                        Text(state.isGenerating ? "Curating..." : "Curate Mix (\(provName))")
                            .lineLimit(1)
                    }
                }
                .buttonStyle(.borderedProminent)
                .tint(state.currentTheme.actionTint)
                .controlSize(.regular)
                .disabled(state.isGenerating)
            }
        }
        .fixedSize()
    }
}
