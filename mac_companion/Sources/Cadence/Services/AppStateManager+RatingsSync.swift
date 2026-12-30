import Foundation

public struct RatingsSyncChangeItem: Identifiable, Hashable, Sendable {
    public let id: String
    public let direction: String
    public let artist: String
    public let title: String
    public let stars: Double

    public var directionLabel: String {
        direction == "to_plex" ? "→ Plex" : "→ Navidrome"
    }

    public var ratingLabel: String {
        stars <= 0 ? "Clear" : String(format: "%.1f★", stars).replacingOccurrences(of: ".0★", with: "★")
    }
}

public struct RatingsSyncConflictItem: Identifiable, Hashable, Sendable {
    public let id: String
    public let title: String
    public let artist: String
    public let plexRating10: Double
    public let navidromeStars: Int
    public let ratingKey: String
    public let navId: String

    public init(id: String, title: String, artist: String, plexRating10: Double, navidromeStars: Int, ratingKey: String = "", navId: String = "") {
        self.id = id
        self.title = title
        self.artist = artist
        self.plexRating10 = plexRating10
        self.navidromeStars = navidromeStars
        self.ratingKey = ratingKey
        self.navId = navId
    }

    public var plexStarsLabel: String {
        let s = plexRating10 / 2.0
        return String(format: "%.1f★", s).replacingOccurrences(of: ".0★", with: "★")
    }
}

public struct RatingsSyncAmbiguousItem: Identifiable, Hashable, Sendable {
    public let id: String
    public let title: String
    public let artist: String
    public let plexTitle: String
    public let plexArtist: String
    public let navidromeStars: Int
}

public struct RatingsSyncCounts: Hashable, Sendable {
    public var inSync: Int = 0
    public var inSyncApprox: Int = 0
    public var conflicts: Int = 0
    public var ambiguous: Int = 0
    public var unmatched: Int = 0
    public var clearsBlocked: Int = 0
    public var errors: Int = 0
}

public struct RatingsSyncPreviewResult: Equatable, Sendable {
    public let summary: String
    public let plexToNavidromeCount: Int
    public let navidromeToPlexCount: Int
    public let changes: [RatingsSyncChangeItem]
    public let conflicts: [RatingsSyncConflictItem]
    public let ambiguousItems: [RatingsSyncAmbiguousItem]
    public let counts: RatingsSyncCounts
}

public struct RatingsSyncDetailsState: Equatable, Sendable {
    public var preview: RatingsSyncPreviewResult? = nil
    public var lastChanges: [RatingsSyncChangeItem] = []
    public var lastConflicts: [RatingsSyncConflictItem] = []
    public var lastAmbiguous: [RatingsSyncAmbiguousItem] = []
    public var lastCounts: RatingsSyncCounts = .init()
}

private func parseRatingsSyncChanges(_ raw: Any?) -> [RatingsSyncChangeItem] {
    guard let list = raw as? [[String: Any]] else { return [] }
    return list.enumerated().map { idx, item in
        let dir = item["direction"] as? String ?? "to_navidrome"
        let art = item["artist"] as? String ?? ""
        let tit = item["title"] as? String ?? "Untitled"
        let stars = (item["stars"] as? NSNumber)?.doubleValue ?? 0.0
        return RatingsSyncChangeItem(id: "\(idx)_\(dir)_\(tit)", direction: dir, artist: art, title: tit, stars: stars)
    }
}

private func parseRatingsSyncConflicts(_ raw: Any?) -> [RatingsSyncConflictItem] {
    guard let list = raw as? [[String: Any]] else { return [] }
    return list.enumerated().map { idx, item in
        let tit = item["title"] as? String ?? "Untitled"
        let art = item["artist"] as? String ?? ""
        let p10 = (item["plex"] as? NSNumber)?.doubleValue ?? 0.0
        let ns = item["navidrome_stars"] as? Int ?? 0
        let rk = item["rating_key"] as? String ?? ""
        let nid = item["nav_id"] as? String ?? ""
        return RatingsSyncConflictItem(id: "\(idx)_\(tit)_\(art)_\(rk)", title: tit, artist: art, plexRating10: p10, navidromeStars: ns, ratingKey: rk, navId: nid)
    }
}

