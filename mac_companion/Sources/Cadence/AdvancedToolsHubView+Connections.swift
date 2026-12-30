import SwiftUI

// Navidrome/AudioMuse/Plex PIN actions (moved out of AdvancedToolsWindowController.swift).
extension AdvancedToolsHubView {
    func testJellyfinConnection() {
        let url = jellyfin.url.trimmingCharacters(in: .whitespacesAndNewlines)
        let key = jellyfin.apiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        let user = jellyfin.user.trimmingCharacters(in: .whitespacesAndNewlines)
        jellyfin.isTesting = true
        jellyfin.success = nil
        jellyfin.message = "Testing Jellyfin connection..."

        DispatchQueue.global(qos: .userInitiated).async {
            // The CLI saves the supplied URL / key / user before testing, like --test-navidrome.
            var args = ["cli_actions.py", "--test-jellyfin"]
            if !url.isEmpty { args += ["--jellyfin-url", url] }
            if !key.isEmpty { args += ["--jellyfin-api-key", key] }
            if !user.isEmpty { args += ["--jellyfin-user", user] }
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]

            DispatchQueue.main.async {
                let success = json["success"] as? Bool ?? false
                self.jellyfin.isTesting = false
                self.jellyfin.success = success
                if success {
                    let name = json["server_name"] as? String ?? "Jellyfin"
                    let version = (json["version"] as? String).map { " \($0)" } ?? ""
                    let tracks = (json["track_count"] as? Int).map { ", \($0.formatted()) tracks" } ?? ""
                    self.jellyfin.message = "Connected to \(name)\(version)\(tracks)"
                    self.state.refreshStatus()
                } else {
                    self.jellyfin.message = json["error"] as? String ?? "Connection failed (no response from the CLI)"
                }
            }
        }
    }

    func syncJellyfinLibrary() {
        jellyfin.isSyncing = true
        jellyfin.syncMessage = "Syncing Jellyfin library..."
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: ["cli_actions.py", "--sync-jellyfin"])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.jellyfin.isSyncing = false
                if json["success"] as? Bool == true {
                    let updated = (json["tracks_updated"] as? Int ?? 0).formatted()
                    let total = ((json["stats"] as? [String: Any])?["total_tracks"] as? Int ?? 0).formatted()
                    self.jellyfin.syncMessage = "Synced \(updated) tracks (\(total) in library)"
                    self.state.refreshStatus()
                } else {
                    self.jellyfin.syncMessage = json["error"] as? String ?? "Sync failed (no response from the CLI)"
                }
            }
        }
    }

    func testNavidromeConnection() {
        let currentUrl = navidromeUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentUser = navidromeUser.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentPw = navidromePassword.trimmingCharacters(in: .whitespacesAndNewlines)

        isTestingNavidrome = true
        testNavidromeSuccess = nil
        testNavidromeMessage = "Testing Navidrome connection..."

        // Save current inputs to credentials so CLI picks them up
        if !currentUrl.isEmpty { StorageManager.shared.setEnvValue(key: "NAVIDROME_URL", value: currentUrl) }
        if !currentUser.isEmpty { StorageManager.shared.setEnvValue(key: "NAVIDROME_USER", value: currentUser) }
        if !currentPw.isEmpty { StorageManager.shared.setEnvValue(key: "NAVIDROME_PASSWORD", value: currentPw) }

        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--test-navidrome"]
            if !currentUrl.isEmpty {
                args.append(contentsOf: ["--navidrome-url", currentUrl])
            }
            if !currentUser.isEmpty {
                args.append(contentsOf: ["--navidrome-user", currentUser])
            }
            if !currentPw.isEmpty {
                args.append(contentsOf: ["--navidrome-password", currentPw])
            }
            let res = AppStateManager.runPythonSync(
                repoPath: state.repoPath,
                arguments: args
            )
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]

            DispatchQueue.main.async {
                self.isTestingNavidrome = false
                let success = json["success"] as? Bool ?? false
                let msg = json["message"] as? String ?? (success ? "Navidrome online" : "Connection failed")
                let latency = json["latency_ms"] as? Int
                let latencyStr = latency != nil ? " (\(latency!)ms)" : ""
                self.testNavidromeSuccess = success
                self.testNavidromeMessage = "\(msg)\(latencyStr)"
                if success {
                    self.state.refreshStatus()
                }
            }
        }
    }

    func fetchAudioMuseStatus() {
        let currentUrl = audioMuseUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentToken = audioMuseToken.trimmingCharacters(in: .whitespacesAndNewlines)
        isFetchingAudioMuseStatus = true

        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--audiomuse-status"]
            if !currentUrl.isEmpty { args.append(contentsOf: ["--url", currentUrl]) }
            if !currentToken.isEmpty { args.append(contentsOf: ["--token", currentToken]) }
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]

            DispatchQueue.main.async {
                self.isFetchingAudioMuseStatus = false
                self.audioMuseIsScanning = json["is_scanning"] as? Bool ?? false
                if let pct = json["progress_pct"] as? Double {
                    self.audioMuseProgressPct = pct
                } else if let pctInt = json["progress_pct"] as? Int {
                    self.audioMuseProgressPct = Double(pctInt)
                } else {
                    self.audioMuseProgressPct = nil
                }
                self.audioMuseSummary = json["summary"] as? String ?? ""
            }
        }
    }

    func startPinLogin() {
        isPollingPin = true
        pollAttempts = 0
        testPlexSuccess = nil
        testPlexMessage = "Opening browser for Plex authorization..."

        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: ["cli_actions.py", "--plex-pin-start"])
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                  let authUrl = json["auth_url"] as? String,
                  let pinId = json["pin_id"] as? Int,
                  let url = URL(string: authUrl) else {
                DispatchQueue.main.async {
                    self.isPollingPin = false
                    self.testPlexSuccess = false
                    self.testPlexMessage = "Failed to initiate OAuth PIN session."
                }
                return
            }

            DispatchQueue.main.async {
                self.activePinId = pinId
                NSWorkspace.shared.open(url)
                self.startPollingTimer(pinId: pinId)
            }
        }
    }

    func startPollingTimer(pinId: Int) {
        pollTimer?.invalidate()
        pollTimer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { _ in
            self.pollPinStatus(pinId: pinId)
        }
    }

    func pollPinStatus(pinId: Int) {
        guard isPollingPin else { return }
        pollAttempts += 1

        if pollAttempts > 60 { // 2 minutes timeout
            cancelPinPolling()
            testPlexSuccess = false
            testPlexMessage = "Browser sign-in timed out. Please try again."
            return
        }

        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: state.repoPath,
                arguments: ["cli_actions.py", "--plex-pin-poll", "\(pinId)"]
            )

            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                  let claimed = json["claimed"] as? Bool, claimed,
                  let token = json["token"] as? String else {
                return // Still waiting for user to click Authorize on plex.tv
            }

            let discoveredUrl = json["discovered_url"] as? String
            let servers = (json["servers"] as? [[String: Any]]) ?? []

            DispatchQueue.main.async {
                self.cancelPinPolling()
                self.plexToken = token
                self.discoveredServers = servers
                if self.plexUrl.isEmpty || self.plexUrl.contains("127.0.0.1") {
                    if let dUrl = discoveredUrl, !dUrl.isEmpty {
                        self.plexUrl = dUrl
                    }
                }
                self.testPlexSuccess = nil
                self.testPlexMessage = "Successfully authorized. Testing connection..."
                self.testPlex()
            }
        }
    }

    func runUnitTests() {
        guard !isRunningUnitTests else { return }
        isRunningUnitTests = true
        LogManager.shared.log("Executing automated unit test suite (30 tests across all subsystems)...", level: .info, category: "TEST")

        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: ["cli_actions.py", "--run-tests"])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]

            DispatchQueue.main.async {
                self.isRunningUnitTests = false
                let success = json["success"] as? Bool ?? false
                let runCount = json["tests_run"] as? Int ?? 0
                let failures = json["failures"] as? Int ?? 0
                let errors = json["errors"] as? Int ?? 0

                if success {
                    LogManager.shared.log("All \(runCount) unit tests passed successfully! Zero regressions.", level: .info, category: "TEST")
                } else {
                    LogManager.shared.log("Test suite failed: \(failures) failures, \(errors) errors.", level: .error, category: "TEST")
                }

                if let report = json["report"] as? String {
                    LogManager.shared.ingestSubprocessOutput(report, defaultCategory: "TEST")
                }
            }
        }
    }

    func cancelPinPolling() {
        pollTimer?.invalidate()
        pollTimer = nil
        activePinId = nil
        isPollingPin = false
    }
}
