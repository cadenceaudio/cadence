import SwiftUI
import Foundation

// MARK: - Shape & Label Styling Enums

public enum ThemeShapeStyle: String, Codable, CaseIterable, Equatable, Hashable {
    case soft
    case sharp
    case native

    public var cardRadius: CGFloat {
        switch self {
        case .soft: return 20
        case .sharp: return 4
        case .native: return 10
        }
    }

    public var controlRadius: CGFloat {
        switch self {
        case .soft: return 18
        case .sharp: return 4
        case .native: return 6
        }
    }

    public var nestedRadius: CGFloat {
        switch self {
        case .soft: return 10
        case .sharp: return 3
        case .native: return 6
        }
    }

    public var displayName: String {
        switch self {
        case .soft: return "Soft"
        case .sharp: return "Sharp"
        case .native: return "Native"
        }
    }
}

public enum ThemeLabelStyle: String, Codable, CaseIterable, Equatable, Hashable {
    case caps
    case normal

    public var displayName: String {
        switch self {
        case .caps: return "Tracked Caps"
        case .normal: return "Standard"
        }
    }
}

// MARK: - Per-Mode Color Overrides

public struct ThemeModeOverrides: Codable, Equatable, Hashable {
    public var canvasHex: String?
    public var sidebarHex: String?
    public var cardHex: String?
    public var borderHex: String?
    public var badgeFillHex: String?
    public var wellHex: String?
    public var accentHex: String?
    public var textHex: String?

    public init(
        canvasHex: String? = nil,
        sidebarHex: String? = nil,
        cardHex: String? = nil,
        borderHex: String? = nil,
        badgeFillHex: String? = nil,
        wellHex: String? = nil,
        accentHex: String? = nil,
        textHex: String? = nil
    ) {
        self.canvasHex = canvasHex
        self.sidebarHex = sidebarHex
        self.cardHex = cardHex
        self.borderHex = borderHex
        self.badgeFillHex = badgeFillHex
        self.wellHex = wellHex
        self.accentHex = accentHex
        self.textHex = textHex
    }

    private enum CodingKeys: String, CodingKey {
        case canvasHex, canvas
        case sidebarHex, sidebar
        case cardHex, card
        case borderHex, border
        case badgeFillHex, badgeFill, badge_fill
        case wellHex, well
        case accentHex, accent
        case textHex, text, textColor, textColorHex
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.canvasHex = (try? container.decodeIfPresent(String.self, forKey: .canvasHex))
            ?? (try? container.decodeIfPresent(String.self, forKey: .canvas))
        self.sidebarHex = (try? container.decodeIfPresent(String.self, forKey: .sidebarHex))
            ?? (try? container.decodeIfPresent(String.self, forKey: .sidebar))
        self.cardHex = (try? container.decodeIfPresent(String.self, forKey: .cardHex))
            ?? (try? container.decodeIfPresent(String.self, forKey: .card))
        self.borderHex = (try? container.decodeIfPresent(String.self, forKey: .borderHex))
            ?? (try? container.decodeIfPresent(String.self, forKey: .border))
        self.badgeFillHex = (try? container.decodeIfPresent(String.self, forKey: .badgeFillHex))
            ?? (try? container.decodeIfPresent(String.self, forKey: .badgeFill))
            ?? (try? container.decodeIfPresent(String.self, forKey: .badge_fill))
        self.wellHex = (try? container.decodeIfPresent(String.self, forKey: .wellHex))
            ?? (try? container.decodeIfPresent(String.self, forKey: .well))
        self.accentHex = (try? container.decodeIfPresent(String.self, forKey: .accentHex))
            ?? (try? container.decodeIfPresent(String.self, forKey: .accent))
        self.textHex = (try? container.decodeIfPresent(String.self, forKey: .textHex))
            ?? (try? container.decodeIfPresent(String.self, forKey: .text))
            ?? (try? container.decodeIfPresent(String.self, forKey: .textColor))
            ?? (try? container.decodeIfPresent(String.self, forKey: .textColorHex))
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encodeIfPresent(canvasHex, forKey: .canvasHex)
        try container.encodeIfPresent(sidebarHex, forKey: .sidebarHex)
        try container.encodeIfPresent(cardHex, forKey: .cardHex)
        try container.encodeIfPresent(borderHex, forKey: .borderHex)
        try container.encodeIfPresent(badgeFillHex, forKey: .badgeFillHex)
        try container.encodeIfPresent(wellHex, forKey: .wellHex)
        try container.encodeIfPresent(accentHex, forKey: .accentHex)
        try container.encodeIfPresent(textHex, forKey: .textHex)
    }

    public var isEmpty: Bool {
        canvasHex == nil && sidebarHex == nil && cardHex == nil &&
        borderHex == nil && badgeFillHex == nil && wellHex == nil && accentHex == nil && textHex == nil
    }
}
