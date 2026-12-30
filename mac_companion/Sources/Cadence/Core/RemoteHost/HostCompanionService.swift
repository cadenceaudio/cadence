import Foundation
import SwiftUI

/// Manages Host Mode pairing codes, paired Mac Companions, and role switching between
/// Standalone, Host Mode (dedicated Mac), and Remote Client Mode.
public final class HostCompanionService: ObservableObject {
    public static let shared = HostCompanionService()

    public struct PairedCompanion: Identifiable, Equatable {
        public let id: String
        public let name: String
        public let clientOS: String
        public let appVersion: String
        public let lastSeen: Date
    }

    @Published public var hostModeEnabled: Bool = false
    @Published public var hostName: String = ProcessInfo.processInfo.hostName.split(separator: ".").first.map(String.init) ?? "Continuum Host"
    @Published public var publicFQDN: String = ""
    @Published public var primaryURL: String = ""
    @Published public var hostURLs: [String] = []
    @Published public var tlsEnabled: Bool = false
    @Published public var tlsFingerprint: String = ""
    @Published public var vaultUnlockSource: String = ""
    @Published public var pairedCompanions: [PairedCompanion] = []
    @Published public var companionPairCode: String = ""
    @Published public var companionPairExpires: Date? = nil
    @Published public var feedbackMessage: String = ""
    @Published public var isBusy: Bool = false

    private let queue = DispatchQueue(label: "cadence.hostcompanion", qos: .userInitiated)

    private init() {}

    private func runCLI(_ args: [String], completion: @escaping ([String: Any]) -> Void) {
        let repo = RepoLocator.shared.repoPath
        queue.async {
            let res = AppStateManager.runPythonSync(repoPath: repo, arguments: ["cli_actions.py"] + args)
            let line = res.output.split(separator: "\n").last(where: { $0.hasPrefix("{") }).map(String.init) ?? ""
            let obj = (try? JSONSerialization.jsonObject(with: Data(line.utf8))) as? [String: Any]
                ?? ["success": false, "error": "CLI error (exit \(res.exitCode))"]
            DispatchQueue.main.async { completion(obj) }
        }
    }

    public func refresh() {
        runCLI(["--host-status"]) { [weak self] r in
            guard let self = self, r["success"] as? Bool == true else { return }
            self.hostModeEnabled = r["host_mode"] as? Bool ?? false
            if let hn = r["host_name"] as? String, !hn.isEmpty { self.hostName = hn }
            self.primaryURL = r["primary_url"] as? String ?? ""
            self.hostURLs = r["urls"] as? [String] ?? []
            self.tlsEnabled = r["tls"] as? Bool ?? false
            self.tlsFingerprint = r["tls_fingerprint"] as? String ?? ""
            self.vaultUnlockSource = r["vault_unlock_source"] as? String ?? ""
        }
        runCLI(["--web-info"]) { [weak self] r in
            if let s = r["settings"] as? [String: Any], let fqdn = s["public_fqdn"] as? String {
                self?.publicFQDN = fqdn
            }
        }
        loadPairedCompanions()
    }

    public func loadPairedCompanions() {
        runCLI(["--companion-devices"]) { [weak self] r in
            let rows = r["devices"] as? [[String: Any]] ?? []
            self?.pairedCompanions = rows.map {
                PairedCompanion(
                    id: $0["id"] as? String ?? "",
                    name: $0["name"] as? String ?? "Mac Companion",
                    clientOS: $0["client_os"] as? String ?? "",
                    appVersion: $0["app_version"] as? String ?? "",
                    lastSeen: Date(timeIntervalSince1970: $0["last_seen"] as? Double ?? 0)
                )
            }
        }
    }

    public func createCompanionPairCode() {
        runCLI(["--pair-companion"]) { [weak self] r in
            guard let self = self, r["success"] as? Bool == true else {
                self?.feedbackMessage = "Could not generate a Mac pairing code."
                return
            }
            self.companionPairCode = r["code"] as? String ?? ""
            self.companionPairExpires = Date().addingTimeInterval(TimeInterval(r["ttl"] as? Int ?? 300))
            if let u = r["primary_url"] as? String, !u.isEmpty { self.primaryURL = u }
            if let fp = r["tls_fingerprint"] as? String, !fp.isEmpty { self.tlsFingerprint = fp }
        }
    }

