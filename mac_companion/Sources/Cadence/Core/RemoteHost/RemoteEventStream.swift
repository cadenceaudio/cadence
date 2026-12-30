import AppKit
import Foundation
import Network

/// Subscribes to `/api/companion/events` (SSE) while in Client Mode to deliver native macOS
/// notifications and live state refreshes when the remote Host finishes background work.
public final class RemoteEventStream: NSObject, URLSessionDataDelegate {
    public static let shared = RemoteEventStream()

    public var onPulseGenerated: ((_ title: String, _ trackCount: Int, _ destinations: [String], _ pushed: Bool) -> Void)?
    public var onHevyCurated: ((_ count: Int) -> Void)?
    public var onHostStatusChanged: (() -> Void)?

    private let queue = DispatchQueue(label: "cadence.remote.events", qos: .utility)
    private var session: URLSession?
    private var task: URLSessionDataTask?
    private var buffer = Data()
    private var lastEventId: Int = 0
    private var running = false
    private var isAsleep = false
    private var backoffSeconds: TimeInterval = 2.0
    private var pathMonitor: NWPathMonitor?
    private var sleepObserver: NSObjectProtocol?
    private var wakeObserver: NSObjectProtocol?
    private var reconnectWorkItem: DispatchWorkItem?

    private override init() {
        super.init()
    }

    public func start() {
        queue.async { [weak self] in
            guard let self = self, !self.running else { return }
            guard CadenceHostRoleStore.shared.isClientMode else { return }
            self.running = true
            self.backoffSeconds = 2.0
            self.installObservers()
            self.connectLocked()
        }
    }

    public func stop() {
        queue.async { [weak self] in
            guard let self = self else { return }
            self.running = false
            self.isAsleep = false
            self.reconnectWorkItem?.cancel()
            self.reconnectWorkItem = nil
            self.task?.cancel()
            self.task = nil
            self.session?.invalidateAndCancel()
            self.session = nil
            self.buffer.removeAll()
            self.pathMonitor?.cancel()
            self.pathMonitor = nil
            if let obs = self.sleepObserver {
                NSWorkspace.shared.notificationCenter.removeObserver(obs)
                self.sleepObserver = nil
            }
            if let obs = self.wakeObserver {
                NSWorkspace.shared.notificationCenter.removeObserver(obs)
                self.wakeObserver = nil
            }
        }
    }

    private func installObservers() {
        if sleepObserver == nil {
            sleepObserver = NSWorkspace.shared.notificationCenter.addObserver(
                forName: NSWorkspace.willSleepNotification,
                object: nil,
                queue: nil
            ) { [weak self] _ in
                self?.suspendForSleep()
            }
        }
        if wakeObserver == nil {
            wakeObserver = NSWorkspace.shared.notificationCenter.addObserver(
                forName: NSWorkspace.didWakeNotification,
                object: nil,
                queue: nil
            ) { [weak self] _ in
                self?.resumeFromWake()
            }
        }
        if pathMonitor == nil {
            let mon = NWPathMonitor()
            mon.pathUpdateHandler = { [weak self] path in
                guard let self = self else { return }
                if path.status == .satisfied {
                    self.scheduleDebouncedReconnect(delay: 1.5, resetSession: false)
                } else {
                    self.queue.async { [weak self] in
                        guard let self = self else { return }
                        self.reconnectWorkItem?.cancel()
                        self.reconnectWorkItem = nil
                        self.task?.cancel()
                        self.task = nil
                    }
                }
            }
            mon.start(queue: queue)
            pathMonitor = mon
        }
    }

    private func suspendForSleep() {
        queue.async { [weak self] in
            guard let self = self else { return }
            self.isAsleep = true
            self.reconnectWorkItem?.cancel()
            self.reconnectWorkItem = nil
            self.task?.cancel()
            self.task = nil
            self.session?.invalidateAndCancel()
            self.session = nil
            self.buffer.removeAll()
        }
    }

    private func resumeFromWake() {
        queue.async { [weak self] in
            guard let self = self else { return }
            self.isAsleep = false
            guard self.running, CadenceHostRoleStore.shared.isClientMode else { return }
            self.backoffSeconds = 2.0
            self.scheduleDebouncedReconnectLocked(delay: 2.0, resetSession: true)
        }
    }

    public func reconnectNow() {
        scheduleDebouncedReconnect(delay: 0.2, resetSession: false)
    }

    private func scheduleDebouncedReconnect(delay: TimeInterval, resetSession: Bool) {
        queue.async { [weak self] in
            self?.scheduleDebouncedReconnectLocked(delay: delay, resetSession: resetSession)
        }
    }

