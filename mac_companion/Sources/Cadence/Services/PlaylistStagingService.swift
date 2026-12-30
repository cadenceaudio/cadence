import SwiftUI
import Foundation

public final class PlaylistStagingService: ObservableObject {
    @Published public var pendingPlaylist: PendingPlaylistSummary? = nil
    @Published public var activeAIPlaylists: [ActiveAIPlaylistItem] = []
    @Published public var playlistsLoadError: String? = nil
    @Published public var isGenerating: Bool = false
    @Published public var isCuratingDual: Bool = false
    @Published public var isPushing: Bool = false
    @Published public var playlistTracksCache: [String: [PendingTrackItem]] = [:]
    @Published public var loadingPlaylistTracks: Set<String> = []

    public let repoPath: String
    var mutationsInFlight = 0
    var refetchAfterMutations = false
    let mutationQueue = DispatchQueue(label: "cadence.staged-mutations", qos: .userInitiated)
    public var onStatusUpdate: ((String) -> Void)?
    public var onOpenBrowser: ((String) -> Void)?
    public var onNeedRefreshStatus: (() -> Void)?
    public var onPushCompleted: ((_ title: String, _ destinations: [String], _ trackCount: Int, _ webUrl: String?) -> Void)?

    public init(repoPath: String = RepoLocator.shared.repoPath) {
        self.repoPath = repoPath
    }

    private static func parseTrackItemList(_ trkList: [[String: Any]]) -> [PendingTrackItem] {
        return trkList.map { t in
            PendingTrackItem(
                ratingKey: t.intValue(forKey: "rating_key"),
                title: t.stringValue(forKey: "title"),
                artist: t.stringValue(forKey: "artist"),
                album: t.stringValue(forKey: "album"),
                durationMs: t.intValue(forKey: "duration_ms"),
                phase: t.stringValue(forKey: "phase", default: "peak"),
                reason: t.stringValue(forKey: "reason"),
                isSonicBridge: t.boolValue(forKey: "is_sonic_bridge"),
                userRating: t.doubleValue(forKey: "user_rating"),
                isSharedPick: t.boolValue(forKey: "is_shared_pick"),
                sonicProvider: t["sonic_provider"] as? String,
                sonicAnchorTitle: t["sonic_anchor_title"] as? String,
                loudnessLufs: t["loudness_lufs"] as? Double,
                loudnessDeltaDb: t["loudness_delta_db"] as? Double,
                bpm: t["bpm"] as? Double, camelotKey: t["camelot_key"] as? String,
                bridgeChoices: Self.bridgeChoicesText(t["bridge_options"] as? [[String: Any]])
            )
        }
    }

