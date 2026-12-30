import Foundation
import AppKit

extension AppStateManager {
    private static let statusSyncLock = NSLock()
    private static var isStatusRefreshInFlight = false
    private static var needsTrailingRefresh = false
    private static var lastRefreshEpoch: TimeInterval = 0

    public func refreshStatusIfStale(minInterval: TimeInterval = 20.0) {
        let now = Date().timeIntervalSince1970
        AppStateManager.statusSyncLock.lock()
        let isFresh = (now - AppStateManager.lastRefreshEpoch) < minInterval
        let inFlight = AppStateManager.isStatusRefreshInFlight
        AppStateManager.statusSyncLock.unlock()
        if isFresh || inFlight { return }
        refreshStatus()
    }

    public func refreshStatus() {
        AppStateManager.statusSyncLock.lock()
        if AppStateManager.isStatusRefreshInFlight {
            AppStateManager.needsTrailingRefresh = true
            AppStateManager.statusSyncLock.unlock()
            return
        }
        AppStateManager.lastRefreshEpoch = Date().timeIntervalSince1970
        AppStateManager.isStatusRefreshInFlight = true
        AppStateManager.statusSyncLock.unlock()

        performStatusRefresh()
    }

    private func performStatusRefresh() {
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            defer {
                AppStateManager.statusSyncLock.lock()
                let runTrailing = AppStateManager.needsTrailingRefresh
                AppStateManager.needsTrailingRefresh = false
                AppStateManager.isStatusRefreshInFlight = false
                AppStateManager.statusSyncLock.unlock()

                if runTrailing {
                    self?.performStatusRefresh()
                }
            }
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--status"])
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any] else {
                if !CadenceHostRoleStore.shared.isClientMode {
                    DispatchQueue.main.async { self.stagingService.fetchPendingPlaylist() }
                }
                return
            }
            if res.exitCode != 0 || (json["success"] as? Bool) == false {
                // Never overwrite last-known Plex/Navidrome/AI configuration state on a remote transport
                // failure or timeout — surface the explicit fault instead of flashing "Plex Server Offline".
                let errMsg = (json["error"] as? String) ?? "Status refresh failed (exit \(res.exitCode))"
                DispatchQueue.main.async {
                    self.setStatus(errMsg, kind: .error)
                }
                return
            }

            var capsDTO: CapabilitiesEnvelopeDTO? = nil
            let musicCapObj = (json["capabilities"] as? [String: Any])?["music"] as? [String: Any]
                ?? json["music_providers"] as? [String: Any]
                ?? json["capabilities"] as? [String: Any]

            if let capObj = musicCapObj,
               let capData = try? JSONSerialization.data(withJSONObject: capObj) {
                capsDTO = try? JSONDecoder().decode(CapabilitiesEnvelopeDTO.self, from: capData)
            }

            let libSource = json.stringValue(forKey: "library_source", default: "plex")
            let enPlex = json.boolValue(forKey: "enable_plex", default: true)
            let pConf = json.boolValue(forKey: "plex_configured")
            let enNav = json.boolValue(forKey: "enable_navidrome", default: false)
            let navConf = json.boolValue(forKey: "navidrome_configured")
            let navUrl = json.stringValue(forKey: "navidrome_url", default: "")
            let navUser = json.stringValue(forKey: "navidrome_user", default: "")
            let navMirror = json.boolValue(forKey: "navidrome_mirror_push")
            let aiConf = json.boolValue(forKey: "ai_configured")
            let aiProv = json.stringValue(forKey: "ai_provider", default: "gemini")
            let gemConf = json.boolValue(forKey: "gemini_configured")
            let oaiConf = json.boolValue(forKey: "openai_configured")
            let enGemini = json.boolValue(forKey: "enable_gemini", default: true)
            let enOpenai = json.boolValue(forKey: "enable_openai", default: true)
            let gemKeyPresent = json.boolValue(forKey: "gemini_key_present", default: gemConf)
            let oaiKeyPresent = json.boolValue(forKey: "openai_key_present", default: oaiConf)
            let sName = json.stringValue(forKey: "server_name", default: "Plex Media Server")
            let eqAvail = json.boolValue(forKey: "equilibrium_available")
            let oOAuth = json.boolValue(forKey: "oura_oauth_connected")
            let oConf = json.boolValue(forKey: "oura_configured")
            let ahAvail = json.boolValue(forKey: "apple_health_available")
            let livingContext = self.parseLivingContext(from: json)
            let hConf = json.boolValue(forKey: "hevy_configured")
            let hSource = json.stringValue(forKey: "hevy_source", default: "none")
            let smartAvail = json.boolValue(forKey: "smart_dj_available", default: true)
            let cEngine = json.stringValue(forKey: "curation_engine", default: aiConf ? "ai" : "smart_local")

