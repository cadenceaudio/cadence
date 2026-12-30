import SwiftUI

/// Compact Settings card consolidating Font Scaling, Text Weight, and Clock Formatting.
public struct ThemeTypographyScaleCard: View {
    @ObservedObject var state: AppStateManager

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        SettingsBubbleCard(
            title: "Typography & Display Format",
            subtitle: "Adjust font scaling, text weight damping, and clock formatting.",
            icon: "textformat.size",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 10) {
                Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 14, verticalSpacing: 8) {
                    GridRow {
                        Text("Scale:")
                            .font(.cadenceSystem(size: 11.5, weight: .medium))
                            .frame(width: 60, alignment: .leading)

                        HStack(spacing: 10) {
                            Picker("Scale", selection: Binding(
                                get: { state.textScale },
                                set: { newScale in
                                    withAnimation(.easeInOut(duration: 0.15)) {
                                        state.setTextScale(newScale)
                                    }
                                }
                            )) {
                                ForEach(AppTextScale.allCases) { scale in
                                    Text(scale.shortLabel).tag(scale)
                                }
                            }
                            .labelsHidden()
                            .pickerStyle(.segmented)
                            .frame(maxWidth: 300)

                            Text("Sample: 124 BPM")
                                .font(.cadenceCaption2)
                                .fontWeight(.semibold)
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2.5)
                                .background(state.currentTheme.actionTint.opacity(0.14))
                                .foregroundColor(state.currentTheme.actionTint)
                                .cornerRadius(4)
                        }
                    }

                    GridRow {
                        Text("Weight:")
                            .font(.cadenceSystem(size: 11.5, weight: .medium))
                            .frame(width: 60, alignment: .leading)

                        HStack(spacing: 16) {
                            Picker("Weight", selection: $state.textWeight) {
                                ForEach(AppTextWeight.allCases) { weight in
                                    Text(weight.displayName).tag(weight)
                                }
                            }
                            .labelsHidden()
                            .pickerStyle(.segmented)
                            .frame(maxWidth: 160)

                            Text("Clock:")
                                .font(.cadenceSystem(size: 11.5, weight: .medium))

                            Picker("Clock", selection: Binding(
                                get: { ClockFormat.use24h },
                                set: { newValue in
                                    ClockFormat.use24h = newValue
                                    state.objectWillChange.send()
                                }
                            )) {
                                Text("12-hour").tag(false)
                                Text("24-hour").tag(true)
                            }
                            .labelsHidden()
                            .pickerStyle(.segmented)
                            .frame(maxWidth: 160)
                        }
                    }

                    GridRow {
                        Text("Density:")
                            .font(.cadenceSystem(size: 11.5, weight: .medium))
                            .frame(width: 60, alignment: .leading)

                        VStack(alignment: .leading, spacing: 3) {
                            Picker("Density", selection: Binding(
                                get: { state.interfaceDensity },
                                set: { newDensity in
                                    withAnimation(.easeInOut(duration: 0.15)) {
                                        state.setInterfaceDensity(newDensity)
                                    }
                                }
                            )) {
                                ForEach(AppInterfaceDensity.allCases) { density in
                                    Text(density.displayName).tag(density)
                                }
                            }
                            .labelsHidden()
                            .pickerStyle(.segmented)
                            .frame(maxWidth: 210)

                            Text("Comfortable keeps extra breathing room; Compact tightens padding across all Studio tabs.")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }

                    GridRow {
                        Text("Art Tint:")
                            .font(.cadenceSystem(size: 11.5, weight: .medium))
                            .frame(width: 60, alignment: .leading)

                        VStack(alignment: .leading, spacing: 3) {
                            Picker("Art Tint", selection: $state.artTintLevel) {
                                ForEach(AppArtTintLevel.allCases) { level in
                                    Text(level.displayName).tag(level)
                                }
                            }
                            .labelsHidden()
                            .pickerStyle(.segmented)
                            .frame(maxWidth: 210)
                            .disabled(state.currentTheme.isMonochrome)

                            Text(state.currentTheme.isMonochrome
                                 ? "Disabled while a Monochrome theme is active."
                                 : "Subtly tints Picks, Preview, and Inspector headers from cover art.")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }

                if state.textScale == .extraLarge && state.popoverWidth < 410 {
                    HStack(spacing: 8) {
                        Image(systemName: "arrow.left.and.right.circle.fill")
                            .foregroundColor(state.currentTheme.actionTint)
                            .font(.system(size: 12))
                        Text("Popover is \(Int(state.popoverWidth))pt wide. Expand to 410pt for optimal comfort.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                        Spacer()
                        Button("Adjust to 410pt") {
                            withAnimation {
                                state.updateSize(width: 410, height: state.popoverHeight)
                                state.saveSize()
                            }
                        }
                        .controlSize(.mini)
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(state.currentTheme.actionTint.opacity(0.08))
                    .cornerRadius(6)
                }
            }
        }
    }
}
