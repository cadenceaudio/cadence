import Foundation

private let personalMixAutoSettingKeys: [String: String] = [
    "rediscover": "PERSONAL_MIX_AUTO_REDISCOVER",
    "daily_mix": "PERSONAL_MIX_AUTO_DAILY_MIX",
    "on_repeat": "PERSONAL_MIX_AUTO_ON_REPEAT",
    "fresh_arrivals": "PERSONAL_MIX_AUTO_FRESH_ARRIVALS",
    "bass_beats": "PERSONAL_MIX_AUTO_BASS_BEATS",
]

extension PersonalMixesView {
    var activeMixServers: [(id: String, label: String)] {
        state.activeMusicServers
    }

    func loadMixes(force: Bool = false) {
        cache.loadMixes(repoPath: state.repoPath, force: force)
    }

    func loadMixStatus() {
        cache.loadMixStatus(repoPath: state.repoPath)
    }

    func isMixBusy(_ mixId: String) -> Bool {
        let pub = "personal-mix-publish-\(mixId)"
        let rem = "personal-mix-remove-\(mixId)"
        return jobCenter.running.contains { job in
            job.id == "personal-mix-refresh-pushed"
                || job.id == pub
                || job.id.hasPrefix("\(pub)-")
                || job.id == rem
                || job.id.hasPrefix("\(rem)-")
        }
    }

    func showStatus(_ message: String) {
        statusMessage = message
        let token = message
        DispatchQueue.main.asyncAfter(deadline: .now() + 4) {
            if self.statusMessage == token { self.statusMessage = nil }
        }
    }

    func publishMix(_ mixId: String, to targets: [String]) {
        guard !isMixBusy(mixId) else { return }
        if targets.count > 1 && targets.count == activeMixServers.count {
            runPublishJob(mixId: mixId, serverId: nil, title: "Sending \(mixId)")
        } else {
            for sv in targets {
                let label = activeMixServers.first { $0.id == sv }?.label ?? sv.capitalized
                runPublishJob(mixId: mixId, serverId: sv, title: "Sending \(mixId) to \(label)")
            }
        }
    }

    private func runPublishJob(mixId: String, serverId: String?, title: String) {
        var args = ["cli_actions.py", "--personal-mix-publish=\(mixId)"]
        if let serverId { args.append("--personal-mix-target=\(serverId)") }
        let jobId = serverId.map { "personal-mix-publish-\(mixId)-\($0)" } ?? "personal-mix-publish-\(mixId)"
        let path = state.repoPath
        let started = BackgroundJobCenter.shared.run(
            id: jobId, title: "Personal Mixes: \(title)",
            tab: 6, repoPath: path, arguments: args
        ) { [state] res in
            let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let ok = res.exitCode == 0 && root?["success"] as? Bool == true
            let sentTo = (root?["sent_to"] as? [String])?.joined(separator: " and ") ?? ""
            let msg = ok ? "Sent to \(sentTo)" : ((root?["error"] as? String) ?? "Send failed")
            self.showStatus(msg)
            state.setStatus("Personal Mixes: \(msg)", kind: ok ? .success : .error)
            PicksCacheStore.shared.loadMixStatus(repoPath: path)
            if ok { state.stagingService.fetchActivePlaylists() }
        }
        if started { showStatus("Sending…") }
    }

    func removeMix(_ mixId: String, from serverIds: [String], label: String) {
        guard !isMixBusy(mixId) else { return }
        let path = state.repoPath
        for serverId in serverIds {
            let serverLabel = activeMixServers.first { $0.id == serverId }?.label ?? serverId.capitalized
            let started = BackgroundJobCenter.shared.run(
                id: "personal-mix-remove-\(mixId)-\(serverId)", title: "Removing from \(serverLabel)",
                tab: 6, repoPath: path,
                arguments: ["cli_actions.py", "--personal-mix-remove=\(mixId)", "--personal-mix-target=\(serverId)"]
            ) { [state] res in
                let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
                let ok = res.exitCode == 0 && root?["success"] as? Bool == true
                let msg = ok ? "Removed from \(serverLabel)" : ((root?["error"] as? String) ?? "Remove failed")
                self.showStatus(msg)
                state.setStatus("Personal Mixes: \(msg)", kind: ok ? .success : .error)
                PicksCacheStore.shared.loadMixStatus(repoPath: path)
                if ok { state.stagingService.fetchActivePlaylists() }
            }
            if started { showStatus("Removing…") }
        }
    }

    func refreshPushedMixesNow() {
        let path = state.repoPath
        let started = BackgroundJobCenter.shared.run(
            id: "personal-mix-refresh-pushed",
            title: "Personal Mixes: updating pushed playlists",
            tab: 6,
            repoPath: path,
            arguments: ["cli_actions.py", "--personal-mix-refresh-pushed"]
        ) { [state] res in
            let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let ok = res.exitCode == 0 && root?["success"] as? Bool == true
            let count = root?["refreshed"] as? Int ?? 0
            let msg = ok ? "Updated \(count) pushed mix(es)" : ((root?["error"] as? String) ?? "Update failed")
            self.showStatus(msg)
            state.setStatus("Personal Mixes: \(msg)", kind: ok ? .success : .error)
            PicksCacheStore.shared.loadMixStatus(repoPath: path)
            if ok { state.stagingService.fetchActivePlaylists() }
        }
        if started { showStatus("Updating pushed mixes…") }
    }

    func setAutoFlag(_ mixId: String, enabled: Bool) {
        guard let key = personalMixAutoSettingKeys[mixId] else { return }
        cache.autoFlags[mixId] = enabled
        saveSetting(key, enabled)
    }

    func saveSetting(_ key: String, _ value: Any) {
        guard let data = try? JSONSerialization.data(withJSONObject: [key: value]),
              let jsonStr = String(data: data, encoding: .utf8) else { return }
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--app-settings-set=\(jsonStr)"])
        }
    }
}
