import SwiftUI
import AppKit

// MARK: - Corner Roles & Radii Resolution

public enum ThemeCornerRole: Equatable, Hashable {
    case card
    case control
    case nested
}

public extension ThemePalette {
    /// Resolves the appropriate corner radius for the specified component role.
    func radius(for role: ThemeCornerRole) -> CGFloat {
        switch role {
        case .card:
            return cardRadius ?? (shapeStyle ?? .soft).cardRadius
        case .control:
            return controlRadius ?? (shapeStyle ?? .soft).controlRadius
        case .nested:
            return (shapeStyle ?? .soft).nestedRadius
        }
    }

    /// Continuous RoundedRectangle matching the theme's role radius.
    func shape(for role: ThemeCornerRole) -> RoundedRectangle {
        RoundedRectangle(cornerRadius: radius(for: role), style: .continuous)
    }
}

// MARK: - Section Label Styling

public struct ThemeSectionLabelModifier: ViewModifier {
    public var style: ThemeLabelStyle?

    public init(style: ThemeLabelStyle? = nil) {
        self.style = style
    }

    public func body(content: Content) -> some View {
        let effectiveStyle = style ?? ThemeManager.shared.activePalette.labelStyle ?? .caps
        switch effectiveStyle {
        case .caps:
            content
                .font(.system(size: 11, weight: .semibold))
                .tracking(0.44)
                .textCase(.uppercase)
        case .normal:
            content
                .font(.system(size: 11, weight: .semibold))
        }
    }
}

// MARK: - Card & Well Surface Modifiers

public struct ThemeCardModifier: ViewModifier {
    public let theme: AppTheme
    public var isSelected: Bool
    public var cornerRadius: CGFloat?

    public init(theme: AppTheme, isSelected: Bool = false, cornerRadius: CGFloat? = nil) {
        self.theme = theme
        self.isSelected = isSelected
        self.cornerRadius = cornerRadius
    }

    public func body(content: Content) -> some View {
        let r = cornerRadius ?? theme.radius(for: .card)
        let shadowColor = theme.cardShadowColor

        return content
            .background(
                RoundedRectangle(cornerRadius: r, style: .continuous)
                    .fill(theme.cardSurface)
                    .overlay(
                        RoundedRectangle(cornerRadius: r, style: .continuous)
                            .fill(isSelected ? theme.selectionWash : (theme.wellWashHex != nil ? theme.wellWashColor : theme.cardBackgroundOverlay))
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: r, style: .continuous)
                            .fill(theme.outerCardShade)
                    )
                    .shadow(color: shadowColor, radius: 3, x: 0, y: 1)
            )
            .overlay(
                RoundedRectangle(cornerRadius: r, style: .continuous)
                    .stroke(theme.cardBorder(isSelected: isSelected), lineWidth: isSelected ? 1.5 : 1)
            )
    }
}

public struct RecessedBubbleWellModifier: ViewModifier {
    public var theme: AppTheme? = nil
    public var accentColor: Color? = nil
    public var washColor: Color = Color.clear
    public var cornerRadius: CGFloat? = nil

    public init(theme: AppTheme? = nil, accentColor: Color? = nil, washColor: Color = Color.clear, cornerRadius: CGFloat? = nil) {
        self.theme = theme
        self.accentColor = accentColor
        self.washColor = washColor
        self.cornerRadius = cornerRadius
    }

    public func body(content: Content) -> some View {
        let currentTheme = theme ?? ThemeManager.shared.activePalette
        let baseSurface = currentTheme.cardSurface
        let effectiveWash = washColor != .clear ? washColor : currentTheme.wellWashColor
        let strokeColor = (currentTheme.cardBorderHex != nil) ? currentTheme.customCardBorderColor : nil
        let r = cornerRadius ?? currentTheme.radius(for: .nested)

        content
            .padding(11)
            .recessedWellBackground(
                baseSurface: baseSurface,
                washColor: effectiveWash,
                accentColor: accentColor,
                strokeColor: strokeColor,
                cornerRadius: r
            )
    }
}

// MARK: - View Extension Shortcuts

public extension View {
    func themeCard(theme: AppTheme, isSelected: Bool = false, cornerRadius: CGFloat? = nil) -> some View {
        modifier(ThemeCardModifier(theme: theme, isSelected: isSelected, cornerRadius: cornerRadius))
    }

    func recessedBubbleWell(theme: AppTheme? = nil, accentColor: Color? = nil, washColor: Color = .clear, cornerRadius: CGFloat? = nil) -> some View {
        modifier(RecessedBubbleWellModifier(theme: theme, accentColor: accentColor, washColor: washColor, cornerRadius: cornerRadius))
    }

    func themeCorner(_ role: ThemeCornerRole, theme: ThemePalette? = nil) -> some View {
        let palette = theme ?? ThemeManager.shared.activePalette
        let r = palette.radius(for: role)
        return self.clipShape(RoundedRectangle(cornerRadius: r, style: .continuous))
    }

    func themePill(theme: ThemePalette? = nil) -> some View {
        let palette = theme ?? ThemeManager.shared.activePalette
        let r = palette.radius(for: .control)
        return self.clipShape(RoundedRectangle(cornerRadius: r, style: .continuous))
    }

    func themeSectionLabel(style: ThemeLabelStyle? = nil) -> some View {
        modifier(ThemeSectionLabelModifier(style: style))
    }
}
