import Foundation
import SwiftUI

/// Polls the remote-web alert log and shows macOS notifications for new events.
public final class WebAlertsService: ObservableObject {
    public static let shared = WebAlertsService()

    public struct Alert: Identifiable { public let id = UUID(); let ts: Double, kind: String, text: String }

    public struct ScrobbleProviderHealth: Equatable {
        public let provider: String
        public let label: String
        public let stale: Bool
        public let reason: String
        public let hint: String
        public let newest: Double?
        public let plexNewest: Double?
    }

    public struct ListenBrainzProvenance: Equatable {
        public let providerSource: String
        public let activeUrl: String
        public let fallbackActive: Bool
        public let fallbackReason: String
        public let fallbackMessage: String

        public static func from(_ dict: [String: Any]?) -> ListenBrainzProvenance? {
            guard let dict, !dict.isEmpty else { return nil }
            return ListenBrainzProvenance(
                providerSource: dict["provider_source"] as? String ?? "listenbrainz",
                activeUrl: dict["active_url"] as? String ?? "",
                fallbackActive: dict["fallback_active"] as? Bool ?? false,
                fallbackReason: dict["fallback_reason"] as? String ?? "",
                fallbackMessage: dict["fallback_message"] as? String ?? ""
            )
        }
    }

    @Published public var alerts: [Alert] = []
    @Published public var muted: Set<String> = []
    @Published public var scrobbleHealth: [String: ScrobbleProviderHealth] = [:]
    @Published public var scrobbleHealthLastCheck: Double = 0
    @Published public var listenbrainzProvenance: ListenBrainzProvenance? = nil
    public let kinds: [(key: String, label: String)] = [
        ("device_paired", "A device is paired"), ("login_burst", "Repeated failed sign-ins"),
        ("blocked_network", "Blocked network attempts"), ("job_failed", "A job fails"), ("key_rotated", "The key is changed"),
        ("ai_billing", "AI provider billing issue"), ("scrobble_stale", "A scrobble service stops updating"),
    ]

    private var timer: Timer?
    private var lastNotified: Double = UserDefaults.standard.double(forKey: "cadence_web_alerts_notified")
    private let queue = DispatchQueue(label: "cadence.webalerts", qos: .utility)

    public func start() {
        guard timer == nil else { return }
        poll(force: true)
        timer = Timer.scheduledTimer(withTimeInterval: 60, repeats: true) { [weak self] _ in self?.poll() }
    }

    public func stop() { timer?.invalidate(); timer = nil }

    public func poll(force: Bool = false) {
        if !force {
            guard WebRemoteService.shared.enabled || WebRemoteService.shared.isRunning else { return }  // no polling when remote web is off
        }
        let repo = RepoLocator.shared.repoPath
        queue.async { [weak self] in
            let res = AppStateManager.runPythonSync(repoPath: repo, arguments: ["cli_actions.py", "--web-alerts"])
            let line = res.output.split(separator: "\n").last(where: { $0.hasPrefix("{") }).map(String.init) ?? ""
            guard let obj = (try? JSONSerialization.jsonObject(with: Data(line.utf8))) as? [String: Any] else { return }
            let rows = (obj["alerts"] as? [[String: Any]] ?? []).map {
                Alert(ts: $0["ts"] as? Double ?? 0, kind: $0["kind"] as? String ?? "", text: $0["text"] as? String ?? "")
            }
            let muted = Set(obj["muted"] as? [String] ?? [])
            let healthObj = obj["scrobble_health"] as? [String: Any] ?? [:]
            let lastCheck = healthObj["last_check"] as? Double ?? 0
            let rawProviders = healthObj["providers"] as? [String: [String: Any]] ?? [:]
            var parsedHealth: [String: ScrobbleProviderHealth] = [:]
            for (key, entry) in rawProviders {
                parsedHealth[key] = ScrobbleProviderHealth(
                    provider: key,
                    label: entry["label"] as? String ?? key,
                    stale: entry["stale"] as? Bool ?? false,
                    reason: entry["reason"] as? String ?? "",
                    hint: entry["hint"] as? String ?? "",
                    newest: entry["newest"] as? Double,
                    plexNewest: entry["plex_newest"] as? Double
                )
            }
            let prov = ListenBrainzProvenance.from(obj["listenbrainz_provenance"] as? [String: Any])
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.alerts = Array(rows.prefix(30)); self.muted = muted
                self.scrobbleHealth = parsedHealth
                self.scrobbleHealthLastCheck = lastCheck
                self.listenbrainzProvenance = prov
                let fresh = rows.filter { $0.ts > self.lastNotified }
                if self.lastNotified > 0 { fresh.forEach { self.notify($0) } }  // no banner flood on first launch
                if let newest = rows.map({ $0.ts }).max() {
                    self.lastNotified = max(self.lastNotified, newest)
                    UserDefaults.standard.set(self.lastNotified, forKey: "cadence_web_alerts_notified")
                }
            }
        }
    }

    private func notify(_ a: Alert) {
        NotificationService.shared.postWebAlert(text: a.text)
    }

    public func setMuted(_ kind: String, _ on: Bool) {
        if on { muted.insert(kind) } else { muted.remove(kind) }
        guard let data = try? JSONSerialization.data(withJSONObject: ["muted_alerts": Array(muted)]),
              let json = String(data: data, encoding: .utf8) else { return }
        let repo = RepoLocator.shared.repoPath
        queue.async { _ = AppStateManager.runPythonSync(repoPath: repo, arguments: ["cli_actions.py", "--web-set", json]) }
    }
}