private func parseRatingsSyncAmbiguous(_ raw: Any?) -> [RatingsSyncAmbiguousItem] {
    guard let list = raw as? [[String: Any]] else { return [] }
    return list.enumerated().map { idx, item in
        let tit = item["title"] as? String ?? "Untitled"
        let art = item["artist"] as? String ?? ""
        let pt = item["plex_title"] as? String ?? ""
        let pa = item["plex_artist"] as? String ?? ""
        let ns = item["navidrome_stars"] as? Int ?? 0
        return RatingsSyncAmbiguousItem(id: "\(idx)_\(tit)_\(pt)", title: tit, artist: art, plexTitle: pt, plexArtist: pa, navidromeStars: ns)
    }
}

extension AppStateManager {
    public func applyRatingsSyncDetails(_ rs: [String: Any]) {
        var next = ratingsSyncDetails
        next.lastChanges = parseRatingsSyncChanges(rs["last_changes"])
        next.lastConflicts = parseRatingsSyncConflicts(rs["last_conflicts"])
        next.lastAmbiguous = parseRatingsSyncAmbiguous(rs["last_ambiguous"])
        if let lc = rs["last_counts"] as? [String: Any] {
            next.lastCounts = RatingsSyncCounts(
                inSync: lc["in_sync"] as? Int ?? 0,
                inSyncApprox: lc["in_sync_approx"] as? Int ?? 0,
                conflicts: lc["conflicts"] as? Int ?? next.lastConflicts.count,
                ambiguous: lc["ambiguous"] as? Int ?? next.lastAmbiguous.count,
                unmatched: lc["unmatched"] as? Int ?? 0,
                clearsBlocked: lc["clears_blocked"] as? Int ?? 0,
                errors: lc["errors"] as? Int ?? 0
            )
        }
        if ratingsSyncDetails != next { ratingsSyncDetails = next }
    }

    public func dismissRatingsSyncPreview() {
        ratingsSyncDetails.preview = nil
    }

