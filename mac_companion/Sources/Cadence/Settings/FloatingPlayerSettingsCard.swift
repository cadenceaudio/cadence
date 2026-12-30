import SwiftUI

/// Settings card for the optional Floating Mini Player & Unrated Track Nudge (off by default).
struct FloatingPlayerSettingsCard: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var settings = FloatingPlayerSettings.shared

    private let labelWidth: CGFloat = 148

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("Floating Mini Player & Rating Nudge:")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Spacer()
                HelpSheetButton(state: state, topic: .floatingPlayer)
            }

            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                settingRow("Mode:", help: settings.mode.subtitle) {
                    Picker("", selection: $settings.mode) {
                        ForEach(FloatingPlayerMode.allCases) { mode in
                            Label(mode.displayName, systemImage: mode.iconName).tag(mode)
                        }
                    }
                    .labelsHidden()
                    .pickerStyle(.menu)
                    .fixedSize(horizontal: true, vertical: false)
                }

                if settings.mode == .alwaysFloating {
                    settingRow(
                        "Auto-Shrink:",
                        help: "Shrinks the floating pill to just album art and track title at rest, expanding smoothly on hover or click."
                    ) {
                        Toggle("Shrink to Art & Title when not hovered", isOn: $settings.autoShrink)
                            .font(.caption)
                    }

                    settingRow(
                        "Visual Nudge:",
                        help: "Subtly pulses the floating pill when a track played 30s+ finishes without a rating. Clears on hover, click, or rating."
                    ) {
                        Toggle("Pulse subtly when last track is unrated", isOn: $settings.unratedVisualNudge)
                            .font(.caption)
                    }

                    settingRow(
                        "Position:",
                        help: "Drag anywhere on the floating pill to move it, or quick-snap it to any screen corner."
                    ) {
                        Menu {
                            ForEach(FloatingPlayerCorner.allCases) { corner in
                                Button(action: { FloatingNowPlayingWindowController.shared.snapToCorner(corner) }) {
                                    Label(corner.displayName, systemImage: corner.iconName)
                                }
                            }
                        } label: {
                            Label("Snap to Corner", systemImage: "viewfinder")
                                .font(.caption)
                        }
                        .menuStyle(.borderedButton)
                        .fixedSize(horizontal: true, vertical: false)
                    }

                    settingRow(
                        "Idle Visibility:",
                        help: "Hides the floating pill automatically when nothing is playing and reappears when playback resumes."
                    ) {
                        Toggle("Auto-hide when nothing is playing", isOn: $settings.autoHideWhenIdle)
                            .font(.caption)
                    }

                    settingRow(
                        "Spaces:",
                        help: "Keep the floating mini player visible across all macOS Desktops and Spaces."
                    ) {
                        Toggle("Show across all Desktops & Spaces", isOn: $settings.showOnAllSpaces)
                            .font(.caption)
                    }
                } else if settings.mode == .unratedNudge {
                    GridRow {
                        Color.clear.frame(width: labelWidth, height: 0)
                        helpText("Non-activating: clicking a star never steals focus. Skips under 30s are ignored, and the pill auto-dismisses after 10s (pauses on hover). Toggle quickly with ⇧⌘M or the Menu Bar ⋯ menu.")
                    }
                }
            }
        }
        .padding(14)
        .themeCard(theme: state.currentTheme)
    }

    private func rowLabel(_ title: String) -> some View {
        Text(title)
            .font(.caption)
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

    @ViewBuilder
    private func settingRow<Control: View>(_ title: String, help: String, @ViewBuilder control: () -> Control) -> some View {
        GridRow {
            rowLabel(title)
            control().gridColumnAlignment(.leading)
        }
        GridRow {
            Color.clear.frame(width: labelWidth, height: 0)
            helpText(help)
        }
    }
}