    public func fetchPendingPlaylist(completion: (() -> Void)? = nil) {
        if !Thread.isMainThread { DispatchQueue.main.async { self.fetchPendingPlaylist(completion: completion) }; return }
        if mutationsInFlight > 0 { refetchAfterMutations = true; completion?(); return }
        let path = self.repoPath
        DispatchQueue.global(qos: .utility).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--pending-playlist"])
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                  json.boolValue(forKey: "has_pending"),
                  let p = json["playlist"] as? [String: Any] else {
                DispatchQueue.main.async {
                    assignIfChanged(&self.pendingPlaylist, nil)
                    completion?()
                }
                return
            }

            let activeSlot = p.stringValue(forKey: "active_slot", default: "A").uppercased()

            // Candidate A (Left Column - Permanent Slot A)
            var candA = CandidatePayload()
            if let candADict = p["candidate_a"] as? [String: Any] {
                let aTracks = (candADict["tracks"] as? [[String: Any]]).map { Self.parseTrackItemList($0) } ?? []
                candA = CandidatePayload(
                    modelId: candADict.stringValue(forKey: "model_id", default: candADict.stringValue(forKey: "model", default: "gemini")),
                    provider: candADict.stringValue(forKey: "provider", default: "gemini"),
                    playlistTitle: candADict.stringValue(forKey: "playlist_title", default: candADict.stringValue(forKey: "title", default: "Candidate A")),
                    rationale: candADict.stringValue(forKey: "rationale"),
                    trackCount: candADict.intValue(forKey: "track_count", default: aTracks.count),
                    durationMinutes: candADict.doubleValue(forKey: "duration_minutes"),
                    tracks: aTracks
                )
            }

            // Candidate B (Right Column - Permanent Slot B)
            var candB: CandidatePayload? = nil
            if let candBDict = p["candidate_b"] as? [String: Any] {
                let bTracks = (candBDict["tracks"] as? [[String: Any]]).map { Self.parseTrackItemList($0) } ?? []
                candB = CandidatePayload(
                    modelId: candBDict.stringValue(forKey: "model_id", default: candBDict.stringValue(forKey: "model", default: "chatgpt")),
                    provider: candBDict.stringValue(forKey: "provider", default: "chatgpt"),
                    playlistTitle: candBDict.stringValue(forKey: "playlist_title", default: candBDict.stringValue(forKey: "title", default: "Candidate B")),
                    rationale: candBDict.stringValue(forKey: "rationale"),
                    trackCount: candBDict.intValue(forKey: "track_count", default: bTracks.count),
                    durationMinutes: candBDict.doubleValue(forKey: "duration_minutes"),
                    tracks: bTracks
                )
            } else if let alt = p["alternative"] as? [String: Any] {
                let altTracks = (alt["tracks"] as? [[String: Any]]).map { Self.parseTrackItemList($0) } ?? []
                candB = CandidatePayload(
                    modelId: alt.stringValue(forKey: "model", default: "chatgpt"),
                    provider: alt.stringValue(forKey: "provider", default: "chatgpt"),
                    playlistTitle: alt.stringValue(forKey: "title", default: "Candidate B"),
                    rationale: alt.stringValue(forKey: "rationale"),
                    trackCount: alt.intValue(forKey: "track_count", default: altTracks.count),
                    durationMinutes: alt.doubleValue(forKey: "duration_minutes"),
                    tracks: altTracks
                )
            }

            // Fallback for single-candidate without explicit candidate_a dictionary
            if candA.tracks.isEmpty, let trkList = p["tracks"] as? [[String: Any]] {
                let parsedTracks = Self.parseTrackItemList(trkList)
                candA = CandidatePayload(
                    modelId: p.stringValue(forKey: "model", default: "Continuum DJ"),
                    provider: p.stringValue(forKey: "provider", default: "gemini"),
                    playlistTitle: p.stringValue(forKey: "title", default: "Curated Playlist"),
                    rationale: p.stringValue(forKey: "rationale"),
                    trackCount: parsedTracks.count > 0 ? parsedTracks.count : p.intValue(forKey: "track_count"),
                    durationMinutes: p.doubleValue(forKey: "duration_minutes"),
                    tracks: parsedTracks
                )
            }

            let active = (activeSlot == "B" && candB != nil) ? candB! : candA
            let alt = (activeSlot == "B" && candB != nil) ? candA : candB

            let compSummary = p.stringValue(forKey: "comparison_summary")
            var routineDeltaSummary = p.stringValue(forKey: "routine_delta_summary")
            if routineDeltaSummary.isEmpty, let judgeDict = p["judge_evaluation"] as? [String: Any] {
                routineDeltaSummary = judgeDict.stringValue(forKey: "routine_delta_summary")
            }

            let repPlId = p.stringValue(forKey: "replace_playlist_id")

            var curationProvenance: CurationProvenanceDTO? = nil
            if let provDict = p["curation_provenance"] as? [String: Any],
               let provData = try? JSONSerialization.data(withJSONObject: provDict),
               let prov = try? JSONDecoder().decode(CurationProvenanceDTO.self, from: provData) {
                curationProvenance = prov
            }

            var summary = PendingPlaylistSummary(
                title: active.playlistTitle,
                routineTitle: p.stringValue(forKey: "routine_title"),
                replacePlaylistId: repPlId.isEmpty ? nil : repPlId,
                rationale: active.rationale,
                prompt: p.stringValue(forKey: "prompt"),
                targetDurationMinutes: p.intValue(forKey: "target_duration_minutes", default: 45),
                durationMinutes: active.durationMinutes,
                trackCount: active.trackCount,
                model: active.modelId,
                tracks: active.tracks,
                alternativeTitle: alt?.playlistTitle,
                alternativeModel: alt?.modelId,
                alternativeRationale: alt?.rationale,
                alternativeTrackCount: alt?.trackCount ?? 0,
                alternativeDurationMinutes: alt?.durationMinutes ?? 0.0,
                alternativeTracks: alt?.tracks ?? [],
                comparisonSummary: compSummary.isEmpty ? nil : compSummary,
                routineDeltaSummary: routineDeltaSummary.isEmpty ? nil : routineDeltaSummary,
                activeSlot: activeSlot,
                candidateA: candA,
                candidateB: candB,
                curationProvenance: curationProvenance
            )
            summary.origin = p.stringValue(forKey: "origin", default: "manual_dj")

            let totalTracks = candA.tracks.count + (candB?.tracks.count ?? 0)
            guard totalTracks > 0 else {
                DispatchQueue.main.async {
                    assignIfChanged(&self.pendingPlaylist, nil)
                    completion?()
                }
                return
            }

            DispatchQueue.main.async {
                if assignIfChanged(&self.pendingPlaylist, summary) { self.logSlots("fetch", summary) }
                completion?()
            }
        }
    }

    public func fetchActivePlaylists() {
        let path = self.repoPath
        DispatchQueue.global(qos: .utility).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--list-playlists"])
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                  let list = json["playlists"] as? [[String: Any]] else {
                let err = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any])?["error"] as? String
                    ?? (res.exitCode != 0 ? "Server unreachable or failed to fetch playlists" : "Failed to load playlists")
                DispatchQueue.main.async {
                    assignIfChanged(&self.playlistsLoadError, err)
                }
                return
            }

            let items = list.map { item in
                var provDTO: CurationProvenanceDTO? = nil
                if let provDict = item["curation_provenance"] as? [String: Any],
                   let provData = try? JSONSerialization.data(withJSONObject: provDict),
                   let decoded = try? JSONDecoder().decode(CurationProvenanceDTO.self, from: provData) {
                    provDTO = decoded
                }
                var built = ActiveAIPlaylistItem(
                    ratingKey: item.stringValue(forKey: "rating_key"),
                    title: item.stringValue(forKey: "title"),
                    trackCount: item.intValue(forKey: "track_count"),
                    durationMs: item.intValue(forKey: "duration_ms"),
                    summary: item.stringValue(forKey: "summary"),
                    webUrl: item.stringValue(forKey: "web_url"),
                    destinations: (item["destinations"] as? [String]) ?? [],
                    navidromeId: item["navidrome_id"] as? String,
                    navidromeWebUrl: item["navidrome_web_url"] as? String,
                    updatedAt: item.doubleValue(forKey: "updated_at"),
                    addedAt: item.doubleValue(forKey: "added_at"),
                    curationProvenance: provDTO,
                    kind: item.stringValue(forKey: "kind")
                )
                built.jellyfinId = item["jellyfin_id"] as? String
                built.jellyfinWebUrl = item["jellyfin_web_url"] as? String
                built.userRating = (item["user_rating"] as? String).flatMap { $0.isEmpty ? nil : $0 }
                built.archiveId = (item["archive_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
                built.pulseEntryId = (item["pulse_entry_id"] as? String).flatMap { $0.isEmpty ? nil : $0 }
                return built
            }

            DispatchQueue.main.async {
                assignIfChanged(&self.playlistsLoadError, nil)
                assignIfChanged(&self.activeAIPlaylists, items)
            }
        }
    }

    public func fetchPlaylistTracks(ratingKey: String, title: String? = nil, completion: (([PendingTrackItem]) -> Void)? = nil) {
        if let cached = playlistTracksCache[ratingKey], !cached.isEmpty {
            completion?(cached)
            return
        }

        loadingPlaylistTracks.insert(ratingKey)
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = ["cli_actions.py", "--playlist-tracks", ratingKey]
            if let t = title, !t.isEmpty {
                args.append(contentsOf: ["--playlist-title", t])
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            var fetchedTracks: [PendingTrackItem] = []

            if let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
               let trackList = json["tracks"] as? [[String: Any]] {
                for t in trackList {
                    fetchedTracks.append(PendingTrackItem(
                        ratingKey: t.intValue(forKey: "rating_key"),
                        title: t.stringValue(forKey: "title"),
                        artist: t.stringValue(forKey: "artist"),
                        album: t.stringValue(forKey: "album"),
                        durationMs: t.intValue(forKey: "duration_ms"),
                        phase: t.stringValue(forKey: "phase", default: "flow"),
                        reason: t.stringValue(forKey: "reason"),
                        isSonicBridge: t.boolValue(forKey: "is_sonic_bridge"),
                        userRating: t.doubleValue(forKey: "user_rating")
                    ))
                }
            }

            DispatchQueue.main.async {
                self.loadingPlaylistTracks.remove(ratingKey)
                if !fetchedTracks.isEmpty {
                    self.playlistTracksCache[ratingKey] = fetchedTracks
                }
                completion?(fetchedTracks)
            }
        }
    }

    public func generatePlaylist(
        prompt: String,
        duration: Int = 45,
        curationMode: CurationMode = .balanced,
        aiConfigured: Bool = false,
        aiProvider: String = "gemini",
        shouldUseDualShootout: Bool = false,
        forceSingle: Bool = false,
        routineTitle: String? = nil,
        preset: String? = nil,
        includeWarmup: Bool = true,
        isReroll: Bool = false,
        excludeKeys: [Int] = [],
        excludeSignatures: [String] = [],
        sonicBridgeMode: String? = nil,
        completion: (() -> Void)? = nil
    ) {
        guard !isGenerating else { return }
        isGenerating = true
        isCuratingDual = shouldUseDualShootout && !forceSingle
        self.pendingPlaylist = nil
        let displayPrompt = prompt.isEmpty ? (preset ?? "Vibe") : prompt
        let startMsg = isReroll
            ? "Re-rolling fresh \(curationMode.displayName) tracks (\(duration)m)..."
            : (aiConfigured ? "Curating \(curationMode.displayName) mix for '\(displayPrompt)'..." : "Smart DJ curating workout flow...")
        onStatusUpdate?(startMsg)

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = [
                "cli_actions.py",
                "--generate-playlist",
                "--prompt", prompt,
                "--duration", "\(duration)",
                "--mode", curationMode.rawValue
            ]
            if let pr = preset, !pr.isEmpty {
                args.append(contentsOf: ["--preset", pr])
            }
            if let rt = routineTitle, !rt.isEmpty {
                args.append(contentsOf: ["--routine-title", rt])
            }
            if forceSingle {
                args.append("--single")
                let prov = (aiProvider.isEmpty || aiProvider == "both" || aiProvider == "compare") ? "gemini" : aiProvider
                args.append(contentsOf: ["--provider", prov])
            } else if shouldUseDualShootout {
                args.append("--compare-dual")
            } else if !aiProvider.isEmpty && aiProvider != "both" {
                args.append(contentsOf: ["--provider", aiProvider])
            }
            if !includeWarmup {
                args.append("--no-warmup")
            }
            if isReroll {
                args.append("--reroll")
            }
            if !excludeKeys.isEmpty {
                let keysCsv = excludeKeys.map(String.init).joined(separator: ",")
                args.append(contentsOf: ["--exclude-keys", keysCsv])
            }
            if !excludeSignatures.isEmpty {
                if let data = try? JSONSerialization.data(withJSONObject: excludeSignatures),
                   let jsonStr = String(data: data, encoding: .utf8) {
                    args.append(contentsOf: ["--exclude-signatures", jsonStr])
                }
            }
            if let sbm = sonicBridgeMode, !sbm.isEmpty {
                args.append(contentsOf: ["--sonic-bridge-mode", sbm])
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)

            var msg = aiConfigured ? "AI Playlist Ready" : "Smart Playlist Ready"
            if let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any] {
                let success = json.boolValue(forKey: "success")
                if !success {
                    let errMsg = json.stringValue(forKey: "error", default: "Generation failed")
                    msg = errMsg
                }
            } else if res.output.lowercased().contains("error") {
                msg = "Generation failed (check logs)"
            }

            DispatchQueue.main.async {
                self.isGenerating = false
                self.isCuratingDual = false
                self.onStatusUpdate?(msg)
                self.fetchPendingPlaylist {
                    self.onNeedRefreshStatus?()
                    completion?()
                }
            }
        }
    }

    public func pushPendingPlaylist(
        librarySource: String = "plex",
        serverWebUrl: String = "https://app.plex.tv/desktop",
        autoOpenBrowserOnPush: Bool = false,
        completion: ((Bool, String) -> Void)? = nil
    ) {
        guard !isPushing else { return }
        isPushing = true
        let startMsg = "Pushing to Plex server..."
        onStatusUpdate?(startMsg)

        let path = self.repoPath

        func attemptPush(retriesRemaining: Int) {
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard let self = self else { return }
                let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--push-playlist"])
                let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
                let success = json.boolValue(forKey: "success")
                let webUrl = json.stringValue(forKey: "web_url", default: serverWebUrl)
                let rawErr = json.stringValue(forKey: "error", default: "Push failed")

                if !success && (rawErr.contains("No route to host") || rawErr.contains("Errno 65")) && retriesRemaining > 0 {
                    DispatchQueue.main.async {
                        self.onStatusUpdate?("Route re-establishing, retrying...")
                    }
                    Thread.sleep(forTimeInterval: 1.0)
                    attemptPush(retriesRemaining: retriesRemaining - 1)
                    return
                }

                let friendlyErr: String
                if rawErr.contains("No route to host") || rawErr.contains("Errno 65") {
                    friendlyErr = "Plex server unreachable (No route to host). Check network & retry."
                } else if rawErr.contains("timed out") || rawErr.contains("Timeout") {
                    friendlyErr = "Plex server timed out. Please retry."
                } else {
                    friendlyErr = rawErr
                }

                DispatchQueue.main.async {
                    self.isPushing = false
                    if success {
                        let rawDests = (json["destinations"] as? [String]) ?? []
                        let dests = rawDests.isEmpty ? ["Plex"] : rawDests
                        let summary = dests.joined(separator: " & ")
                        let pushedTitle = json.stringValue(forKey: "title", default: "AI Playlist")
                        let trackCount = json.intValue(forKey: "track_count", default: 0)

                        self.onStatusUpdate?("Pushed to \(summary)! Ready for listening.")
                        self.onPushCompleted?(pushedTitle, dests, trackCount, webUrl)

                        self.pendingPlaylist = nil
                        self.fetchActivePlaylists()
                        if autoOpenBrowserOnPush {
                            self.onOpenBrowser?(webUrl)
                        }
                    } else {
                        self.onStatusUpdate?(friendlyErr)
                    }
                    completion?(success, success ? webUrl : friendlyErr)
                }
            }
        }

        attemptPush(retriesRemaining: 1)
    }

    public func pushBothPlaylists(
        librarySource: String = "plex",
        serverWebUrl: String = "https://app.plex.tv/desktop",
        autoOpenBrowserOnPush: Bool = false,
        completion: ((Bool, String) -> Void)? = nil
    ) {
        guard !isPushing else { return }
        isPushing = true
        let startMsg = "Pushing both playlists to Plex..."
        onStatusUpdate?(startMsg)

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--push-both"])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let success = json.boolValue(forKey: "success")
            let webUrl = json.stringValue(forKey: "web_url", default: serverWebUrl)
            let rawErr = json.stringValue(forKey: "error", default: "Push both failed")

            DispatchQueue.main.async {
                self.isPushing = false
                if success {
                    let rawDests = (json["destinations"] as? [String]) ?? []
                    let dests = rawDests.isEmpty ? ["Plex"] : rawDests
                    let summary = dests.joined(separator: " & ")
                    let titleA = json.stringValue(forKey: "title_a", default: "Candidate A")
                    let titleB = json.stringValue(forKey: "title_b", default: "Candidate B")
                    let totalTracks = json.intValue(forKey: "track_count", default: 0)

                    self.onStatusUpdate?("Pushed both playlists to \(summary)!")
                    self.onPushCompleted?("\(titleA) & \(titleB)", dests, totalTracks, webUrl)

                    self.pendingPlaylist = nil
                    self.fetchActivePlaylists()
                    if autoOpenBrowserOnPush {
                        self.onOpenBrowser?(webUrl)
                    }
                } else {
                    self.onStatusUpdate?(rawErr)
                }
                completion?(success, success ? webUrl : rawErr)
            }
        }
    }

    public func selectCandidateSlot(_ slot: String) {
        guard var p = pendingPlaylist else { return }
        let targetSlot = slot.uppercased()
        guard targetSlot == "A" || targetSlot == "B" else { return }
        if targetSlot == p.activeSlot { return }

        p.activeSlot = targetSlot
        let active = (targetSlot == "B" && p.candidateB != nil) ? p.candidateB! : p.candidateA
        let alt = (targetSlot == "B" && p.candidateB != nil) ? p.candidateA : p.candidateB

        p.title = active.playlistTitle
        p.rationale = active.rationale
        p.model = active.modelId
        p.trackCount = active.trackCount
        p.durationMinutes = active.durationMinutes
        p.tracks = active.tracks

        if let alt = alt {
            p.alternativeTitle = alt.playlistTitle
            p.alternativeRationale = alt.rationale
            p.alternativeModel = alt.modelId
            p.alternativeTrackCount = alt.trackCount
            p.alternativeDurationMinutes = alt.durationMinutes
            p.alternativeTracks = alt.tracks
        }

        self.pendingPlaylist = p
        logSlots("select \(targetSlot)", p)
        runStagedMutation(["cli_actions.py", "--swap-pending", "--slot", targetSlot])
    }

    public func swapToAlternativePlaylist() {
        guard let p = pendingPlaylist else { return }
        let nextSlot = (p.activeSlot == "A") ? "B" : "A"
        selectCandidateSlot(nextSlot)
    }

    public func removeStagedTrack(ratingKey: Int, slot: String? = nil, completion: (() -> Void)? = nil) {
        guard var summary = pendingPlaylist else { return }
        // Optimistic UI update
        let targetSlot = slot?.uppercased()
        if targetSlot == "A" || targetSlot == nil {
            summary.candidateA.tracks.removeAll { $0.ratingKey == ratingKey }
            summary.candidateA.trackCount = summary.candidateA.tracks.count
            let totalMs = summary.candidateA.tracks.reduce(0) { $0 + $1.durationMs }
            summary.candidateA.durationMinutes = (Double(totalMs) / 60000.0 * 10).rounded() / 10
        }
        if targetSlot == "B" || targetSlot == nil {
            summary.candidateB?.tracks.removeAll { $0.ratingKey == ratingKey }
            if var b = summary.candidateB {
                b.trackCount = b.tracks.count
                let totalMs = b.tracks.reduce(0) { $0 + $1.durationMs }
                b.durationMinutes = (Double(totalMs) / 60000.0 * 10).rounded() / 10
                summary.candidateB = b
            }
        }

        // Sync active projections
        let active = (summary.activeSlot == "B" && summary.candidateB != nil) ? summary.candidateB! : summary.candidateA
        let alt = (summary.activeSlot == "B" && summary.candidateB != nil) ? summary.candidateA : summary.candidateB

        summary.tracks = active.tracks
        summary.trackCount = active.trackCount
        summary.durationMinutes = active.durationMinutes
        summary.title = active.playlistTitle
        summary.model = active.modelId
        summary.rationale = active.rationale

        if let alt = alt {
            summary.alternativeTracks = alt.tracks
            summary.alternativeTrackCount = alt.trackCount
            summary.alternativeDurationMinutes = alt.durationMinutes
            summary.alternativeTitle = alt.playlistTitle
            summary.alternativeModel = alt.modelId
            summary.alternativeRationale = alt.rationale
        }

        self.pendingPlaylist = summary

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = ["cli_actions.py", "--remove-staged-track", "\(ratingKey)"]
            if let s = slot {
                args.append(contentsOf: ["--slot", s])
            }
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            DispatchQueue.main.async {
                self.fetchPendingPlaylist()
                completion?()
            }
        }
    }

    public func swapStagedTrack(ratingKey: Int, slot: String? = nil, completion: (() -> Void)? = nil) {
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = ["cli_actions.py", "--swap-staged-track", "\(ratingKey)"]
            if let s = slot {
                args.append(contentsOf: ["--slot", s])
            }
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            DispatchQueue.main.async {
                self.fetchPendingPlaylist()
                completion?()
            }
        }
    }

    public func rateTrack(ratingKey: Int, rating: Double, completion: (() -> Void)? = nil) {
        // Optimistic UI update
        if var summary = pendingPlaylist {
            for i in 0..<summary.tracks.count {
                if summary.tracks[i].ratingKey == ratingKey {
                    summary.tracks[i].userRating = rating
                }
            }
            for i in 0..<summary.alternativeTracks.count {
                if summary.alternativeTracks[i].ratingKey == ratingKey {
                    summary.alternativeTracks[i].userRating = rating
                }
            }
            for i in 0..<summary.candidateA.tracks.count {
                if summary.candidateA.tracks[i].ratingKey == ratingKey {
                    summary.candidateA.tracks[i].userRating = rating
                }
            }
            if summary.candidateB != nil {
                for i in 0..<summary.candidateB!.tracks.count {
                    if summary.candidateB!.tracks[i].ratingKey == ratingKey {
                        summary.candidateB!.tracks[i].userRating = rating
                    }
                }
            }
            self.pendingPlaylist = summary
        }

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard self != nil else { return }
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--rate-track", "\(ratingKey)", String(format: "%.1f", rating), "--rating-scale=10"])
            DispatchQueue.main.async {
                completion?()
            }
        }
    }

    public func clearPendingPlaylist() {
        self.pendingPlaylist = nil
        onStatusUpdate?("Cleared staged playlist")
        PlaylistPreviewWindowController.shared.close()

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--clear-pending"])
            DispatchQueue.main.async {
                self.fetchPendingPlaylist()
            }
        }
    }

    public func deletePlaylist(ratingKey: String, title: String? = nil, completion: ((Bool, String) -> Void)? = nil) {
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = ["cli_actions.py", "--delete-playlist", ratingKey]
            if let t = title, !t.isEmpty {
                args.append(contentsOf: ["--playlist-title", t])
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            var success = false
            var msg = "Playlist deletion finished."
            if let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any] {
                success = json["success"] as? Bool ?? false
                msg = json["message"] as? String ?? msg
            }
            DispatchQueue.main.async {
                self.fetchActivePlaylists()
                completion?(success, msg)
            }
        }
    }

    public func deletePlaylistsBulk(items: [[String: String]], completion: ((Bool, String) -> Void)? = nil) {
        guard !items.isEmpty else {
            completion?(true, "No playlists selected.")
            return
        }
        let path = self.repoPath
        guard let jsonData = try? JSONSerialization.data(withJSONObject: items),
              let jsonStr = String(data: jsonData, encoding: .utf8) else {
            completion?(false, "Failed to encode bulk deletion items.")
            return
        }

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let args = ["cli_actions.py", "--delete-playlists-json", jsonStr]
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            var success = false
            var msg = "Bulk deletion completed."
            if let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any] {
                success = json["success"] as? Bool ?? false
                msg = json["message"] as? String ?? msg
            }
            DispatchQueue.main.async {
                self.fetchActivePlaylists()
                completion?(success, msg)
            }
        }
    }
}
