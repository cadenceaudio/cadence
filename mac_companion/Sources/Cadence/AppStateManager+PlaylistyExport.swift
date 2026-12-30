import AppKit
import Foundation
import UniformTypeIdentifiers

/// Outcome of handing a playlist to Apple Music through Playlisty.
public struct AppleMusicSendResult {
    public let success: Bool
    /// True when the Shortcut or Playlisty is not set up yet; `message` then holds the setup steps.
    public let needsSetup: Bool
    public let message: String
}

extension AppStateManager {
    /// The Shortcut polls Playlisty for up to ~150 s; Python enforces its own 300 s limit.
    private static let playlistyTimeout: TimeInterval = 330

    // MARK: - Settings Mutators

    public func setEnablePlaylisty(_ enabled: Bool) {
        self.enablePlaylisty = enabled
        StorageManager.shared.setEnvValue(key: "ENABLE_PLAYLISTY", value: enabled ? "true" : "false")
        let arg = enabled ? "on" : "off"
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--toggle-playlisty", arg])
            self?.refreshStatus()
        }
    }

    public func setPlaylistyHandoffMode(_ mode: String) {
        self.playlistyHandoffMode = mode
        StorageManager.shared.setEnvValue(key: "PLAYLISTY_HANDOFF_MODE", value: mode)
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--set-playlisty-mode", mode])
            self?.refreshStatus()
        }
    }

    public func setPlaylistyShortcutName(_ name: String) {
        let clean = name.trimmingCharacters(in: .whitespacesAndNewlines)
        self.playlistyShortcutName = clean.isEmpty ? "Cadence to Apple Music" : clean
        StorageManager.shared.setEnvValue(key: "PLAYLISTY_SHORTCUT_NAME", value: self.playlistyShortcutName)
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--set-playlisty-shortcut", self?.playlistyShortcutName ?? ""])
            self?.refreshStatus()
        }
    }

    public func setAutoExportICloudPlaylists(_ enabled: Bool) {
        self.autoExportICloudPlaylists = enabled
        StorageManager.shared.setEnvValue(key: "AUTO_EXPORT_ICLOUD_PLAYLISTS", value: enabled ? "true" : "false")
        let arg = enabled ? "on" : "off"
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--toggle-auto-export-icloud", arg])
            self?.refreshStatus()
        }
    }

    public func setICloudPlaylistRetention(scope: String? = nil, maxCount: Int? = nil, maxAgeDays: Int? = nil) {
        var args = ["cli_actions.py", "--set-icloud-playlist-retention"]
        if let scope = scope {
            self.icloudPlaylistRetention.scope = scope
            StorageManager.shared.setEnvValue(key: "ICLOUD_PLAYLISTS_SCOPE", value: scope)
            args.append(contentsOf: ["--icloud-scope", scope])
        }
        if let maxCount = maxCount {
            let clamped = max(0, maxCount)
            self.icloudPlaylistRetention.maxCount = clamped
            StorageManager.shared.setEnvValue(key: "ICLOUD_PLAYLISTS_MAX_COUNT", value: "\(clamped)")
            args.append(contentsOf: ["--icloud-max-count", "\(clamped)"])
        }
        if let maxAgeDays = maxAgeDays {
            let clamped = max(0, maxAgeDays)
            self.icloudPlaylistRetention.maxAgeDays = clamped
            StorageManager.shared.setEnvValue(key: "ICLOUD_PLAYLISTS_MAX_AGE_DAYS", value: "\(clamped)")
            args.append(contentsOf: ["--icloud-max-age-days", "\(clamped)"])
        }
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            self?.refreshStatus()
        }
    }

    public func pruneICloudPlaylistsNow(completion: @escaping (Bool, String) -> Void) {
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--prune-icloud-playlists"])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let success = json.boolValue(forKey: "success")
            let removedFiles = (json["removed_files"] as? Int) ?? 0
            let removedPlaylists = (json["removed_playlists"] as? Int) ?? 0
            let remainingPlaylists = (json["remaining_playlists"] as? Int) ?? 0
            let remainingFiles = (json["remaining_files"] as? Int) ?? 0

            let msg: String
            if success {
                if removedFiles == 0 {
                    msg = "Already within limits (\(remainingPlaylists) playlists, \(remainingFiles) files)."
                } else {
                    msg = "Removed \(removedFiles) file\(removedFiles == 1 ? "" : "s") across \(removedPlaylists) playlist\(removedPlaylists == 1 ? "" : "s") (\(remainingPlaylists) remaining)."
                }
            } else {
                msg = json.stringValue(forKey: "error", default: "Failed to prune iCloud playlists.")
            }

            DispatchQueue.main.async {
                self?.refreshStatus()
                completion(success, msg)
            }
        }
    }

    // MARK: - Shortcut Installation & Signing

    public func installPlaylistyShortcuts(completion: @escaping (Bool, String) -> Void) {
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: path, arguments: ["cli_actions.py", "--install-playlisty-shortcuts"]
            )
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let success = json.boolValue(forKey: "success")
            let directPath = json.stringValue(forKey: "direct_shortcut_path")

            DispatchQueue.main.async {
                if success && !directPath.isEmpty && FileManager.default.fileExists(atPath: directPath) {
                    NSWorkspace.shared.open(URL(fileURLWithPath: directPath))
                    completion(true, "Installed signed shortcuts in iCloud & opened in Shortcuts.app")
                } else if success && CadenceHostRoleStore.shared.isClientMode {
                    completion(true, "Signed shortcuts generated on Host (open from iCloud Drive/Cadence/Playlists/Shortcuts).")
                } else if success {
                    completion(true, "Signed shortcuts created successfully.")
                } else {
                    let err = json.stringValue(forKey: "error", default: "Failed to build signed shortcuts.")
                    completion(false, err)
                }
            }
        }
    }

    // MARK: - Native .plif Save Panel

    @MainActor
    public static func promptSavePlif(defaultTitle: String, completion: @escaping (URL?) -> Void) {
        let panel = NSSavePanel()
        panel.title = "Export Playlist for Playlisty (.plif)"
        panel.message = "Choose a destination for the PlayList Interchange Format file."
        let cleanName = defaultTitle.replacingOccurrences(of: "/", with: "-")
        panel.nameFieldStringValue = cleanName.hasSuffix(".plif") ? cleanName : "\(cleanName).plif"
        if let plifType = UTType(filenameExtension: "plif") {
            panel.allowedContentTypes = [plifType]
        }
        panel.canCreateDirectories = true

        panel.begin { response in
            completion(response == .OK ? panel.url : nil)
        }
    }

    // MARK: - Staged & Archive Actions

    public func sendStagedToAppleMusic(completion: @escaping (AppleMusicSendResult) -> Void) {
        var args = ["cli_actions.py", "--send-playlisty-staged", "--archive-and-clear"]
        if !playlistyHandoffMode.isEmpty {
            args.append(contentsOf: ["--playlisty-mode", playlistyHandoffMode])
        }
        runPlaylistySend(arguments: args) { [weak self] result in
            if result.success, let self = self {
                self.pendingPlaylist = nil
                self.fetchPendingPlaylist()
                self.fetchArchivedPlaylists()
            }
            completion(result)
        }
    }

    public func sendArchivedToAppleMusic(archiveId: String, completion: @escaping (AppleMusicSendResult) -> Void) {
        var args = ["cli_actions.py", "--send-playlisty-archive", archiveId]
        if !playlistyHandoffMode.isEmpty {
            args.append(contentsOf: ["--playlisty-mode", playlistyHandoffMode])
        }
        runPlaylistySend(arguments: args, completion: completion)
    }

    public func exportStagedToICloudInbox(archiveAndClear: Bool = true, completion: ((Bool, String) -> Void)? = nil) {
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            var args = ["cli_actions.py", "--send-playlisty-staged", "--playlisty-mode", "icloud_inbox"]
            if archiveAndClear { args.append("--archive-and-clear") }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let success = json.boolValue(forKey: "success")
            let msg = success ? "✓ Saved to iCloud Playlists Inbox" : json.stringValue(forKey: "error", default: "Failed to save to iCloud inbox.")

            DispatchQueue.main.async {
                if success && archiveAndClear, let self = self {
                    self.pendingPlaylist = nil
                    self.fetchPendingPlaylist()
                    self.fetchArchivedPlaylists()
                }
                completion?(success, msg)
            }
        }
    }

    public func exportArchivedToICloudInbox(archiveId: String, completion: ((Bool, String) -> Void)? = nil) {
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let args = ["cli_actions.py", "--send-playlisty-archive", archiveId, "--playlisty-mode", "icloud_inbox"]
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let success = json.boolValue(forKey: "success")
            let msg = success ? "✓ Saved to iCloud Playlists Inbox" : json.stringValue(forKey: "error", default: "Failed to save to iCloud inbox.")

            DispatchQueue.main.async {
                completion?(success, msg)
            }
        }
    }

    private func runPlaylistySend(arguments: [String], completion: @escaping (AppleMusicSendResult) -> Void) {
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: path, arguments: arguments, timeout: AppStateManager.playlistyTimeout
            )
            let result: AppleMusicSendResult
            if let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any] {
                let success = json.boolValue(forKey: "success")
                var message = json.stringValue(forKey: "error", default: "Failed to send playlist to Apple Music.")
                if success {
                    let mode = json.stringValue(forKey: "mode")
                    let sent = (json["track_count"] as? Int) ?? 0
                    if mode == "plif_preview" {
                        message = "✓ Opened \(sent) tracks in Playlisty app"
                    } else if mode == "icloud_inbox" {
                        message = "✓ Queued \(sent) tracks to iCloud Playlists Inbox"
                    } else {
                        let skipped = (json["skipped_count"] as? Int) ?? 0
                        message = "✓ Sent \(sent) tracks to Apple Music"
                            + (skipped > 0 ? " (\(skipped) skipped: missing artist or title)" : "")
                    }
                }
                result = AppleMusicSendResult(
                    success: success, needsSetup: json.boolValue(forKey: "not_configured"), message: message
                )
            } else {
                let tail = String(res.output.suffix(300))
                result = AppleMusicSendResult(
                    success: false, needsSetup: false, message: "Internal CLI Fault (exit \(res.exitCode)): \(tail)"
                )
            }
            DispatchQueue.main.async { completion(result) }
        }
    }
}
