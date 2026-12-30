import SwiftUI

/// Links Flow history rows to their Generation Archive entry.
extension AppStateManager {
    private static func instant(_ iso: String) -> Date? {
        let trimmed = iso.replacingOccurrences(of: "\\.[0-9]+", with: "", options: .regularExpression)
        return ISO8601DateFormatter().date(from: trimmed)
    }

    /// The archive entry for a history row: same playlist id when both have one, otherwise the same
    /// title pushed within two minutes (history rows don't always store an id, and Plex/Navidrome
    /// twins are collapsed to one archive entry).
    func archiveEntry(for entry: DailyPulseHistoryEntry) -> ArchivedPlaylistItem? {
        if !entry.playlistId.isEmpty,
           let byId = archivedPlaylists.first(where: { $0.playlistId == entry.playlistId || $0.archiveId == entry.playlistId }) {
            return byId
        }
        guard let rowTime = Self.instant(entry.timestamp) else { return nil }
        return archivedPlaylists
            .filter { $0.title == entry.title }
            .compactMap { item -> (ArchivedPlaylistItem, TimeInterval)? in
                guard let t = Self.instant(item.pushedAt) else { return nil }
                return (item, abs(t.timeIntervalSince(rowTime)))
            }
            .filter { $0.1 <= 120 }
            .min(by: { $0.1 < $1.1 })?.0
    }

    /// Reverse link: finds the Flow history entry corresponding to an archive item.
    func dailyPulseEntry(for item: ArchivedPlaylistItem) -> DailyPulseHistoryEntry? {
        if let pid = item.pulseEntryId, !pid.isEmpty,
           let byEntryId = dailyPulseHistory.first(where: { $0.id == pid }) {
            return byEntryId
        }
        let archTime = Self.instant(item.pushedAt)
        let candidateIds = Set([item.playlistId, item.archiveId].filter { !$0.isEmpty })
        if !candidateIds.isEmpty {
            let idMatches = dailyPulseHistory.filter { candidateIds.contains($0.playlistId) }
            if let archTime {
                if let near = idMatches
                    .compactMap({ entry -> (DailyPulseHistoryEntry, TimeInterval)? in
                        guard let t = Self.instant(entry.timestamp) else { return nil }
                        return (entry, abs(t.timeIntervalSince(archTime)))
                    })
                    .filter({ $0.1 <= 120 })
                    .min(by: { $0.1 < $1.1 })?.0 {
                    return near
                }
            } else if idMatches.count == 1 {
                return idMatches.first
            }
        }
        guard let archTime else { return nil }
        return dailyPulseHistory
            .filter { $0.title == item.title || $0.title == item.displayTitle }
            .compactMap { entry -> (DailyPulseHistoryEntry, TimeInterval)? in
                guard let t = Self.instant(entry.timestamp) else { return nil }
                return (entry, abs(t.timeIntervalSince(archTime)))
            }
            .filter { $0.1 <= 120 }
            .min(by: { $0.1 < $1.1 })?.0
    }

    /// The archive entry a shootout decision pushed: closest push within two minutes, preferring the
    /// winning model (for "both", candidate A). Nil when the decision was never pushed or was pruned.
    func archiveEntry(for session: ShootoutSessionItem) -> ArchivedPlaylistItem? {
        guard let when = Self.instant(session.timestamp) else { return nil }
        let wanted = (session.decision == "BOTH" ? session.candidateAModel : session.winnerModel).lowercased()
        let near = archivedPlaylists.compactMap { item -> (ArchivedPlaylistItem, TimeInterval)? in
            guard let t = Self.instant(item.pushedAt) else { return nil }
            let d = abs(t.timeIntervalSince(when))
            return d <= 120 ? (item, d) : nil
        }
        let preferred = near.filter { !wanted.isEmpty && $0.0.model.lowercased() == wanted }
        return (preferred.isEmpty ? near : preferred).min(by: { $0.1 < $1.1 })?.0
    }

    /// The archive entry for a Hevy workout routine's playlist: returns the newest entry matching ID or title.
    func archiveEntry(forHevyRoutine routine: HevyRoutineItem) -> ArchivedPlaylistItem? {
        return archivedPlaylists.first { item in
            (!routine.existingPlaylistId.isEmpty && (item.playlistId == routine.existingPlaylistId || item.archiveId == routine.existingPlaylistId)) ||
            (!routine.existingPlaylistTitle.isEmpty && item.title == routine.existingPlaylistTitle)
        }
    }

    /// Matching Generation Archive entry for an Active on Server playlist.
    func archiveEntry(for active: ActiveAIPlaylistItem) -> ArchivedPlaylistItem? {
        if let aid = active.archiveId, !aid.isEmpty,
           let direct = archivedPlaylists.first(where: { $0.archiveId == aid || $0.playlistId == aid }) {
            return direct
        }
        let ids = Set([active.ratingKey, active.navidromeId ?? "", active.jellyfinId ?? ""].filter { !$0.isEmpty })
        guard !ids.isEmpty else { return nil }
        return archivedPlaylists.first { ids.contains($0.archiveId) || ids.contains($0.playlistId) }
    }

    /// Matching Flow history entry for an Active on Server playlist.
    func dailyPulseEntry(for active: ActiveAIPlaylistItem) -> DailyPulseHistoryEntry? {
        if let pid = active.pulseEntryId, !pid.isEmpty,
           let direct = dailyPulseHistory.first(where: { $0.id == pid }) {
            return direct
        }
        let ids = Set([active.ratingKey, active.navidromeId ?? "", active.jellyfinId ?? ""].filter { !$0.isEmpty })
        if !ids.isEmpty,
           let byPid = dailyPulseHistory.first(where: { ids.contains($0.playlistId) }) {
            return byPid
        }
        if let arch = archiveEntry(for: active) {
            return dailyPulseEntry(for: arch)
        }
        return nil
    }

