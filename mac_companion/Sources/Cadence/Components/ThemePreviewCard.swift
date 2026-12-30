import SwiftUI
import AppKit

/// An interactive live UI showcase card demonstrating how a ThemePalette or live custom colors
/// appear in Light and Dark modes side-by-side across Cadence's actual controls:
/// buttons, chips, solid waveform visualizers, segmented controls, sliders, status badges, and card borders.
public struct ThemePreviewCard: View {
    public let primaryColor: Color
    public let secondaryColor: Color
    public let waveformColor: Color
    public let cardBorderColor: Color
    public let wellWashColor: Color
    public let badgeFillColor: Color
    public let primarySurfaceColor: Color
    public let cardBorderHex: String?
    public let wellWashHex: String?
    public let badgeFillHex: String?
    public let primarySurfaceHex: String?
    public let themeName: String
    public let isMonochrome: Bool
    public let textColor: Color?
    public let textColorHex: String?
    public let lightOverrides: ThemeModeOverrides?
    public let darkOverrides: ThemeModeOverrides?
    public let shapeStyle: ThemeShapeStyle
    public let cardRadius: CGFloat?
    public let controlRadius: CGFloat?
    public let shadowStrength: Double
    public let labelStyle: ThemeLabelStyle

    @State private var previewSegment: Int = 0

    public init(
        primaryColor: Color,
        secondaryColor: Color,
        waveformColor: Color? = nil,
        cardBorderColor: Color? = nil,
        wellWashColor: Color? = nil,
        badgeFillColor: Color? = nil,
        primarySurfaceColor: Color? = nil,
        cardBorderHex: String? = nil,
        wellWashHex: String? = nil,
        badgeFillHex: String? = nil,
        primarySurfaceHex: String? = nil,
        textColor: Color? = nil,
        textColorHex: String? = nil,
        themeName: String = "Preview Theme",
        isMonochrome: Bool = false,
        lightOverrides: ThemeModeOverrides? = nil,
        darkOverrides: ThemeModeOverrides? = nil,
        shapeStyle: ThemeShapeStyle = .soft,
        cardRadius: CGFloat? = nil,
        controlRadius: CGFloat? = nil,
        shadowStrength: Double = 1.0,
        labelStyle: ThemeLabelStyle = .caps
    ) {
        self.primaryColor = primaryColor
        self.secondaryColor = secondaryColor
        self.waveformColor = waveformColor ?? (isMonochrome ? Color.secondary : primaryColor)
        self.cardBorderColor = cardBorderColor ?? (isMonochrome ? Color.primary.opacity(0.18) : primaryColor.opacity(0.28))
        self.wellWashColor = wellWashColor ?? (isMonochrome ? Color.clear : primaryColor.opacity(0.02))
        self.badgeFillColor = badgeFillColor ?? (isMonochrome ? Color.primary.opacity(0.08) : primaryColor.opacity(0.14))
        self.primarySurfaceColor = primarySurfaceColor ?? Color.black.opacity(0.05)
        self.cardBorderHex = cardBorderHex
        self.wellWashHex = wellWashHex
        self.badgeFillHex = badgeFillHex
        self.primarySurfaceHex = primarySurfaceHex
        self.textColor = textColor
        self.textColorHex = textColorHex
        self.themeName = themeName
        self.isMonochrome = isMonochrome
        self.lightOverrides = lightOverrides
        self.darkOverrides = darkOverrides
        self.shapeStyle = shapeStyle
        self.cardRadius = cardRadius
        self.controlRadius = controlRadius
        self.shadowStrength = shadowStrength
        self.labelStyle = labelStyle
    }

