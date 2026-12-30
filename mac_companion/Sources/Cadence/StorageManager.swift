import Foundation

public final class StorageManager {
    public static let shared = StorageManager()

    public let appSupportURL: URL
    public var appSupportDir: URL { appSupportURL }
    public let credentialsURL: URL
    public let iCloudURL: URL

    private var envCache: [String: String] = [:]
    private var storedSecrets: Set<String> = []
    private var pendingChanges: [String: String] = [:]
    private var flushScheduled = false
    private var _hasLoadedVaultSnapshot = false
    private let cacheLock = NSLock()
    /// One serial queue owns every settings write so batches never interleave.
    private let writeQueue = DispatchQueue(label: "cadence.settings.write", qos: .utility)

    public var hasLoadedVaultSnapshot: Bool {
        cacheLock.lock()
        defer { cacheLock.unlock() }
        return _hasLoadedVaultSnapshot
    }

    private var prefsCacheKey: String {
        let snap = CadenceHostRoleStore.shared.currentSnapshot()
        if snap.role == .client, let devId = snap.profile?.deviceId, !devId.isEmpty {
            return "CadenceNonSecretPrefsCache.client.\(devId)"
        }
        return "CadenceNonSecretPrefsCache.\(snap.role.rawValue)"
    }

    private func loadPersistedPrefsCacheLocked() {
        guard let saved = UserDefaults.standard.dictionary(forKey: prefsCacheKey) as? [String: String] else { return }
        for (k, v) in saved where !StorageManager.isSecretKey(k) {
            if !v.isEmpty || envCache[k] == nil {
                envCache[k] = v
            }
        }
    }

    private func persistPrefsCacheLocked() {
        let safe = envCache.filter { !StorageManager.isSecretKey($0.key) }
        UserDefaults.standard.set(safe, forKey: prefsCacheKey)
    }

    public func allNonSecretValues() -> [String: String] {
        cacheLock.lock()
        defer { cacheLock.unlock() }
        return envCache.filter { !StorageManager.isSecretKey($0.key) }
    }

    private init() {
        let fileManager = FileManager.default
        let appSupport = fileManager.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
            .appendingPathComponent("Cadence", isDirectory: true)
        try? fileManager.createDirectory(at: appSupport, withIntermediateDirectories: true)

        self.appSupportURL = appSupport
        self.credentialsURL = appSupport.appendingPathComponent("credentials.env")

        let cadenceCacheDir = appSupport.appendingPathComponent("cache", isDirectory: true)
        try? fileManager.createDirectory(at: cadenceCacheDir, withIntermediateDirectories: true)

        let homeDir = fileManager.homeDirectoryForCurrentUser
        let cloudURL = homeDir.appendingPathComponent("Library/Mobile Documents/com~apple~CloudDocs/Cadence", isDirectory: true)
        self.iCloudURL = cloudURL
        try? fileManager.createDirectory(at: cloudURL, withIntermediateDirectories: true)

        cacheLock.lock()
        loadPersistedPrefsCacheLocked()
        cacheLock.unlock()
        reloadEnvCache()
        refreshVaultSnapshot()
    }

    public func reloadEnvCache() {
        guard !CadenceHostRoleStore.shared.isClientMode else { return }
        let repoCreds = URL(fileURLWithPath: "\(RepoLocator.shared.repoPath)/data/creds/credentials.env")
        let eqCreds = FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
            .appendingPathComponent("Equilibrium", isDirectory: true)
            .appendingPathComponent("credentials.env")
        let candidates = [eqCreds, repoCreds, credentialsURL]

        var loaded: [String: String] = [:]
        for url in candidates {
            if let content = try? String(contentsOf: url, encoding: .utf8) {
                for line in content.components(separatedBy: .newlines) {
                    let trimmed = line.trimmingCharacters(in: .whitespaces)
                    if trimmed.hasPrefix("#") || !trimmed.contains("=") { continue }
                    let parts = trimmed.split(separator: "=", maxSplits: 1, omittingEmptySubsequences: false)
                    if parts.count == 2 {
                        let k = parts[0].trimmingCharacters(in: .whitespaces)
                        if StorageManager.isSecretKey(k) { continue }
                        let val = parts[1].trimmingCharacters(in: CharacterSet(charactersIn: "\"' \t"))
                        loaded[k] = val
                    }
                }
            }
        }
        cacheLock.lock()
        for (k, v) in loaded {
            if !v.isEmpty || envCache[k] == nil {
                envCache[k] = v
            }
        }
        persistPrefsCacheLocked()
        cacheLock.unlock()
    }