    /// Resolves or constructs an ActiveAIPlaylistItem suitable for PlaylistInspectorWindowController.
    func inspectorItem(forHevyRoutine routine: HevyRoutineItem) -> ActiveAIPlaylistItem {
        if var existing = activeAIPlaylists.first(where: {
            (!routine.existingPlaylistId.isEmpty && ($0.ratingKey == routine.existingPlaylistId || $0.navidromeId == routine.existingPlaylistId || $0.jellyfinId == routine.existingPlaylistId)) ||
            (!routine.existingPlaylistTitle.isEmpty && $0.title == routine.existingPlaylistTitle)
        }) {
            if existing.updatedAt <= 0 && routine.playlistPushedAt > 0 { existing.updatedAt = Double(routine.playlistPushedAt) }
            return existing
        }

        let arch = archiveEntry(forHevyRoutine: routine)
        let rKey = !routine.existingPlaylistId.isEmpty ? routine.existingPlaylistId : (arch?.archiveId ?? (arch?.playlistId ?? routine.existingPlaylistTitle))
        let durMs = (arch != nil && arch!.durationMs > 0 ? arch!.durationMs : routine.paddedDurationMinutes * 60_000)
        let wUrl = !routine.plexWebUrl.isEmpty ? routine.plexWebUrl : (!routine.existingPlaylistWebUrl.isEmpty ? routine.existingPlaylistWebUrl : (!routine.navidromeWebUrl.isEmpty ? routine.navidromeWebUrl : routine.jellyfinWebUrl))

        var item = ActiveAIPlaylistItem(
            ratingKey: rKey,
            title: routine.existingPlaylistTitle,
            trackCount: arch?.trackCount ?? 0,
            durationMs: durMs,
            summary: arch?.summary ?? "",
            webUrl: wUrl,
            destinations: routine.destinations,
            navidromeId: !routine.navidromeWebUrl.isEmpty ? routine.existingPlaylistId : nil,
            navidromeWebUrl: !routine.navidromeWebUrl.isEmpty ? routine.navidromeWebUrl : nil,
            updatedAt: Double(routine.playlistPushedAt),
            curationProvenance: arch?.curationProvenance,
            kind: "routine"
        )
        item.jellyfinId = !routine.jellyfinWebUrl.isEmpty ? routine.existingPlaylistId : nil
        item.jellyfinWebUrl = !routine.jellyfinWebUrl.isEmpty ? routine.jellyfinWebUrl : nil
        return item
    }

    /// Resolves an ActiveAIPlaylistItem for a pushed Picks playlist so rotated-out pills can still be inspected.
    func inspectorItem(forPicksTitle title: String, genre: String, pushedAt: Int?, servers: [String]) -> ActiveAIPlaylistItem {
        let normTitle = title.replacingOccurrences(of: "\u{2011}", with: "-").lowercased()
        let normGenre = genre.replacingOccurrences(of: "\u{2011}", with: "-").lowercased()
        if let existing = activeAIPlaylists.first(where: {
            let t = $0.title.replacingOccurrences(of: "\u{2011}", with: "-").lowercased()
            return t == normTitle || (t.hasPrefix("[cadence] - picks") && t.hasSuffix(normGenre))
        }) {
            return existing
        }
        return ActiveAIPlaylistItem(
            ratingKey: title,
            title: title,
            trackCount: 0,
            durationMs: 0,
            summary: "Picks • \(genre)",
            webUrl: "",
            destinations: servers,
            updatedAt: Double(pushedAt ?? 0),
            kind: "picks"
        )
    }

    /// Jumps to Playlists & Archive > Generation Archive with `item` selected.
    func openInArchive(_ item: ArchivedPlaylistItem) {
        pendingArchiveFocusId = item.archiveId
        playlistsStudioSegment = 2
        activeStudioTab = 4
    }

    /// Opens the Generation Archive focusing the most recently curated Hevy routine playlist.
    func openLastCuratedRoutineInArchive() {
        if let rid = lastCuratedHevyRoutineId,
           let routine = hevyRoutines.first(where: { $0.id == rid }),
           let match = archiveEntry(forHevyRoutine: routine) {
            openInArchive(match)
            return
        }
        if let firstFit = archivedPlaylists.first(where: { $0.title.hasPrefix("[Continuum Fit]") }) ?? archivedPlaylists.first {
            openInArchive(firstFit)
            return
        }
        playlistsStudioSegment = 2
        activeStudioTab = 4
    }
}

/// Wraps a history row: the whole row opens that generation in the Generation Archive (when one exists).
struct HistoryArchiveLink<Content: View>: View {
    @ObservedObject var state: AppStateManager
    let match: ArchivedPlaylistItem?
    @ViewBuilder let content: Content

    var body: some View {
        Button(action: { if let match { state.openInArchive(match) } }) {
            HStack(spacing: 6) {
                content
                Image(systemName: "arrow.up.right.square")
                    .font(.cadenceSystem(size: 12))
                    .foregroundColor(match == nil ? Color.secondary.opacity(0.4) : state.currentTheme.actionTint)
                    .frame(width: 24, height: 24)
            }
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .onAppear { if state.archivedPlaylists.isEmpty { state.fetchArchivedPlaylists() } }
        .disabled(match == nil)
        .help(match == nil ? "No archive entry for this push (it may have been pruned)" : "Open this generation in the Archive")
    }
}
