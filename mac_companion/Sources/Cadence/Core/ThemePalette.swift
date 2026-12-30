import SwiftUI
import AppKit

// MARK: - Color Hex Conversion
public extension Color {
    init(hex: String) {
        let hex = hex.trimmingCharacters(in: CharacterSet.alphanumerics.inverted)
        var int: UInt64 = 0
        Scanner(string: hex).scanHexInt64(&int)
        let a, r, g, b: UInt64
        switch hex.count {
        case 3: // RGB (12-bit)
            (a, r, g, b) = (255, (int >> 8) * 17, (int >> 4 & 0xF) * 17, (int & 0xF) * 17)
        case 6: // RGB (24-bit)
            (a, r, g, b) = (255, int >> 16, int >> 8 & 0xFF, int & 0xFF)
        case 8: // ARGB (32-bit)
            (a, r, g, b) = (int >> 24, int >> 16 & 0xFF, int >> 8 & 0xFF, int & 0xFF)
        default:
            (a, r, g, b) = (255, 128, 128, 128)
        }

        self.init(
            .sRGB,
            red: Double(r) / 255,
            green: Double(g) / 255,
            blue: Double(b) / 255,
            opacity: Double(a) / 255
        )
    }

    func toHex() -> String {
        let nsColor = NSColor(self)
        guard let rgbColor = nsColor.usingColorSpace(.sRGB) else {
            return "#888888"
        }
        let r = Int(round(rgbColor.redComponent * 255))
        let g = Int(round(rgbColor.greenComponent * 255))
        let b = Int(round(rgbColor.blueComponent * 255))
        let a = Int(round(rgbColor.alphaComponent * 255))
        if a < 255 {
            return String(format: "#%02X%02X%02X%02X", a, r, g, b)
        }
        return String(format: "#%02X%02X%02X", r, g, b)
    }
}

// MARK: - Dynamic Theme Palette Model
public struct ThemePalette: Identifiable, Codable, Equatable, Hashable {
    public var id: String
    public var displayName: String
    public var subtitle: String
    public var iconName: String
    public var primaryAccentHex: String
    public var secondaryAccentHex: String
    public var isMonochrome: Bool
    public var isCustom: Bool
    public var waveformHex: String?
    public var cardBorderHex: String?
    public var wellWashHex: String?
    public var badgeFillHex: String?
    public var primarySurfaceHex: String?
    public var windowSurfaceHex: String?
    public var textColorHex: String?
    public var lightOverrides: ThemeModeOverrides?
    public var darkOverrides: ThemeModeOverrides?
    public var shapeStyle: ThemeShapeStyle?
    public var cardRadius: CGFloat?
    public var controlRadius: CGFloat?
    public var shadowStrength: Double?
    public var labelStyle: ThemeLabelStyle?
    public var schemaVersion: Int?

    public init(
        id: String,
        displayName: String,
        subtitle: String,
        iconName: String = "paintbrush.fill",
        primaryAccentHex: String,
        secondaryAccentHex: String,
        isMonochrome: Bool = false,
        isCustom: Bool = false,
        waveformHex: String? = nil,
        cardBorderHex: String? = nil,
        wellWashHex: String? = nil,
        badgeFillHex: String? = nil,
        primarySurfaceHex: String? = nil,
        windowSurfaceHex: String? = nil,
        textColorHex: String? = nil,
        lightOverrides: ThemeModeOverrides? = nil,
        darkOverrides: ThemeModeOverrides? = nil,
        shapeStyle: ThemeShapeStyle? = .soft,
        cardRadius: CGFloat? = nil,
        controlRadius: CGFloat? = nil,
        shadowStrength: Double? = nil,
        labelStyle: ThemeLabelStyle? = nil,
        schemaVersion: Int? = 1
    ) {
        self.id = id
        self.displayName = displayName
        self.subtitle = subtitle
        self.iconName = iconName
        self.primaryAccentHex = primaryAccentHex
        self.secondaryAccentHex = secondaryAccentHex
        self.isMonochrome = isMonochrome
        self.isCustom = isCustom
        self.waveformHex = waveformHex
        self.cardBorderHex = cardBorderHex
        self.wellWashHex = wellWashHex
        self.badgeFillHex = badgeFillHex
        self.primarySurfaceHex = primarySurfaceHex
        self.windowSurfaceHex = windowSurfaceHex
        self.textColorHex = textColorHex
        self.lightOverrides = lightOverrides
        self.darkOverrides = darkOverrides
        self.shapeStyle = shapeStyle
        self.cardRadius = cardRadius
        self.controlRadius = controlRadius
        self.shadowStrength = shadowStrength
        self.labelStyle = labelStyle
        self.schemaVersion = schemaVersion
    }