    public init(palette: ThemePalette) {
        self.primaryColor = palette.primaryAccent
        self.secondaryColor = palette.secondaryAccent
        self.waveformColor = palette.waveformColor
        self.cardBorderColor = palette.customCardBorderColor
        self.wellWashColor = palette.wellWashColor
        self.badgeFillColor = palette.customBadgeFillColor
        self.primarySurfaceColor = palette.primarySurfaceColor
        self.cardBorderHex = palette.cardBorderHex
        self.wellWashHex = palette.wellWashHex
        self.badgeFillHex = palette.badgeFillHex
        self.primarySurfaceHex = palette.primarySurfaceHex
        self.textColor = palette.textColorHex.map { Color(hex: $0) }
        self.textColorHex = palette.textColorHex
        self.themeName = palette.displayName
        self.isMonochrome = palette.isMonochrome
        self.lightOverrides = palette.lightOverrides
        self.darkOverrides = palette.darkOverrides
        self.shapeStyle = palette.shapeStyle ?? .soft
        self.cardRadius = palette.cardRadius
        self.controlRadius = palette.controlRadius
        self.shadowStrength = palette.shadowStrength ?? 1.0
        self.labelStyle = palette.labelStyle ?? .caps
    }

    private var effectiveCardRadius: CGFloat {
        cardRadius ?? shapeStyle.cardRadius
    }

    private var effectiveControlRadius: CGFloat {
        controlRadius ?? shapeStyle.controlRadius
    }

