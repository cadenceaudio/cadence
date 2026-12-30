import SwiftUI

/// Collapsible top settings card for Fit in the Studio window.
/// Displays sync status and a compact summary bar when collapsed; when expanded, keeps
/// primary controls (Auto-Curate, Time Padding, Fit Method, Genre Steering) visible and tucks
/// secondary options (Curator Model, Sonic Bridges, Cohesion, Genre Toggles) into a Details expansion.
struct CadenceFitSettingsCard: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var jobs = BackgroundJobCenter.shared
    @Environment(\.cadenceStudioSpacing) private var spacing
    @Binding var isSyncingHevy: Bool
    @Binding var syncStatusMessage: String
    @AppStorage("cadence_fit_settings_expanded") private var isExpanded: Bool = false
    @AppStorage("cadence_fit_details_expanded") private var isDetailsExpanded: Bool = false

    private static let bridgeModeHelp = "Fit Sonic Bridge Mode:\n• Subtle (Max 2, Recommended): Bridges up to 2 widest energy gaps while strictly preserving high workout drive and momentum.\n• Off: Strict workout selections only; zero inserted bridge songs.\n• Balanced (Max 3): Up to 3 bilateral harmonic bridges.\n• Expressive (Max 6): Up to 6 bridge tracks across phases.\n• Flow Reorder + Bridge: Acoustically re-sequences workout tracks along the smoothest harmonic momentum path, inserting bridges only where energy gaps remain.\n\nFallback: If AudioMuse-AI is unavailable, seamlessly cascades across Plex Sonic ➔ Navidrome ➔ ListenBrainz / Last.fm ➔ Local DB Acoustic Metadata."

    private static let fitGuideItems: [BridgeSettingsRow.GuideItem] = [
        BridgeSettingsRow.GuideItem(title: "Sonic Bridges", detail: "Sets how many bridge tracks are added to smooth wide gaps (Subtle is recommended to keep workout drive high)."),
        BridgeSettingsRow.GuideItem(title: "Bridge Method", detail: "Picks which source finds them: Automatic, Plex Sonic Analysis, AudioMuse Song Path, or Plex and AudioMuse compared for each gap."),
        BridgeSettingsRow.GuideItem(title: "Cohesion", detail: "Sets how closely neighbouring songs sound alike (Loose gives more surprise)."),
        BridgeSettingsRow.GuideItem(title: "Sonic Map", detail: "Builds playlists from groups of tracks that really sound alike.")
    ]

    private var effectiveSyncing: Bool {
        isSyncingHevy || jobs.isRunning("hevy-sync") || jobs.isRunning("hevy-curate")
    }

    private var statusBadgeView: some View {
        let isConfigured = state.hevyConfigured
        let badgeColor: Color = isConfigured ? .green : .orange
        let badgeText: String = isConfigured ? "Hevy API Connected" : "Local Standalone Cache"

        return HStack(spacing: 4) {
            Circle()
                .fill(badgeColor)
                .frame(width: 6, height: 6)
            Text(badgeText)
                .font(.cadenceSystem(size: 9.5, weight: .semibold))
                .foregroundColor(badgeColor)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
        }
        .padding(.horizontal, 6)
        .padding(.vertical, 2.5)
        .background(badgeColor.opacity(0.12))
        .cornerRadius(4)
    }

    private var modelDisplayName: String {
        let m = state.cadenceFitModel.trimmingCharacters(in: .whitespaces)
        if m == "default" || m.isEmpty { return "Default" }
        if m == "local" { return "Smart Local" }
        return ModelCatalogService.shared.models.first(where: { $0.id == m })?.label ?? m
    }

    private func summaryChip(icon: String, text: String, color: Color = .secondary) -> some View {
        HStack(spacing: 3) {
            Image(systemName: icon)
                .font(.cadenceSystem(size: 7.5))
            Text(text)
                .font(.cadenceSystem(size: 9.5, weight: .medium))
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
        }
        .padding(.horizontal, 6)
        .padding(.vertical, 2.5)
        .background(color.opacity(0.10))
        .foregroundColor(color)
        .cornerRadius(4)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: spacing.innerSpacing) {
            mergedHeaderSection

            if !isExpanded {
                Divider().opacity(0.3)
                summaryChipsRow
            }

            if isExpanded {
                Divider().opacity(0.3)
                primaryControlsSection
                Divider().opacity(0.3)
                CadenceFitGenreSteeringHeaderView(state: state, showToggles: false)
                Divider().opacity(0.3)
                detailsDisclosureSection
            }
        }
        .padding(spacing.cardPadding)
        .themeCard(theme: state.currentTheme)
    }

    private var mergedHeaderSection: some View {
        let summaryText: String = state.lastHevySyncSummary.isEmpty
            ? "Routines synchronized with Continuum AI DJ for exact workout duration matching."
            : state.lastHevySyncSummary

        return ViewThatFits(in: .horizontal) {
            HStack(alignment: .center, spacing: 12) {
                headerTitleBlock(summaryText: summaryText)
                Spacer(minLength: 8)
                headerActionsBlock
            }
            VStack(alignment: .leading, spacing: 8) {
                headerTitleBlock(summaryText: summaryText)
                HStack {
                    Spacer()
                    headerActionsBlock
                }
            }
        }
    }

    private func headerTitleBlock(summaryText: String) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            HStack(spacing: 8) {
                Image(systemName: "dumbbell.fill")
                    .font(.cadenceSystem(size: 13, weight: .bold))
                    .foregroundColor(state.currentTheme.actionTint)
                Text("CONTINUUM FIT — WORKOUT & RECOVERY SYNC")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
            }
            Text(summaryText)
                .font(.cadenceCaption)
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(2)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var headerActionsBlock: some View {
        HStack(spacing: 8) {
            statusBadgeView

            Button(action: {
                isSyncingHevy = true
                state.forceSyncRoutines { success in
                    isSyncingHevy = false
                    syncStatusMessage = success ? "Hevy sync complete" : "Sync completed with cached routines"
                }
            }) {
                HStack(spacing: 5) {
                    if effectiveSyncing {
                        ProgressView().controlSize(.mini)
                        Text("Syncing...")
                    } else {
                        Image(systemName: "arrow.clockwise")
                        Text("Force Sync Hevy API")
                    }
                }
                .lineLimit(1)
            }
            .buttonStyle(.bordered)
            .tint(state.currentTheme.buttonBorderTint)
            .controlSize(.small)
            .disabled(effectiveSyncing)

            settingsToggleButton
        }
        .fixedSize()
    }

    private var settingsToggleButton: some View {
        Button(action: {
            withAnimation(.easeInOut(duration: 0.2)) {
                isExpanded.toggle()
            }
        }) {
            HStack(spacing: 4) {
                Image(systemName: isExpanded ? "chevron.up" : "chevron.down")
                    .font(.cadenceSystem(size: 8, weight: .bold))
                Text(isExpanded ? "Hide Settings" : "Fit Settings")
                    .font(.cadenceSystem(size: 10.5, weight: .medium))
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }
        }
        .buttonStyle(.bordered)
        .tint(state.currentTheme.buttonBorderTint)
        .controlSize(.small)
    }

    private var summaryChipsRow: some View {
        FlowLayout(horizontalSpacing: 6, verticalSpacing: 6) {
            summaryChip(
                icon: "sparkles",
                text: state.hevyAutoCurateEnabled ? "Auto-Curate On" : "Auto-Curate Off",
                color: state.hevyAutoCurateEnabled ? state.currentTheme.actionTint : .secondary
            )
            summaryChip(
                icon: "clock.arrow.circlepath",
                text: "+\(state.hevyDurationPaddingPct)% Pad",
                color: .primary
            )
            summaryChip(
                icon: "cpu",
                text: "Model: \(modelDisplayName)",
                color: .primary
            )
            summaryChip(
                icon: "waveform.path",
                text: "Bridges: \(state.cadenceFitBridgeMode.capitalized)",
                color: .secondary
            )
            summaryChip(
                icon: "music.note.list",
                text: "\(state.fitGenreState.selectedGlobalGenres.count) Genres",
                color: .secondary
            )
        }
    }

    private var primaryControlsSection: some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .center, spacing: 16) {
                autoCurateToggle
                Spacer(minLength: 8)
                fitMethodControl
                HevyPaddingPicker(state: state)
            }
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 16) {
                    autoCurateToggle
                    Spacer(minLength: 8)
                    HevyPaddingPicker(state: state)
                }
                fitMethodControl
            }
        }
    }

    private var autoCurateToggle: some View {
        Toggle(isOn: Binding(
            get: { state.hevyAutoCurateEnabled },
            set: { state.setHevyAutoCurateEnabled($0) }
        )) {
            HStack(spacing: 4) {
                Image(systemName: "sparkles")
                    .foregroundColor(state.currentTheme.actionTint)
                Text("Auto-Curate on Routine Creation / Update")
                    .font(.cadenceSystem(size: 11, weight: .medium))
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }
        }
        .toggleStyle(.switch)
        .controlSize(.small)
        .fixedSize()
    }

    private var fitMethodControl: some View {
        HStack(spacing: 6) {
            Text("Fit Method:")
                .font(.cadenceSystem(size: 11, weight: .medium))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
            CurationMethodPicker(domain: .fit, width: 215)
                .controlSize(.small)
            CurationMethodInfoButton(domain: .fit, state: state)
        }
        .fixedSize()
    }

    private var detailsDisclosureSection: some View {
        VStack(alignment: .leading, spacing: 10) {
            Button(action: {
                withAnimation(.easeInOut(duration: 0.18)) {
                    isDetailsExpanded.toggle()
                }
            }) {
                HStack(spacing: 6) {
                    Image(systemName: isDetailsExpanded ? "chevron.down" : "chevron.right")
                        .font(.cadenceSystem(size: 9, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)
                        .frame(width: 10)
                    Text("Details")
                        .font(.cadenceSystem(size: 11, weight: .semibold))
                        .foregroundColor(.primary)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                    if !isDetailsExpanded {
                        Text("Model, Push Target, Sonic Bridges, Cohesion & Genre Options")
                            .font(.cadenceSystem(size: 10.5))
                            .foregroundColor(.cadenceSecondaryText)
                            .lineLimit(1)
                    }
                    Spacer()
                }
                .frame(minHeight: 24)
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help(isDetailsExpanded
                ? "Hide curator model, sonic bridges, cohesion, and genre behavior options"
                : "Show curator model, sonic bridges, cohesion, and genre behavior options")

            if isDetailsExpanded {
                VStack(alignment: .leading, spacing: 12) {
                    CadenceFitModelPicker(state: state, width: 225)
                    CadenceFitTargetPicker(state: state, width: 225, showInlineLabel: true)
                        .controlSize(.small)

                    BridgeSettingsRow(
                        mode: Binding(get: { state.cadenceFitBridgeMode }, set: { state.setCadenceFitBridgeMode($0) }),
                        methodKey: "CADENCE_FIT_BRIDGE_METHOD",
                        modeHelp: Self.bridgeModeHelp,
                        state: state,
                        guideItems: Self.fitGuideItems
                    )
                    .controlSize(.small)

                    CadenceFitGenreTogglesView(state: state)
                }
                .recessedBubbleWell(theme: state.currentTheme)
            }
        }
    }
}
