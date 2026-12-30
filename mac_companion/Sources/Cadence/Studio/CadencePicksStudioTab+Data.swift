import Foundation

extension CadencePicksStudioTab {
    var activePicksServers: [(id: String, label: String)] {
        state.activeMusicServers
    }

    func loadPicks(refresh: Bool = false) {
        cache.loadPicks(repoPath: state.repoPath, force: refresh, refresh: refresh)
    }

    func loadStatus() {
        cache.loadPicksStatus(repoPath: state.repoPath)
    }

    func setPreference(_ genre: String, pinned on: Bool? = nil, hidden hideOn: Bool? = nil) {
        var nextPinned = cache.pinned, nextHidden = cache.hidden
        if let on { if on { nextPinned.insert(genre) } else { nextPinned.remove(genre) } }
        if let hideOn { if hideOn { nextHidden.insert(genre) } else { nextHidden.remove(genre) } }
        let payload: [String: Any] = ["pinned": Array(nextPinned), "hidden": Array(nextHidden)]
        guard let json = try? JSONSerialization.data(withJSONObject: payload), let jsonStr = String(data: json, encoding: .utf8) else { return }
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--picks-prefs-set=\(jsonStr)"])
            DispatchQueue.main.async { self.cache.loadPicks(repoPath: path, force: true) }
        }
    }

    func setNextContinuousSeed(_ pick: CadencePick) {
        let isQueued = cache.nextContinuousGenre == pick.genre
        let keys = isQueued ? [] : pick.tracks.map { String($0.ratingKey) }
        var payload: [String: Any] = ["next_continuous_genre": isQueued ? NSNull() : pick.genre]
        if !isQueued && !keys.isEmpty { payload["next_continuous_keys"] = keys }
        guard let json = try? JSONSerialization.data(withJSONObject: payload),
              let jsonStr = String(data: json, encoding: .utf8) else { return }
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--picks-prefs-set=\(jsonStr)"])
            DispatchQueue.main.async {
                if res.exitCode == 0 {
                    self.cache.nextContinuousGenre = isQueued ? nil : pick.genre
                    self.showStatus(isQueued
                        ? "Cleared Continuous seed"
                        : "Queued \(pick.genre) to seed your next Continuous run")
                }
                self.cache.loadPicks(repoPath: path, force: true)
            }
        }
    }

    /// Sends run as background jobs (one per server) so they finish and report even if the user leaves this tab.
    func sendPick(_ genre: String, to targets: [String]) {
        for target in targets {
            let label = activePicksServers.first { $0.id == target }?.label ?? target.capitalized
            runPicksJob(id: "picks-send-\(target)", title: "Picks: sending \(genre) to \(label)",
                        arguments: ["cli_actions.py", "--picks-publish=\(genre)", "--picks-target=\(target)"],
                        success: "Sent \(genre) to \(label)", failurePrefix: label)
        }
    }

    func removePick(from targets: [String], label: String, genre: String? = nil) {
        for target in targets {
            let serverLabel = activePicksServers.first { $0.id == target }?.label ?? target.capitalized
            var args = ["cli_actions.py", "--picks-remove", "--picks-target=\(target)"]
            if let genre, !genre.isEmpty { args.append("--picks-genre=\(genre)") }
            let actionLabel = genre.map { "removing \($0) from \(serverLabel)" } ?? "removing all from \(serverLabel)"
            let successMsg = genre.map { "Removed \($0) from \(serverLabel)" } ?? "Removed all Picks from \(serverLabel)"
            runPicksJob(id: "picks-remove-\(target)", title: "Picks: \(actionLabel)",
                        arguments: args, success: successMsg, failurePrefix: serverLabel)
        }
    }

    func refreshPushedPicksNow(genre: String? = nil) {
        let cleanGenre = (genre ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        var args = ["cli_actions.py", "--picks-refresh-pushed"]
        if !cleanGenre.isEmpty { args.append("--picks-genre=\(cleanGenre)") }
        let jobTitle = cleanGenre.isEmpty
            ? "Picks: updating pushed playlists"
            : "Picks: updating \(cleanGenre)"
        let started = BackgroundJobCenter.shared.run(
            id: cleanGenre.isEmpty ? "picks-refresh-pushed" : "picks-refresh-\(cleanGenre.lowercased())",
            title: jobTitle,
            tab: 6,
            repoPath: state.repoPath,
            arguments: args
        ) { [state] res in
            let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let ok = res.exitCode == 0 && root?["success"] as? Bool == true
            let count = root?["refreshed"] as? Int ?? 0
            let message = ok
                ? (cleanGenre.isEmpty ? "Updated \(count) pushed playlist(s)" : "Updated \(cleanGenre) on server")
                : ((root?["error"] as? String) ?? "Update failed")
            state.setStatus("Picks: \(message)", kind: ok ? .success : .error)
            self.showStatus(message)
            self.loadStatus()
            state.stagingService.fetchActivePlaylists()
        }
        if started { showStatus(cleanGenre.isEmpty ? "Updating pushed picks…" : "Updating \(cleanGenre)…") }
    }

    private func runPicksJob(id: String, title: String, arguments: [String], success: String, failurePrefix: String) {
        let started = BackgroundJobCenter.shared.run(id: id, title: title, tab: 6, repoPath: state.repoPath,
                                                     arguments: arguments) { [state] res in
            let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let ok = res.exitCode == 0 && root?["success"] as? Bool == true
            let message = ok ? success : "\(failurePrefix): \((root?["error"] as? String) ?? "failed or timed out")"
            state.setStatus("Picks: \(message)", kind: ok ? .success : .error)
            self.showStatus(message)
            self.loadStatus()
        }
        if started { showStatus("\(title)…") }
    }

    func showStatus(_ message: String) {
        statusMessage = message
        let token = message
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) {
            if self.statusMessage == token { self.statusMessage = nil }
        }
    }

    func savePicksAutoSetting(_ key: String, _ value: Any) {
        guard let json = try? JSONSerialization.data(withJSONObject: [key: value]),
              let jsonStr = String(data: json, encoding: .utf8) else { return }
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--app-settings-set=\(jsonStr)"])
            if res.exitCode != 0 {
                DispatchQueue.main.async {
                    self.showStatus("Could not save setting")
                }
            }
        }
    }
}
