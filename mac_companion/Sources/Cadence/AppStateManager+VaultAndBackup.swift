import Foundation
import AppKit

// MARK: - AppStateManager Zero-Plaintext Vault & App Backup Extensions

extension AppStateManager {

    // MARK: - Zero-Plaintext Credential Vault Methods

    public func refreshVaultStatus(completion: (() -> Void)? = nil) {
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--vault-status"])
            if let dict = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
               let vault = dict["vault"] as? [String: Any] {
                let stateStr = vault["state"] as? String ?? "UNINITIALIZED"
                let p = vault["path"] as? String ?? ""
                let keys = vault["configured_key_names"] as? [String] ?? []
                let bak = vault["has_backup"] as? Bool ?? false
                DispatchQueue.main.async {
                    self.vaultState = stateStr
                    self.vaultPath = p
                    self.vaultConfiguredKeys = keys
                    self.vaultHasBackup = bak
                    completion?()
                }
            } else {
                DispatchQueue.main.async {
                    completion?()
                }
            }
        }
    }

    public func unlockVault(passphrase: String, completion: ((Bool, String) -> Void)? = nil) {
        isVaultBusy = true
        vaultStatusMessage = "Unlocking vault..."
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--vault-unlock", passphrase])
            let dict = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let ok = dict["success"] as? Bool ?? false
            let msg = dict["message"] as? String ?? (ok ? "Unlocked successfully!" : "Failed to unlock vault.")
            DispatchQueue.main.async {
                self.isVaultBusy = false
                self.vaultStatusMessage = msg
                self.refreshVaultStatus {
                    completion?(ok, msg)
                }
            }
        }
    }

    public func saveVaultCredentials(keys: [String: String], passphrase: String? = nil, completion: ((Bool, String) -> Void)? = nil) {
        isVaultBusy = true
        vaultStatusMessage = "Encrypting and saving credentials to local vault..."
        guard let jsonData = try? JSONSerialization.data(withJSONObject: keys),
              let jsonStr = String(data: jsonData, encoding: .utf8) else {
            isVaultBusy = false
            completion?(false, "Invalid credentials payload")
            return
        }
        var args = ["cli_actions.py", "--vault-save", jsonStr]
        if let pass = passphrase, !pass.isEmpty {
            args.append(contentsOf: ["--vault-passphrase", pass])
        }
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: args)
            let dict = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let ok = dict["success"] as? Bool ?? false
            let msg = dict["message"] as? String ?? (ok ? "Vault saved!" : "Failed to save vault.")
            DispatchQueue.main.async {
                self.isVaultBusy = false
                self.vaultStatusMessage = msg
                self.refreshVaultStatus {
                    completion?(ok, msg)
                }
            }
        }
    }

    public func resetVault(completion: ((Bool, String) -> Void)? = nil) {
        isVaultBusy = true
        vaultStatusMessage = "Resetting vault and clearing local Keychain..."
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--vault-reset"])
            let dict = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let ok = dict["success"] as? Bool ?? false
            let msg = dict["message"] as? String ?? (ok ? "Vault reset." : "Failed to reset.")
            DispatchQueue.main.async {
                self.isVaultBusy = false
                self.vaultStatusMessage = msg
                self.refreshVaultStatus {
                    completion?(ok, msg)
                }
            }
        }
    }

    public func purgePlaintextCredentials(completion: ((Bool, String) -> Void)? = nil) {
        isVaultBusy = true
        vaultStatusMessage = "Purging plaintext credential files from disk..."
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--vault-purge-plaintext"])
            let dict = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let ok = dict["success"] as? Bool ?? false
            DispatchQueue.main.async {
                self.isVaultBusy = false
                self.vaultStatusMessage = ok ? "Plaintext credentials securely shredded." : "Failed to shred plaintext files."
                completion?(ok, self.vaultStatusMessage ?? "")
            }
        }
    }

    // MARK: - Shared App Backup Methods

    public func refreshBackupStatus(completion: (() -> Void)? = nil) {
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--backup-status"])
            if let dict = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any] {
                let en = dict["enabled"] as? Bool ?? true
                let bdir = dict["backup_dir"] as? String ?? ""
                let lFile = dict["last_backup_file"] as? String ?? ""
                let lAt = dict["last_backup_at"] as? String ?? ""
                let lSize = dict["last_backup_size_kb"] as? Double ?? 0.0
                let bCount = dict["backup_count"] as? Int ?? 0

                DispatchQueue.main.async {
                    self.backupEnabled = en
                    self.backupDirectory = bdir
                    self.lastBackupFile = lFile
                    self.lastBackupAt = lAt
                    self.lastBackupSizeKb = lSize
                    self.backupCount = bCount
                    completion?()
                }
            } else {
                DispatchQueue.main.async { completion?() }
            }
        }
    }

    public func createBackupNow(completion: ((Bool, String) -> Void)? = nil) {
        isBackupBusy = true
        backupStatusMessage = "Creating backup archive in Backups folder..."
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--backup-now"])
            let dict = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let ok = dict["success"] as? Bool ?? false
            let fName = dict["filename"] as? String ?? "backup.zip"
            let msg = ok ? "Backup created: \(fName)" : (dict["error"] as? String ?? "Failed to create backup")
            DispatchQueue.main.async {
                self.isBackupBusy = false
                self.backupStatusMessage = msg
                self.refreshBackupStatus {
                    completion?(ok, msg)
                }
            }
        }
    }

    public func checkDailyBackup() {
        DispatchQueue.global(qos: .utility).async { [weak self] in
            guard let self = self else { return }
            if CadenceHostRoleStore.shared.isClientMode {
                // Host owns its own 24/7 vault/DB backups; Client Mac saves a lightweight local UI/profile snapshot.
                self.saveClientProfileBackupIfDue()
                self.refreshBackupStatus()
                return
            }
            _ = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--backup-daily-check"])
            self.refreshBackupStatus()
        }
    }

    private func saveClientProfileBackupIfDue() {
        let fm = FileManager.default
        let backupDir = StorageManager.shared.iCloudURL.appendingPathComponent("Backups", isDirectory: true)
        try? fm.createDirectory(at: backupDir, withIntermediateDirectories: true)

        let rawHost = (Host.current().localizedName ?? ProcessInfo.processInfo.hostName)
            .lowercased()
            .replacingOccurrences(of: "[^a-z0-9_-]+", with: "-", options: .regularExpression)
            .trimmingCharacters(in: CharacterSet(charactersIn: "-"))
        let hostSlug = rawHost.isEmpty ? "mac" : rawHost
        let df = DateFormatter()
        df.dateFormat = "yyyy-MM-dd"
        let todayStr = df.string(from: Date())
        let outURL = backupDir.appendingPathComponent("cadence_client_\(hostSlug)_\(todayStr).json")
        if fm.fileExists(atPath: outURL.path) { return }

        let roleSnap = CadenceHostRoleStore.shared.currentSnapshot()
        let profileDict: [String: Any] = [
            "kind": "cadence_client_profile",
            "date": todayStr,
            "host_name": Host.current().localizedName ?? "",
            "theme_id": UserDefaults.standard.string(forKey: "CadenceActiveThemeId") ?? "cadenceSignature",
            "text_scale": UserDefaults.standard.integer(forKey: "cadence_app_text_scale"),
            "interface_density": UserDefaults.standard.string(forKey: "cadence_interface_density") ?? "comfortable",
            "floating_mode": UserDefaults.standard.string(forKey: "CadenceFloatingPlayerMode") ?? "off",
            "remote_host_url": roleSnap.profile?.baseURL ?? "",
            "remote_host_name": roleSnap.profile?.hostName ?? "",
        ]
        if let data = try? JSONSerialization.data(withJSONObject: profileDict, options: [.prettyPrinted, .sortedKeys]) {
            try? data.write(to: outURL, options: .atomic)
        }

        // Prune client profile snapshots older than 7 days
        let cutoff = Date().addingTimeInterval(-7 * 86400)
        if let items = try? fm.contentsOfDirectory(at: backupDir, includingPropertiesForKeys: [.contentModificationDateKey]) {
            for item in items where item.lastPathComponent.hasPrefix("cadence_client_\(hostSlug)_") && item.pathExtension == "json" {
                let mtime = (try? item.resourceValues(forKeys: [.contentModificationDateKey]).contentModificationDate) ?? Date()
                if mtime < cutoff {
                    try? fm.removeItem(at: item)
                }
            }
        }
    }

    public func setAutoBackup(enabled: Bool, completion: ((Bool) -> Void)? = nil) {
        self.backupEnabled = enabled
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let val = enabled ? "true" : "false"
            let res = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--set-auto-backup", val])
            let dict = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let ok = dict["success"] as? Bool ?? false
            DispatchQueue.main.async {
                self.refreshBackupStatus {
                    completion?(ok)
                }
            }
        }
    }

    public func restoreBackup(from pathOrFilename: String, isLocalUpload: Bool = false, completion: ((Bool, String) -> Void)? = nil) {
        isBackupBusy = true
        backupStatusMessage = "Restoring settings, vault, and app data from backup..."
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let ok: Bool
            let msg: String
            if isLocalUpload && CadenceHostRoleStore.shared.isClientMode {
                let url = URL(fileURLWithPath: pathOrFilename)
                if let zipData = try? Data(contentsOf: url), !zipData.isEmpty {
                    let res = RemoteTransportClient.shared.uploadRestoreBackup(zipData: zipData, filename: url.lastPathComponent)
                    ok = res.ok
                    msg = res.message
                } else {
                    ok = false
                    msg = "Could not read local backup archive."
                }
            } else {
                let res = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--restore-backup", pathOrFilename])
                let dict = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
                ok = dict["success"] as? Bool ?? false
                msg = dict["message"] as? String ?? (dict["error"] as? String ?? (ok ? "Backup restored successfully." : "Failed to restore backup."))
            }
            DispatchQueue.main.async {
                self.isBackupBusy = false
                self.backupStatusMessage = msg
                if ok {
                    self.refreshStatus()
                    self.refreshVaultStatus()
                    self.refreshBackupStatus()
                    self.fetchActivePlaylists()
                    self.fetchHevyRoutines()
                    self.fetchArchivedPlaylists()
                }
                completion?(ok, msg)
            }
        }
    }
}
