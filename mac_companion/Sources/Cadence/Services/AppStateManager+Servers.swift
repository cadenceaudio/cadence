import Foundation

// Server selection helpers (kept out of AppStateManager.swift for the file-size ratchet).
extension AppStateManager {
    public var isJellyfinConfigured: Bool {
        (capabilities?.isConfigured("jellyfin") ?? false) || jellyfin.configured
    }

    public var isJellyfinActive: Bool {
        (capabilities?.isActive("jellyfin") ?? false) || (jellyfin.configured && jellyfin.enabled && isNetworkReachable)
    }

    /// Enabled servers, main first, at most `ServerKind.maxActive`. Comes from Python so the app and
    /// the push/sync commands always agree; falls back to the local flags until the first status arrives.
    public var activeServers: [ServerKind] {
        if !jellyfin.enabledServers.isEmpty {
            return jellyfin.enabledServers.compactMap(ServerKind.init(rawValue:))
        }
        var local: [ServerKind] = []
        if enablePlex { local.append(.plex) }
        if enableNavidrome { local.append(.navidrome) }
        if jellyfin.enabled { local.append(.jellyfin) }
        return Array(local.prefix(ServerKind.maxActive))
    }

    /// The server whose library is curated. Follows `librarySource` immediately after a switch, ahead of the next status refresh.
    public var mainServer: ServerKind {
        let active = activeServers
        if let chosen = ServerKind(rawValue: librarySource), active.contains(chosen) { return chosen }
        return active.first ?? .plex
    }

    /// Enabled AND configured music servers in display order.
    public var activeMusicServers: [(id: String, label: String)] {
        activeServers.compactMap { kind in
            let isConfigured: Bool
            switch kind {
            case .plex: isConfigured = plexConfigured
            case .navidrome: isConfigured = navidromeConfigured
            case .jellyfin: isConfigured = isJellyfinConfigured
            }
            return isConfigured ? (kind.rawValue, kind.displayName) : nil
        }
    }

    /// Formatted list of active/enabled music servers (e.g. "Plex and Navidrome").
    public var enabledServersSummary: String {
        let names = activeMusicServers.isEmpty ? activeServers.map(\.displayName) : activeMusicServers.map(\.label)
        guard !names.isEmpty else { return "your enabled music servers" }
        if names.count == 1 { return names[0] }
        if names.count == 2 { return "\(names[0]) and \(names[1])" }
        return "\(names.dropLast().joined(separator: ", ")), and \(names.last!)"
    }

    public func setPushToJellyfin(_ enabled: Bool) {
        jellyfin.pushEnabled = enabled
        StorageManager.shared.setEnvValue(key: "PUSH_TO_JELLYFIN", value: enabled ? "true" : "false")
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            _ = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--toggle-push-jellyfin", enabled ? "on" : "off"])
            DispatchQueue.main.async { self.refreshStatus() }
        }
    }
}
