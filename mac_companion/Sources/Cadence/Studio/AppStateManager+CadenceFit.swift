import Foundation

/// Extension providing Fit routine curation, playlist management, and model/bridge preferences.
extension AppStateManager {
    public func setCadenceFitBridgeMode(_ mode: String) {
        let valid = ["off", "subtle", "balanced", "expressive", "acoustic_flow"].contains(mode.lowercased()) ? mode.lowercased() : "subtle"
        self.cadenceFitBridgeMode = valid
        StorageManager.shared.setEnvValue(key: "CADENCE_FIT_BRIDGE_MODE", value: valid)
        if self.vaultState == "UNLOCKED" {
            self.saveVaultCredentials(keys: ["CADENCE_FIT_BRIDGE_MODE": valid])
        }
    }

    public func setCadenceFitModel(_ model: String) {
        let clean = model.trimmingCharacters(in: .whitespaces)
        let valid = clean.isEmpty ? "default" : clean
        self.cadenceFitModel = valid
        StorageManager.shared.setEnvValue(key: "CADENCE_FIT_MODEL", value: valid)
        if self.vaultState == "UNLOCKED" {
            self.saveVaultCredentials(keys: ["CADENCE_FIT_MODEL": valid])
        }
    }

    public func deleteRoutinePlaylist(routineId: String, routineTitle: String, playlistId: String, playlistTitle: String, completion: @escaping (Bool, String) -> Void) {
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = ["cli_actions.py", "--delete-routine-playlist", routineId]
            if !routineTitle.isEmpty {
                args += ["--routine-title", routineTitle]
            }
            if !playlistId.isEmpty {
                args += ["--playlist-id", playlistId]
            }
            if !playlistTitle.isEmpty {
                args += ["--playlist-title", playlistTitle]
            }

            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let success = json.boolValue(forKey: "success")
            let msg = json.stringValue(forKey: "message", default: success ? "Routine playlist removed." : "Failed to delete routine playlist.")

            DispatchQueue.main.async {
                self.telemetryService.fetchHevyRoutines()
                self.stagingService.fetchActivePlaylists()
                completion(success, msg)
            }
        }
    }

    public func curateHevyRoutine(routineId: String, isReroll: Bool = false, selectedGenre: String? = nil, completion: ((Bool, String) -> Void)? = nil) {
        let path = self.repoPath
        DispatchQueue.main.async {
            self.curatingHevyRoutineIds.insert(routineId)
            self.setStatus(isReroll ? "Re-rolling fresh mix for routine..." : "Curating AI mix for routine...", kind: .inProgress)
            if let g = selectedGenre?.trimmingCharacters(in: .whitespacesAndNewlines),
               !g.isEmpty, self.fitStickyRoutineGenres {
                self.fitGenreState.routineGenreOverrides[routineId] = [g]
            }
        }
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = ["cli_actions.py", "--curate-hevy-routine", routineId]
            if isReroll {
                args.append("--force-reroll")
            }
            args.append(contentsOf: ["--trigger", isReroll ? "reroll" : "manual_curate"])
            args.append(contentsOf: ["--padding-pct", "\(self.hevyDurationPaddingPct)"])
            if self.cadenceFitModel != "default" && !self.cadenceFitModel.isEmpty {
                args.append(contentsOf: ["--model", self.cadenceFitModel])
            }
            if !self.cadenceFitBridgeMode.isEmpty {
                args.append(contentsOf: ["--sonic-bridge-mode", self.cadenceFitBridgeMode])
            }
            if let g = selectedGenre, !g.isEmpty {
                args.append(contentsOf: ["--genre", g])
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args, timeout: 120.0)
            var ok = false
            var summaryMsg = isReroll ? "Re-rolled routine playlist!" : "Curated & synced routine playlist!"

            if let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any] {
                if let manual = json["manual_curated"] as? [String: Any] {
                    ok = manual.boolValue(forKey: "success", default: json.boolValue(forKey: "success"))
                    let plTitle = manual.stringValue(forKey: "playlist_title", default: "Routine Mix")
                    let tCount = manual.intValue(forKey: "track_count")
                    let dests = (manual["destinations"] as? [String]) ?? []
                    let destStr = dests.isEmpty ? "your music servers" : dests.map { $0.capitalized }.joined(separator: " & ")
                    if ok && tCount > 0 {
                        summaryMsg = "\(isReroll ? "Re-rolled" : "Curated") '\(plTitle)' with \(tCount) tracks across \(destStr)."
                    }
                } else {
                    ok = json.boolValue(forKey: "success")
                    if !ok {
                        let err = json.stringValue(forKey: "error", default: "Failed to curate routine mix.")
                        summaryMsg = err
                    }
                }
            }

            DispatchQueue.main.async {
                self.curatingHevyRoutineIds.remove(routineId)
                if ok {
                    self.lastCuratedHevyRoutineId = routineId
                    self.fetchFitGenreSettings()
                    NotificationService.shared.notifyHevyCuration(title: "Continuum • Routine Playlist Ready", detail: summaryMsg)
                }
                self.telemetryService.fetchHevyRoutines()
                self.stagingService.fetchPendingPlaylist()
                self.stagingService.fetchActivePlaylists()
                self.fetchArchivedPlaylists()
                self.setStatus(summaryMsg, kind: ok ? .success : .error)
                completion?(ok, summaryMsg)
            }
        }
    }

    public func forceSyncRoutines(completion: ((Bool) -> Void)? = nil) {
        let path = self.repoPath
        let autoCurate = self.hevyAutoCurateEnabled
        let started = BackgroundJobCenter.shared.run(
            id: "hevy-sync",
            title: "Fit: syncing Hevy routines",
            tab: 2,
            repoPath: path,
            arguments: ["cli_actions.py", "--list-hevy-routines", "--force-refresh"]
        ) { [weak self] res in
            guard let self = self else { completion?(false); return }
            let ok = res.exitCode == 0
            if ok && autoCurate {
                BackgroundJobCenter.shared.run(
                    id: "hevy-curate",
                    title: "Fit: curating Hevy playlists",
                    tab: 2,
                    repoPath: path,
                    arguments: ["cli_actions.py", "--auto-sync-hevy-playlists", "--force-refresh"],
                    timeout: 120.0
                ) { _ in
                    self.fetchHevyRoutines()
                    completion?(true)
                }
            } else {
                self.fetchHevyRoutines()
                completion?(ok)
            }
        }
        if !started { completion?(false) }
    }
}