            var stats = LibraryStatsSummary()
            if let st = json["library_stats"] as? [String: Any] {
                stats = LibraryStatsSummary.fromDict(st)
            }
            var plexStats = stats
            if let pst = json["plex_library_stats"] as? [String: Any] {
                plexStats = LibraryStatsSummary.fromDict(pst)
            }
            var navCatalogStats = LibraryStatsSummary()
            if let nst = json["navidrome_library_stats"] as? [String: Any] {
                navCatalogStats = LibraryStatsSummary.fromDict(nst)
            }

            var syncSummary: String? = nil
            var sProgPct: Double? = nil
            var sProgProcessed: Int? = nil
            var sProgTotal: Int? = nil
            var sProgBatchInfo: String? = nil

            if let sp = json["sync_progress"] as? [String: Any], sp["active"] as? Bool == true {
                sProgPct = sp["progress_pct"] as? Double
                sProgProcessed = sp["processed_tracks"] as? Int
                sProgTotal = sp["total_tracks"] as? Int
                if let curB = sp["current_batch"] as? Int, let totB = sp["total_batches"] as? Int, totB > 0 {
                    sProgBatchInfo = "Batch \(curB)/\(totB)"
                }
            }

            var amSummary: String? = nil
            var amPct: Double? = nil
            if let am = json["audiomuse_status"] as? [String: Any] {
                amSummary = am["summary"] as? String
                amPct = am["progress_pct"] as? Double
            }

            if let wm = json["watermark"] as? [String: Any] {
                let lastEpoch = wm.intValue(forKey: "last_sync_epoch")
                let syncTracks = wm.intValue(forKey: "total_tracks")
                if lastEpoch > 0 {
                    let date = Date(timeIntervalSince1970: TimeInterval(lastEpoch))
                    let df = DateFormatter()
                    df.dateFormat = ClockFormat.syncStampFormat
                    let timeStr = df.string(from: date)
                    if syncTracks > 0 {
                        syncSummary = "Last sync: \(timeStr) (+\(syncTracks) tracks)"
                    } else {
                        syncSummary = "Last sync: \(timeStr) (up to date)"
                    }
                }
            }

            var uName = self.currentUserName
            var uUuid = self.currentUserUuid
            var uEmail = self.currentUserEmail
            var uThumb = self.currentUserThumb
            if let cu = json["current_user"] as? [String: Any] {
                uName = cu.stringValue(forKey: "title", default: uName)
                uUuid = cu.stringValue(forKey: "uuid", default: uUuid)
                uEmail = cu.stringValue(forKey: "email", default: uEmail)
                uThumb = cu.stringValue(forKey: "thumb", default: uThumb)
            }

            var hUsers: [PlexHomeUserItem] = []
            if let huList = json["home_users"] as? [[String: Any]] {
                for u in huList {
                    hUsers.append(PlexHomeUserItem(
                        id: u.stringValue(forKey: "uuid"),
                        title: u.stringValue(forKey: "title", default: "User"),
                        admin: u.boolValue(forKey: "admin"),
                        protected: u.boolValue(forKey: "protected"),
                        thumb: u.stringValue(forKey: "thumb")
                    ))
                }
            }

            var exGenres: [String] = []
            if let exList = json["excluded_genres"] as? [String] {
                exGenres = exList
            }

