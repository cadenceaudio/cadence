import SwiftUI

private struct PushedPickSummary: Identifiable {
    let id: String
    let genre: String
    let latestPushedAt: Int?
    let serverEntries: [(id: String, label: String, entry: CadencePicksServerEntry)]
}

extension CadencePicksStudioTab {
    private func normalizePickGenre(_ raw: String) -> String {
        raw.replacingOccurrences(of: "\u{2011}", with: "-")
            .trimmingCharacters(in: .whitespacesAndNewlines)
            .lowercased()
    }

    private var pushedPickSummaries: [PushedPickSummary] {
        var grouped: [String: (display: String, entries: [(id: String, label: String, entry: CadencePicksServerEntry)])] = [:]
        for sv in activePicksServers {
            for entry in (cache.picksServerStatus[sv.id] ?? []) {
                let key = normalizePickGenre(entry.genre)
                guard !key.isEmpty else { continue }
                let display = entry.genre
                    .replacingOccurrences(of: "\u{2011}", with: "-")
                    .trimmingCharacters(in: .whitespacesAndNewlines)
                if var existing = grouped[key] {
                    existing.entries.append((sv.id, sv.label, entry))
                    grouped[key] = existing
                } else {
                    grouped[key] = (display, [(sv.id, sv.label, entry)])
                }
            }
        }
        return grouped.map { key, value in
            let latest = value.entries.compactMap(\.entry.pushedAt).filter { $0 > 0 }.max()
            return PushedPickSummary(id: key, genre: value.display, latestPushedAt: latest, serverEntries: value.entries)
        }
        .sorted { lhs, rhs in
            let lts = lhs.latestPushedAt ?? 0
            let rts = rhs.latestPushedAt ?? 0
            if lts != rts { return lts > rts }
            return lhs.genre.localizedCaseInsensitiveCompare(rhs.genre) == .orderedAscending
        }
    }

