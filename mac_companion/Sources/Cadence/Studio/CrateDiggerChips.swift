import SwiftUI
import AppKit

public extension UnownedArtistDiscovery {
    var categoryBadgeTitle: String {
        switch lineageCategory {
        case "influencer_roots": return "Roots & Influencer"
        case "lateral_peer": return "Missing Peer"
        case "modern_scion": return "Next-Wave Scion"
        default: return lineageCategory.replacingOccurrences(of: "_", with: " ").capitalized
        }
    }

    var categoryBadgeColor: Color {
        switch lineageCategory {
        case "influencer_roots": return .orange
        case "lateral_peer": return .purple
        case "modern_scion": return .blue
        default: return .secondary
        }
    }

    var categoryTextColor: Color {
        Color(nsColor: NSColor(name: nil) { [self] appearance in
            let isDark = appearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
            if isDark {
                return NSColor(self.categoryBadgeColor)
            }
            let base = NSColor(self.categoryBadgeColor).usingColorSpace(.sRGB) ?? NSColor(self.categoryBadgeColor)
            return base.blended(withFraction: 0.40, of: .black) ?? base
        })
    }

    var categoryIcon: String {
        switch lineageCategory {
        case "influencer_roots": return "clock.arrow.circlepath"
        case "lateral_peer": return "person.2.fill"
        case "modern_scion": return "sparkles"
        default: return "music.note"
        }
    }
}
