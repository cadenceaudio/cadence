import Foundation

extension PendingTrackItem {
    /// Badge text for a bridge track, by the backend that supplied it.
    public var bridgeBadgeLabel: String {
        switch sonicProvider ?? "" {
        case "audiomuse": return "AUDIOMUSE SOUND MATCH"
        case "plex": return "PLEX SONIC"
        case "navidrome": return "NAVIDROME MATCH"
        case "plex+audiomuse": return "PLEX + AUDIOMUSE"
        default: return "SOUND-ALIKE BRIDGE"
        }
    }
}