            let artPolicy = json.stringValue(forKey: "artist_cap_policy", default: StorageManager.shared.getEnvValue(for: "ARTIST_CAP_POLICY") ?? "dynamic")
            let cooldownHist = json.boolValue(forKey: "enable_cooldown_history", default: (StorageManager.shared.getEnvValue(for: "ENABLE_COOLDOWN_HISTORY") ?? "true").lowercased() != "false")
            let minSeparation = json.intValue(forKey: "min_artist_separation_tracks", default: Int(StorageManager.shared.getEnvValue(for: "MIN_ARTIST_SEPARATION_TRACKS") ?? "5") ?? 5)

            var dpEnabled = self.dailyPulseEnabled
            var dpDuration = self.dailyPulseDuration
            var dpTime = self.dailyPulseTime
            var dpModel = self.dailyPulseModel
            var dpMode = self.dailyPulseCurationMode
            var dpDoneToday = self.dailyPulseCompletedToday
            var dpPendingOffline = self.dailyPulsePendingOfflinePush
            var dpLivingEnabled = self.livingPulseEnabled
            var dpActivePhase = self.activeCircadianPhase
            var dpPhasesDone = self.circadianPhasesCompleted
            var dpSchedule = self.circadianSchedule
            var dpLastPhase = self.lastCircadianPhase
            var dpHistory: [DailyPulseHistoryEntry] = self.dailyPulseHistory
            var dpRatingsSummary = self.pulseCoordinator.mixRatingsSummary
            var dpLifecycleModel = self.cadenceLifecycleModel
            if let dp = json["daily_pulse_status"] as? [String: Any] {
                dpEnabled = dp.boolValue(forKey: "enabled", default: true)
                dpDuration = dp.intValue(forKey: "duration_minutes", default: 60)
                dpTime = dp.stringValue(forKey: "schedule_time", default: "07:00")
                dpModel = dp.stringValue(forKey: "model", default: StorageManager.shared.getEnvValue(for: "DAILY_PULSE_MODEL") ?? "default")
                let modeRaw = dp.stringValue(forKey: "curation_mode", default: StorageManager.shared.getEnvValue(for: "DAILY_PULSE_CURATION_MODE") ?? "balanced").lowercased()
                dpMode = CurationMode(rawValue: modeRaw) ?? .balanced
                dpLifecycleModel = dp.stringValue(forKey: "lifecycle_model", default: StorageManager.shared.getEnvValue(for: "CADENCE_LIFECYCLE_MODEL") ?? "evergreen")
                dpDoneToday = dp.boolValue(forKey: "completed_today", default: false)
                dpPendingOffline = dp.boolValue(forKey: "pending_offline_push", default: false)
                dpLivingEnabled = dp.boolValue(forKey: "living_mode_enabled", default: true)
                dpActivePhase = dp.stringValue(forKey: "active_circadian_phase", default: "morning")
                dpPhasesDone = (dp["phases_completed"] as? [String]) ?? []
                if let rawSchedule = dp["circadian_schedule"] as? [[String: Any]], !rawSchedule.isEmpty {
                    dpSchedule = rawSchedule.map { item in
                        CircadianPhaseSlot(
                            phase: item.stringValue(forKey: "phase"),
                            time: item.stringValue(forKey: "time"),
                            enabled: item.boolValue(forKey: "enabled", default: true)
                        )
                    }
                }
                dpLastPhase = dp.stringValue(forKey: "last_phase", default: "morning")
                if let rawHist = dp["history"] as? [[String: Any]] {
                    dpHistory = rawHist.map { item in
                        let rawDests = (item["destinations"] as? [String]) ?? []
                        let pc = item["pulse_context"] as? [String: Any]
                        let pMethod = pc?["pulse_method"] as? String ?? ""
                        let pMethodCfg = pc?["pulse_method_configured"] as? String ?? ""
                        let pDaypart = pc?["daypart"] as? String ?? ""
                        let rawRating = (item["user_rating"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
                        return DailyPulseHistoryEntry(
                            id: item.stringValue(forKey: "id"),
                            title: item.stringValue(forKey: "title"),
                            archetype: item.stringValue(forKey: "archetype", default: "Flow"),
                            trackCount: item.intValue(forKey: "track_count"),
                            durationMs: item.intValue(forKey: "duration_ms"),
                            destinations: rawDests.isEmpty ? ["Plex"] : rawDests,
                            weatherSummary: item.stringValue(forKey: "weather_summary"),
                            readinessSummary: item.stringValue(forKey: "readiness_summary"),
                            workoutSummary: item.stringValue(forKey: "workout_summary"),
                            playlistId: item.stringValue(forKey: "playlist_id"),
                            summary: item.stringValue(forKey: "summary"),
                            timestamp: item.stringValue(forKey: "timestamp"),
                            pulseMethod: pMethod,
                            pulseMethodConfigured: pMethodCfg,
                            daypart: pDaypart,
                            userRating: (rawRating?.isEmpty == false ? rawRating : nil)
                        )
                    }
                }
                if let rsDict = dp["ratings_summary"] as? [String: Any] {
                    dpRatingsSummary = MixRatingsSummary.fromDict(rsDict)
                }
            }

            var parsedAiUsage = self.aiUsage
            if let uDict = json["ai_usage"] as? [String: Any] {
                parsedAiUsage = AIUsageSummary.fromDict(uDict)
            }
            let defDual = json.boolValue(forKey: "default_dual_compare", default: true)

            var navStats = NavidromeStatsSummary()
            if let nd = json["navidrome_stats"] as? [String: Any] {
                navStats.connected = nd["connected"] as? Bool ?? false
                navStats.totalTracks = nd["total_tracks"] as? Int ?? 0
                navStats.totalFolders = nd["total_folders"] as? Int ?? 0
                navStats.starredTracks = nd["starred_tracks"] as? Int ?? 0
                navStats.ratedTracks = nd["rated_tracks"] as? Int ?? 0
                navStats.serverVersion = nd["server_version"] as? String ?? ""
                navStats.openSubsonic = nd["open_subsonic"] as? Bool ?? false
                navStats.lastScan = nd["last_scan"] as? String ?? ""
                navStats.isScanning = nd["is_scanning"] as? Bool ?? false
                navStats.stale = nd["stale"] as? Bool ?? false
                navStats.latencyMs = nd["latency_ms"] as? Int ?? 0
            }

            var rsStatus = RatingsSyncStatusSummary()
            let rsRaw = json["ratings_sync_status"] as? [String: Any]
            if let rs = rsRaw {
                rsStatus.syncEnabled = rs["sync_enabled"] as? Bool ?? true
                rsStatus.status = rs["status"] as? String ?? "in_sync"
                rsStatus.lastSyncTimestamp = rs["last_sync_timestamp"] as? String ?? ""
                rsStatus.lastSyncSummary = rs["last_sync_summary"] as? String ?? "Ready to sync"
                rsStatus.plexRatedCount = rs["plex_rated_count"] as? Int ?? 0
                rsStatus.navidromeRatedCount = rs["navidrome_rated_count"] as? Int ?? 0
                rsStatus.navidromeStarredCount = rs["navidrome_starred_count"] as? Int ?? 0
            }

            var vState = self.vaultState
            var vPath = self.vaultPath
            var vKeys = self.vaultConfiguredKeys
            var vHasBak = self.vaultHasBackup
            if let vault = json["vault"] as? [String: Any] {
                vState = vault["state"] as? String ?? "UNINITIALIZED"
                vPath = vault["path"] as? String ?? ""
                vKeys = vault["configured_key_names"] as? [String] ?? []
                vHasBak = vault["has_backup"] as? Bool ?? false
            }

            let jfStatus = JellyfinStatus(json: json)
            let pushPlex = json.boolValue(forKey: "push_to_plex", default: true)
            let pushNav = json.boolValue(forKey: "push_to_navidrome", default: (StorageManager.shared.getEnvValue(for: "NAVIDROME_MIRROR_PUSH") ?? "false").lowercased() == "true")
            let dpRetention = json.intValue(forKey: "daily_pulse_window", default: Int(StorageManager.shared.getEnvValue(for: "DAILY_PULSE_WINDOW") ?? "5") ?? 5)
            let aiRetention = json.intValue(forKey: "ai_playlist_retention_limit", default: Int(StorageManager.shared.getEnvValue(for: "AI_PLAYLIST_RETENTION_LIMIT") ?? "20") ?? 20)
            let sBridgeMode = json.stringValue(forKey: "sonic_bridge_mode", default: StorageManager.shared.getEnvValue(for: "SONIC_BRIDGE_MODE") ?? "balanced")
            let dpBridgeMode = json.stringValue(forKey: "daily_pulse_bridge_mode", default: StorageManager.shared.getEnvValue(for: "DAILY_PULSE_BRIDGE_MODE") ?? "balanced")
            let cfBridgeMode = json.stringValue(forKey: "cadence_fit_bridge_mode", default: StorageManager.shared.getEnvValue(for: "CADENCE_FIT_BRIDGE_MODE") ?? "subtle")
            let cfModel = json.stringValue(forKey: "cadence_fit_model", default: StorageManager.shared.getEnvValue(for: "CADENCE_FIT_MODEL") ?? "default")
            let enPlaylisty = json.boolValue(forKey: "enable_playlisty", default: false)
            let plHandoff = json.stringValue(forKey: "playlisty_handoff_mode", default: "plif_preview")
            let plShortcut = json.stringValue(forKey: "playlisty_shortcut_name", default: "Cadence to Apple Music")
            let plAutoICloud = json.boolValue(forKey: "auto_export_icloud_playlists", default: false)
            var icloudRetention = ICloudPlaylistRetentionConfig()
            icloudRetention.scope = json.stringValue(forKey: "icloud_playlists_scope", default: "all")
            icloudRetention.maxCount = json.intValue(forKey: "icloud_playlists_max_count", default: 15)
            icloudRetention.maxAgeDays = json.intValue(forKey: "icloud_playlists_max_age_days", default: 14)
            icloudRetention.playlistCount = json.intValue(forKey: "icloud_playlists_count", default: 0)
            icloudRetention.fileCount = json.intValue(forKey: "icloud_playlists_file_count", default: 0)

            DispatchQueue.main.async {
                assignIfChanged(&self.sonicBridgeMode, sBridgeMode)
                assignIfChanged(&self.dailyPulseBridgeMode, dpBridgeMode)
                assignIfChanged(&self.cadenceFitBridgeMode, cfBridgeMode)
                assignIfChanged(&self.enablePlaylisty, enPlaylisty)
                assignIfChanged(&self.playlistyHandoffMode, plHandoff)
                assignIfChanged(&self.playlistyShortcutName, plShortcut)
                assignIfChanged(&self.autoExportICloudPlaylists, plAutoICloud)
                assignIfChanged(&self.icloudPlaylistRetention, icloudRetention)
                if self.cadenceFitModel == "default" || self.cadenceFitModel.isEmpty {
                    assignIfChanged(&self.cadenceFitModel, cfModel)
                }
                assignIfChanged(&self.pushToPlex, pushPlex)
                assignIfChanged(&self.pushToNavidrome, pushNav)
                assignIfChanged(&self.jellyfin, jfStatus)
                assignIfChanged(&self.dailyPulseRetentionDays, dpRetention)
                assignIfChanged(&self.aiPlaylistRetentionLimit, aiRetention)
                assignIfChanged(&self.cadenceLifecycleModel, dpLifecycleModel)
                assignIfChanged(&self.authCoordinator.librarySource, libSource)
                assignIfChanged(&self.authCoordinator.enablePlex, enPlex)
                assignIfChanged(&self.authCoordinator.plexConfigured, pConf)
                assignIfChanged(&self.authCoordinator.enableNavidrome, enNav)
                assignIfChanged(&self.authCoordinator.navidromeConfigured, navConf)
                assignIfChanged(&self.authCoordinator.navidromeUrl, navUrl)
                assignIfChanged(&self.authCoordinator.navidromeUser, navUser)
                assignIfChanged(&self.authCoordinator.navidromeMirrorPush, navMirror)
                assignIfChanged(&self.authCoordinator.aiConfigured, aiConf)
                assignIfChanged(&self.authCoordinator.aiProvider, aiProv)
                assignIfChanged(&self.authCoordinator.geminiConfigured, gemConf)
                assignIfChanged(&self.authCoordinator.openaiConfigured, oaiConf)
                assignIfChanged(&self.authCoordinator.enableGemini, enGemini)
                assignIfChanged(&self.authCoordinator.enableOpenai, enOpenai)
                assignIfChanged(&self.authCoordinator.geminiKeyPresent, gemKeyPresent)
                assignIfChanged(&self.authCoordinator.openaiKeyPresent, oaiKeyPresent)
                let newAnth = LLMProviderFlags(configured: json.boolValue(forKey: "anthropic_configured"), enabled: json.boolValue(forKey: "enable_anthropic", default: true), keyPresent: json.boolValue(forKey: "anthropic_key_present"))
                assignIfChanged(&self.authCoordinator.anthropic, newAnth)
                let newLocal = LLMProviderFlags(configured: json.boolValue(forKey: "local_llm_configured"), enabled: json.boolValue(forKey: "enable_local_llm", default: false), keyPresent: json.boolValue(forKey: "local_llm_key_present"))
                assignIfChanged(&self.authCoordinator.localLlm, newLocal)
                assignIfChanged(&self.authCoordinator.defaultDualCompare, defDual)
                assignIfChanged(&self.authCoordinator.serverName, sName)
                assignIfChanged(&self.authCoordinator.currentUserName, uName)
                assignIfChanged(&self.authCoordinator.currentUserUuid, uUuid)
                assignIfChanged(&self.authCoordinator.currentUserEmail, uEmail)
                assignIfChanged(&self.authCoordinator.currentUserThumb, uThumb)
                assignIfChanged(&self.authCoordinator.homeUsers, hUsers)
                assignIfChanged(&self.authCoordinator.smartDjAvailable, smartAvail)
                assignIfChanged(&self.authCoordinator.curationEngine, cEngine)
                assignIfChanged(&self.authCoordinator.serverWebUrl, json.stringValue(forKey: "web_url", default: self.serverWebUrl))

                assignIfChanged(&self.telemetryService.libraryStats, stats)
                assignIfChanged(&self.telemetryService.plexLibraryStats, plexStats)
                assignIfChanged(&self.telemetryService.navidromeLibraryStats, navCatalogStats)
                assignIfChanged(&self.telemetryService.navidromeStats, navStats)
                assignIfChanged(&self.telemetryService.ratingsSyncStatus, rsStatus)
                if let rsRaw { self.applyRatingsSyncDetails(rsRaw) }
                assignIfChanged(&self.telemetryService.equilibriumAvailable, eqAvail)
                assignIfChanged(&self.telemetryService.ouraOAuthConnected, oOAuth)
                assignIfChanged(&self.telemetryService.ouraConfigured, oConf)
                assignIfChanged(&self.telemetryService.appleHealthAvailable, ahAvail)
                self.applyLivingContext(livingContext)
                assignIfChanged(&self.telemetryService.excludedGenres, exGenres)
                assignIfChanged(&self.artistCapPolicy, artPolicy)
                assignIfChanged(&self.enableCooldownHistory, cooldownHist)
                assignIfChanged(&self.minArtistSeparationTracks, minSeparation)
                assignIfChanged(&self.telemetryService.aiUsage, parsedAiUsage)
                assignIfChanged(&self.telemetryService.aiDailyRequestLimit, parsedAiUsage.dailyLimit)
                BackgroundJobCenter.shared.updateHostActivity(from: json["active_llm_activity"] as? [String: Any])
                assignIfChanged(&self.telemetryService.hevyConfigured, hConf)
                assignIfChanged(&self.telemetryService.hevyKeySource, hSource)
                if let sSum = syncSummary, !sSum.isEmpty {
                    assignIfChanged(&self.telemetryService.lastSyncSummary, sSum)
                }
                assignIfChanged(&self.telemetryService.syncProgressPct, sProgPct)
                assignIfChanged(&self.telemetryService.syncProcessedTracks, sProgProcessed)
                assignIfChanged(&self.telemetryService.syncTotalTracks, sProgTotal)
                assignIfChanged(&self.telemetryService.syncBatchInfo, sProgBatchInfo)
                assignIfChanged(&self.telemetryService.audiomuseTaskSummary, amSummary)
                assignIfChanged(&self.telemetryService.audiomuseProgressPct, amPct)

                assignIfChanged(&self.pulseCoordinator.dailyPulseEnabled, dpEnabled)
                assignIfChanged(&self.pulseCoordinator.dailyPulseDuration, dpDuration)
                assignIfChanged(&self.pulseCoordinator.dailyPulseTime, dpTime)
                assignIfChanged(&self.pulseCoordinator.dailyPulseModel, dpModel)
                assignIfChanged(&self.pulseCoordinator.dailyPulseCurationMode, dpMode)
                assignIfChanged(&self.pulseCoordinator.dailyPulseCompletedToday, dpDoneToday)
                assignIfChanged(&self.pulseCoordinator.dailyPulsePendingOfflinePush, dpPendingOffline)
                assignIfChanged(&self.livingPulseEnabled, dpLivingEnabled)
                assignIfChanged(&self.activeCircadianPhase, dpActivePhase)
                assignIfChanged(&self.circadianPhasesCompleted, dpPhasesDone)
                assignIfChanged(&self.circadianSchedule, dpSchedule)
                assignIfChanged(&self.lastCircadianPhase, dpLastPhase)
                assignIfChanged(&self.pulseCoordinator.dailyPulseHistory, dpHistory)
                assignIfChanged(&self.dailyPulseHistory, dpHistory)
                if self.pulseCoordinator.mixRatingsSummary != dpRatingsSummary {
                    self.objectWillChange.send()
                    self.pulseCoordinator.mixRatingsSummary = dpRatingsSummary
                }

                assignIfChanged(&self.vaultState, vState)
                assignIfChanged(&self.vaultPath, vPath)
                assignIfChanged(&self.vaultConfiguredKeys, vKeys)
                assignIfChanged(&self.vaultHasBackup, vHasBak)
                assignIfChanged(&self.capabilities, capsDTO)
                self.parseProviderSummaries(from: json)

                let lowerStatus = self.statusMessage.lowercased()
                let isRecoverableStatus = self.statusKind == .error
                    || self.statusMessage == "Ready"
                    || lowerStatus.contains("ready")
                    || lowerStatus.contains("offline")
                    || lowerStatus.contains("unreachable")
                    || lowerStatus.contains("timed out")
                    || lowerStatus.contains("status refresh failed")
                if isRecoverableStatus {
                    let hasProvider = pConf || (enNav && navConf) || jfStatus.configured
                    let engineLabel = LLMProvider.label(aiProv)
                    let nextStatus = hasProvider
                        ? (aiConf ? "AI DJ Ready (\(engineLabel))" : "Smart Mood DJ Ready (Local & Sonic)")
                        : "Plex Server Offline"
                    let nextKind: StatusKind = hasProvider ? .success : .error
                    if self.statusMessage != nextStatus || self.statusKind != nextKind {
                        self.setStatus(nextStatus, kind: nextKind)
                    }
                }
            }

            self.stagingService.fetchPendingPlaylist()
            self.stagingService.fetchActivePlaylists()
            self.telemetryService.fetchHevyRoutines()
            self.fetchFitGenreSettings()
        }
    }

    public var isEvergreenShiftsLifecycle: Bool {
        cadenceLifecycleModel.lowercased() == "evergreen_shifts"
    }

    public func dailyPulseTargetTitle(for phase: String? = nil, dayName: String? = nil) -> String {
        if isRollingDailyLifecycle {
            return "[Continuum] - Daily • \(dayName ?? TimeFormattingUtils.currentDayOfWeek())"
        }
        if isEvergreenShiftsLifecycle {
            let raw = (phase ?? activeCircadianPhase).trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            let label: String
            switch raw {
            case "pre_morning", "morning": label = "Morning"
            case "afternoon": label = "Afternoon"
            case "evening", "night": label = "Evening"
            default: label = "Morning"
            }
            return "[Continuum] - Flow · \(label)"
        }
        return "[Continuum] - Flow"
    }

    public func syncPlexOnly(forceFull: Bool = false) {
        telemetryService.syncPlexLibrary(librarySource: "plex", forceFull: forceFull, command: "--sync-plex")
    }
}

@discardableResult
func assignIfChanged<T: Equatable>(_ target: inout T, _ newValue: T) -> Bool {
    guard target != newValue else { return false }
    target = newValue
    return true
}
