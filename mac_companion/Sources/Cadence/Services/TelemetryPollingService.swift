import SwiftUI
import Foundation

public final class TelemetryPollingService: ObservableObject {
    @Published public var libraryStats: LibraryStatsSummary = .init()
    @Published public var plexLibraryStats: LibraryStatsSummary = .init()
    @Published public var navidromeLibraryStats: LibraryStatsSummary = .init()
    @Published public var equilibriumAvailable: Bool = false
    @Published public var syncEquilibrium: Bool = true
    @Published public var equilibriumSummary: String = ""
    @Published public var equilibriumReadiness: String = ""
    @Published public var equilibriumSourcePath: String = ""
    @Published public var equilibriumSourceTier: String = ""
    @Published public var equilibriumSourceAgeHours: Double = 0.0
    @Published public var equilibriumSourceMtimeEpoch: Int? = nil
    @Published public var equilibriumSourceAgeDays: Int? = nil
    @Published public var readinessBasis: String = ""
    @Published public var readinessWakeTime: String? = nil
    @Published public var readinessSleepStart: String? = nil
    @Published public var equilibriumContributors: [String] = []
    @Published public var ouraReadinessScore: Int? = nil
    @Published public var ouraSleepScore: Int? = nil
    @Published public var ouraTotalSleepHours: Double? = nil
    @Published public var ouraTempDeviationC: Double? = nil
    @Published public var ouraOAuthConnected: Bool = false
    @Published public var ouraConfigured: Bool = false
    @Published public var appleHealthAvailable: Bool = false
    @Published public var readinessIsSynthetic: Bool = false
    @Published public var readinessSourceMode: String = ""
    @Published public var weatherSummary: String = ""
    @Published public var weatherDetails: [String: Any]? = nil
    @Published public var excludedGenres: [String] = []
    @Published public var aiUsage: AIUsageSummary = .init()
    @Published public var aiDailyRequestLimit: Int = 100
    @Published public var hevyConfigured: Bool = false
    private var lastPlayLedgerDispatch: Date = .distantPast
    private let playLedgerLock = NSLock()
    @Published public var hevyKeySource: String = "none"
    @Published public var hevyDurationPaddingPct: Int = 25
    @Published public var hevyAutoCurateEnabled: Bool = true
    @Published public var hevyRoutines: [HevyRoutineItem] = []
    @Published public var hevyFolders: [HevyFolderItem] = []
    @Published public var hevyCategoryTags: [HevyFolderItem] = []
    @Published public var hevyUnassignedCount: Int = 0
    @Published public var lastHevySyncSummary: String = ""
    @Published public var lastHevySyncEpoch: Int = 0
    @Published public var lastHevySyncSource: String = ""
    @Published public var workoutAlignmentTitle: String = "Rest / Active Recovery"
    @Published public var workoutAlignmentSubtitle: String = "Autonomous circadian pacing"
    @Published public var workoutAlignmentIcon: String = "bed.double.fill"
    @Published public var workoutAlignmentTint: String = "teal"
    @Published public var workoutLastTrainedAt: Int? = nil
    @Published public var workoutDaysSinceTrained: Int? = nil
    @Published public var lastContextRefreshEpoch: Int? = nil
    @Published public var isSyncing: Bool = false
    @Published public var lastSyncSummary: String = ""
    @Published public var navidromeStats: NavidromeStatsSummary = .init()
    @Published public var ratingsSyncStatus: RatingsSyncStatusSummary = .init()
    @Published public var syncProgressPct: Double? = nil
    @Published public var syncProcessedTracks: Int? = nil
    @Published public var syncTotalTracks: Int? = nil
    @Published public var syncBatchInfo: String? = nil
    @Published public var audiomuseTaskSummary: String? = nil
    @Published public var audiomuseProgressPct: Double? = nil

    public let repoPath: String
    public var onStatusUpdate: ((String) -> Void)?
    public var onNeedRefreshStatus: (() -> Void)?

    public init(repoPath: String = RepoLocator.shared.repoPath) {
        self.repoPath = repoPath
    }

