import SwiftUI
import AppKit

public extension ThemePalette {
    /// Fallback surface color redirects to semantic `cardSurface`.
    var fallbackCardSurface: Color {
        cardSurface
    }

    /// Card shadow: 0 1px 3px rgba(0,0,0,.1) in light mode; clear in dark mode (ring only).
    var cardShadowColor: Color {
        Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            let strength = CGFloat(shadowStrength ?? 1.0)
            return isDark ? NSColor.clear : NSColor.black.withAlphaComponent(0.10 * strength)
        })
    }

    /// Card border color redirects to semantic `hairline`.
    var dynamicCardBorder: Color {
        hairline
    }

    /// Recessed chip/pill surface redirects to semantic `insetFill`.
    var chipSurface: Color {
        insetFill
    }
}

public extension Color {
    /// Dynamic secondary text color: white @ 60% in dark mode, black @ 62% in light mode.
    static let cadenceSecondaryText = Color(nsColor: NSColor(name: nil) { appearance in
        let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        return isDark ? NSColor.white.withAlphaComponent(0.60) : NSColor.black.withAlphaComponent(0.62)
    })

    /// Dynamic status green: darkened in light mode for crisp >5.5:1 contrast on white cards,
    /// standard system green in dark mode.
    static let cadenceStatusGreen = Color(nsColor: NSColor(name: nil) { appearance in
        let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        if isDark {
            return NSColor.systemGreen
        }
        let base = NSColor.systemGreen.usingColorSpace(.sRGB) ?? NSColor.systemGreen
        return base.blended(withFraction: 0.40, of: .black) ?? base
    })

    /// Inset well fill for controls, sidebar chrome, and stat containers.
    /// Redirects to dynamic `themeInsetFill` / `insetFill`.
    static func cadenceInsetWell(darkAlpha: CGFloat = 0.20) -> Color {
        ThemeManager.shared.activePalette.insetFill
    }

    /// Readable color variant for text and telemetry values on light card/well backgrounds.
    /// In light mode, blends ~40% toward black to ensure >= 4.5:1 WCAG AA contrast.
    /// In dark mode, returns the original color unchanged.
    static func cadenceReadable(_ color: Color) -> Color {
        Color(nsColor: NSColor(name: nil) { appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark {
                return NSColor(color)
            }
            let base = NSColor(color).usingColorSpace(.sRGB) ?? NSColor(color)
            return base.blended(withFraction: 0.40, of: .black) ?? base
        })
    }
}

public extension ShapeStyle where Self == Color {
    static var cadenceSecondaryText: Color { .cadenceSecondaryText }
    static var cadenceStatusGreen: Color { .cadenceStatusGreen }
    static func cadenceInsetWell(darkAlpha: CGFloat = 0.20) -> Color { .cadenceInsetWell(darkAlpha: darkAlpha) }
}

/// Shared tactile background for recessed inner wells across Studio cards and preview showcases.
public struct RecessedBubbleWellBackground: View {
    public var baseSurface: Color
    public var washColor: Color
    public var accentColor: Color?
    public var strokeColor: Color?
    public var cornerRadius: CGFloat

    public init(
        baseSurface: Color,
        washColor: Color = .clear,
        accentColor: Color? = nil,
        strokeColor: Color? = nil,
        cornerRadius: CGFloat = 11
    ) {
        self.baseSurface = baseSurface
        self.washColor = washColor
        self.accentColor = accentColor
        self.strokeColor = strokeColor
        self.cornerRadius = cornerRadius
    }

    private var wellFill: Color {
        Color(nsColor: NSColor(name: nil) { appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            return NSColor.black.withAlphaComponent(isDark ? 0.28 : 0.04)
        })
    }

    public var body: some View {
        ZStack {
            RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                .fill(baseSurface.opacity(0.70))
            RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                .fill(wellFill)
            if washColor != .clear {
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .fill(washColor)
            }
            if let sc = strokeColor {
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .strokeBorder(sc, lineWidth: 1)
            } else {
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .strokeBorder(
                        LinearGradient(
                            colors: [
                                (accentColor?.opacity(0.24) ?? Color.primary.opacity(0.12)),
                                Color.primary.opacity(0.06)
                            ],
                            startPoint: .topLeading,
                            endPoint: .bottomTrailing
                        ),
                        lineWidth: 1
                    )
            }
        }
    }
}

public extension View {
    func recessedWellBackground(
        baseSurface: Color,
        washColor: Color = .clear,
        accentColor: Color? = nil,
        strokeColor: Color? = nil,
        cornerRadius: CGFloat = 11
    ) -> some View {
        self.background(
            RecessedBubbleWellBackground(
                baseSurface: baseSurface,
                washColor: washColor,
                accentColor: accentColor,
                strokeColor: strokeColor,
                cornerRadius: cornerRadius
            )
        )
        .clipShape(RoundedRectangle(cornerRadius: cornerRadius, style: .continuous))
    }
}