    public func resolveRatingsConflict(_ item: RatingsSyncConflictItem, winner: String, completion: ((Bool, String) -> Void)? = nil) {
        guard !isSyncingRatings else { return }
        var payload: [String: Any] = [
            "winner": winner,
            "title": item.title,
            "artist": item.artist,
            "plex": item.plexRating10,
            "navidrome_stars": item.navidromeStars,
        ]
        if !item.ratingKey.isEmpty { payload["rating_key"] = item.ratingKey }
        if !item.navId.isEmpty { payload["nav_id"] = item.navId }
        guard let data = try? JSONSerialization.data(withJSONObject: payload),
              let jsonStr = String(data: data, encoding: .utf8) else {
            completion?(false, "Failed to encode conflict resolution payload.")
            return
        }

        isSyncingRatings = true
        let sideLabel = winner == "plex" ? "Plex" : "Navidrome"
        setStatus("Resolving rating conflict for \(item.title) (keeping \(sideLabel))...", kind: .inProgress)
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--resolve-ratings-conflict", jsonStr])
            DispatchQueue.main.async {
                self.isSyncingRatings = false
                guard res.exitCode == 0,
                      let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                      let ok = json["success"] as? Bool, ok else {
                    let msg = res.output.isEmpty ? "Failed to resolve rating conflict." : res.output
                    self.setStatus(msg, kind: .error)
                    completion?(false, msg)
                    return
                }
                if let rem = json["remaining_conflicts"] {
                    self.ratingsSyncDetails.lastConflicts = parseRatingsSyncConflicts(rem)
                    self.ratingsSyncDetails.lastCounts.conflicts = self.ratingsSyncDetails.lastConflicts.count
                }
                if let prev = self.ratingsSyncDetails.preview {
                    let remainingPrev = prev.conflicts.filter { c in
                        if !item.ratingKey.isEmpty && !c.ratingKey.isEmpty { return c.ratingKey != item.ratingKey }
                        return !(c.title == item.title && c.artist == item.artist)
                    }
                    self.ratingsSyncDetails.preview = RatingsSyncPreviewResult(
                        summary: prev.summary,
                        plexToNavidromeCount: prev.plexToNavidromeCount,
                        navidromeToPlexCount: prev.navidromeToPlexCount,
                        changes: prev.changes,
                        conflicts: remainingPrev,
                        ambiguousItems: prev.ambiguousItems,
                        counts: prev.counts
                    )
                }
                let msg = "Resolved conflict for \(item.title) (\(sideLabel))"
                self.setStatus(msg, kind: .success)
                self.refreshStatus()
                completion?(true, msg)
            }
        }
    }

    public func syncRatingsNow(dryRun: Bool = false, completion: ((Bool, String) -> Void)? = nil) {
        guard !isSyncingRatings else { return }
        isSyncingRatings = true
        setStatus(dryRun ? "Previewing rating changes between Plex and Navidrome..." : "Syncing song ratings between Plex and Navidrome...", kind: .inProgress)

        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = ["cli_actions.py", "--sync-ratings"]
            if dryRun { args.append("--dry-run") }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)

            DispatchQueue.main.async {
                self.isSyncingRatings = false
                guard res.exitCode == 0,
                      let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                      let success = json["success"] as? Bool, success else {
                    let errMsg = res.output.isEmpty ? "Internal CLI Fault while syncing ratings." : res.output
                    self.setStatus("Ratings sync error: \(errMsg)", kind: .error)
                    self.refreshStatus()
                    completion?(false, errMsg)
                    return
                }

                let p2n = json["plex_to_navidrome_updated"] as? Int ?? 0
                let n2p = json["navidrome_to_plex_updated"] as? Int ?? 0
                let skip = json["already_rated_skipped"] as? Int ?? 0
                let summary = (json["summary"] as? String) ?? "\(p2n) pushed to Navidrome, \(n2p) to Plex (\(skip) in sync)"

                if dryRun {
                    let conflicts = parseRatingsSyncConflicts(json["conflicts"])
                    let ambiguous = parseRatingsSyncAmbiguous(json["ambiguous_items"])
                    let counts = RatingsSyncCounts(
                        inSync: skip,
                        inSyncApprox: json["in_sync_approx"] as? Int ?? 0,
                        conflicts: json["conflict_count"] as? Int ?? conflicts.count,
                        ambiguous: json["ambiguous_skipped"] as? Int ?? ambiguous.count,
                        unmatched: json["unmatched_skipped"] as? Int ?? 0,
                        clearsBlocked: json["clears_blocked"] as? Int ?? 0,
                        errors: json["errors"] as? Int ?? 0
                    )
                    self.ratingsSyncDetails.preview = RatingsSyncPreviewResult(
                        summary: summary,
                        plexToNavidromeCount: p2n,
                        navidromeToPlexCount: n2p,
                        changes: parseRatingsSyncChanges(json["changes"]),
                        conflicts: conflicts,
                        ambiguousItems: ambiguous,
                        counts: counts
                    )
                    self.setStatus("Ratings preview ready: \(summary)", kind: .success)
                } else {
                    self.ratingsSyncDetails.preview = nil
                    self.setStatus("Ratings sync complete: \(summary)", kind: .success)
                    self.refreshStatus()
                }
                completion?(true, summary)
            }
        }
    }

    public func setEnableRatingsSync(_ enabled: Bool) {
        StorageManager.shared.setEnvValue(key: "ENABLE_RATINGS_SYNC", value: enabled ? "true" : "false")
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .utility).async {
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--toggle-ratings-sync", enabled ? "on" : "off"])
        }
        ratingsSyncStatus.syncEnabled = enabled
    }
}