    public func fetchHevyRoutines() {
        let path = self.repoPath
        DispatchQueue.global(qos: .utility).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--list-hevy-routines"])
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                  let list = json["routines"] as? [[String: Any]] else { return }

            var parsedFolders: [HevyFolderItem] = []
            if let fList = json["folders"] as? [[String: Any]] {
                for f in fList {
                    let fid = f["id"] as? Int
                    let title = f["title"] as? String ?? "Folder"
                    let count = f["routine_count"] as? Int ?? 0
                    parsedFolders.append(HevyFolderItem(rawId: fid, title: title, routineCount: count))
                }
                parsedFolders.sort { $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending }
            }

            var parsedTags: [HevyFolderItem] = []
            if let tList = json["category_tags"] as? [[String: Any]] {
                for t in tList {
                    let tid = t["id"] as? String ?? "tag:\(t["title"] as? String ?? "")"
                    let title = t["title"] as? String ?? "Tag"
                    let count = t["routine_count"] as? Int ?? 0
                    parsedTags.append(HevyFolderItem(id: tid, rawId: nil, title: title, routineCount: count))
                }
            }
            let unassigned = json["unassigned_count"] as? Int ?? 0

            let items = list.map { r in
                let recDict = r["recommended_vibe"] as? [String: Any]
                let rawDetails = (r["exercise_details"] as? [[String: Any]]) ?? []
                let details = rawDetails.map { ed in
                    let rawSets = (ed["sets"] as? [[String: Any]]) ?? []
                    let sets = rawSets.map { s in
                        HevySetDetail(
                            index: s.intValue(forKey: "index"),
                            type: s.stringValue(forKey: "type", default: "normal"),
                            weightKg: s["weight_kg"] as? Double,
                            weightLbs: s["weight_lbs"] as? Double,
                            reps: s["reps"] as? Int,
                            durationSeconds: s["duration_seconds"] as? Int,
                            distanceMeters: s["distance_meters"] as? Double
                        )
                    }
                    return HevyExerciseDetail(
                        index: ed.intValue(forKey: "index"),
                        title: ed.stringValue(forKey: "title"),
                        notes: ed.stringValue(forKey: "notes"),
                        supersetId: ed["superset_id"] as? Int,
                        restSeconds: ed.intValue(forKey: "rest_seconds"),
                        sets: sets
                    )
                }
                return HevyRoutineItem(
                    id: r.stringValue(forKey: "id"),
                    title: r.stringValue(forKey: "title"),
                    folderId: r["folder_id"] as? Int,
                    folderName: r.stringValue(forKey: "folder_name", default: "Unassigned"),
                    categoryTag: r.stringValue(forKey: "category_tag"),
                    durationMinutes: r.intValue(forKey: "duration_minutes", default: 45),
                    paddedDurationMinutes: r.intValue(forKey: "padded_duration_minutes", default: r.intValue(forKey: "duration_minutes", default: 45)),
                    paddingPct: r.intValue(forKey: "padding_pct", default: 25),
                    discipline: r.stringValue(forKey: "discipline", default: "Strength"),
                    difficulty: r.doubleValue(forKey: "difficulty", default: 3.0),
                    muscleSummary: r.stringValue(forKey: "muscle_summary"),
                    exercises: (r["exercises"] as? [String]) ?? [],
                    exerciseDetails: details,
                    syncStatus: r.stringValue(forKey: "sync_status", default: "new"),
                    syncLabel: r.stringValue(forKey: "sync_label", default: "New"),
                    updatedAt: r.stringValue(forKey: "updated_at"),
                    createdAt: r.stringValue(forKey: "created_at"),
                    lastPerformedAt: r.stringValue(forKey: "last_performed_at"),
                    timesCompleted: r.intValue(forKey: "times_completed", default: 0),
                    existingPlaylistTitle: r.stringValue(forKey: "existing_playlist_title"),
                    existingPlaylistId: r.stringValue(forKey: "existing_playlist_id"),
                    existingPlaylistWebUrl: r.stringValue(forKey: "existing_playlist_web_url"),
                    destinations: (r["destinations"] as? [String]) ?? [],
                    plexWebUrl: r.stringValue(forKey: "plex_web_url"),
                    navidromeWebUrl: r.stringValue(forKey: "navidrome_web_url"),
                    jellyfinWebUrl: r.stringValue(forKey: "jellyfin_web_url"),
                    recommendedVibeKey: recDict?.stringValue(forKey: "vibe_key"),
                    recommendedVibeName: recDict?.stringValue(forKey: "vibe_name"),
                    recommendedVibeReason: recDict?.stringValue(forKey: "reason"),
                    hasUpdateDelta: r["has_update_delta"] as? Bool ?? false,
                    deltaReason: r.stringValue(forKey: "delta_reason"),
                    playlistPushedAt: r.intValue(forKey: "playlist_pushed_at", default: 0)
                )
            }
            let sortedItems = items.sorted { $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending }
            let parsedPadPct = json["padding_pct"] as? Int ?? 25
            let parsedAutoCurate = json["auto_curate_enabled"] as? Bool ?? true
            let syncEpoch = json["last_sync_epoch"] as? Int ?? 0
            let syncSource = json["sync_source"] as? String ?? "cache"
            var hevySummary = ""
            if syncEpoch > 0 {
                let date = Date(timeIntervalSince1970: TimeInterval(syncEpoch))
                let df = DateFormatter()
                df.dateFormat = ClockFormat.syncStampFormat
                let timeStr = df.string(from: date)
                let srcLabel = (syncSource == "hevy_api") ? "Live API" : "Cache"
                hevySummary = "Last Hevy sync: \(timeStr) • \(list.count) routines (\(srcLabel))"
            }
            DispatchQueue.main.async {
                assignIfChanged(&self.hevyFolders, parsedFolders)
                assignIfChanged(&self.hevyCategoryTags, parsedTags)
                assignIfChanged(&self.hevyUnassignedCount, unassigned)
                assignIfChanged(&self.hevyRoutines, sortedItems)
                assignIfChanged(&self.hevyDurationPaddingPct, parsedPadPct)
                assignIfChanged(&self.hevyAutoCurateEnabled, parsedAutoCurate)
                assignIfChanged(&self.lastHevySyncEpoch, syncEpoch)
                assignIfChanged(&self.lastHevySyncSource, syncSource)
                if !hevySummary.isEmpty {
                    assignIfChanged(&self.lastHevySyncSummary, hevySummary)
                }
            }
        }
    }

    public func syncPlexLibrary(librarySource: String, forceFull: Bool = false, command: String = "--sync-library") {
        guard !isSyncing else { return }
        isSyncing = true
        let srcLabel: String
        switch librarySource.lowercased() {
        case "navidrome": srcLabel = "Navidrome"
        default: srcLabel = "Plex"
        }
        onStatusUpdate?(forceFull ? "Running full \(srcLabel) re-sync..." : "Syncing music catalog from \(srcLabel)...")

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = ["cli_actions.py", command]
            if forceFull {
                args.append("--force-full-sync")
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]

            DispatchQueue.main.async {
                self.isSyncing = false
                if json["success"] as? Bool == true {
                    let isInc = json["incremental"] as? Bool ?? false
                    let count = json["tracks_updated"] as? Int ?? 0
                    let stats = json["stats"] as? [String: Any]
                    let total = stats?["total_tracks"] as? Int ?? 0
                    let loud = json["loudness"] as? [String: Any]
                    let loudNote = (loud?["total"] as? Int).map { t in " · Loudness measured: \(loud?["measured"] as? Int ?? 0) of \(t)" } ?? ""
                    if isInc {
                        let msg = (count > 0 ? "Incremental sync: +\(count) tracks updated (\(total) total)" : "Library up to date (\(total) total tracks)") + loudNote
                        self.lastSyncSummary = msg
                        self.onStatusUpdate?(msg)
                    } else {
                        let msg = "Library sync complete: \(total) tracks indexed" + loudNote
                        self.lastSyncSummary = msg
                        self.onStatusUpdate?(msg)
                    }
                } else {
                    let err = json["error"] as? String ?? "Library sync failed"
                    self.lastSyncSummary = "Sync failed: \(err)"
                    self.onStatusUpdate?(err)
                }
                self.onNeedRefreshStatus?()
            }
        }
    }

    public func setHevyDurationPaddingPct(_ pct: Int) {
        self.hevyDurationPaddingPct = pct
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--set-hevy-padding-pct", "\(pct)"])
            self.fetchHevyRoutines()
        }
    }

    public func setHevyAutoCurateEnabled(_ enabled: Bool) {
        self.hevyAutoCurateEnabled = enabled
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--set-hevy-auto-curate", enabled ? "true" : "false"])
            self.fetchHevyRoutines()
        }
    }

    public func setAiDailyRequestLimit(_ limit: Int) {
        self.aiDailyRequestLimit = limit
        self.aiUsage.dailyLimit = limit
        self.aiUsage.limitReached = (limit > 0 && self.aiUsage.todayRequests >= limit)
        StorageManager.shared.setEnvValue(key: "AI_DAILY_REQUEST_LIMIT", value: "\(limit)")
        onStatusUpdate?(limit > 0 ? "Daily AI request cap set to \(limit)/day" : "Daily AI request cap set to Unlimited")
    }

    public func resetAiUsage() {
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--reset-ai-usage"])
            if let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
               let uDict = json["ai_usage"] as? [String: Any] {
                let parsed = AIUsageSummary.fromDict(uDict)
                DispatchQueue.main.async {
                    self.aiUsage = parsed
                    self.onStatusUpdate?("Reset LLM usage & token telemetry ledger")
                }
            }
        }
    }

    /// Triggers a single throttled catch-up sync of Plex/ListenBrainz/Last.fm play_events (no wake backlog).
    public func syncPlayLedgerIfDue() {
        let now = Date()
        playLedgerLock.lock()
        let elapsed = now.timeIntervalSince(lastPlayLedgerDispatch)
        if elapsed < 120.0 {
            playLedgerLock.unlock()
            return
        }
        lastPlayLedgerDispatch = now
        playLedgerLock.unlock()

        let path = self.repoPath
        DispatchQueue.global(qos: .utility).async { [weak self] in
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--sync-play-ledger"])
            if let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
               (json["skipped"] as? Bool) == false {
                DispatchQueue.main.async {
                    self?.onNeedRefreshStatus?()
                }
            }
        }
    }
}
