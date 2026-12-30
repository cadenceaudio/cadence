import SwiftUI
import AppKit

/// Unified server branding presence pill for multi-destination music libraries
public struct ServerPresencePill: View {
    public let server: String
    public let webUrl: String?
    public let isInteractive: Bool

    public init(server: String, webUrl: String? = nil, isInteractive: Bool = false) {
        self.server = server.lowercased().trimmingCharacters(in: .whitespacesAndNewlines)
        self.webUrl = webUrl
        self.isInteractive = isInteractive
    }

    public var body: some View {
        if isInteractive, let raw = webUrl, let url = URL(string: raw), !raw.isEmpty {
            Button(action: {
                NSWorkspace.shared.open(url)
            }) {
                pillContent
            }
            .buttonStyle(.plain)
            .help("Open in \(displayName)")
        } else {
            pillContent
        }
    }

    private var pillContent: some View {
        HStack(spacing: 3.5) {
            Image(systemName: iconName)
                .font(.system(size: 8, weight: .bold))
                .foregroundColor(brandColor)

            Text(displayName)
                .font(.system(size: 9.5, weight: .semibold))
                .foregroundColor(brandColor.opacity(0.95))

            if isInteractive && webUrl != nil {
                Image(systemName: "arrow.up.right")
                    .font(.system(size: 7, weight: .bold))
                    .foregroundColor(brandColor.opacity(0.7))
            }
        }
        .padding(.horizontal, 6)
        .padding(.vertical, 2.5)
        .background(
            RoundedRectangle(cornerRadius: 4.5)
                .fill(brandColor.opacity(0.12))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 4.5)
                .stroke(brandColor.opacity(0.35), lineWidth: 0.6)
        )
    }

    private var displayName: String {
        switch server {
        case "plex": return "Plex"
        case "navidrome": return "Navidrome"
        case "jellyfin": return "Jellyfin"
        default: return server.capitalized
        }
    }

    private var iconName: String {
        switch server {
        case "plex": return "play.square.fill"
        case "navidrome": return "opticaldisc.fill"
        case "jellyfin": return "tv.fill"
        default: return "server.rack"
        }
    }

    private var brandColor: Color {
        switch server {
        case "plex": return Color(red: 0.88, green: 0.55, blue: 0.18) // Plex Amber
        case "navidrome": return Color(red: 0.22, green: 0.68, blue: 0.88) // Navidrome Cyan
        case "jellyfin": return Color(red: 0.65, green: 0.40, blue: 0.88) // Jellyfin Purple
        default: return .secondary
        }
    }
}
