import SwiftUI

/// Identifies which server(s) and optional genre a destructive "Remove" confirmation is for.
public struct CadencePicksRemoveTarget: Identifiable {
    public let id: String
    public let serverIds: [String]
    public let label: String
    public let genre: String?
}

extension CadencePicksStudioTab {
    func pickDetail(_ pick: CadencePick) -> some View {
        VStack(alignment: .leading, spacing: spacing.innerSpacing) {
            detailHeader(pick)
            placementRow(pick)
            ForEach(Array(pick.tracks.enumerated()), id: \.element.id) { index, track in
                PickMixTrackRow(track: track, index: index, repoPath: state.repoPath)
                Divider().opacity(0.3)
            }
        }
        .padding(spacing.cardPadding)
        .artTintedSurface(
            artist: pick.tracks.first?.artist,
            album: pick.tracks.first?.album,
            ratingKey: pick.tracks.first?.ratingKey,
            state: state,
            baseColor: state.currentTheme.cardSurface
        )
        .clipShape(state.currentTheme.shape(for: .card))
        .overlay(
            state.currentTheme.shape(for: .card)
                .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
        )
    }

    private func detailHeader(_ pick: CadencePick) -> some View {
        ViewThatFits(in: .horizontal) {
            HStack(alignment: .top, spacing: 10) {
                detailTitleBlock(pick)
                Spacer(minLength: 8)
                HStack(spacing: 6) {
                    sendButtons(pick)
                    pinHideButtons(pick)
                }
                .fixedSize()
            }
            VStack(alignment: .leading, spacing: 8) {
                detailTitleBlock(pick)
                FlowLayout(horizontalSpacing: 6, verticalSpacing: 6) {
                    sendButtons(pick)
                    pinHideButtons(pick)
                }
            }
        }
    }

    private func detailTitleBlock(_ pick: CadencePick) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(pick.genre).font(.cadenceSystem(size: 14, weight: .bold))
            Text("\(pick.trackCount) tracks, \(pick.artistCount) artists" + (pick.parent.map { ", in \($0)" } ?? ""))
                .font(.caption).foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func matchesPickGenre(_ entryGenre: String, _ pickGenre: String) -> Bool {
        let norm: (String) -> String = {
            $0.replacingOccurrences(of: "\u{2011}", with: "-")
                .trimmingCharacters(in: .whitespacesAndNewlines)
                .lowercased()
        }
        return norm(entryGenre) == norm(pickGenre)
    }

    private func sendButtons(_ pick: CadencePick) -> some View {
        let active = activePicksServers.map { ServerSendRemoveActions.ServerRef(id: $0.id, label: $0.label) }
        let present = activePicksServers.compactMap { sv -> ServerSendRemoveActions.ServerRef? in
            let rows = cache.picksServerStatus[sv.id] ?? []
            return rows.contains { matchesPickGenre($0.genre, pick.genre) }
                ? ServerSendRemoveActions.ServerRef(id: sv.id, label: sv.label)
                : nil
        }
        let extraRemove = activePicksServers.compactMap { sv -> ServerSendRemoveActions.ExtraRemoveItem? in
            let rows = cache.picksServerStatus[sv.id] ?? []
            guard rows.count > 1 else { return nil }
            return ServerSendRemoveActions.ExtraRemoveItem(
                id: "all-\(sv.id)",
                title: "Remove all Picks from \(sv.label)"
            ) {
                removeConfirmTarget = CadencePicksRemoveTarget(
                    id: "all-\(sv.id)", serverIds: [sv.id], label: sv.label, genre: nil
                )
            }
        }
        return ServerSendRemoveActions(
            activeServers: active,
            presentServers: present,
            extraRemoveItems: extraRemove,
            sendHelp: "Replaces your single Picks playlist on that server",
            onSend: { sendPick(pick.genre, to: $0) },
            onRemove: { ids, label in
                removeConfirmTarget = CadencePicksRemoveTarget(
                    id: "\(pick.genre)-\(ids.joined(separator: ","))",
                    serverIds: ids,
                    label: label,
                    genre: pick.genre
                )
            }
        )
    }

    private func pinHideButtons(_ pick: CadencePick) -> some View {
        let isPinned = cache.pinned.contains(pick.genre)
        return HStack(spacing: 6) {
            Button(isPinned ? "Unpin" : "Pin") { setPreference(pick.genre, pinned: !isPinned) }
                .buttonStyle(.bordered).controlSize(.small)
            Button("Hide") { setPreference(pick.genre, hidden: true) }
                .buttonStyle(.bordered).controlSize(.small)
        }
    }

    private func placementRow(_ pick: CadencePick) -> some View {
        FlowLayout(horizontalSpacing: 8, verticalSpacing: 6) {
            ForEach(activePicksServers, id: \.id) { server in
                let rows = cache.picksServerStatus[server.id] ?? []
                let matching = rows.first { matchesPickGenre($0.genre, pick.genre) }
                let others = rows.filter { !matchesPickGenre($0.genre, pick.genre) }
                let labelText: String = {
                    if let match = matching {
                        var parts = ["On \(server.label)"]
                        if let d = PicksMixDateFormatter.shortLabel(epoch: match.pushedAt) { parts.append("Updated \(d)") }
                        var text = parts.joined(separator: " • ")
                        if !others.isEmpty { text += " (+\(others.count) other\(others.count == 1 ? "" : "s"))" }
                        return text
                    }
                    if rows.isEmpty { return "Not on \(server.label)" }
                    return "Not on \(server.label) (\(rows.count) other\(rows.count == 1 ? "" : "s"))"
                }()
                let tooltipText: String = {
                    if rows.isEmpty { return "No Picks playlist on \(server.label)" }
                    let lines = rows.map { row in
                        let when = PicksMixDateFormatter.fullTooltip(epoch: row.pushedAt) ?? "date unknown"
                        return "\(row.genre) — \(when)"
                    }
                    return "Last updated on \(server.label):\n" + lines.joined(separator: "\n")
                }()
                PicksMixStatusPill(
                    text: labelText,
                    isPresent: matching != nil,
                    accent: state.currentTheme.readableAccent,
                    tooltip: tooltipText
                )
                .contextMenu {
                    if !rows.isEmpty {
                        Button("Remove all Picks from \(server.label)", role: .destructive) {
                            removeConfirmTarget = CadencePicksRemoveTarget(
                                id: "all-\(server.id)", serverIds: [server.id], label: server.label, genre: nil
                            )
                        }
                    }
                }
            }
            let isQueued = cache.nextContinuousGenre == pick.genre
            Button(isQueued ? "Queued for Continuous ✓" : "Use in next Continuous") {
                setNextContinuousSeed(pick)
            }
            .buttonStyle(.bordered)
            .tint(isQueued ? state.currentTheme.readableAccent : nil)
            .controlSize(.small)
            .lineLimit(1)
            .fixedSize()
            .help(isQueued ? "Click to clear \(pick.genre) from your next Continuous run"
                           : "Seed your next Continuous Daily Pulse run with tracks from \(pick.genre)")
        }
    }
}
