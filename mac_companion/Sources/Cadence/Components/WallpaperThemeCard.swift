import SwiftUI
import AppKit

/// Settings card for Dynamic Desktop Wallpaper Theme generation (shared architecture with Equilibrium).
public struct WallpaperThemeCard: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var themeManager = ThemeManager.shared
    @State private var savedBanner: String? = nil

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        SettingsBubbleCard(
            title: "Dynamic Wallpaper Theme",
            subtitle: "Extract colors from your current macOS desktop wallpaper to generate a coordinating or complementary studio palette.",
            icon: "photo.artframe",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 12) {
                headerToggleRow
                harmonyModeRow
                surfaceTintAndSwatchRow
                if let msg = savedBanner {
                    HStack(spacing: 4) {
                        Image(systemName: "checkmark.circle.fill")
                        Text(msg)
                    }
                    .font(.cadenceCaption2)
                    .foregroundColor(.cadenceStatusGreen)
                }
            }
        }
        .onAppear {
            if themeManager.extractedWallpaperSwatches.isEmpty {
                themeManager.refreshWallpaperPalette(applyIfActive: false)
            }
        }
    }

    private var headerToggleRow: some View {
        HStack(spacing: 10) {
            Toggle(isOn: Binding(
                get: { themeManager.isWallpaperThemeActive },
                set: { enabled in
                    if enabled {
                        themeManager.activateWallpaperTheme()
                    } else {
                        themeManager.selectTheme(byId: ThemePalette.cadenceSignature.id)
                    }
                }
            )) {
                Text("Sync Theme Palette with Desktop Wallpaper")
                    .font(.cadenceSystem(size: 12, weight: .semibold))
            }
            .toggleStyle(.switch)
            .controlSize(.small)

            Spacer()

            Button(action: {
                themeManager.refreshWallpaperPalette(applyIfActive: true, forceApply: themeManager.isWallpaperThemeActive)
            }) {
                Label("Refresh", systemImage: "arrow.clockwise")
                    .font(.cadenceCaption2)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }
            .buttonStyle(.bordered)
            .tint(state.currentTheme.buttonBorderTint)
            .controlSize(.small)
            .frame(minHeight: 24)
            .help("Re-sample colors from your current desktop wallpaper")
        }
    }

    private var harmonyModeRow: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("HARMONY STRATEGY")
                .themeSectionLabel()
                .foregroundColor(.cadenceSecondaryText)

            FlowLayout(spacing: 8) {
                ForEach(WallpaperHarmonyMode.allCases) { mode in
                    let isSelected = themeManager.wallpaperHarmonyMode == mode
                    Button(action: {
                        themeManager.wallpaperHarmonyMode = mode
                        if !themeManager.isWallpaperThemeActive {
                            themeManager.activateWallpaperTheme()
                        }
                    }) {
                        HStack(spacing: 5) {
                            Image(systemName: mode.iconName)
                                .font(.cadenceSystem(size: 10, weight: .semibold))
                            Text(mode.displayName)
                                .font(.cadenceSystem(size: 11, weight: isSelected ? .bold : .medium))
                                .lineLimit(1)
                                .fixedSize(horizontal: true, vertical: false)
                        }
                        .padding(.horizontal, 10)
                        .padding(.vertical, 6)
                        .frame(minHeight: 26)
                        .background(
                            RoundedRectangle(cornerRadius: state.currentTheme.radius(for: .nested), style: .continuous)
                                .fill(isSelected ? state.currentTheme.primaryAccent.opacity(0.18) : state.currentTheme.insetFill)
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: state.currentTheme.radius(for: .nested), style: .continuous)
                                .stroke(isSelected ? state.currentTheme.primaryAccent.opacity(0.6) : state.currentTheme.hairline, lineWidth: 1)
                        )
                        .foregroundColor(isSelected ? state.currentTheme.readableAccent : .primary)
                    }
                    .buttonStyle(.plain)
                    .help(mode.shortDescription)
                }
            }

            Text(themeManager.wallpaperHarmonyMode.shortDescription)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
                .multilineTextAlignment(.leading)
        }
    }

    private var surfaceTintAndSwatchRow: some View {
        HStack(spacing: 12) {
            Toggle(isOn: $themeManager.wallpaperSurfaceTint) {
                Text("Subtle 4% Surface Tint")
                    .font(.cadenceSystem(size: 11, weight: .medium))
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }
            .toggleStyle(.checkbox)
            .controlSize(.small)
            .help("Blend ~4% of the harmonized wallpaper accent into surfaces instead of pure neutral charcoal / crisp light")

            if !themeManager.extractedWallpaperSwatches.isEmpty {
                let srcSuffix = themeManager.wallpaperSourceLabel.isEmpty ? "" : " · \(themeManager.wallpaperSourceLabel)"
                HStack(spacing: 4) {
                    Text("Extracted:")
                        .font(.cadenceCaption2)
                        .foregroundColor(.cadenceSecondaryText)
                    ForEach(themeManager.extractedWallpaperSwatches, id: \.self) { hex in
                        Circle()
                            .fill(Color(hex: hex))
                            .frame(width: 12, height: 12)
                            .overlay(Circle().stroke(Color.primary.opacity(0.25), lineWidth: 0.75))
                            .help("\(hex)\(srcSuffix)")
                    }
                }
                .help(themeManager.wallpaperSourceLabel.isEmpty ? "Extracted wallpaper swatches" : "Source: \(themeManager.wallpaperSourceLabel)")
            }

            Spacer()

            if themeManager.isWallpaperThemeActive {
                Button(action: {
                    themeManager.saveCurrentWallpaperPaletteAsCustom()
                    savedBanner = "Saved current wallpaper palette to Your Saved Custom Palettes."
                    DispatchQueue.main.asyncAfter(deadline: .now() + 3.0) { savedBanner = nil }
                }) {
                    Label("Save as Custom", systemImage: "square.and.arrow.down")
                        .font(.cadenceCaption2)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
                .buttonStyle(.bordered)
                .tint(state.currentTheme.buttonBorderTint)
                .controlSize(.small)
                .frame(minHeight: 24)
                .help("Freeze this wallpaper palette into Your Saved Custom Palettes")
            }
        }
    }
}