    private var effectiveNestedRadius: CGFloat {
        shapeStyle.nestedRadius
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            // Contrast Warning Chips if < 4.5:1
            let lightCard = resolveCardColor(isDark: false)
            let lightText = resolveReadableAccent(isDark: false)
            let lightRatio = ThemeContrastHelper.contrastRatio(foreground: lightText, background: lightCard)

            let darkCard = resolveCardColor(isDark: true)
            let darkText = resolveReadableAccent(isDark: true)
            let darkRatio = ThemeContrastHelper.contrastRatio(foreground: darkText, background: darkCard)

            if lightRatio < 4.5 || darkRatio < 4.5 {
                HStack(spacing: 8) {
                    if lightRatio < 4.5 {
                        ContrastWarningChip(ratio: lightRatio, modeName: "Light")
                    }
                    if darkRatio < 4.5 {
                        ContrastWarningChip(ratio: darkRatio, modeName: "Dark")
                    }
                }
            }

            // Dual Mode Side-by-Side Showcase
            HStack(alignment: .top, spacing: 12) {
                previewTile(isDark: false)
                    .environment(\.colorScheme, .light)
                previewTile(isDark: true)
                    .environment(\.colorScheme, .dark)
            }
        }
    }

    // MARK: - Single Mode Preview Tile
    @ViewBuilder
    private func previewTile(isDark: Bool) -> some View {
        let baseCardBg = Color(hex: isDark ? "#171719" : "#ffffff")
        let cardBg = resolveCardColor(isDark: isDark)
        let borderCol = resolveBorderColor(isDark: isDark)
        let baseWellBg = Color(hex: isDark ? "#202023" : "#f0ede8")
        let wellBg = resolveWellColor(isDark: isDark)
        let badgeBg = resolveBadgeFillColor(isDark: isDark)
        let accentTextCol = resolveReadableAccent(isDark: isDark)
        let shadowCol = isDark ? Color.clear : Color.black.opacity(0.10 * shadowStrength)

        VStack(alignment: .leading, spacing: 10) {
            // Header Row
            HStack(spacing: 8) {
                ZStack {
                    RoundedRectangle(cornerRadius: effectiveControlRadius, style: .continuous)
                        .fill((isMonochrome ? Color.primary : primaryColor).opacity(0.15))
                        .frame(width: 22, height: 22)
                    Image(systemName: isDark ? "moon.stars.fill" : "sun.max.fill")
                        .font(.system(size: 10, weight: .semibold))
                        .foregroundColor(isMonochrome ? .primary : primaryColor)
                }

                VStack(alignment: .leading, spacing: 1) {
                    Text(themeName)
                        .font(.system(size: 11.5, weight: .bold))
                        .foregroundColor(resolveTextColor(isDark: isDark))
                    Text(isDark ? "Soft Dark Surface" : "Soft Light Surface")
                        .font(.system(size: 9))
                        .foregroundColor(isDark ? Color.white.opacity(0.60) : Color.black.opacity(0.62))
                }

                Spacer()

                // Mode Badge
                HStack(spacing: 3) {
                    Circle()
                        .fill(secondaryColor)
                        .frame(width: 5, height: 5)
                    Text(isDark ? "DARK" : "LIGHT")
                        .font(.system(size: 8, weight: .bold))
                        .foregroundColor(secondaryColor)
                }
                .padding(.horizontal, 6)
                .padding(.vertical, 2.5)
                .background(
                    RoundedRectangle(cornerRadius: effectiveControlRadius, style: .continuous)
                        .fill(badgeBg)
                )
            }

            Divider().opacity(0.4)

            // Inner Recessed Well
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text("Recessed Well")
                        .themeSectionLabel(style: labelStyle)
                        .foregroundColor(isDark ? Color.white.opacity(0.60) : Color.black.opacity(0.62))
                    Spacer()
                    Text("Visualizer & Actions")
                        .font(.system(size: 8.5, weight: .medium))
                        .foregroundColor(accentTextCol)
                }

                // Solid Waveform Visualizer
                HStack(spacing: 3) {
                    ForEach(0..<14) { index in
                        let heights: [CGFloat] = [10, 16, 22, 14, 28, 20, 12, 24, 30, 26, 18, 14, 22, 28]
                        RoundedRectangle(cornerRadius: 1.5, style: .continuous)
                            .fill(waveformColor)
                            .frame(maxWidth: .infinity)
                            .frame(height: heights[index])
                    }
                }
                .frame(height: 30, alignment: .bottom)

                // Controls Showcase
                HStack(spacing: 8) {
                    // Primary Action Button
                    HStack(spacing: 4) {
                        Image(systemName: "sparkles")
                            .font(.system(size: 8.5))
                        Text("Action")
                            .font(.system(size: 9.5, weight: .semibold))
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4.5)
                    .background(
                        RoundedRectangle(cornerRadius: effectiveControlRadius, style: .continuous)
                            .fill((isMonochrome && isDark) ? Color.white.opacity(0.18) : primaryColor.opacity(0.20))
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: effectiveControlRadius, style: .continuous)
                            .stroke((isMonochrome && isDark) ? Color.white.opacity(0.70) : primaryColor.opacity(0.60), lineWidth: 1)
                    )
                    .foregroundColor(accentTextCol)

                    // Secondary Tag
                    HStack(spacing: 3) {
                        Image(systemName: "tag.fill")
                            .font(.system(size: 8))
                        Text("Vibe")
                            .font(.system(size: 9.5, weight: .medium))
                    }
                    .padding(.horizontal, 7)
                    .padding(.vertical, 4.5)
                    .background(
                        RoundedRectangle(cornerRadius: effectiveControlRadius, style: .continuous)
                            .fill(secondaryColor.opacity(0.15))
                    )
                    .foregroundColor(secondaryColor)

                    Spacer()

                    // Mini Segmented Control
                    HStack(spacing: 0) {
                        Text("A")
                            .font(.system(size: 9, weight: .bold))
                            .padding(.horizontal, 6)
                            .padding(.vertical, 3)
                            .background((isMonochrome && isDark) ? Color.white : primaryColor)
                            .foregroundColor((isMonochrome && isDark) ? Color.black : .white)
                        Text("B")
                            .font(.system(size: 9, weight: .medium))
                            .padding(.horizontal, 6)
                            .padding(.vertical, 3)
                            .foregroundColor(isDark ? Color.white.opacity(0.60) : Color.black.opacity(0.62))
                    }
                    .background(isDark ? Color.white.opacity(0.08) : Color.black.opacity(0.05))
                    .clipShape(RoundedRectangle(cornerRadius: effectiveControlRadius, style: .continuous))
                }
            }
            .padding(10)
            .background(
                RoundedRectangle(cornerRadius: effectiveNestedRadius, style: .continuous)
                    .fill(baseWellBg)
                    .overlay(
                        RoundedRectangle(cornerRadius: effectiveNestedRadius, style: .continuous)
                            .fill(wellBg)
                    )
            )
            .overlay(
                RoundedRectangle(cornerRadius: effectiveNestedRadius, style: .continuous)
                    .strokeBorder(borderCol.opacity(0.6), lineWidth: 1)
            )
        }
        .padding(12)
        .background(
            RoundedRectangle(cornerRadius: effectiveCardRadius, style: .continuous)
                .fill(baseCardBg)
                .overlay(
                    RoundedRectangle(cornerRadius: effectiveCardRadius, style: .continuous)
                        .fill(cardBg)
                )
                .shadow(color: shadowCol, radius: 3, x: 0, y: 1)
        )
        .overlay(
            RoundedRectangle(cornerRadius: effectiveCardRadius, style: .continuous)
                .strokeBorder(borderCol, lineWidth: 1)
        )
    }

    // MARK: - Color Resolution Helpers
    private var sanitizedPrimarySurfaceHex: String? {
        guard let hex = primarySurfaceHex, !hex.isEmpty else { return nil }
        let upper = hex.uppercased()
        if upper == "#0D000000" || upper == "#5E000000" { return nil }
        return hex
    }

    private func resolveCardColor(isDark: Bool) -> Color {
        if isDark {
            if let hex = darkOverrides?.cardHex, !hex.isEmpty { return Color(hex: hex) }
            if let hex = sanitizedPrimarySurfaceHex { return Color(hex: hex) }
            return Color(hex: "#171719")
        } else {
            if let hex = lightOverrides?.cardHex, !hex.isEmpty { return Color(hex: hex) }
            if let hex = sanitizedPrimarySurfaceHex { return Color(hex: hex) }
            return Color(hex: "#ffffff")
        }
    }

    private func resolveBorderColor(isDark: Bool) -> Color {
        if isDark {
            if let hex = darkOverrides?.borderHex, !hex.isEmpty { return Color(hex: hex) }
            if let hex = cardBorderHex, !hex.isEmpty { return Color(hex: hex) }
            return Color(hex: "#28282b")
        } else {
            if let hex = lightOverrides?.borderHex, !hex.isEmpty { return Color(hex: hex) }
            if let hex = cardBorderHex, !hex.isEmpty { return Color(hex: hex) }
            return Color(hex: "#e5e5e5")
        }
    }

    private func resolveWellColor(isDark: Bool) -> Color {
        if isDark {
            if let hex = darkOverrides?.wellHex, !hex.isEmpty { return Color(hex: hex) }
            if let hex = wellWashHex, !hex.isEmpty { return Color(hex: hex) }
            return Color(hex: "#202023")
        } else {
            if let hex = lightOverrides?.wellHex, !hex.isEmpty { return Color(hex: hex) }
            if let hex = wellWashHex, !hex.isEmpty { return Color(hex: hex) }
            return Color(hex: "#f0ede8")
        }
    }

    private func resolveBadgeFillColor(isDark: Bool) -> Color {
        if isDark {
            if let hex = darkOverrides?.badgeFillHex, !hex.isEmpty { return Color(hex: hex) }
            if let hex = badgeFillHex, !hex.isEmpty { return Color(hex: hex) }
            return secondaryColor.opacity(0.14)
        } else {
            if let hex = lightOverrides?.badgeFillHex, !hex.isEmpty { return Color(hex: hex) }
            if let hex = badgeFillHex, !hex.isEmpty { return Color(hex: hex) }
            return secondaryColor.opacity(0.14)
        }
    }

    private func resolveReadableAccent(isDark: Bool) -> Color {
        if isMonochrome {
            return isDark ? Color.white : Color.black
        }
        let hex = isDark ? (darkOverrides?.accentHex ?? primaryColor.toHex()) : (lightOverrides?.accentHex ?? primaryColor.toHex())
        let base = NSColor(Color(hex: hex)).usingColorSpace(.sRGB) ?? NSColor(Color(hex: hex))
        if isDark {
            return Color(nsColor: base.blended(withFraction: 0.20, of: .white) ?? base)
        } else {
            return Color(nsColor: base.blended(withFraction: 0.40, of: .black) ?? base)
        }
    }

    private func resolveTextColor(isDark: Bool) -> Color {
        if isDark {
            if let hex = darkOverrides?.textHex, !hex.isEmpty { return Color(hex: hex) }
            if let hex = textColorHex, !hex.isEmpty { return Color(hex: hex) }
            if let col = textColor { return col }
            return .white
        } else {
            if let hex = lightOverrides?.textHex, !hex.isEmpty { return Color(hex: hex) }
            if let hex = textColorHex, !hex.isEmpty { return Color(hex: hex) }
            if let col = textColor { return col }
            return Color(hex: "#14151a")
        }
    }
}
