import Foundation

extension AppStateManager {
    public static func inferStatusKind(for message: String) -> StatusKind {
        let lower = message.lowercased()
        if lower.contains("error") || lower.contains("failed") || lower.contains("fault") ||
           lower.contains("unreachable") || lower.contains("offline") || lower.contains("refused") ||
           lower.contains("timed out") || lower.contains("exception") {
            return .error
        }
        if lower.contains("warning") || lower.contains("caution") || lower.contains("alert") {
            return .warning
        }
        if lower.contains("pushed") || lower.contains("complete") || lower.contains("ready") ||
           lower.contains("saved") || lower.contains("synced") || lower.contains("connected") {
            return .success
        }
        return .idle
    }

    public func setStatus(_ message: String, kind: StatusKind? = nil) {
        self.statusMessage = message
        if let explicitKind = kind {
            self.statusKind = explicitKind
        } else {
            self.statusKind = Self.inferStatusKind(for: message)
        }
    }

    public func setTransientStatus(_ message: String, kind: StatusKind, clearAfter seconds: TimeInterval = 6.0) {
        setStatus(message, kind: kind)
        DispatchQueue.main.asyncAfter(deadline: .now() + seconds) { [weak self] in
            guard let self, self.statusMessage == message else { return }
            self.setStatus("Ready", kind: .idle)
        }
    }

    public func clearStatusIfMatching(_ message: String?) {
        guard let message, !message.isEmpty, self.statusMessage == message else { return }
        setStatus("Ready", kind: .idle)
    }

    func wireConnectionStatusObserver() {
        CadenceHostRoleStore.shared.$connectionStatus
            .removeDuplicates()
            .receive(on: DispatchQueue.main)
            .sink { [weak self] newStatus in
                guard let self = self, newStatus.isConnected else { return }
                let lower = self.statusMessage.lowercased()
                let isRemoteTransportErr = lower.contains("remote cadence host unreachable")
                    || lower.contains("host unreachable")
                    || lower.contains("internet connection appears to be offline")
                    || lower.contains("offline cooldown")
                    || lower.contains("paused during sleep")
                    || lower.contains("remote cli timed out")
                if self.statusKind == .error && isRemoteTransportErr {
                    self.setStatus("Connected to Remote Host", kind: .success)
                }
                self.refreshStatusIfStale(minInterval: 2.0)
            }
            .store(in: &cancellables)
    }
}
