import SwiftUI

public enum AppInterfaceDensity: String, CaseIterable, Codable, Identifiable {
    case comfortable
    case compact

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .comfortable: return "Comfortable"
        case .compact: return "Compact"
        }
    }

    public var shortLabel: String { displayName }

    public var iconName: String {
        switch self {
        case .comfortable: return "rectangle.expand.vertical"
        case .compact: return "rectangle.compress.vertical"
        }
    }
}

/// Shared layout padding & spacing tokens for all Studio tabs, with inverse
/// damping at Large/+2pt and Extra Large/+3pt text scales so wider copy never wraps prematurely.
public struct StudioSpacing: Equatable {
    public let outerPadding: CGFloat
    public let cardPadding: CGFloat
    public let sectionGap: CGFloat
    public let innerSpacing: CGFloat
    public let headerPadding: CGFloat
    public let compactCardPadding: CGFloat

    public static func resolve(density: AppInterfaceDensity, textScale: AppTextScale) -> StudioSpacing {
        let isLargeText = textScale.rawValue >= AppTextScale.large.rawValue
        switch (density, isLargeText) {
        case (.comfortable, false):
            return StudioSpacing(
                outerPadding: 20,
                cardPadding: 16,
                sectionGap: 18,
                innerSpacing: 10,
                headerPadding: 12,
                compactCardPadding: 10
            )
        case (.comfortable, true):
            return StudioSpacing(
                outerPadding: 14,
                cardPadding: 12,
                sectionGap: 14,
                innerSpacing: 8,
                headerPadding: 10,
                compactCardPadding: 9
            )
        case (.compact, false):
            return StudioSpacing(
                outerPadding: 12,
                cardPadding: 11,
                sectionGap: 10,
                innerSpacing: 8,
                headerPadding: 10,
                compactCardPadding: 8
            )
        case (.compact, true):
            return StudioSpacing(
                outerPadding: 9,
                cardPadding: 9,
                sectionGap: 8,
                innerSpacing: 6,
                headerPadding: 8,
                compactCardPadding: 7
            )
        }
    }
}

private struct CadenceStudioSpacingKey: EnvironmentKey {
    static let defaultValue: StudioSpacing = .resolve(density: .comfortable, textScale: .standard)
}

public extension EnvironmentValues {
    var cadenceStudioSpacing: StudioSpacing {
        get { self[CadenceStudioSpacingKey.self] }
        set { self[CadenceStudioSpacingKey.self] = newValue }
    }
}
