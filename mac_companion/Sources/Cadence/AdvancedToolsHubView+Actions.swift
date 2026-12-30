import SwiftUI

// Genre pills and connection test actions (moved out of AdvancedToolsWindowController.swift).
extension AdvancedToolsHubView {
    var artistPolicyExplanation: String {
        switch artistCapPolicy {
        case "strict":
            return "Strict 1 track per artist regardless of duration."
        case "relaxed":
            return "Up to 3 tracks per artist (2 for <=45m)."
        case "unrestricted":
            return "No hard ceiling per artist (enforces spacing only)."
        default:
            return "Auto-scales: 1 (<=1h), 2 (<=2h), 3 (<=4h), 4 (<=6h)."
        }
    }

    var dailyPulseScheduleChoices: [(value: String, label: String)] { ClockFormat.scheduleChoices() }

    func genrePill(_ genre: String) -> some View {
        let isExcluded = isGenreExcluded(genre)
        return Button(action: {
            toggleExcludedGenre(genre)
        }) {
            HStack(spacing: 3) {
                Image(systemName: isExcluded ? "nosign" : "circle")
                    .font(.cadenceSystem(size: 9))
                Text(genre)
                    .font(.cadenceSystem(size: 10.5, weight: isExcluded ? .bold : .regular))
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(RoundedRectangle(cornerRadius: 12).fill(isExcluded ? Color.red.opacity(0.18) : state.currentTheme.cardSurface))
            .overlay(RoundedRectangle(cornerRadius: 12).stroke(isExcluded ? Color.red.opacity(0.4) : state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
            .foregroundColor(isExcluded ? .red : .primary)
        }
        .buttonStyle(.plain)
    }

    func toggleExcludedGenre(_ genre: String) {
        var current = excludedGenresStr
            .split(separator: ",")
            .map { $0.trimmingCharacters(in: .whitespaces).lowercased() }
            .filter { !$0.isEmpty }
        let g = genre.lowercased()
        if let idx = current.firstIndex(of: g) {
            current.remove(at: idx)
        } else {
            current.append(g)
        }
        excludedGenresStr = current.joined(separator: ", ")
    }

    func isGenreExcluded(_ genre: String) -> Bool {
        let current = excludedGenresStr
            .split(separator: ",")
            .map { $0.trimmingCharacters(in: .whitespaces).lowercased() }
        return current.contains(genre.lowercased())
    }

    func discoverServers() {
        let token = plexToken.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !token.isEmpty else {
            discoverySuccess = false
            discoveryMessage = "Plex token required to discover servers."
            return
        }
        isDiscoveringServers = true
        discoverySuccess = nil
        discoveryMessage = "Scanning plex.tv for your servers..."

        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: state.repoPath,
                arguments: ["cli_actions.py", "--discover-servers", token]
            )
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let servers = (json["servers"] as? [[String: Any]]) ?? []

            DispatchQueue.main.async {
                self.isDiscoveringServers = false
                self.discoveredServers = servers
                if servers.isEmpty {
                    self.discoverySuccess = false
                    self.discoveryMessage = "No servers found on this account."
                } else {
                    self.discoverySuccess = true
                    self.discoveryMessage = "Found \(servers.count) server(s) on your account."
                    if let first = servers.first.map(PlexDiscoveredServer.init), !first.uri.isEmpty {
                        self.plexUrl = first.uri
                    }
                }
            }
        }
    }

    func autoDetectLocation() {
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: state.repoPath,
                arguments: ["cli_actions.py", "--weather-status"]
            )
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                  let city = json["city"] as? String, !city.isEmpty else {
                return
            }
            let region = json["region"] as? String ?? ""
            DispatchQueue.main.async {
                self.userLocation = region.isEmpty ? city : "\(city), \(region)"
                self.state.refreshStatus()
            }
        }
    }

    func testPlex() {
        let currentUrl = plexUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentToken = plexToken.trimmingCharacters(in: .whitespacesAndNewlines)

        guard !currentUrl.isEmpty else {
            testPlexSuccess = false
            testPlexMessage = "Enter a Server URL or pick a discovered server."
            return
        }
        guard !currentToken.isEmpty || StorageManager.shared.isSecretStored("PLEX_TOKEN") else {
            testPlexSuccess = false
            testPlexMessage = "No Plex token entered or configured."
            return
        }

        isTestingPlex = true
        testPlexSuccess = nil
        testPlexMessage = "Testing connection..."

        // Pre-warm local network permission natively in Swift so macOS 15+ displays Local Network alert
        if let targetUrl = URL(string: "\(currentUrl)/identity") {
            var req = URLRequest(url: targetUrl)
            req.timeoutInterval = 2.0
            URLSession.shared.dataTask(with: req) { _, _, _ in }.resume()
        }

        DispatchQueue.global(qos: .userInitiated).async {
            // No typed token: Python falls back to the one stored in the vault.
            var plexArgs = ["cli_actions.py", "--test-plex", "--url", currentUrl]
            if !currentToken.isEmpty { plexArgs.append(contentsOf: ["--token", currentToken]) }
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: plexArgs)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                isTestingPlex = false
                if let success = json["success"] as? Bool, success {
                    let name = json["server_name"] as? String ?? "Plex"
                    testPlexSuccess = true
                    testPlexMessage = "Connected to '\(name)'"
                    // Auto-save verified credentials
                    if !currentUrl.isEmpty { StorageManager.shared.setEnvValue(key: "PLEX_URL", value: currentUrl) }
                    if !currentToken.isEmpty { StorageManager.shared.setEnvValue(key: "PLEX_TOKEN", value: currentToken) }
                    state.refreshStatus()
                } else {
                    testPlexSuccess = false
                    testPlexMessage = json["error"] as? String ?? "Failed to connect"
                }
            }
        }
    }

    func testAi(provider: String? = nil) {
        let activeProv = provider ?? (["openai", "anthropic"].contains(aiProvider) ? aiProvider : "gemini")
        let label = activeProv == "openai" ? "OpenAI" : (activeProv == "anthropic" ? "Claude" : "Gemini")
        let rawKey = activeProv == "openai" ? openaiKey : (activeProv == "anthropic" ? anthropicKey : geminiKey)
        let rawModel = activeProv == "openai" ? openaiModel : (activeProv == "anthropic" ? anthropicModel : aiModel)
        let currentKey = rawKey.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentModel = rawModel.trimmingCharacters(in: .whitespacesAndNewlines)

        let aiKeyEnv = ["openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"][activeProv] ?? "GEMINI_API_KEY"
        guard !currentKey.isEmpty || StorageManager.shared.isSecretStored(aiKeyEnv) else {
            testAiSuccess = false
            testAiMessage = "No \(label) API key entered or configured."
            return
        }

        isTestingAi = true
        testAiSuccess = nil
        testAiMessage = "Testing \(label) key..."
        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--test-ai"]
            if !currentKey.isEmpty {
                args.append(contentsOf: ["--key", currentKey])
            }
            if !currentModel.isEmpty {
                args.append(contentsOf: ["--model", currentModel])
            }
            args.append(contentsOf: ["--provider", activeProv])

            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                isTestingAi = false
                if let success = json["success"] as? Bool, success {
                    let modelName = json["model"] as? String ?? currentModel
                    let latency = json["latency_ms"] as? Int ?? 0
                    testAiSuccess = true
                    testAiMessage = "Connected to \(modelName) (\(latency)ms)"
                    // Auto-save verified credentials without switching default provider
                    let keyEnv = ["openai": "OPENAI_API_KEY", "anthropic": "ANTHROPIC_API_KEY"][activeProv] ?? "GEMINI_API_KEY"
                    let modelEnv = ["openai": "OPENAI_MODEL", "anthropic": "ANTHROPIC_MODEL"][activeProv] ?? "AI_MODEL"
                    if !currentKey.isEmpty { StorageManager.shared.setEnvValue(key: keyEnv, value: currentKey) }
                    if !currentModel.isEmpty { StorageManager.shared.setEnvValue(key: modelEnv, value: currentModel) }
                    state.refreshStatus()
                } else {
                    testAiSuccess = false
                    testAiMessage = json["error"] as? String ?? "Key verification failed"
                }
            }
        }
    }

    func testHevy() {
        let currentKey = hevyKey.trimmingCharacters(in: .whitespacesAndNewlines)
        isTestingHevy = true
        testHevySuccess = nil
        testHevyMessage = "Testing Hevy API key..."
        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--test-hevy"]
            if !currentKey.isEmpty {
                args.append(contentsOf: ["--key", currentKey])
            }
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                isTestingHevy = false
                if let success = json["success"] as? Bool, success {
                    let count = json["workout_count"] as? Int ?? 0
                    let latency = json["latency_ms"] as? Int ?? 0
                    testHevySuccess = true
                    testHevyMessage = "Authenticated with Hevy (\(count) workouts found, \(latency)ms)"
                    if !currentKey.isEmpty {
                        StorageManager.shared.setEnvValue(key: "HEVY_API_KEY", value: currentKey)
                    }
                    state.refreshStatus()
                    state.fetchHevyRoutines()
                } else {
                    testHevySuccess = false
                    testHevyMessage = json["error"] as? String ?? "Failed to connect to Hevy"
                }
            }
        }
    }

    func testAudioMuse() {
        let currentUrl = audioMuseUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentToken = audioMuseToken.trimmingCharacters(in: .whitespacesAndNewlines)

        isTestingAudioMuse = true
        testAudioMuseSuccess = nil
        testAudioMuseMessage = "Testing AudioMuse-AI..."

        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--test-audiomuse"]
            if !currentUrl.isEmpty {
                args.append(contentsOf: ["--url", currentUrl])
            }
            if !currentToken.isEmpty {
                args.append(contentsOf: ["--token", currentToken])
            }

            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isTestingAudioMuse = false
                let success = json["success"] as? Bool ?? false
                let health = json["health"] as? [String: Any] ?? [:]
                let msg = health["message"] as? String ?? (success ? "AudioMuse-AI healthy" : "Connection failed")
                let latency = health["latency_ms"] as? Int
                let latencyStr = latency != nil ? " (\(latency!)ms)" : ""
                self.testAudioMuseSuccess = success
                self.testAudioMuseMessage = "\(msg)\(latencyStr)"
                if success {
                    if !currentUrl.isEmpty { StorageManager.shared.setEnvValue(key: "AUDIOMUSE_URL", value: currentUrl) }
                    if !currentToken.isEmpty {
                        StorageManager.shared.setEnvValue(key: "AUDIOMUSE_TOKEN", value: currentToken)
                    }
                    self.state.refreshStatus()
                    self.fetchAudioMuseStatus()
                }
            }
        }
    }

    func testLastFM() {
        let currentKey = lastfmApiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentUsername = lastfmUsername.trimmingCharacters(in: .whitespacesAndNewlines)

        isTestingLastFM = true
        testLastFMSuccess = nil
        testLastFMMessage = "Testing Last.fm connection..."

        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--test-lastfm"]
            if !currentKey.isEmpty {
                args.append(contentsOf: ["--lastfm-api-key", currentKey])
            }
            if !currentUsername.isEmpty {
                args.append(contentsOf: ["--lastfm-username", currentUsername])
            }

            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isTestingLastFM = false
                let success = json["success"] as? Bool ?? false
                let msgField = (json["message"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
                let errField = (json["error"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines)
                let msg = (msgField?.isEmpty == false ? msgField : nil)
                    ?? (errField?.isEmpty == false ? errField : nil)
                    ?? (success ? "Last.fm connected successfully" : "Connection failed")
                let latency = json["latency_ms"] as? Int
                let latencyStr = latency != nil ? " (\(latency!)ms)" : ""
                self.testLastFMSuccess = success
                self.testLastFMMessage = "\(msg)\(latencyStr)"
                if success {
                    StorageManager.shared.setEnvValue(key: "LASTFM_API_KEY", value: currentKey)
                    if !currentUsername.isEmpty {
                        StorageManager.shared.setEnvValue(key: "LASTFM_USERNAME", value: currentUsername)
                    }
                }
                self.state.refreshStatus()
                WebAlertsService.shared.poll(force: true)
            }
        }
    }

    func testListenBrainz() {
        let currentUsername = listenbrainzUsername.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentToken = listenbrainzUserToken.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentServerUrl = listenbrainzMirror.serverUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentBackupUrl = listenbrainzMirror.backupUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentBackupUser = listenbrainzMirror.backupUsername.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentBackupTok = listenbrainzMirror.backupToken.trimmingCharacters(in: .whitespacesAndNewlines)

        isTestingListenBrainz = true
        testListenBrainzSuccess = nil
        testListenBrainzMessage = "Testing ListenBrainz connection..."

        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--test-listenbrainz"]
            if !currentUsername.isEmpty { args.append(contentsOf: ["--listenbrainz-username", currentUsername]) }
            if !currentToken.isEmpty { args.append(contentsOf: ["--listenbrainz-token", currentToken]) }
            if !currentServerUrl.isEmpty { args.append(contentsOf: ["--listenbrainz-server-url", currentServerUrl]) }
            if !currentBackupUrl.isEmpty { args.append(contentsOf: ["--listenbrainz-backup-url", currentBackupUrl]) }
            if !currentBackupUser.isEmpty { args.append(contentsOf: ["--listenbrainz-backup-username", currentBackupUser]) }
            if !currentBackupTok.isEmpty { args.append(contentsOf: ["--listenbrainz-backup-token", currentBackupTok]) }

            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isTestingListenBrainz = false
                let success = json["success"] as? Bool ?? false
                let msg = json["message"] as? String ?? (success ? "ListenBrainz connected successfully" : "Connection failed")
                let latency = json["latency_ms"] as? Int
                let latencyStr = latency != nil ? " (\(latency!)ms)" : ""
                self.testListenBrainzSuccess = success
                self.testListenBrainzMessage = "\(msg)\(latencyStr)"
                if let prov = WebAlertsService.ListenBrainzProvenance.from(json["provenance"] as? [String: Any]) {
                    WebAlertsService.shared.listenbrainzProvenance = prov
                }
                if success {
                    if !currentUsername.isEmpty { StorageManager.shared.setEnvValue(key: "LISTENBRAINZ_USERNAME", value: currentUsername) }
                    if !currentToken.isEmpty { StorageManager.shared.setEnvValue(key: "LISTENBRAINZ_USER_TOKEN", value: currentToken) }
                    if !currentServerUrl.isEmpty { StorageManager.shared.setEnvValue(key: "LISTENBRAINZ_SERVER_URL", value: currentServerUrl) }
                    self.state.refreshStatus()
                    WebAlertsService.shared.poll(force: true)
                }
            }
        }
    }

    func testListenBrainzBackup() {
        let backupUrl = listenbrainzMirror.backupUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        let backupUser = listenbrainzMirror.backupUsername.trimmingCharacters(in: .whitespacesAndNewlines)
        let backupTok = listenbrainzMirror.backupToken.trimmingCharacters(in: .whitespacesAndNewlines)

        listenbrainzMirror.isTestingBackup = true
        listenbrainzMirror.backupTestSuccess = nil
        listenbrainzMirror.backupTestMessage = "Testing backup mirror..."

        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--test-listenbrainz-backup"]
            if !backupUrl.isEmpty { args.append(contentsOf: ["--listenbrainz-backup-url", backupUrl]) }
            if !backupUser.isEmpty { args.append(contentsOf: ["--listenbrainz-backup-username", backupUser]) }
            if !backupTok.isEmpty { args.append(contentsOf: ["--listenbrainz-backup-token", backupTok]) }

            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.listenbrainzMirror.isTestingBackup = false
                let success = json["success"] as? Bool ?? false
                let msg = json["message"] as? String ?? (success ? "Backup mirror connected" : "Backup connection failed")
                let latency = json["latency_ms"] as? Int
                let latencyStr = (latency ?? 0) > 0 ? " (\(latency!)ms)" : ""
                self.listenbrainzMirror.backupTestSuccess = success
                self.listenbrainzMirror.backupTestMessage = "\(msg)\(latencyStr)"
                if success {
                    if !backupUrl.isEmpty { StorageManager.shared.setEnvValue(key: "LISTENBRAINZ_BACKUP_URL", value: backupUrl) }
                    if !backupUser.isEmpty { StorageManager.shared.setEnvValue(key: "LISTENBRAINZ_BACKUP_USERNAME", value: backupUser) }
                    if !backupTok.isEmpty { StorageManager.shared.setEnvValue(key: "LISTENBRAINZ_BACKUP_TOKEN", value: backupTok) }
                    self.state.refreshStatus()
                }
            }
        }
    }

    func clearScrobbleData() {
        isClearingScrobbles = true
        testLastFMMessage = "Clearing external scrobble telemetry..."
        testLastFMSuccess = nil

        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: ["cli_actions.py", "--clear-scrobble-cache"])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isClearingScrobbles = false
                let success = json["success"] as? Bool ?? false
                let msg = json["message"] as? String ?? "Scrobble data cleared."
                self.testLastFMSuccess = success
                self.testLastFMMessage = msg
                self.state.refreshStatus()
            }
        }
    }

    func cleanLegacyDailyPlaylists(keepCurrent: Bool) {
        isCleaningDailyPlaylists = true
        cleanDailyPlaylistsMessage = ""
        StorageManager.shared.setEnvValue(key: "CADENCE_LIFECYCLE_MODEL", value: cadenceLifecycleModel)

        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--clean-daily-playlists"]
            if keepCurrent {
                args.append("--keep-current")
            }
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isCleaningDailyPlaylists = false
                let count = json["deleted_count"] as? Int ?? 0
                if count > 0 {
                    self.cleanDailyPlaylistsMessage = "✓ Cleaned \(count) daily playlist\(count == 1 ? "" : "s")"
                } else {
                    self.cleanDailyPlaylistsMessage = "✓ No old daily playlists found to clean"
                }
                self.state.fetchActivePlaylists()
                DispatchQueue.main.asyncAfter(deadline: .now() + 5.0) {
                    self.cleanDailyPlaylistsMessage = ""
                }
            }
        }
    }
}