    public func revokeCompanion(_ id: String) {
        runCLI(["--companion-revoke", id]) { [weak self] _ in
            self?.loadPairedCompanions()
        }
    }

    public func revokeAllCompanions() {
        runCLI(["--companion-revoke-all"]) { [weak self] _ in
            self?.loadPairedCompanions()
            self?.feedbackMessage = "Revoked all paired Mac Companions."
        }
    }

    /// Switches this Mac into Host Mode: enables TLS + web/companion server + 24/7 host scheduler.
    public func activateHostMode(state: AppStateManager) {
        isBusy = true
        feedbackMessage = "Enabling Host Mode & HTTPS…"
        RemoteEventStream.shared.stop()
        CadenceHostRoleStore.shared.setRole(.host)
        ThemeManager.shared.reloadThemeForRoleChange()
        let name = hostName.trimmingCharacters(in: .whitespacesAndNewlines)
        let fqdn = publicFQDN.trimmingCharacters(in: .whitespacesAndNewlines)
        let patch: [String: Any] = [
            "enabled": true,
            "host_mode": true,
            "companion_enabled": true,
            "tls": true,
            "host_name": name.isEmpty ? (ProcessInfo.processInfo.hostName.split(separator: ".").first.map(String.init) ?? "Continuum Host") : name,
            "public_fqdn": fqdn,
        ]
        guard let data = try? JSONSerialization.data(withJSONObject: patch),
              let json = String(data: data, encoding: .utf8) else {
            isBusy = false
            return
        }
        runCLI(["--web-set", json]) { [weak self] r in
            guard let self = self else { return }
            self.isBusy = false
            if r["success"] as? Bool == false {
                self.feedbackMessage = r["error"] as? String ?? "Could not enable Host Mode."
                return
            }
            self.feedbackMessage = "Host Mode active — 24/7 scheduler, Web UI, and Mac Companion HTTPS server running."
            WebRemoteService.shared.refresh()
            WebRemoteService.shared.restart()
            self.refresh()
            state.refreshStatus()
        }
    }

    /// Switches this Mac back to Standalone Mode (local engine, stops companion host mode flag).
    public func activateStandaloneMode(state: AppStateManager) {
        let wasClient = CadenceHostRoleStore.shared.isClientMode
        RemoteEventStream.shared.stop()
        CadenceHostRoleStore.shared.setRole(.standalone)
        ThemeManager.shared.reloadThemeForRoleChange()
        PythonIPCWorker.shared.stop()
        ArtworkCacheEngine.clearMemoryCache()
        StorageManager.shared.resetAndRefreshForRoleChange()
        if !wasClient {
            let patch: [String: Any] = ["host_mode": false, "companion_enabled": false]
            if let data = try? JSONSerialization.data(withJSONObject: patch),
               let json = String(data: data, encoding: .utf8) {
                runCLI(["--web-set", json]) { [weak self] _ in
                    WebRemoteService.shared.refresh()
                    if WebRemoteService.shared.isRunning { WebRemoteService.shared.restart() }
                    self?.refresh()
                }
            }
        }
        feedbackMessage = "Switched to Standalone (Local) mode."
        reloadAllClientStores(state: state)
    }

    /// Activates Client Mode using an already-paired profile.
    public func activateExistingClientMode(state: AppStateManager) {
        guard CadenceHostRoleStore.shared.profile != nil,
              CompanionKeychainStore.loadToken() != nil else {
            feedbackMessage = "Pair with a Remote Host first."
            return
        }
        WebRemoteService.shared.stop()
        PythonIPCWorker.shared.stop()
        ArtworkCacheEngine.clearMemoryCache()
        CadenceHostRoleStore.shared.setRole(.client)
        ThemeManager.shared.reloadThemeForRoleChange()
        StorageManager.shared.resetAndRefreshForRoleChange()
        RemoteEventStream.shared.start()
        syncActiveThemeToHost()
        testRemoteConnection { [weak self] ok, msg in
            self?.feedbackMessage = msg
            if ok {
                self?.reloadAllClientStores(state: state)
                WebRemoteService.shared.refresh()
                self?.refresh()
            }
        }
    }