    /// Settings values for non-secret keys. Secret values are never loaded into Swift:
    /// use `isSecretStored(_:)` to show a masked "Saved" state instead.
    public func getEnvValue(for key: String) -> String? {
        if StorageManager.isSecretKey(key) { return nil }
        cacheLock.lock()
        let val = envCache[key]
        cacheLock.unlock()
        return val
    }

    public func isSecretStored(_ key: String) -> Bool {
        cacheLock.lock()
        defer { cacheLock.unlock() }
        return storedSecrets.contains(key)
    }

    /// Clears cached env/secret state when switching between Standalone and Remote Client modes
    /// so Settings views immediately reflect the active target (local Mac vs remote Host).
    public func resetAndRefreshForRoleChange(completion: (() -> Void)? = nil) {
        cacheLock.lock()
        envCache.removeAll()
        storedSecrets.removeAll()
        _hasLoadedVaultSnapshot = false
        loadPersistedPrefsCacheLocked()
        cacheLock.unlock()
        if !CadenceHostRoleStore.shared.isClientMode {
            reloadEnvCache()
        }
        refreshVaultSnapshot(completion: completion)
    }

    /// Asks Python (`--vault-status`) which secrets are stored and for the non-secret
    /// values the vault holds; the vault is authoritative for keys it contains.
    /// Runs off the main thread; `completion` is called on the main queue.
    public func refreshVaultSnapshot(completion: (() -> Void)? = nil) {
        writeQueue.async {
            let res = AppStateManager.runPythonSync(
                repoPath: RepoLocator.shared.repoPath,
                arguments: ["cli_actions.py", "--vault-status"]
            )
            if res.exitCode == 0,
               let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
               (json["success"] as? Bool) != false {
                let vault = json["vault"] as? [String: Any] ?? [:]
                let names = (vault["configured_key_names"] as? [String] ?? []).filter(StorageManager.isSecretKey)
                let pub = json["public_values"] as? [String: String] ?? [:]
                self.cacheLock.lock()
                self.storedSecrets = Set(names)
                if CadenceHostRoleStore.shared.isClientMode {
                    self.envCache.removeAll()
                }
                for (k, v) in pub where !StorageManager.isSecretKey(k) { self.envCache[k] = v }
                self._hasLoadedVaultSnapshot = true
                self.persistPrefsCacheLocked()
                self.cacheLock.unlock()
            }
            DispatchQueue.main.async {
                NotificationCenter.default.post(name: .cadenceVaultSnapshotDidChange, object: nil)
                completion?()
            }
        }
    }

    public static let secretKeys: Set<String> = [
        "PLEX_TOKEN", "NAVIDROME_PASSWORD", "JELLYFIN_API_KEY", "AUDIOMUSE_TOKEN",
        "LASTFM_API_KEY", "LISTENBRAINZ_USER_TOKEN", "LISTENBRAINZ_BACKUP_TOKEN", "GEMINI_API_KEY", "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY", "HEVY_API_KEY", "OURA_API_TOKEN", "OURA_CLIENT_SECRET",
        "WHOOP_API_TOKEN", "WHOOP_ACCESS_TOKEN", "WHOOP_OAUTH_ACCESS_TOKEN",
        "WHOOP_REFRESH_TOKEN", "WHOOP_CLIENT_SECRET"
    ]

    public static func isSecretKey(_ key: String) -> Bool {
        if secretKeys.contains(key) { return true }
        let upper = key.uppercased()
        return upper.hasSuffix("_KEY") || upper.hasSuffix("_TOKEN") || upper.hasSuffix("_SECRET") || upper.hasSuffix("_PASSWORD")
    }

