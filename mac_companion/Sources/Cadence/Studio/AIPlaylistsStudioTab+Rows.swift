import SwiftUI

extension AIPlaylistsStudioTab {
    func serverDestinationBadge(destination: String) -> some View {
        let kind = ServerKind.match(destination)
        let tint: Color = kind?.brandColor ?? .secondary
        let name: String = kind?.displayName ?? destination.capitalized
        let icon: String = kind?.icon ?? "server.rack"

        return HStack(spacing: 2.5) {
            Image(systemName: icon)
                .font(.cadenceSystem(size: 7))
            Text(name)
                .font(.cadenceSystem(size: 8, weight: .bold))
                .lineLimit(1)
                .truncationMode(.tail)
        }
        .padding(.horizontal, 4)
        .padding(.vertical, 1)
        .background(tint.opacity(0.14))
        .foregroundColor(tint)
        .cornerRadius(3)
        .overlay(RoundedRectangle(cornerRadius: 3).stroke(tint.opacity(0.3), lineWidth: 0.5))
        .help(name)
    }

    func playlistRow(_ pl: ActiveAIPlaylistItem, isSelected: Bool) -> some View {
        let durMin = pl.durationMs / 60000
        return VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 5) {
                Text(pl.title)
                    .font(.cadenceSystem(size: 11, weight: isSelected ? .bold : .semibold))
                    .foregroundColor(isSelected ? state.currentTheme.actionTint : .primary)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .help(pl.title)
                Spacer()
                ArchiveRatingBadge(state: state, rating: state.resolvedActivePlaylistRating(for: pl))
                Text("\(pl.trackCount) tracks")
                    .font(.cadenceSystem(size: 9.5))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .fixedSize()
            }

            HStack(spacing: 5) {
                // Server Presence Badges
                if !pl.destinations.isEmpty {
                    ForEach(pl.destinations, id: \.self) { dest in
                        serverDestinationBadge(destination: dest)
                            .layoutPriority(2)
                    }
                    Text("•")
                        .font(.caption2)
                        .foregroundColor(.secondary.opacity(0.4))
                        .fixedSize()
                }

                PlaylistKindChip(kind: pl.kind)
                    .layoutPriority(1)
                Text("~\(durMin)m")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .layoutPriority(2)
                let genTs = pl.updatedAt > 0 ? pl.updatedAt : pl.addedAt
                if genTs > 0 {
                    Text("• \(HevyRoutineDateFormatting.shortLabel(epoch: genTs))")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                        .truncationMode(.tail)
                        .help("Last generated: \(HevyRoutineDateFormatting.fullTooltip(epoch: genTs))")
                }
                if !pl.summary.isEmpty {
                    Text("•")
                        .font(.caption2)
                        .foregroundColor(.secondary.opacity(0.5))
                        .fixedSize()
                    Text(pl.summary)
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                        .truncationMode(.tail)
                        .help(pl.summary)
                }
            }
        }
        .padding(8)
        .background(RoundedRectangle(cornerRadius: 6).fill(isSelected ? state.currentTheme.actionTint.opacity(0.14) : state.currentTheme.cardSurface))
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(isSelected ? state.currentTheme.actionTint.opacity(0.4) : state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
        .playlistRatingContextMenu(currentRating: state.resolvedActivePlaylistRating(for: pl)) { state.rateActivePlaylist(pl, rating: $0) }
    }

    func archivedPlaylistRow(_ item: ArchivedPlaylistItem, isSelected: Bool) -> some View {
        let durMin = item.durationMs / 60000
        let dateStr = formatPushedAt(item.pushedAt)

        return VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 5) {
                Text(item.displayTitle)
                    .help(item.displayTitle)
                    .font(.cadenceSystem(size: 11, weight: isSelected ? .bold : .semibold))
                    .foregroundColor(isSelected ? state.currentTheme.actionTint : .primary)
                    .lineLimit(1)
                    .truncationMode(.tail)
                Spacer()
                ArchiveRatingBadge(state: state, rating: state.resolvedArchiveRating(for: item))
                Text("\(item.trackCount) tracks")
                    .font(.cadenceSystem(size: 9.5))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .fixedSize()
            }

            HStack(spacing: 6) {
                if item.isM3UOnly {
                    Text("M3U")
                        .font(.cadenceSystem(size: 7.5, weight: .bold))
                        .lineLimit(1)
                        .fixedSize()
                        .padding(.horizontal, 4)
                        .padding(.vertical, 1)
                        .background(Color.orange.opacity(0.18))
                        .foregroundColor(.orange)
                        .cornerRadius(3)
                    Text("•")
                        .font(.caption2)
                        .foregroundColor(.secondary.opacity(0.5))
                        .fixedSize()
                }

                if !dateStr.isEmpty {
                    Text(dateStr)
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                        .truncationMode(.tail)
                        .layoutPriority(1)
                    Text("•")
                        .font(.caption2)
                        .foregroundColor(.secondary.opacity(0.5))
                        .fixedSize()
                }

                Text("~\(durMin)m")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .layoutPriority(2)

                if !item.model.isEmpty {
                    Text("•")
                        .font(.caption2)
                        .foregroundColor(.secondary.opacity(0.5))
                        .fixedSize()
                    Text(item.model)
                        .font(.cadenceSystem(size: 8, weight: .bold))
                        .lineLimit(1)
                        .truncationMode(.tail)
                        .padding(.horizontal, 3.5)
                        .padding(.vertical, 1)
                        .background(Color.primary.opacity(0.06))
                        .foregroundColor(.cadenceSecondaryText)
                        .cornerRadius(3)
                        .help(item.model)
                }
            }
        }
        .padding(8)
        .background(RoundedRectangle(cornerRadius: 6).fill(isSelected ? state.currentTheme.actionTint.opacity(0.14) : state.currentTheme.cardSurface))
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(isSelected ? state.currentTheme.actionTint.opacity(0.4) : state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
        .playlistRatingContextMenu(currentRating: state.resolvedArchiveRating(for: item)) { state.rateArchivedPlaylist(item, rating: $0) }
    }
}