    private enum CodingKeys: String, CodingKey {
        case id, displayName, subtitle, iconName
        case primaryAccentHex, secondaryAccentHex, isMonochrome, isCustom
        case waveformHex, cardBorderHex, wellWashHex, badgeFillHex, primarySurfaceHex, windowSurfaceHex, textColorHex, textColor, textHex
        case lightOverrides, darkOverrides, shapeStyle
        case cardRadius, controlRadius, shadowStrength, labelStyle, schemaVersion
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decode(String.self, forKey: .id)
        self.displayName = try container.decode(String.self, forKey: .displayName)
        self.subtitle = (try? container.decodeIfPresent(String.self, forKey: .subtitle)) ?? ""
        self.iconName = (try? container.decodeIfPresent(String.self, forKey: .iconName)) ?? "paintbrush.fill"
        self.primaryAccentHex = (try? container.decodeIfPresent(String.self, forKey: .primaryAccentHex)) ?? "#D69438"
        self.secondaryAccentHex = (try? container.decodeIfPresent(String.self, forKey: .secondaryAccentHex)) ?? "#BD7A52"
        self.isMonochrome = (try? container.decodeIfPresent(Bool.self, forKey: .isMonochrome)) ?? false
        self.isCustom = (try? container.decodeIfPresent(Bool.self, forKey: .isCustom)) ?? false
        self.waveformHex = try? container.decodeIfPresent(String.self, forKey: .waveformHex)
        self.cardBorderHex = try? container.decodeIfPresent(String.self, forKey: .cardBorderHex)
        self.wellWashHex = try? container.decodeIfPresent(String.self, forKey: .wellWashHex)
        self.badgeFillHex = try? container.decodeIfPresent(String.self, forKey: .badgeFillHex)
        self.primarySurfaceHex = try? container.decodeIfPresent(String.self, forKey: .primarySurfaceHex)
        self.windowSurfaceHex = try? container.decodeIfPresent(String.self, forKey: .windowSurfaceHex)
        self.textColorHex = (try? container.decodeIfPresent(String.self, forKey: .textColorHex))
            ?? (try? container.decodeIfPresent(String.self, forKey: .textColor))
            ?? (try? container.decodeIfPresent(String.self, forKey: .textHex))
        self.lightOverrides = try? container.decodeIfPresent(ThemeModeOverrides.self, forKey: .lightOverrides)
        self.darkOverrides = try? container.decodeIfPresent(ThemeModeOverrides.self, forKey: .darkOverrides)
        self.shapeStyle = try? container.decodeIfPresent(ThemeShapeStyle.self, forKey: .shapeStyle)
        self.cardRadius = try? container.decodeIfPresent(CGFloat.self, forKey: .cardRadius)
        self.controlRadius = try? container.decodeIfPresent(CGFloat.self, forKey: .controlRadius)
        self.shadowStrength = try? container.decodeIfPresent(Double.self, forKey: .shadowStrength)
        self.labelStyle = try? container.decodeIfPresent(ThemeLabelStyle.self, forKey: .labelStyle)
        self.schemaVersion = try? container.decodeIfPresent(Int.self, forKey: .schemaVersion)
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(id, forKey: .id)
        try container.encode(displayName, forKey: .displayName)
        try container.encode(subtitle, forKey: .subtitle)
        try container.encode(iconName, forKey: .iconName)
        try container.encode(primaryAccentHex, forKey: .primaryAccentHex)
        try container.encode(secondaryAccentHex, forKey: .secondaryAccentHex)
        try container.encode(isMonochrome, forKey: .isMonochrome)
        try container.encode(isCustom, forKey: .isCustom)
        try container.encodeIfPresent(waveformHex, forKey: .waveformHex)
        try container.encodeIfPresent(cardBorderHex, forKey: .cardBorderHex)
        try container.encodeIfPresent(wellWashHex, forKey: .wellWashHex)
        try container.encodeIfPresent(badgeFillHex, forKey: .badgeFillHex)
        try container.encodeIfPresent(primarySurfaceHex, forKey: .primarySurfaceHex)
        try container.encodeIfPresent(windowSurfaceHex, forKey: .windowSurfaceHex)
        try container.encodeIfPresent(textColorHex, forKey: .textColorHex)
        try container.encodeIfPresent(lightOverrides, forKey: .lightOverrides)
        try container.encodeIfPresent(darkOverrides, forKey: .darkOverrides)
        try container.encodeIfPresent(shapeStyle, forKey: .shapeStyle)
        try container.encodeIfPresent(cardRadius, forKey: .cardRadius)
        try container.encodeIfPresent(controlRadius, forKey: .controlRadius)
        try container.encodeIfPresent(shadowStrength, forKey: .shadowStrength)
        try container.encodeIfPresent(labelStyle, forKey: .labelStyle)
        try container.encodeIfPresent(schemaVersion, forKey: .schemaVersion)
    }

