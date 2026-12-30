import Foundation

/// Long-running pipeline jobs (Crate Digger, graph sync, Picks sends) that must outlive the view that
/// started them: switching Studio tabs destroys that view and its `@State`, so a result written there is lost.
/// The center tracks what's running for the global progress strip; each job's owner keeps its results in a
/// long-lived model (e.g. `CrateDiggerSession`) and receives them via `completion`.
public final class BackgroundJobCenter: ObservableObject {
    public static let shared = BackgroundJobCenter()

    public struct ProviderProgress: Identifiable, Equatable, Decodable {
        public let id: String
        public let label: String
        public let status: String
        public let processed: Int
        public let total: Int
        public let edges: Int
    }

    public struct JobProgress: Equatable, Decodable {
        public let active: Bool
        public let phase: String
        public let provider: String
        public let providerLabel: String
        public let currentItem: String
        public let processed: Int
        public let total: Int
        public let progressPct: Double
        public let edgesHarvested: Int
        public let albumsUpdated: Int
        public let providers: [ProviderProgress]
        public let message: String
        public let updatedAt: Int

        enum CodingKeys: String, CodingKey {
            case active, phase, provider, processed, total, providers, message
            case providerLabel = "provider_label"
            case currentItem = "current_item"
            case progressPct = "progress_pct"
            case edgesHarvested = "edges_harvested"
            case albumsUpdated = "albums_updated"
            case updatedAt = "updated_at"
        }

        public var compactSummary: String {
            let base = phase.isEmpty ? providerLabel : phase
            guard !base.isEmpty else { return "" }
            var parts = [base]
            if total > 0 {
                parts.append("\(Self.fmt(processed))/\(Self.fmt(total))")
            }
            if progressPct >= 1 {
                parts.append("(\(Int(progressPct.rounded()))%)")
            }
            return parts.joined(separator: " ")
        }

        public var tooltipSummary: String {
            var lines: [String] = []
            if !compactSummary.isEmpty { lines.append(compactSummary) }
            if !currentItem.isEmpty { lines.append("Current: \(currentItem)") }
            var stats = "\(Self.fmt(edgesHarvested)) edges"
            if albumsUpdated > 0 { stats += " · \(Self.fmt(albumsUpdated)) albums" }
            lines.append(stats)
            for p in providers {
                let mark = p.status == "done" ? "✓" : (p.status == "running" ? "⟳" : (p.status == "error" ? "!" : "○"))
                let detail = p.status == "running" && p.total > 0
                    ? "\(Self.fmt(p.processed))/\(Self.fmt(p.total))"
                    : (p.edges > 0 ? "\(Self.fmt(p.edges)) links" : p.status)
                lines.append("\(mark) \(p.label): \(detail)")
            }
            lines.append("Click to open tab.")
            return lines.joined(separator: "\n")
        }

        private static func fmt(_ n: Int) -> String {
            n.formatted(.number.grouping(.automatic))
        }
    }

    public struct Job: Identifiable, Equatable {
        public let id: String      // stable kind, e.g. "crate-digger"
        public let title: String   // shown in the strip, e.g. "Crate Digger: digging (Trip-Hop)"
        public let tab: Int?       // Studio tab to jump to from the strip
        public let startedAt: Date
        public let progressFile: String?
        public var progress: JobProgress?
    }

    @Published public private(set) var running: [Job] = []
    @Published public internal(set) var activeHostActivity: HostLLMActivity? = nil

    private let pollQueue = DispatchQueue(label: "com.cadence.job-progress", qos: .utility)
    private var pollTimer: DispatchSourceTimer?
    let hostActivityQueue = DispatchQueue(label: "com.cadence.host-llm-activity", qos: .utility)
    var hostActivityTimer: DispatchSourceTimer?

    public func isRunning(_ id: String) -> Bool { running.contains { $0.id == id } }

    /// Runs `arguments` through `cli_actions.py` off the main thread and calls `completion` on the main thread.
    /// Returns false (and does nothing) when a job with the same id is already running. Call from the main thread.
    @discardableResult
    public func run(id: String, title: String, tab: Int?, repoPath: String, arguments: [String],
                    timeout: TimeInterval = 300, progressFile: String? = nil,
                    completion: @escaping ((output: String, data: Data, exitCode: Int32)) -> Void) -> Bool {
        guard !isRunning(id) else { return false }
        running.append(Job(id: id, title: title, tab: tab, startedAt: Date(), progressFile: progressFile, progress: nil))
        ensurePollingState()
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: repoPath, arguments: arguments, timeout: timeout)
            DispatchQueue.main.async {
                self.running.removeAll { $0.id == id }
                self.ensurePollingState()
                completion(res)
            }
        }
        return true
    }

    private func ensurePollingState() {
        let hasWatched = running.contains { $0.progressFile != nil }
        if hasWatched && pollTimer == nil {
            let timer = DispatchSource.makeTimerSource(queue: pollQueue)
            timer.schedule(deadline: .now() + 0.4, repeating: 0.75)
            timer.setEventHandler { [weak self] in self?.pollTick() }
            timer.resume()
            pollTimer = timer
        } else if !hasWatched, let timer = pollTimer {
            timer.cancel()
            pollTimer = nil
        }
    }

    private func pollTick() {
        DispatchQueue.main.async {
            let targets: [(id: String, path: String, minTime: Int)] = self.running.compactMap { job in
                guard let file = job.progressFile else { return nil }
                return (job.id, file, Int(job.startedAt.timeIntervalSince1970) - 2)
            }
            guard !targets.isEmpty else { return }
            let baseDir = StorageManager.shared.appSupportDir
            self.pollQueue.async {
                var updates: [String: JobProgress] = [:]
                let isRemote = CadenceHostRoleStore.shared.isClientMode
                for item in targets {
                    let rawData: Data?
                    if isRemote {
                        let kind = item.path.contains("generation") ? "generation" : (item.path.contains("benchmark") ? "benchmark" : "graph_sync")
                        rawData = RemoteTransportClient.shared.fetchRemoteProgress(kind: kind)
                    } else {
                        let url = baseDir.appendingPathComponent(item.path)
                        rawData = try? Data(contentsOf: url)
                    }
                    guard let data = rawData,
                          let decoded = try? JSONDecoder().decode(JobProgress.self, from: data),
                          decoded.active else { continue }
                    // Local files check updatedAt against job.startedAt; remote hosts may have clock skew.
                    if !isRemote && decoded.updatedAt < item.minTime { continue }
                    updates[item.id] = decoded
                }
                guard !updates.isEmpty else { return }
                DispatchQueue.main.async {
                    for idx in self.running.indices {
                        let id = self.running[idx].id
                        if let next = updates[id], self.running[idx].progress != next {
                            self.running[idx].progress = next
                        }
                    }
                }
            }
        }
    }
}