    /// Refreshes all UI stores after switching between Standalone, Host, and Remote Client modes.
    public func reloadAllClientStores(state: AppStateManager) {
        state.refreshStatus()
        state.fetchPendingPlaylist()
        state.fetchActivePlaylists()
        state.fetchArchivedPlaylists()
        state.fetchHevyRoutines()
        state.refreshBackupStatus()
        state.refreshVaultStatus()
        PicksCacheStore.shared.loadAutoSettings(repoPath: state.repoPath, qos: .utility)
        PicksCacheStore.shared.loadPicks(repoPath: state.repoPath, force: true, qos: .utility)
        PicksCacheStore.shared.loadMixes(repoPath: state.repoPath, force: true, qos: .utility)
        WebAlertsService.shared.poll(force: true)
        ModelCatalogService.shared.refresh(force: true)
        NowPlayingStore.shared.refresh()
        VibePresetHistoryStore.shared.reseed()
    }

    public func testRemoteConnection(completion: ((Bool, String) -> Void)? = nil) {
        queue.async {
            let res = RemoteTransportClient.shared.ping()
            DispatchQueue.main.async {
                switch res {
                case .success(let info):
                    let sched = info.schedulerActive ? "scheduler active" : "scheduler idle"
                    let msg = "Connected to \(info.hostName) (\(info.hostOS), v\(info.version), \(info.latencyMs) ms, \(sched))."
                    self.feedbackMessage = msg
                    completion?(true, msg)
                case .failure(let err):
                    let msg = "Connection failed: \(err.localizedDescription)"
                    self.feedbackMessage = msg
                    completion?(false, msg)
                }
            }
        }
    }

    /// Pushes this Mac's active theme palette to the Remote Host so iPads/phones mirror it.
    /// Dynamic Wallpaper remains local to each Mac and is never pushed from Client to Host.
    public func syncActiveThemeToHost() {
        guard CadenceHostRoleStore.shared.isClientMode else { return }
        let theme = ThemeManager.shared.activePalette
        guard theme.id != WallpaperPaletteSynthesizer.dynamicPaletteId else { return }
        let use24h = UserDefaults.standard.bool(forKey: "CadenceUse24HourTime")
        let shape = (theme.shapeStyle ?? .soft).rawValue
        var payload: [String: Any] = [
            "theme_id": theme.id,
            "name": theme.displayName,
            "accent": theme.primaryAccentHex,
            "accent2": theme.secondaryAccentHex,
            "surface": theme.primarySurfaceHex ?? "#191512",
            "card_border": theme.cardBorderHex ?? "#38291e",
            "badge_fill": theme.badgeFillHex ?? "#291c13",
            "well": theme.wellWashHex ?? "",
            "text": theme.textColorHex ?? "#FFFFFF",
            "use_24h": use24h,
            "shape": shape,
            "mono": theme.isMonochrome,
            "label_style": (theme.labelStyle ?? .caps).rawValue,
        ]
        if let cr = theme.cardRadius { payload["card_radius"] = cr }
        if let ctrl = theme.controlRadius { payload["control_radius"] = ctrl }
        if let sh = theme.shadowStrength { payload["shadow"] = sh }
        let encodeMode: (ThemeModeOverrides?) -> [String: String]? = { ov in
            guard let ov = ov else { return nil }
            var out: [String: String] = [:]
            if let v = ov.canvasHex { out["canvas"] = v }
            if let v = ov.sidebarHex { out["sidebar"] = v }
            if let v = ov.cardHex { out["card"] = v }
            if let v = ov.borderHex { out["border"] = v }
            if let v = ov.badgeFillHex { out["badge_fill"] = v }
            if let v = ov.wellHex { out["well"] = v }
            if let v = ov.accentHex { out["accent"] = v }
            if let v = ov.textHex { out["text"] = v }
            return out.isEmpty ? nil : out
        }
        if let light = encodeMode(theme.lightOverrides) { payload["light"] = light }
        if let dark = encodeMode(theme.darkOverrides) { payload["dark"] = dark }
        RemoteTransportClient.shared.pushTheme(payload)
    }
}
