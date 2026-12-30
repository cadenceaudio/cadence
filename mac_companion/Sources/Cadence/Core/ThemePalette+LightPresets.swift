import Foundation

// MARK: - Richer Tinted Light-Mode Presets & Dynamic Wallpaper Helper

public extension ThemeModeOverrides {
    static let cadenceSignatureLight = ThemeModeOverrides(
        canvasHex: "#EDE0CD",
        sidebarHex: "#E5D5BC",
        cardHex: "#F8F2E6",
        borderHex: "#D9C19E",
        badgeFillHex: "#E2CEAE",
        wellHex: "#E4D4BA",
        textHex: "#1C1712"
    )

    static let electricPulseLight = ThemeModeOverrides(
        canvasHex: "#D2E7EB",
        sidebarHex: "#C4DEE5",
        cardHex: "#EAF4F7",
        borderHex: "#A7CCD7",
        badgeFillHex: "#BBD9E2",
        wellHex: "#C4DEE5",
        textHex: "#101A1D"
    )

    static let vinylLoungeLight = ThemeModeOverrides(
        canvasHex: "#ECDAD4",
        sidebarHex: "#E4CDC5",
        cardHex: "#F8EEEA",
        borderHex: "#D6B5AA",
        badgeFillHex: "#DFC3B9",
        wellHex: "#E3CCC4",
        textHex: "#1C1513"
    )

    static let synthwaveDuskLight = ThemeModeOverrides(
        canvasHex: "#E4DBEE",
        sidebarHex: "#DACFE7",
        cardHex: "#F3EEF8",
        borderHex: "#C6B6D8",
        badgeFillHex: "#D3C5E3",
        wellHex: "#D9CDE6",
        textHex: "#18141E"
    )

    static let nordicMinimalistLight = ThemeModeOverrides(
        canvasHex: "#DADFEF",
        sidebarHex: "#CED6EA",
        cardHex: "#EEF1F9",
        borderHex: "#B5BFDC",
        badgeFillHex: "#C5CFE7",
        wellHex: "#CED6EA",
        textHex: "#131620"
    )

    static let jadeAcousticsLight = ThemeModeOverrides(
        canvasHex: "#D6E7E0",
        sidebarHex: "#C8DFD6",
        cardHex: "#ECF5F1",
        borderHex: "#ADCEC0",
        badgeFillHex: "#BFD9CF",
        wellHex: "#C8DFD6",
        textHex: "#111B17"
    )

    /// Synthesizes a cohesive, richly tinted light-mode override set from an extracted accent color.
    static func tintedLight(fromAccent accent: ExtractedRGB) -> ThemeModeOverrides {
        ThemeModeOverrides(
            canvasHex: ExtractedRGB(r: 0.937, g: 0.937, b: 0.937).blended(with: accent, fraction: 0.14).hexString,
            sidebarHex: ExtractedRGB(r: 0.902, g: 0.902, b: 0.902).blended(with: accent, fraction: 0.18).hexString,
            cardHex: ExtractedRGB(r: 0.980, g: 0.980, b: 0.980).blended(with: accent, fraction: 0.07).hexString,
            borderHex: ExtractedRGB(r: 0.839, g: 0.839, b: 0.839).blended(with: accent, fraction: 0.24).hexString,
            badgeFillHex: ExtractedRGB(r: 0.878, g: 0.878, b: 0.878).blended(with: accent, fraction: 0.21).hexString,
            wellHex: ExtractedRGB(r: 0.902, g: 0.902, b: 0.902).blended(with: accent, fraction: 0.18).hexString
        )
    }
}
