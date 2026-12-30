import SwiftUI

/// Interactive Up / OK / Down rating control for a Generation Archive detail header.
struct ArchiveMixRatingControl: View {
    @ObservedObject var state: AppStateManager
    let arch: ArchivedPlaylistItem

    private var isLinked: Bool {
        arch.pulseEntryId != nil || state.dailyPulseEntry(for: arch) != nil
    }

    var body: some View {
        MixRatingButtons(
            state: state,
            selected: state.resolvedArchiveRating(for: arch),
            compact: false,
            isMethodLinked: isLinked
        ) { rating in
            state.rateArchivedPlaylist(arch, rating: rating)
        }
    }
}

/// Interactive Up / OK / Down rating control for an Active on Server detail header or inspector.
struct ActivePlaylistRatingControl: View {
    @ObservedObject var state: AppStateManager
    let playlist: ActiveAIPlaylistItem

    private var isLinked: Bool {
        playlist.pulseEntryId != nil || state.dailyPulseEntry(for: playlist) != nil
    }

    var body: some View {
        MixRatingButtons(
            state: state,
            selected: state.resolvedActivePlaylistRating(for: playlist),
            compact: false,
            isMethodLinked: isLinked
        ) { rating in
            state.rateActivePlaylist(playlist, rating: rating)
        }
    }
}

/// Right-click context menu for rating or clearing a playlist directly from sidebar rows.
struct PlaylistRatingContextMenuModifier: ViewModifier {
    let currentRating: String?
    let onSelect: (String?) -> Void

    func body(content: Content) -> some View {
        content.contextMenu {
            Button {
                onSelect(currentRating == "up" ? nil : "up")
            } label: {
                Label(currentRating == "up" ? "Rated Up ✓" : "Rate Up", systemImage: "hand.thumbsup")
            }
            Button {
                onSelect(currentRating == "ok" ? nil : "ok")
            } label: {
                Label(currentRating == "ok" ? "Rated OK ✓" : "Rate OK", systemImage: "checkmark.circle")
            }
            Button {
                onSelect(currentRating == "down" ? nil : "down")
            } label: {
                Label(currentRating == "down" ? "Rated Down ✓" : "Rate Down", systemImage: "hand.thumbsdown")
            }
            if currentRating != nil {
                Divider()
                Button {
                    onSelect(nil)
                } label: {
                    Label("Clear Rating", systemImage: "xmark.circle")
                }
            }
        }
    }
}

extension View {
    func playlistRatingContextMenu(currentRating: String?, onSelect: @escaping (String?) -> Void) -> some View {
        modifier(PlaylistRatingContextMenuModifier(currentRating: currentRating, onSelect: onSelect))
    }
}

/// Compact read-only rating badge displayed inside left-sidebar Generation Archive rows.
struct ArchiveRatingBadge: View {
    @ObservedObject var state: AppStateManager
    let rating: String?

    var body: some View {
        if let rating {
            Group {
                switch rating {
                case "up":
                    badgeLabel(icon: "hand.thumbsup.fill", text: nil, tint: .green, tooltip: "Rated Up")
                case "ok":
                    badgeLabel(icon: nil, text: "OK", tint: state.currentTheme.readableAccent, tooltip: "Rated OK")
                case "down":
                    badgeLabel(icon: "hand.thumbsdown.fill", text: nil, tint: .orange, tooltip: "Rated Down")
                default:
                    EmptyView()
                }
            }
        }
    }

    private func badgeLabel(icon: String?, text: String?, tint: Color, tooltip: String) -> some View {
        Group {
            if let icon {
                Image(systemName: icon)
                    .font(.cadenceSystem(size: 8.5, weight: .semibold))
            } else if let text {
                Text(text)
                    .font(.cadenceSystem(size: 7.5, weight: .bold))
            }
        }
        .lineLimit(1)
        .fixedSize(horizontal: true, vertical: false)
        .padding(.horizontal, 4.5)
        .padding(.vertical, 1.5)
        .background(tint.opacity(0.16))
        .foregroundColor(tint)
        .cornerRadius(3.5)
        .help(tooltip)
    }
}
