import SwiftUI

/// Small chip showing how retention treats a playlist (from the playlist registry kind).
/// Unclassified playlists ("") show nothing: Cadence never auto-deletes those.
struct PlaylistKindChip: View {
    let kind: String

    private var label: String? {
        switch kind {
        case "continuous": return "Kept"
        case "daily": return "Daily rotation"
        case "managed": return "Rotates by limit"
        default: return nil
        }
    }

    private var help: String {
        switch kind {
        case "continuous": return "Continuous playlist: replaced in place each day, never rotated or pruned."
        case "daily": return "Daily playlist: removed after the Daily retention window."
        case "managed": return "Managed playlist: oldest are pruned beyond the AI playlist retention limit."
        default: return ""
        }
    }

    var body: some View {
        if let label {
            Text(label)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .truncationMode(.tail)
                .padding(.horizontal, 5)
                .padding(.vertical, 1)
                .background(Capsule().fill(Color.secondary.opacity(0.14)))
                .help(help)
        }
    }
}
