import SwiftUI
import AppKit

public enum AppTextScale: Int, CaseIterable, Codable, Identifiable {
    case standard = 0
    case comfortable = 1
    case large = 2
    case extraLarge = 3

    public var id: Int { rawValue }

    public var displayName: String {
        switch self {
        case .standard: return "Default (100%)"
        case .comfortable: return "Comfortable (+1pt)"
        case .large: return "Large (+2pt)"
        case .extraLarge: return "Extra Large (+3pt)"
        }
    }

    public var shortLabel: String {
        switch self {
        case .standard: return "Default"
        case .comfortable: return "+1 pt"
        case .large: return "+2 pt"
        case .extraLarge: return "+3 pt"
        }
    }

    public var headerBadgeTitle: String {
        switch self {
        case .standard: return "0pt"
        case .comfortable: return "+1pt"
        case .large: return "+2pt"
        case .extraLarge: return "+3pt"
        }
    }

    public var iconName: String {
        switch self {
        case .standard: return "textformat.size.smaller"
        case .comfortable: return "textformat.size"
        case .large: return "textformat.size.larger"
        case .extraLarge: return "plus.magnifyingglass"
        }
    }

    public var stepMultiplier: CGFloat { CGFloat(self.rawValue) }

    public func scaledDimension(_ base: CGFloat, incrementPerStep: CGFloat) -> CGFloat {
        base + (stepMultiplier * incrementPerStep)
    }

    /// Dynamic width for Studio & Setup navigation sidebars so titles and subtitles
    /// do not truncate as typography scales up (+0pt to +3pt).
    public func scaledSidebarWidth(base: CGFloat = 265, incrementPerStep: CGFloat = 18) -> CGFloat {
        scaledDimension(base, incrementPerStep: incrementPerStep)
    }

    public func scaledSize(width: CGFloat, height: CGFloat, widthStep: CGFloat) -> CGSize {
        let aspect = height / max(width, 1)
        let newWidth = width + (stepMultiplier * widthStep)
        return CGSize(width: newWidth, height: round(newWidth * aspect))
    }

    public var rawDelta: CGFloat { CGFloat(rawValue) }

    /// Equilibrium-aligned 3-bracket damping curve
    public func scaledSize(for baseSize: CGFloat) -> CGFloat {
        guard rawValue > 0 else { return baseSize }
        if baseSize < 10.0 {
            return baseSize + min(rawDelta * 0.6, 1.75)
        } else if baseSize < 13.0 {
            return baseSize + min(rawDelta * 0.9, 2.75)
        } else {
            return baseSize + (rawDelta * 1.0)
        }
    }
}

public typealias CadenceTextScale = AppTextScale

/// Interface text weight. `.light` (default) steps Bold/Semibold/Medium one weight lighter.
public enum AppTextWeight: Int, CaseIterable, Codable, Identifiable {
    case light = 0
    case standard = 1

    public var id: Int { rawValue }

    public var displayName: String {
        switch self {
        case .light: return "Lighter"
        case .standard: return "Standard"
        }
    }

    public func adjust(_ weight: Font.Weight) -> Font.Weight {
        guard self == .light else { return weight }
        switch weight {
        case .heavy, .black: return .bold
        case .bold: return .semibold
        case .semibold: return .medium
        case .medium: return .regular
        default: return weight
        }
    }
}

// MARK: - SwiftUI Font Extensions
public extension Font {
    static func cadenceSystem(size: CGFloat, weight: Font.Weight = .regular, design: Font.Design = .default) -> Font {
        let scale = ThemeManager.shared.textScale
        let adjusted = ThemeManager.shared.textWeight.adjust(weight)
        return .system(size: scale.scaledSize(for: size), weight: adjusted, design: design)
    }

    static var cadenceCaption2: Font { cadenceSystem(size: 9.5) }
    static var cadenceCaption: Font { cadenceSystem(size: 10.5) }
    static var cadenceFootnote: Font { cadenceSystem(size: 11.0) }
    static var cadenceSubheadline: Font { cadenceSystem(size: 11.5) }
    static var cadenceCallout: Font { cadenceSystem(size: 12.0) }
    static var cadenceBody: Font { cadenceSystem(size: 13.0) }
    static var cadenceHeadline: Font { cadenceSystem(size: 13.0, weight: .semibold) }
    static var cadenceTitle3: Font { cadenceSystem(size: 15.0, weight: .semibold) }
}

// MARK: - Reactive Environment Key
private struct CadenceTextScaleKey: EnvironmentKey {
    static let defaultValue: AppTextScale = .standard
}

public extension EnvironmentValues {
    var cadenceTextScale: AppTextScale {
        get { self[CadenceTextScaleKey.self] }
        set { self[CadenceTextScaleKey.self] = newValue }
    }
}
