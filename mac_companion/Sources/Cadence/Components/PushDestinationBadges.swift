import SwiftUI
import AppKit

/// Capsule badge per server a playlist was just pushed to.
struct PushDestinationBadges: View {
    let destinations: [String]

    var body: some View {
        ForEach(destinations, id: \.self) { dest in
            let kind = ServerKind.match(dest)
            let color = kind?.brandColor ?? .purple
            HStack(spacing: 2) {
                Image(systemName: kind?.icon ?? "music.note")
                    .font(.cadenceSystem(size: 8))
                Text(dest)
                    .font(.cadenceSystem(size: 8.5, weight: .semibold))
                    .lineLimit(1)
            }
            .fixedSize()
            .padding(.horizontal, 4.5)
            .padding(.vertical, 1.5)
            .background(Capsule().fill(color.opacity(0.18)))
            .foregroundColor(color)
        }
    }
}

/// "Open Plexamp / Navidrome / Jellyfin" quick links shown under a push confirmation.
struct PushOpenLinksRow: View {
    @ObservedObject var state: AppStateManager
    let destinations: [String]

    private func pushed(_ kind: ServerKind) -> Bool {
        destinations.contains { ServerKind.match($0) == kind }
    }

    private var links: [(label: String, url: URL, color: Color)] {
        var out: [(String, URL, Color)] = []
        if pushed(.plex), let url = URL(string: "plexamp://") {
            out.append(("Open Plexamp", url, .orange))
        }
        if pushed(.navidrome), let url = URL(string: state.navidromeUrl), !state.navidromeUrl.isEmpty {
            out.append(("Open Navidrome", url, .cyan))
        }
        if pushed(.jellyfin), let url = URL(string: state.jellyfin.url), !state.jellyfin.url.isEmpty {
            out.append(("Open Jellyfin", url, ServerKind.jellyfin.brandColor))
        }
        return out
    }

    var body: some View {
        if !links.isEmpty {
            HStack(spacing: 8) {
                ForEach(links, id: \.label) { link in
                    Button(action: { NSWorkspace.shared.open(link.url) }) {
                        HStack(spacing: 3) {
                            Image(systemName: "arrow.up.right.square")
                                .font(.cadenceSystem(size: 9))
                            Text(link.label)
                                .font(.cadenceSystem(size: 9.5, weight: .medium))
                                .lineLimit(1)
                        }
                    }
                    .buttonStyle(.plain)
                    .foregroundColor(link.color)
                }
            }
            .padding(.top, 2)
        }
    }
}
