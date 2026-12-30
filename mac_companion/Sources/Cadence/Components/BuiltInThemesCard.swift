import SwiftUI
import AppKit

public struct BuiltInThemesCard: View {
    @ObservedObject var state: AppStateManager
    public var onApply: (ThemePalette) -> Void
    public var onCustomize: (ThemePalette) -> Void

    public init(
        state: AppStateManager,
        onApply: @escaping (ThemePalette) -> Void,
        onCustomize: @escaping (ThemePalette) -> Void
    ) {
        self.state = state
        self.onApply = onApply
        self.onCustomize = onCustomize
    }

    public var body: some View {
        SettingsBubbleCard(
            title: "Built-in Studio Palettes",
            subtitle: "Curated harmonic color palettes designed for low-distraction audio workstations.",
            icon: "paintpalette.fill",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(spacing: 8) {
                ForEach(ThemePalette.allBuiltInPresets) { preset in
                    let isCurrent = (state.currentTheme.id == preset.id)
                    HStack(spacing: 12) {
                        Circle()
                            .fill(preset.primaryAccent)
                            .frame(width: 12, height: 12)

                        Circle()
                            .fill(preset.secondaryAccent)
                            .frame(width: 12, height: 12)

                        VStack(alignment: .leading, spacing: 2) {
                            Text(preset.displayName)
                                .font(.cadenceSystem(size: 12, weight: isCurrent ? .bold : .semibold))
                                .foregroundColor(.primary)
                            Text(preset.subtitle)
                                .font(.cadenceSystem(size: 10))
                                .foregroundColor(.cadenceSecondaryText)
                        }

                        Spacer()

                        if isCurrent {
                            HStack(spacing: 4) {
                                Image(systemName: "checkmark")
                                Text("Active")
                            }
                            .font(.cadenceSystem(size: 10, weight: .bold))
                            .foregroundColor(preset.actionTint)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3.5)
                            .background(preset.actionTint.opacity(0.16))
                            .themePill()
                        } else {
                            Button("Apply") {
                                onApply(preset)
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                        }

                        Button(action: {
                            onCustomize(preset)
                        }) {
                            HStack(spacing: 3) {
                                Image(systemName: "doc.on.doc")
                                Text("Customize")
                            }
                            .font(.cadenceSystem(size: 10, weight: .medium))
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 8)
                    .contentShape(Rectangle())
                    .onTapGesture {
                        if !isCurrent {
                            onApply(preset)
                        }
                    }
                    .background(
                        ZStack {
                            RoundedRectangle(cornerRadius: state.currentTheme.radius(for: .nested), style: .continuous)
                                .fill(Color.cadenceInsetWell(darkAlpha: 0.26))
                            RoundedRectangle(cornerRadius: state.currentTheme.radius(for: .nested), style: .continuous)
                                .fill(isCurrent ? state.currentTheme.actionTint.opacity(0.08) : state.currentTheme.wellWashColor)
                            RoundedRectangle(cornerRadius: state.currentTheme.radius(for: .nested), style: .continuous)
                                .strokeBorder(isCurrent ? state.currentTheme.actionTint.opacity(0.35) : state.currentTheme.hairline, lineWidth: 1)
                        }
                    )
                }
            }
        }
    }
}
