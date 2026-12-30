import SwiftUI
import AppKit

// MARK: - Dynamic Surface & Semantic Design Tokens

public extension ThemePalette {
    /// Window and background canvas surface.
    /// Resolves: Mode override -> windowSurfaceHex (dark) -> Soft default (#0a0a0b dark / #f5f5f5 light)
    var canvasSurface: Color {
        Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark {
                if let hex = darkOverrides?.canvasHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                if let hex = windowSurfaceHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedDark(baseHex: "#0B0B0D", fraction: 0.06)
            } else {
                if let hex = lightOverrides?.canvasHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedLight(baseHex: "#EFEFEF", fraction: 0.14)
            }
        })
    }

    /// Explicit window backing surface (used for AppKit NSWindow.backgroundColor to block wallpaper bleed).
    /// Resolves: Mode override -> windowSurfaceHex (dark) -> neutral charcoal (#1B1B1E dark / #F5F5F7 light)
    var windowSurface: Color {
        Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark {
                if let hex = darkOverrides?.canvasHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                if let hex = windowSurfaceHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedDark(baseHex: "#121215", fraction: 0.07)
            } else {
                if let hex = lightOverrides?.canvasHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedLight(baseHex: "#EFEFEF", fraction: 0.14)
            }
        })
    }

    /// Softly tinted input field surface (#1C1C20 dark / card-tinted light).
    /// Replaces AppKit NSColor.textBackgroundColor to prevent desktop wallpaper tinting.
    var inputSurface: Color {
        Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark {
                return autoTintedDark(baseHex: "#16161A", fraction: 0.06)
            }
            if !isMonochrome, let hex = lightOverrides?.cardHex, !hex.isEmpty {
                let card = NSColor(Color(hex: hex)).usingColorSpace(.sRGB) ?? .white
                return card.blended(withFraction: 0.25, of: .white) ?? card
            }
            return NSColor.white
        })
    }

    /// Sidebar and navigation surface.
    /// Resolves: Mode override -> Soft default (#111113 dark / #fafafa light)
    var sidebarSurface: Color {
        Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark {
                if let hex = darkOverrides?.sidebarHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedDark(baseHex: "#111114", fraction: 0.08)
            } else {
                if let hex = lightOverrides?.sidebarHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedLight(baseHex: "#E6E6E6", fraction: 0.18)
            }
        })
    }

    /// Primary card container surface.
    /// Resolves: Mode override -> shared legacy primarySurfaceHex -> Soft default (#171719 dark / #ffffff light)
    var cardSurface: Color {
        Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark {
                if let hex = darkOverrides?.cardHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                if let hex = primarySurfaceHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedDark(baseHex: "#17171B", fraction: 0.09)
            } else {
                if let hex = lightOverrides?.cardHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                if let hex = primarySurfaceHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedLight(baseHex: "#FAFAFA", fraction: 0.07)
            }
        })
    }

    /// Hairline stroke / border for cards, dividers, and wells.
    /// Resolves: Mode override -> shared legacy cardBorderHex -> Soft default (white @ 10% dark / #e5e5e5 light)
    var hairline: Color {
        Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark {
                if let hex = darkOverrides?.borderHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                if let hex = cardBorderHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedDark(baseHex: "#2B2B30", fraction: 0.22)
            } else {
                if let hex = lightOverrides?.borderHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                if let hex = cardBorderHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedLight(baseHex: "#D6D6D6", fraction: 0.24)
            }
        })
    }

    /// Recessed chip, well, and pill fill.
    /// Resolves: Mode override -> shared legacy wellWashHex -> Soft default (black @ 30% dark / black @ 4.5% light)
    var insetFill: Color {
        Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark {
                if let hex = darkOverrides?.wellHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                if let hex = wellWashHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedDark(baseHex: "#0E0E11", fraction: 0.07)
            } else {
                if let hex = lightOverrides?.wellHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                if let hex = wellWashHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return autoTintedLight(baseHex: "#E6E6E6", fraction: 0.18)
            }
        })
    }

    /// Crisp secondary text color (white @ 60% dark / black @ 62% light).
    var secondaryText: Color {
        Color(nsColor: NSColor(name: nil) { appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            return isDark ? NSColor.white.withAlphaComponent(0.60) : NSColor.black.withAlphaComponent(0.62)
        })
    }

    /// Accent color optimized for text contrast.
    /// In light mode, mixed ~40% toward black (>= 4.5:1 WCAG AA).
    /// In dark mode, lightened ~20% toward white.
    var readableAccent: Color {
        if isMonochrome {
            return Color(nsColor: NSColor(name: nil) { appearance in
                let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
                return isDark ? NSColor.white : NSColor.black
            })
        }
        return Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            let hex = (isDark ? darkOverrides?.accentHex : lightOverrides?.accentHex) ?? primaryAccentHex
            let baseColor = Color(hex: hex)
            let base = NSColor(baseColor).usingColorSpace(.sRGB) ?? NSColor(baseColor)
            if isDark {
                return base.blended(withFraction: 0.20, of: .white) ?? base
            } else {
                return base.blended(withFraction: 0.40, of: .black) ?? base
            }
        })
    }

    /// High-contrast foreground color (text/icons) for solid `actionTint` fills.
    /// In Darkroom Monochrome: dark ink on white in dark mode, white on charcoal in light mode.
    /// In colored/custom themes: uses WCAG relative luminance to choose dark ink vs white.
    var actionTintForeground: Color {
        if isMonochrome {
            return Color(nsColor: NSColor(name: nil) { appearance in
                let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
                return isDark ? NSColor(Color(hex: "#14151A")) : NSColor.white
            })
        }
        let bg = NSColor(primaryAccent)
        return ThemeContrastHelper.relativeLuminance(of: bg) > 0.45
            ? Color(hex: "#14151A")
            : .white
    }

    /// Secondary accent color optimized for text contrast.
    var readableSecondaryAccent: Color {
        if isMonochrome {
            return Color.secondary
        }
        return Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            let baseColor = secondaryAccent
            let base = NSColor(baseColor).usingColorSpace(.sRGB) ?? NSColor(baseColor)
            if isDark {
                return base.blended(withFraction: 0.20, of: .white) ?? base
            } else {
                return base.blended(withFraction: 0.40, of: .black) ?? base
            }
        })
    }

    /// Primary text color for cards, titles, and body content.
    /// Resolves: Mode override -> shared textColorHex -> Soft mode default (#FFFFFF dark / #14151a light)
    var primaryText: Color {
        Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark {
                if let hex = darkOverrides?.textHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                if let hex = textColorHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return NSColor.white
            } else {
                if let hex = lightOverrides?.textHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                if let hex = textColorHex, !hex.isEmpty {
                    return NSColor(Color(hex: hex))
                }
                return NSColor(Color(hex: "#14151a"))
            }
        })
    }

    private func autoTintedLight(baseHex: String, fraction: CGFloat) -> NSColor {
        let base = NSColor(Color(hex: baseHex)).usingColorSpace(.sRGB) ?? NSColor(Color(hex: baseHex))
        if isMonochrome {
            return base
        }
        let accent = NSColor(Color(hex: primaryAccentHex)).usingColorSpace(.sRGB) ?? base
        return base.blended(withFraction: fraction, of: accent) ?? base
    }

    private func autoTintedDark(baseHex: String, fraction: CGFloat) -> NSColor {
        let base = NSColor(Color(hex: baseHex)).usingColorSpace(.sRGB) ?? NSColor(Color(hex: baseHex))
        if isMonochrome {
            return base
        }
        let accent = NSColor(Color(hex: primaryAccentHex)).usingColorSpace(.sRGB) ?? base
        return base.blended(withFraction: fraction, of: accent) ?? base
    }
}

// MARK: - Color Semantic Convenience Extensions

public extension Color {
    /// Active theme canvas surface.
    static var themeCanvas: Color {
        ThemeManager.shared.activePalette.canvasSurface
    }

    /// Active theme sidebar surface.
    static var themeSidebar: Color {
        ThemeManager.shared.activePalette.sidebarSurface
    }

    /// Active theme card surface.
    static var themeCard: Color {
        ThemeManager.shared.activePalette.cardSurface
    }

    /// Active theme hairline border.
    static var themeHairline: Color {
        ThemeManager.shared.activePalette.hairline
    }

    /// Active theme inset fill.
    static var themeInsetFill: Color {
        ThemeManager.shared.activePalette.insetFill
    }

    /// Active theme window surface.
    static var themeWindow: Color {
        ThemeManager.shared.activePalette.windowSurface
    }

    /// Active theme input surface.
    static var themeInput: Color {
        ThemeManager.shared.activePalette.inputSurface
    }

    /// Active theme primary text color.
    static var themePrimaryText: Color {
        ThemeManager.shared.activePalette.primaryText
    }
}