    private func scheduleDebouncedReconnectLocked(delay: TimeInterval, resetSession: Bool) {
        guard running, !isAsleep, CadenceHostRoleStore.shared.isClientMode else { return }
        reconnectWorkItem?.cancel()
        let item = DispatchWorkItem { [weak self] in
            guard let self = self, self.running, !self.isAsleep, CadenceHostRoleStore.shared.isClientMode else { return }
            self.backoffSeconds = 2.0
            self.task?.cancel()
            self.task = nil
            if resetSession {
                self.session?.invalidateAndCancel()
                self.session = nil
            }
            self.connectLocked()
        }
        reconnectWorkItem = item
        queue.asyncAfter(deadline: .now() + delay, execute: item)
    }

    private func connectLocked() {
        guard running, !isAsleep, CadenceHostRoleStore.shared.isClientMode else { return }
        let path = "/api/companion/events?since=\(lastEventId)"
        guard let req = RemoteTransportClient.shared.authorizedRequest(path: path, method: "GET", timeout: 60.0) else {
            scheduleReconnectLocked()
            return
        }
        if session == nil {
            session = RemoteTransportClient.shared.makeStreamingSession(delegate: self)
        }
        buffer.removeAll()
        let newTask = session?.dataTask(with: req)
        task = newTask
        newTask?.resume()
    }

    private func scheduleReconnectLocked() {
        guard running, !isAsleep, CadenceHostRoleStore.shared.isClientMode else { return }
        let delay = backoffSeconds
        backoffSeconds = min(backoffSeconds * 2.0, 30.0)
        reconnectWorkItem?.cancel()
        let item = DispatchWorkItem { [weak self] in
            self?.connectLocked()
        }
        reconnectWorkItem = item
        queue.asyncAfter(deadline: .now() + delay, execute: item)
    }

    // MARK: - URLSessionDataDelegate

    public func urlSession(
        _ session: URLSession,
        didReceive challenge: URLAuthenticationChallenge,
        completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void
    ) {
        RemoteTransportClient.shared.urlSession(session, didReceive: challenge, completionHandler: completionHandler)
    }

    public func urlSession(_ session: URLSession, dataTask: URLSessionDataTask, didReceive data: Data) {
        queue.async { [weak self] in
            guard let self = self, self.running, !self.isAsleep, self.task === dataTask else { return }
            self.backoffSeconds = 2.0
            if !CadenceHostRoleStore.shared.currentConnectionStatus().isConnected {
                RemoteTransportClient.shared.resetOfflineCircuitBreaker()
                CadenceHostRoleStore.shared.updateConnectionStatus(.connected(latencyMs: 0, hostVersion: ""))
                DispatchQueue.main.async { [weak self] in
                    self?.onHostStatusChanged?()
                }
            }
            self.buffer.append(data)
            self.drainFramesLocked()
        }
    }

    public func urlSession(_ session: URLSession, task: URLSessionTask, didCompleteWithError error: Error?) {
        queue.async { [weak self] in
            guard let self = self, self.running, !self.isAsleep, self.task === task else { return }
            self.task = nil
            self.scheduleReconnectLocked()
        }
    }

    private func drainFramesLocked() {
        let sep = Data("\n\n".utf8)
        while let range = buffer.range(of: sep) {
            let chunk = buffer.subdata(in: 0..<range.lowerBound)
            buffer.removeSubrange(0..<range.upperBound)
            if let text = String(data: chunk, encoding: .utf8) {
                parseFrame(text)
            }
        }
    }

    private func parseFrame(_ raw: String) {
        var dataLines: [String] = []
        for line in raw.split(separator: "\n", omittingEmptySubsequences: false) {
            if line.hasPrefix("id:") {
                if let parsed = Int(line.dropFirst(3).trimmingCharacters(in: .whitespaces)) {
                    lastEventId = max(lastEventId, parsed)
                }
            } else if line.hasPrefix("data:") {
                dataLines.append(String(line.dropFirst(5)).trimmingCharacters(in: .whitespaces))
            }
        }
        guard !dataLines.isEmpty,
              let jsonData = dataLines.joined(separator: "\n").data(using: .utf8),
              let evt = try? JSONSerialization.jsonObject(with: jsonData) as? [String: Any],
              let kind = evt["kind"] as? String else { return }

        let payload = (evt["payload"] as? [String: Any]) ?? [:]
        DispatchQueue.main.async { [weak self] in
            switch kind {
            case "pulse_generated":
                let title = (payload["title"] as? String) ?? "Flow"
                let count = (payload["track_count"] as? Int) ?? 0
                let dests = (payload["destinations"] as? [String]) ?? []
                let pushed = (payload["pushed"] as? Bool) ?? false
                self?.onPulseGenerated?(title, count, dests, pushed)
            case "hevy_curated":
                let count = (payload["count"] as? Int) ?? 0
                self?.onHevyCurated?(count)
            default:
                self?.onHostStatusChanged?()
            }
        }
    }
}