    public var primaryAccent: Color { Color(hex: primaryAccentHex) }
    public var secondaryAccent: Color { Color(hex: secondaryAccentHex) }
    public var actionTint: Color {
        if isMonochrome {
            return Color(nsColor: NSColor(name: nil) { appearance in
                let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
                return isDark ? NSColor.white : NSColor(Color(hex: "#14151A"))
            })
        }
        return primaryAccent
    }
    public var buttonBorderTint: Color {
        if isMonochrome {
            return Color(nsColor: NSColor(name: nil) { _ in
                NSColor.white.withAlphaComponent(0.35)
            })
        }
        return primaryAccent.opacity(0.4)
    }
    
    public var wellWashColor: Color {
        Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark, let hex = darkOverrides?.wellHex, !hex.isEmpty {
                return NSColor(Color(hex: hex))
            }
            if !isDark, let hex = lightOverrides?.wellHex, !hex.isEmpty {
                return NSColor(Color(hex: hex))
            }
            if let hex = wellWashHex, !hex.isEmpty {
                return NSColor(Color(hex: hex))
            }
            return isMonochrome ? NSColor.clear : NSColor(primaryAccent).withAlphaComponent(0.016)
        })
    }

    public var primarySurfaceColor: Color {
        if let hex = primarySurfaceHex, !hex.isEmpty { return Color(hex: hex) }
        // Darker in dark appearance so bubbles separate from the window; light keeps the soft fill.
        return Color(nsColor: NSColor(name: nil) { appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            return NSColor.black.withAlphaComponent(isDark ? 0.37 : 0.05)
        })
    }

    public var waveformColor: Color {
        if let hex = waveformHex, !hex.isEmpty { return Color(hex: hex) }
        return isMonochrome ? Color.secondary : primaryAccent
    }

    public var customCardBorderColor: Color {
        if let hex = cardBorderHex, !hex.isEmpty { return Color(hex: hex) }
        return cardBorder()
    }

    public var customBadgeFillColor: Color {
        if let hex = badgeFillHex, !hex.isEmpty { return Color(hex: hex) }
        return badgeFill()
    }

    public func sectionAccent(for section: CadenceSection) -> Color {
        if isMonochrome { return Color.secondary }
        switch section {
        case .dailyPulse, .moodStudio, .managedPlaylists:
            return primaryAccent
        case .quickVibes, .telemetry:
            return secondaryAccent
        }
    }

    /// Extra darkening for outer card containers is cleared in soft restyle.
    public var outerCardShade: Color {
        Color.clear
    }

    public var cardBackgroundOverlay: Color {
        if let hex = primarySurfaceHex, !hex.isEmpty { return Color.clear }
        if isMonochrome { return Color.clear }
        return primaryAccent.opacity(0.025)
    }

    public func cardBorder(isSelected: Bool = false) -> Color {
        if isSelected {
            return isMonochrome ? Color.primary.opacity(0.40) : primaryAccent.opacity(0.50)
        }
        return hairline
    }

    public var selectionWash: Color {
        if isMonochrome { return Color.primary.opacity(0.08) }
        return primaryAccent.opacity(0.10)
    }

    public var segmentedSelectedBackground: Color {
        primaryAccent
    }

    public var segmentedSelectedForeground: Color {
        if isMonochrome {
            return Color(nsColor: NSColor(name: nil) { appearance in
                let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
                return isDark ? NSColor.black : NSColor.white
            })
        }
        return Color.white
    }

    public func badgeFill(isSecondary: Bool = false) -> Color {
        if !isSecondary, let hex = badgeFillHex, !hex.isEmpty {
            return Color(hex: hex)
        }
        if isMonochrome { return Color.primary.opacity(0.08) }
        let base = isSecondary ? secondaryAccent : primaryAccent
        return Color(nsColor: NSColor(name: nil) { appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            return NSColor(base).withAlphaComponent(isDark ? 0.14 : 0.18)
        })
    }

    public func badgeBorder(isSecondary: Bool = false) -> Color {
        if isMonochrome { return Color.primary.opacity(0.18) }
        return (isSecondary ? secondaryAccent : primaryAccent).opacity(0.28)
    }

    public func badgeText(isSecondary: Bool = false) -> Color {
        if isMonochrome { return isSecondary ? Color.secondary : Color.primary }
        return isSecondary ? readableSecondaryAccent : readableAccent
    }

    // MARK: - Synthesis & Waveform Helpers
    public var secondaryActionTint: Color {
        isMonochrome ? Color.secondary : secondaryAccent
    }

    public var progressGradientColors: [Color] {
        if isMonochrome {
            return [Color.primary, Color.secondary, Color.primary.opacity(0.6)]
        }
        return [actionTint, secondaryActionTint, waveformColor]
    }

    public func waveformBarColor(at index: Int) -> Color {
        if isMonochrome {
            return index == 2 ? Color.primary : Color.secondary
        }
        switch index {
        case 2: // Center peak bar
            return waveformColor
        case 1, 3: // Inner flanking bars
            return actionTint
        default: // Outer flanking bars (0, 4)
            return secondaryActionTint
        }
    }

    // MARK: - Built-in Studio Presets
    public static let cadenceSignature = ThemePalette(
        id: "cadenceSignature",
        displayName: "Continuum Amber",
        subtitle: "Warm vacuum-tube amber & brushed copper",
        iconName: "play.circle.fill",
        primaryAccentHex: "#D69438",
        secondaryAccentHex: "#BD7A52",
        lightOverrides: .cadenceSignatureLight,
        darkOverrides: .cadenceSignatureDark,
        shapeStyle: .soft
    )

    public static let electricPulse = ThemePalette(
        id: "electricPulse",
        displayName: "Mastering Console",
        subtitle: "Desaturated studio teal & slate blue",
        iconName: "slider.vertical.3",
        primaryAccentHex: "#42A8C2",
        secondaryAccentHex: "#618ABC",
        lightOverrides: .electricPulseLight,
        darkOverrides: .electricPulseDark,
        shapeStyle: .soft
    )

    public static let vinylLounge = ThemePalette(
        id: "vinylLounge",
        displayName: "Vinyl & Warm Tube",
        subtitle: "Rich bourbon terracotta & warm brass",
        iconName: "opticaldisc.fill",
        primaryAccentHex: "#C76B57",
        secondaryAccentHex: "#C29961",
        lightOverrides: .vinylLoungeLight,
        darkOverrides: .vinylLoungeDark,
        shapeStyle: .soft
    )

    public static let synthwaveDusk = ThemePalette(
        id: "synthwaveDusk",
        displayName: "Analog Synth Dusk",
        subtitle: "Muted amethyst violet & sunset rose",
        iconName: "waveform.path.ecg",
        primaryAccentHex: "#9E75C7",
        secondaryAccentHex: "#BD7094",
        lightOverrides: .synthwaveDuskLight,
        darkOverrides: .synthwaveDuskDark,
        shapeStyle: .soft
    )

    public static let nordicMinimalist = ThemePalette(
        id: "nordicMinimalist",
        displayName: "Nordic Soundstage",
        subtitle: "Fjord slate indigo & cool ice mist",
        iconName: "hifispeaker.2.fill",
        primaryAccentHex: "#7085C7",
        secondaryAccentHex: "#7A9EBD",
        lightOverrides: .nordicMinimalistLight,
        darkOverrides: .nordicMinimalistDark,
        shapeStyle: .soft
    )

    public static let jadeAcoustics = ThemePalette(
        id: "jadeAcoustics",
        displayName: "Studio Monitor Sage",
        subtitle: "Acoustic foam sage & seafoam slate",
        iconName: "headphones",
        primaryAccentHex: "#52A88A",
        secondaryAccentHex: "#66999E",
        lightOverrides: .jadeAcousticsLight,
        darkOverrides: .jadeAcousticsDark,
        shapeStyle: .soft
    )

    public static let minimalMonochrome = ThemePalette(
        id: "minimalMonochrome",
        displayName: "Darkroom Monochrome",
        subtitle: "Neutral distraction-free studio grayscale",
        iconName: "circle.lefthalf.filled",
        primaryAccentHex: "#FFFFFF",
        secondaryAccentHex: "#8E8E93",
        isMonochrome: true,
        cardBorderHex: "#28282b",
        badgeFillHex: "#1e1e20",
        primarySurfaceHex: "#141416",
        textColorHex: "#FFFFFF",
        lightOverrides: ThemeModeOverrides(
            canvasHex: "#f5f5f5",
            sidebarHex: "#fafafa",
            cardHex: "#ffffff",
            borderHex: "#e5e5e5",
            badgeFillHex: "#ecece8",
            wellHex: "#f0ede8",
            accentHex: "#14151A",
            textHex: "#14151A"
        ),
        darkOverrides: ThemeModeOverrides(
            canvasHex: "#0a0a0b",
            sidebarHex: "#111113",
            cardHex: "#141416",
            borderHex: "#28282b",
            badgeFillHex: "#1e1e20",
            wellHex: "#0e0e10",
            accentHex: "#FFFFFF",
            textHex: "#FFFFFF"
        ),
        shapeStyle: .soft
    )

    public static let parchment = ThemePalette(
        id: "parchment",
        displayName: "Parchment & Charcoal",
        subtitle: "Warm tactile paper & darkroom charcoal",
        iconName: "doc.plaintext.fill",
        primaryAccentHex: "#8C5E3C",
        secondaryAccentHex: "#6B5B52",
        lightOverrides: ThemeModeOverrides(
            canvasHex: "#e5e4e0",
            sidebarHex: "#dedcd7",
            cardHex: "#f5f4f0",
            borderHex: "#d4d2cc",
            badgeFillHex: "#dedcd7",
            wellHex: "#dedcd7",
            accentHex: "#8C5E3C"
        ),
        darkOverrides: ThemeModeOverrides(
            canvasHex: "#141412",
            sidebarHex: "#191916",
            cardHex: "#1d1d1a",
            borderHex: "#2c2c27",
            badgeFillHex: "#252521",
            wellHex: "#161613",
            accentHex: "#D4A373"
        ),
        shapeStyle: .sharp,
        cardRadius: 4,
        controlRadius: 4
    )

    public static let allBuiltInPresets: [ThemePalette] = [
        cadenceSignature,
        electricPulse,
        vinylLounge,
        synthwaveDusk,
        nordicMinimalist,
        jadeAcoustics,
        minimalMonochrome,
        parchment
    ]

    public static let plexSignature: ThemePalette = cadenceSignature

    public static var allCases: [ThemePalette] {
        ThemeManager.shared.allPalettes
    }
}