    /// Queue one setting. Writes are coalesced into a single `--set-env-batch` call.
    /// An empty value for a secret key is ignored (untouched field); use `clearSecret` to delete.
    public func setEnvValue(key: String, value: String) {
        let isSecret = StorageManager.isSecretKey(key)
        if isSecret && value.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { return }
        cacheLock.lock()
        if !isSecret {
            envCache[key] = value
            persistPrefsCacheLocked()
        }
        pendingChanges[key] = value
        let needsSchedule = !flushScheduled
        flushScheduled = true
        cacheLock.unlock()
        if needsSchedule {
            writeQueue.asyncAfter(deadline: .now() + 0.25) { [weak self] in self?.flushPending() }
        }
    }

    /// Save several settings in one Python call. Calls `completion` on the main queue with
    /// per-key errors (empty when everything saved).
    public func saveBatch(_ changes: [String: String], clear: [String] = [], completion: (([String: String]) -> Void)? = nil) {
        writeQueue.async {
            self.cacheLock.lock()
            var merged = self.pendingChanges
            self.pendingChanges.removeAll()
            self.cacheLock.unlock()
            for (k, v) in changes { merged[k] = v }
            let errors = self.runBatch(merged, clear: clear)
            if let completion = completion { DispatchQueue.main.async { completion(errors) } }
        }
    }

    /// Explicit removal of a stored secret (the only way a secret is ever deleted).
    public func clearSecret(_ key: String, completion: (([String: String]) -> Void)? = nil) {
        saveBatch([:], clear: [key], completion: completion)
    }

    private func flushPending() {
        cacheLock.lock()
        let batch = pendingChanges
        pendingChanges.removeAll()
        flushScheduled = false
        cacheLock.unlock()
        if !batch.isEmpty { _ = runBatch(batch, clear: []) }
    }

    /// Must run on `writeQueue`. Secrets travel on stdin only.
    private func runBatch(_ changes: [String: String], clear: [String]) -> [String: String] {
        var payload: [String: Any] = [:]
        for (k, v) in changes {
            if StorageManager.isSecretKey(k) && v.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty { continue }
            payload[k] = v
        }
        if !clear.isEmpty { payload["__clear__"] = clear }
        if payload.isEmpty { return [:] }
        guard let body = try? JSONSerialization.data(withJSONObject: payload) else { return ["_payload": "Could not encode settings"] }
        let res = AppStateManager.runPythonSync(
            repoPath: RepoLocator.shared.repoPath,
            arguments: ["cli_actions.py", "--set-env-batch"],
            stdinData: body
        )
        let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
        let errors = json["errors"] as? [String: String] ?? (res.exitCode == 0 ? [:] : ["_cli": "Settings save failed (exit \(res.exitCode))"])
        if !errors.isEmpty { NSLog("Cadence: settings batch save errors for keys: %@", errors.keys.sorted().joined(separator: ", ")) }
        let saved = Set(json["saved"] as? [String] ?? [])
        let hasGlobalErr = errors["_cli"] != nil || errors["_payload"] != nil
        cacheLock.lock()
        if !hasGlobalErr {
            for (k, v) in changes where !StorageManager.isSecretKey(k) && errors[k] == nil {
                if saved.isEmpty || saved.contains(k) {
                    envCache[k] = v
                }
            }
            persistPrefsCacheLocked()
        }
        for k in saved where StorageManager.isSecretKey(k) && !clear.contains(k) { storedSecrets.insert(k) }
        for k in clear where errors[k] == nil { storedSecrets.remove(k) }
        cacheLock.unlock()
        if !errors.isEmpty && CadenceHostRoleStore.shared.isClientMode {
            refreshVaultSnapshot()
        }
        if !saved.isEmpty || !clear.isEmpty {
            DispatchQueue.main.async { NotificationCenter.default.post(name: .cadenceVaultSnapshotDidChange, object: nil) }
        }
        return errors
    }
}

public extension Notification.Name {
    static let cadenceVaultSnapshotDidChange = Notification.Name("cadenceVaultSnapshotDidChange")
}
