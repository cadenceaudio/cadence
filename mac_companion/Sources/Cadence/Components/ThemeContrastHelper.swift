import SwiftUI
import AppKit

public struct ThemeContrastHelper {
    public static func relativeLuminance(of color: NSColor) -> CGFloat {
        guard let rgb = color.usingColorSpace(.sRGB) else { return 0.5 }
        func adjust(_ c: CGFloat) -> CGFloat {
            c <= 0.03928 ? c / 12.92 : pow((c + 0.055) / 1.055, 2.4)
        }
        let r = adjust(rgb.redComponent)
        let g = adjust(rgb.greenComponent)
        let b = adjust(rgb.blueComponent)
        return 0.2126 * r + 0.7152 * g + 0.0722 * b
    }

    public static func contrastRatio(_ c1: NSColor, _ c2: NSColor) -> CGFloat {
        let l1 = relativeLuminance(of: c1)
        let l2 = relativeLuminance(of: c2)
        let lighter = max(l1, l2)
        let darker = min(l1, l2)
        return (lighter + 0.05) / (darker + 0.05)
    }

    public static func contrastRatio(foreground: Color, background: Color) -> CGFloat {
        let fg = NSColor(foreground)
        let bg = NSColor(background)
        return contrastRatio(fg, bg)
    }
}

public struct ContrastWarningChip: View {
    public let ratio: CGFloat
    public let modeName: String

    public init(ratio: CGFloat, modeName: String) {
        self.ratio = ratio
        self.modeName = modeName
    }

    public var body: some View {
        if ratio < 4.5 {
            HStack(spacing: 4) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .font(.system(size: 9))
                Text("\(modeName): Accent contrast \(String(format: "%.1f", ratio)):1 on card (min 4.5:1)")
                    .font(.cadenceSystem(size: 9.5, weight: .semibold))
            }
            .foregroundColor(.orange)
            .padding(.horizontal, 7)
            .padding(.vertical, 3)
            .background(Color.orange.opacity(0.12))
            .themePill()
            .help("WCAG AA requires at least 4.5:1 contrast for normal body text against its background surface.")
        }
    }
}
