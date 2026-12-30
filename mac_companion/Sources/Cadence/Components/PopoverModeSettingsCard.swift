import SwiftUI

/// Mode selector card shown in LayoutCustomizeView to toggle between Compact and Full popover layouts.
struct PopoverModeSettingsCard: View {
    @ObservedObject var config: AppLayoutConfig
    @ObservedObject private var themeManager = ThemeManager.shared

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Image(systemName: config.displayMode.iconName)
                    .font(.system(size: 12))
                    .foregroundColor(themeManager.activePalette.actionTint)
                Text("Menu Bar Layout Mode:")
                    .font(.system(size: 12, weight: .bold))
                Spacer()
            }

            Picker("", selection: Binding(
                get: { config.displayMode },
                set: { config.setDisplayMode($0) }
            )) {
                ForEach(PopoverDisplayMode.allCases) { mode in
                    Label(mode.displayName, systemImage: mode.iconName).tag(mode)
                }
            }
            .pickerStyle(.segmented)

            Text(config.displayMode.subtitle)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)

            if config.displayMode == .compact {
                Text("Section order, visibility, and Studio cards configured below apply in Full mode and stay saved.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(12)
        .background(themeManager.activePalette.cardSurface.opacity(0.5))
        .cornerRadius(8)
    }
}
