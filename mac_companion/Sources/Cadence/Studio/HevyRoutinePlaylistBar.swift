import SwiftUI

/// Presence strip and quick actions for an existing Fit routine playlist.
struct HevyRoutinePlaylistBar: View {
    @ObservedObject var state: AppStateManager
    let routine: HevyRoutineItem
    let isCuratingThis: Bool

    private var destinationLabel: String {
        if !routine.destinations.isEmpty {
            return routine.destinations.map { d in
                switch d.lowercased() {
                case "plex": return "Plex"
                case "navidrome": return "Navidrome"
                case "jellyfin": return "Jellyfin"
                default: return d.capitalized
                }
            }.joined(separator: " · ")
        }
        return "Playlist"
    }

    var body: some View {
        if !routine.existingPlaylistTitle.isEmpty {
            HStack(spacing: 8) {
                if isCuratingThis {
                    ProgressView()
                        .controlSize(.mini)
                } else {
                    Text("♫")
                        .font(.cadenceSystem(size: 10, weight: .bold))
                        .foregroundColor(.green)
                }

                // Clickable destination summary button opening Playlist Inspector
                Button(action: {
                    PlaylistInspectorWindowController.shared.show(
                        playlist: state.inspectorItem(forHevyRoutine: routine),
                        state: state
                    )
                }) {
                    Text(destinationLabel)
                        .font(.cadenceSystem(size: 9.5, weight: .semibold))
                        .foregroundColor(.green)
                        .lineLimit(1)
                }
                .buttonStyle(.plain)
                .help(routine.existingPlaylistTitle)

                if !isCuratingThis, routine.playlistPushedAt > 0 {
                    let genEpoch = Double(routine.playlistPushedAt)
                    let sameDayAsEdit = HevyRoutineDateFormatting.isSameLocalDay(epoch: genEpoch, isoRaw: routine.updatedAt)
                    let genLabel = HevyRoutineDateFormatting.shortLabel(epoch: genEpoch, includeTime: sameDayAsEdit)
                    let genTip = HevyRoutineDateFormatting.fullTooltip(epoch: genEpoch)
                    Text("·")
                        .font(.cadenceSystem(size: 8))
                        .foregroundColor(.secondary.opacity(0.45))
                    Text("Last generated \(genLabel)")
                        .font(.cadenceSystem(size: 9.5))
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                        .help("Last generated: \(genTip)")
                }

                if isCuratingThis {
                    Text("• Re-rolling fresh tracks...")
                        .font(.cadenceSystem(size: 9, weight: .semibold))
                        .foregroundColor(.orange)
                } else {
                    // Main Review Button
                    Button(action: {
                        PlaylistInspectorWindowController.shared.show(
                            playlist: state.inspectorItem(forHevyRoutine: routine),
                            state: state
                        )
                    }) {
                        HStack(spacing: 3) {
                            Text("Review")
                                .font(.cadenceSystem(size: 9, weight: .bold))
                            Image(systemName: "chevron.right")
                                .font(.cadenceSystem(size: 7, weight: .bold))
                        }
                        .padding(.horizontal, 6)
                        .padding(.vertical, 3)
                        .frame(minHeight: 24)
                        .background(RoundedRectangle(cornerRadius: 4).fill(state.currentTheme.actionTint.opacity(0.18)))
                        .foregroundColor(state.currentTheme.actionTint)
                    }
                    .buttonStyle(.plain)
                    .help("Review tracklist, sonic bridges & star ratings for '\(routine.existingPlaylistTitle)'")

                    // Archive Icon Button
                    if let arch = state.archiveEntry(forHevyRoutine: routine) {
                        Button(action: {
                            state.openInArchive(arch)
                        }) {
                            Image(systemName: "archivebox")
                                .font(.cadenceSystem(size: 10, weight: .semibold))
                                .frame(width: 24, height: 24)
                                .contentShape(Rectangle())
                                .foregroundColor(.blue)
                        }
                        .buttonStyle(.plain)
                        .help("Open in Generation Archive")
                    }
                }

                Spacer()
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(RoundedRectangle(cornerRadius: 5).fill(Color.green.opacity(0.04)))
            .overlay(RoundedRectangle(cornerRadius: 5).stroke(Color.green.opacity(0.2), lineWidth: 1))
            .contextMenu {
                if !routine.plexWebUrl.isEmpty {
                    Button("Open in Plex") {
                        state.openInBrowser(routine.plexWebUrl)
                    }
                }
                if !routine.navidromeWebUrl.isEmpty {
                    Button("Open in Navidrome") {
                        state.openInBrowser(routine.navidromeWebUrl)
                    }
                }
                if !routine.jellyfinWebUrl.isEmpty {
                    Button("Open in Jellyfin") {
                        state.openInBrowser(routine.jellyfinWebUrl)
                    }
                }
                if routine.plexWebUrl.isEmpty && routine.navidromeWebUrl.isEmpty && routine.jellyfinWebUrl.isEmpty,
                   !routine.existingPlaylistWebUrl.isEmpty {
                    Button("Open in Web Player") {
                        state.openInBrowser(routine.existingPlaylistWebUrl)
                    }
                }
            }
        }
    }
}
