import SwiftUI
import AppKit

/// Neutral rounded-border text field style that uses `ThemePalette.inputSurface`
/// instead of `NSColor.textBackgroundColor`, preventing macOS desktop wallpaper tinting.
public struct NeutralRoundedTextFieldStyle: TextFieldStyle {
    private let customSurface: Color?

    public init(theme: ThemePalette? = nil) {
        self.customSurface = theme?.inputSurface
    }

    public func _body(configuration: TextField<Self._Label>) -> some View {
        NeutralRoundedTextFieldContainer(surface: customSurface) {
            configuration.textFieldStyle(.plain)
        }
    }
}

private struct NeutralRoundedTextFieldContainer<Content: View>: View {
    @ObservedObject private var themeManager = ThemeManager.shared
    let surface: Color?
    @ViewBuilder let content: Content

    var body: some View {
        let effectiveSurface = surface ?? themeManager.activePalette.inputSurface
        content
            .padding(.horizontal, 8)
            .padding(.vertical, 5)
            .background(
                RoundedRectangle(cornerRadius: 6, style: .continuous)
                    .fill(effectiveSurface)
            )
            .overlay(
                RoundedRectangle(cornerRadius: 6, style: .continuous)
                    .stroke(Color.primary.opacity(0.14), lineWidth: 1)
            )
    }
}
