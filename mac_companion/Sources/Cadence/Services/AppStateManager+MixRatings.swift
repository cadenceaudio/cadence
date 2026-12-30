import Foundation

extension DailyPulseHistoryEntry {
    private static let isoFractional: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f
    }()

    private static let isoStandard: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f
    }()

    public var parsedTimestamp: Date? {
        guard !timestamp.isEmpty else { return nil }
        return Self.isoFractional.date(from: timestamp) ?? Self.isoStandard.date(from: timestamp)
    }

    public var isFromToday: Bool {
        guard let d = parsedTimestamp else { return false }
        return Calendar.current.isDateInToday(d)
    }

    public var pulseMethodDisplayLabel: String {
        switch pulseMethod.lowercased() {
        case "context_archetype": return "Context Archetype"
        case "circadian_mirror": return "Circadian Mirror"
        case "picks_hybrid": return "Picks Hybrid"
        case "sonic_drift": return "Sonic Drift"
        case "bass_showcase": return "Bass Showcase"
        default: return ""
        }
    }
}

public struct MethodRatingSummaryItem: Identifiable, Hashable {
    public let id: String
    public let label: String
    public let up: Int
    public let ok: Int
    public let down: Int
    public let morningScore: Double
    public let afternoonScore: Double
    public let eveningScore: Double
    public let overallScore: Double
}

public struct MixRatingsSummary: Equatable {
    public var halfLifeDays: Int = 30
    public var totalRated: Int = 0
    public var totalUp: Int = 0
    public var totalOk: Int = 0
    public var totalDown: Int = 0
    public var hasLearnedData: Bool = false
    public var methods: [MethodRatingSummaryItem] = []

    public init() {}

    public static func fromDict(_ d: [String: Any]) -> MixRatingsSummary {
        var s = MixRatingsSummary()
        s.halfLifeDays = d.intValue(forKey: "half_life_days", default: 30)
        s.totalRated = d.intValue(forKey: "total_rated")
        s.totalUp = d.intValue(forKey: "total_up")
        s.totalOk = d.intValue(forKey: "total_ok")
        s.totalDown = d.intValue(forKey: "total_down")
        s.hasLearnedData = d.boolValue(forKey: "has_learned_data")
        if let arr = d["methods"] as? [[String: Any]] {
            s.methods = arr.map { m in
                let sc = m["scores"] as? [String: Any] ?? [:]
                return MethodRatingSummaryItem(
                    id: m.stringValue(forKey: "id"),
                    label: m.stringValue(forKey: "label"),
                    up: m.intValue(forKey: "up"),
                    ok: m.intValue(forKey: "ok"),
                    down: m.intValue(forKey: "down"),
                    morningScore: (sc["morning"] as? NSNumber)?.doubleValue ?? 0.0,
                    afternoonScore: (sc["afternoon"] as? NSNumber)?.doubleValue ?? 0.0,
                    eveningScore: (sc["evening"] as? NSNumber)?.doubleValue ?? 0.0,
                    overallScore: (m["overall_score"] as? NSNumber)?.doubleValue ?? 0.0
                )
            }
        }
        return s
    }
}

extension AppStateManager {
    public var mixRatingsSummary: MixRatingsSummary {
        pulseCoordinator.mixRatingsSummary
    }

    public var todayDailyPulseEntries: [DailyPulseHistoryEntry] {
        dailyPulseHistory.filter { $0.isFromToday }
    }

    public var unratedTodayDailyPulseCount: Int {
        todayDailyPulseEntries.filter { ($0.userRating ?? "").isEmpty }.count
    }