    @ViewBuilder
    var pushedPicksStrip: some View {
        let summaries = pushedPickSummaries
        if !summaries.isEmpty {
            FlowLayout(horizontalSpacing: 6, verticalSpacing: 6) {
                Text("On server:")
                    .font(.caption2.weight(.semibold))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .padding(.vertical, 3)

                ForEach(summaries) { item in
                    let dateLabel = PicksMixDateFormatter.shortLabel(epoch: item.latestPushedAt)
                    let pillText = dateLabel != nil ? "\(item.genre) • \(dateLabel!)" : item.genre
                    let tooltip = "Last pushed to server:\n" + item.serverEntries.map {
                        let when = PicksMixDateFormatter.fullTooltip(epoch: $0.entry.pushedAt) ?? "date unknown"
                        return "\($0.label): \(when)"
                    }.joined(separator: "\n")

                    let resolvedTitle = item.serverEntries.first?.entry.title ?? "[Continuum] - Picks · \(item.genre)"
                    let resolvedPlaylist = state.inspectorItem(
                        forPicksTitle: resolvedTitle,
                        genre: item.genre,
                        pushedAt: item.latestPushedAt,
                        servers: item.serverEntries.map(\.id)
                    )
                    let inTodayGrid = cache.picks.first(where: { normalizePickGenre($0.genre) == item.id })

                    Button(action: {
                        if let match = inTodayGrid {
                            cache.selectedGenre = match.genre
                        } else {
                            PlaylistInspectorWindowController.shared.show(playlist: resolvedPlaylist, state: state)
                        }
                    }) {
                        HStack(spacing: 4) {
                            Image(systemName: "checkmark.circle.fill")
                                .font(.cadenceSystem(size: 9))
                            Text(pillText)
                                .font(.caption2.weight(.medium))
                                .lineLimit(1)
                                .fixedSize(horizontal: true, vertical: false)
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3)
                        .background(state.currentTheme.readableAccent.opacity(0.12))
                        .foregroundColor(state.currentTheme.readableAccent)
                        .clipShape(Capsule())
                    }
                    .buttonStyle(.plain)
                    .help("\(tooltip)\n\nClick to \(inTodayGrid != nil ? "select tile" : "review tracks") • Right-click to update, open, or remove")
                    .contextMenu {
                        Button("Review Tracks…") {
                            PlaylistInspectorWindowController.shared.show(playlist: resolvedPlaylist, state: state)
                        }
                        if !resolvedPlaylist.webUrl.isEmpty {
                            Button("Open in \(resolvedPlaylist.destinations.contains("plex") ? "Plex" : "Web Player")") {
                                state.openInBrowser(resolvedPlaylist.webUrl)
                            }
                        }
                        if let navUrl = resolvedPlaylist.navidromeWebUrl, !navUrl.isEmpty, navUrl != resolvedPlaylist.webUrl {
                            Button("Open in Navidrome") { state.openInBrowser(navUrl) }
                        }
                        if let jfUrl = resolvedPlaylist.jellyfinWebUrl, !jfUrl.isEmpty, jfUrl != resolvedPlaylist.webUrl {
                            Button("Open in Jellyfin") { state.openInBrowser(jfUrl) }
                        }
                        Button("Update \(item.genre) Now") {
                            refreshPushedPicksNow(genre: item.genre)
                        }
                        Divider()
                        ForEach(item.serverEntries, id: \.id) { sv in
                            Button("Remove \(item.genre) from \(sv.label)", role: .destructive) {
                                removeConfirmTarget = CadencePicksRemoveTarget(
                                    id: "\(item.genre)-\(sv.id)",
                                    serverIds: [sv.id],
                                    label: sv.label,
                                    genre: item.genre
                                )
                            }
                        }
                        if item.serverEntries.count > 1 {
                            Button("Remove \(item.genre) from all servers", role: .destructive) {
                                let ids = item.serverEntries.map(\.id)
                                removeConfirmTarget = CadencePicksRemoveTarget(
                                    id: "\(item.genre)-\(ids.joined(separator: ","))",
                                    serverIds: ids,
                                    label: "all servers",
                                    genre: item.genre
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    var picksRailList: some View {
        VStack(alignment: .leading, spacing: max(5, spacing.innerSpacing - 2)) {
            ForEach(cache.picks) { pick in
                pickRailRow(pick)
            }
        }
    }

    var picksGrid: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 150), spacing: spacing.innerSpacing)], spacing: spacing.innerSpacing) {
            ForEach(cache.picks) { pick in
                pickTile(pick)
            }
        }
    }

    private func pickRailRow(_ pick: CadencePick) -> some View {
        let isSelected = pick.genre == (cache.selectedGenre ?? cache.picks.first?.genre)
        let matchingEntries = matchingServerEntries(for: pick)
        let footerText = PicksMixDateFormatter.tileFooterText(
            trackText: "\(pick.trackCount) tracks",
            epochs: matchingEntries.map(\.entry.pushedAt),
            fallbackDate: cache.picksLoadedAt ?? Date()
        )
        let helpSuffix = matchingHelpSuffix(matchingEntries)
        return Button(action: { cache.selectedGenre = pick.genre }) {
            HStack(alignment: .center, spacing: 8) {
                VStack(alignment: .leading, spacing: 2) {
                    Text(pick.genre)
                        .font(.cadenceSystem(size: 12.5, weight: .semibold))
                        .lineLimit(1)
                    Text(pick.reason)
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                }
                Spacer(minLength: 4)
                Text(footerText)
                    .font(.caption2.monospacedDigit())
                    .foregroundColor(matchingEntries.isEmpty ? .cadenceSecondaryText : state.currentTheme.readableAccent)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }
            .padding(.horizontal, spacing.compactCardPadding)
            .padding(.vertical, max(6, spacing.compactCardPadding - 2))
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                state.currentTheme.shape(for: .nested)
                    .fill(isSelected ? state.currentTheme.readableAccent.opacity(0.14) : state.currentTheme.cardSurface)
            )
            .overlay(
                state.currentTheme.shape(for: .nested)
                    .stroke(state.currentTheme.cardBorder(isSelected: isSelected), lineWidth: isSelected ? 1.5 : 1)
            )
        }
        .buttonStyle(.plain)
        .help("\(pick.genre): \(pick.reason)\(helpSuffix)")
    }

    private func matchingServerEntries(for pick: CadencePick) -> [(label: String, entry: CadencePicksServerEntry)] {
        let norm: (String) -> String = {
            $0.replacingOccurrences(of: "\u{2011}", with: "-")
                .trimmingCharacters(in: .whitespacesAndNewlines)
                .lowercased()
        }
        return activePicksServers.compactMap { sv -> (label: String, entry: CadencePicksServerEntry)? in
            guard let entry = (cache.picksServerStatus[sv.id] ?? []).first(where: { norm($0.genre) == norm(pick.genre) }) else {
                return nil
            }
            return (sv.label, entry)
        }
    }

    private func matchingHelpSuffix(_ matchingEntries: [(label: String, entry: CadencePicksServerEntry)]) -> String {
        guard !matchingEntries.isEmpty else { return "" }
        return "\n" + matchingEntries.map { item in
            let when = PicksMixDateFormatter.fullTooltip(epoch: item.entry.pushedAt) ?? "pushed"
            return "Last updated on \(item.label): \(when)"
        }.joined(separator: " • ")
    }

    private func pickTile(_ pick: CadencePick) -> some View {
        let isSelected = pick.genre == (cache.selectedGenre ?? cache.picks.first?.genre)
        let matchingEntries = matchingServerEntries(for: pick)
        let footerText = PicksMixDateFormatter.tileFooterText(
            trackText: "\(pick.trackCount) tracks",
            epochs: matchingEntries.map(\.entry.pushedAt),
            fallbackDate: cache.picksLoadedAt ?? Date()
        )
        let helpSuffix = matchingHelpSuffix(matchingEntries)
        return Button(action: { cache.selectedGenre = pick.genre }) {
            VStack(alignment: .leading, spacing: 2) {
                Text(pick.genre).font(.cadenceSystem(size: 13, weight: .semibold)).lineLimit(1)
                Text(pick.reason).font(.caption2).foregroundColor(.cadenceSecondaryText).lineLimit(2)
                Spacer(minLength: 4)
                Text(footerText)
                    .font(.caption2)
                    .foregroundColor(matchingEntries.isEmpty ? .cadenceSecondaryText : state.currentTheme.readableAccent)
                    .lineLimit(1)
            }
            .padding(spacing.compactCardPadding)
            .frame(maxWidth: .infinity, minHeight: 60, alignment: .topLeading)
            .background(
                state.currentTheme.shape(for: .nested)
                    .fill(isSelected ? state.currentTheme.readableAccent.opacity(0.14) : state.currentTheme.cardSurface)
            )
            .overlay(
                state.currentTheme.shape(for: .nested)
                    .stroke(state.currentTheme.cardBorder(isSelected: isSelected), lineWidth: isSelected ? 1.5 : 1)
            )
        }
        .buttonStyle(.plain)
        .help("\(pick.genre): \(pick.reason)\(helpSuffix)")
    }
}

/// Flow-wrapped chip list for every genre, muted (with a reason tooltip) when it's too thin to be a pick.
struct CadencePicksAllGenresFlow: View {
    let entries: [CadenceAllGenreEntry]

    var body: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 110), spacing: 6)], spacing: 6) {
            ForEach(entries) { entry in
                Text("\(entry.genre) \(entry.tracks)")
                    .font(.caption2)
                    .padding(.horizontal, 7).padding(.vertical, 3)
                    .background(Color.secondary.opacity(entry.eligible ? 0.1 : 0.05))
                    .foregroundColor(entry.eligible ? .primary : .cadenceSecondaryText)
                    .cornerRadius(8)
                    .help(entry.eligible ? "" : "Too few tracks or artists for a pick")
            }
        }
    }
}