    public func resolvedArchiveRating(for item: ArchivedPlaylistItem) -> String? {
        if let pulse = dailyPulseEntry(for: item) {
            let r = (pulse.userRating ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            return r.isEmpty ? nil : r
        }
        let r = (item.userRating ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        return r.isEmpty ? nil : r
    }

    public func resolvedActivePlaylistRating(for item: ActiveAIPlaylistItem) -> String? {
        if let pulse = dailyPulseEntry(for: item) {
            let r = (pulse.userRating ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            return r.isEmpty ? nil : r
        }
        if let arch = archiveEntry(for: item) {
            let r = (arch.userRating ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            return r.isEmpty ? nil : r
        }
        let r = (item.userRating ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        return r.isEmpty ? nil : r
    }

    private func syncActivePlaylistRatingOptimistically(
        rating: String?,
        matchingIds: Set<String>,
        pulseId: String? = nil,
        archiveId: String? = nil
    ) {
        let matches: (ActiveAIPlaylistItem) -> Bool = { pl in
            let ids = Set([pl.ratingKey, pl.navidromeId ?? "", pl.jellyfinId ?? ""].filter { !$0.isEmpty })
            if !ids.isDisjoint(with: matchingIds) { return true }
            if let aid = archiveId, !aid.isEmpty, pl.archiveId == aid { return true }
            if let pid = pulseId, !pid.isEmpty, pl.pulseEntryId == pid { return true }
            return false
        }
        for idx in stagingService.activeAIPlaylists.indices where matches(stagingService.activeAIPlaylists[idx]) {
            stagingService.activeAIPlaylists[idx].userRating = rating
        }
        for idx in activeAIPlaylists.indices where matches(activeAIPlaylists[idx]) {
            activeAIPlaylists[idx].userRating = rating
        }
    }

    public func rateActivePlaylist(_ item: ActiveAIPlaylistItem, rating: String?) {
        let normalized = rating.flatMap { r in
            let clean = r.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            return clean.isEmpty || clean == "clear" ? nil : clean
        }

        let altIds = [item.navidromeId, item.jellyfinId].compactMap { $0 }.filter { !$0.isEmpty }
        let allIds = Set([item.ratingKey] + altIds)
        let matchedArch = archiveEntry(for: item)
        let matchedPulse = dailyPulseEntry(for: item)

        syncActivePlaylistRatingOptimistically(
            rating: normalized,
            matchingIds: allIds,
            pulseId: matchedPulse?.id,
            archiveId: matchedArch?.archiveId ?? item.archiveId
        )
        if let arch = matchedArch {
            for idx in archivedPlaylists.indices where archivedPlaylists[idx].archiveId == arch.archiveId {
                archivedPlaylists[idx].userRating = normalized
            }
        }
        if let pulse = matchedPulse {
            for idx in dailyPulseHistory.indices where dailyPulseHistory[idx].id == pulse.id {
                dailyPulseHistory[idx].userRating = normalized
            }
            for idx in pulseCoordinator.dailyPulseHistory.indices where pulseCoordinator.dailyPulseHistory[idx].id == pulse.id {
                pulseCoordinator.dailyPulseHistory[idx].userRating = normalized
            }
        }

        let argRating = normalized ?? "clear"
        let path = self.repoPath
        let pid = item.ratingKey
        let title = item.title
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            var args = ["cli_actions.py", "--rate-active-playlist", pid, "--mix-rating", argRating]
            if !altIds.isEmpty {
                args.append(contentsOf: ["--alt-ids", altIds.joined(separator: ",")])
            }
            if !title.isEmpty {
                args.append(contentsOf: ["--playlist-title", title])
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            DispatchQueue.main.async {
                guard let self = self else { return }
                if res.exitCode != 0 {
                    self.setStatus("Failed saving playlist rating", kind: .warning)
                }
                self.refreshStatus()
                self.fetchArchivedPlaylists()
                self.stagingService.fetchActivePlaylists()
            }
        }
    }

    public func rateArchivedPlaylist(_ item: ArchivedPlaylistItem, rating: String?) {
        let normalized = rating.flatMap { r in
            let clean = r.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            return clean.isEmpty || clean == "clear" ? nil : clean
        }

        for idx in archivedPlaylists.indices where archivedPlaylists[idx].archiveId == item.archiveId {
            archivedPlaylists[idx].userRating = normalized
        }
        let matchedPulse = dailyPulseEntry(for: item)
        if let pulse = matchedPulse {
            for idx in dailyPulseHistory.indices where dailyPulseHistory[idx].id == pulse.id {
                dailyPulseHistory[idx].userRating = normalized
            }
            for idx in pulseCoordinator.dailyPulseHistory.indices where pulseCoordinator.dailyPulseHistory[idx].id == pulse.id {
                pulseCoordinator.dailyPulseHistory[idx].userRating = normalized
            }
        }
        let ids = Set([item.archiveId, item.playlistId].filter { !$0.isEmpty })
        syncActivePlaylistRatingOptimistically(
            rating: normalized,
            matchingIds: ids,
            pulseId: matchedPulse?.id ?? item.pulseEntryId,
            archiveId: item.archiveId
        )

        let argRating = normalized ?? "clear"
        let path = self.repoPath
        let archiveId = item.archiveId
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let res = AppStateManager.runPythonSync(
                repoPath: path,
                arguments: ["cli_actions.py", "--rate-archived-playlist", archiveId, "--mix-rating", argRating]
            )
            DispatchQueue.main.async {
                guard let self = self else { return }
                if res.exitCode != 0 {
                    self.setStatus("Failed saving playlist rating", kind: .warning)
                }
                self.refreshStatus()
                self.fetchArchivedPlaylists()
                self.stagingService.fetchActivePlaylists()
            }
        }
    }

    public func rateDailyPulseMix(entryId: String, rating: String?) {
        let normalized = rating.flatMap { r in
            let clean = r.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            return clean.isEmpty || clean == "clear" ? nil : clean
        }

        // Optimistic UI update across both published arrays
        var matchedEntry: DailyPulseHistoryEntry? = nil
        for idx in dailyPulseHistory.indices where dailyPulseHistory[idx].id == entryId {
            dailyPulseHistory[idx].userRating = normalized
            matchedEntry = dailyPulseHistory[idx]
        }
        for idx in pulseCoordinator.dailyPulseHistory.indices where pulseCoordinator.dailyPulseHistory[idx].id == entryId {
            pulseCoordinator.dailyPulseHistory[idx].userRating = normalized
            if matchedEntry == nil { matchedEntry = pulseCoordinator.dailyPulseHistory[idx] }
        }
        if let entry = matchedEntry {
            let matchedArch = archiveEntry(for: entry)
            if let arch = matchedArch {
                for idx in archivedPlaylists.indices where archivedPlaylists[idx].archiveId == arch.archiveId {
                    archivedPlaylists[idx].userRating = normalized
                }
            }
            let ids = Set([entry.playlistId].filter { !$0.isEmpty })
            syncActivePlaylistRatingOptimistically(
                rating: normalized,
                matchingIds: ids,
                pulseId: entry.id,
                archiveId: matchedArch?.archiveId
            )
        }

        let argRating = normalized ?? "clear"
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let res = AppStateManager.runPythonSync(
                repoPath: path,
                arguments: ["cli_actions.py", "--rate-pulse-mix", entryId, "--mix-rating", argRating]
            )
            DispatchQueue.main.async {
                guard let self = self else { return }
                if res.exitCode != 0 {
                    self.setStatus("Failed saving mix rating", kind: .warning)
                }
                self.refreshStatus()
            }
        }
    }

    public func resetLearnedMixRatings(completion: ((Bool) -> Void)? = nil) {
        self.objectWillChange.send()
        let linkedPulseIds = Set(dailyPulseHistory.compactMap { $0.playlistId.isEmpty ? nil : $0.playlistId })
        let linkedEntryIds = Set(dailyPulseHistory.map { $0.id })
        for idx in dailyPulseHistory.indices {
            dailyPulseHistory[idx].userRating = nil
        }
        for idx in pulseCoordinator.dailyPulseHistory.indices {
            pulseCoordinator.dailyPulseHistory[idx].userRating = nil
        }
        for idx in archivedPlaylists.indices {
            if archivedPlaylists[idx].pulseEntryId != nil || dailyPulseEntry(for: archivedPlaylists[idx]) != nil {
                archivedPlaylists[idx].userRating = nil
            }
        }
        syncActivePlaylistRatingOptimistically(
            rating: nil,
            matchingIds: linkedPulseIds,
            pulseId: nil,
            archiveId: nil
        )
        for idx in stagingService.activeAIPlaylists.indices {
            if let pid = stagingService.activeAIPlaylists[idx].pulseEntryId, linkedEntryIds.contains(pid) {
                stagingService.activeAIPlaylists[idx].userRating = nil
            }
        }
        for idx in activeAIPlaylists.indices {
            if let pid = activeAIPlaylists[idx].pulseEntryId, linkedEntryIds.contains(pid) {
                activeAIPlaylists[idx].userRating = nil
            }
        }
        pulseCoordinator.mixRatingsSummary = .init()

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let res = AppStateManager.runPythonSync(
                repoPath: path,
                arguments: ["cli_actions.py", "--clear-mix-ratings"]
            )
            DispatchQueue.main.async {
                guard let self = self else { return }
                let ok = res.exitCode == 0
                self.setStatus(
                    ok ? "Reset learned method ratings and outcome weights." : "Failed resetting learned ratings.",
                    kind: ok ? .success : .warning
                )
                self.refreshStatus()
                completion?(ok)
            }
        }
    }
}
