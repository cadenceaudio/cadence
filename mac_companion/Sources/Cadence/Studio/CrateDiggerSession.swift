import Foundation
import Combine

/// Crate Digger results and jobs, kept outside `CrateDiggerStudioTab` so a discovery or graph sync started
/// there keeps running and lands its results even if the user switches Studio tabs mid-run.
public final class CrateDiggerSession: ObservableObject {
    public static let shared = CrateDiggerSession()
    static let discoverJob = "crate-digger"
    static let graphJob = "crate-digger-graph"
    static let studioTab = 3

    @Published public var unownedArtists: [UnownedArtistDiscovery] = []
    @Published public var dormantArtists: [DormantArtistRevisit] = []
    @Published public var connectedServices: [ConnectedServiceItem] = []
    @Published public var curationOverview: String = ""
    @Published public var graphSyncSummary: String = ""

    private let jobs = BackgroundJobCenter.shared
    private var forward: AnyCancellable?

    private init() {
        forward = jobs.objectWillChange.sink { [weak self] _ in self?.objectWillChange.send() }
    }

    public var isDiscovering: Bool { jobs.isRunning(Self.discoverJob) }
    public var isHarvestingGraph: Bool { jobs.isRunning(Self.graphJob) }
    public var graphSyncProgress: BackgroundJobCenter.JobProgress? {
        jobs.running.first { $0.id == Self.graphJob }?.progress
    }
    public var graphSyncStartedAt: Date? {
        jobs.running.first { $0.id == Self.graphJob }?.startedAt
    }

    /// Runs `--discover-artists` in the background; `styleLens` only labels the progress strip.
    public func runDiscover(state: AppStateManager, arguments: [String], styleLens: String) {
        let title = styleLens == "All" ? "Crate Digger: digging" : "Crate Digger: digging (\(styleLens))"
        let started = jobs.run(id: Self.discoverJob, title: title, tab: Self.studioTab,
                               repoPath: state.repoPath, arguments: arguments) { [weak self, weak state] res in
            guard let self, let state else { return }
            self.finishDiscover(res, state: state)
        }
        if started { state.setStatus("\(title)… you can keep using the app.", kind: .inProgress) }
    }

    private func finishDiscover(_ res: (output: String, data: Data, exitCode: Int32), state: AppStateManager) {
        guard res.exitCode == 0 else {
            state.setStatus("Crate Digger timed out or could not run; the results shown are unchanged.", kind: .error)
            return
        }
        guard let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any] else {
            state.setStatus("Crate Digger returned an unreadable response; the results shown are unchanged.", kind: .error)
            return
        }
        guard root["success"] as? Bool == true else {
            state.setStatus("Crate Digger: \((root["error"] as? String) ?? "Discovery failed")", kind: .error)
            return
        }
        apply(root)
        state.setStatus("Crate Digger found \(unownedArtists.count) new and \(dormantArtists.count) dormant artists.", kind: .success)
    }

    /// Loads the last saved session once (cheap; skipped when results are already in memory or a run is going).
    public func loadLastDiscoveries(repoPath: String) {
        guard unownedArtists.isEmpty, dormantArtists.isEmpty, !isDiscovering else { return }
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: repoPath, arguments: ["cli_actions.py", "--last-discoveries"])
            guard res.exitCode == 0,
                  let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any],
                  root["success"] as? Bool == true else { return }
            DispatchQueue.main.async {
                guard self.unownedArtists.isEmpty, self.dormantArtists.isEmpty else { return }
                self.apply(root)
            }
        }
    }

    public func runHarvestGraph(state: AppStateManager) {
        graphSyncSummary = ""
        jobs.run(id: Self.graphJob, title: "Crate Digger: syncing similar graph", tab: Self.studioTab,
                 repoPath: state.repoPath, arguments: ["cli_actions.py", "--sync-artist-graph"],
                 progressFile: "state/graph_sync_progress.json") { [weak self] res in
            guard let self, res.exitCode == 0,
                  let obj = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any] else {
                self?.graphSyncSummary = "Similar graph sync failed or timed out."
                return
            }
            let edges = obj["similarity_edges_harvested"] as? Int ?? 0
            let albs = obj["albums_updated"] as? Int ?? 0
            if let msg = obj["message"] as? String, !msg.isEmpty {
                self.graphSyncSummary = "✓ \(msg)"
            } else {
                self.graphSyncSummary = "✓ Harvested \(edges) similar artist links and updated \(albs) albums with critic ratings!"
            }
        }
    }

    private func apply(_ root: [String: Any]) {
        curationOverview = root["curation_overview"] as? String ?? ""
        unownedArtists = decode([UnownedArtistDiscovery].self, root["unowned_artists"]) ?? []
        dormantArtists = decode([DormantArtistRevisit].self, root["dormant_library_revisits"]) ?? []
        if let services = decode([ConnectedServiceItem].self, root["connected_services"]) {
            connectedServices = services
        }
    }

    private func decode<T: Decodable>(_ type: T.Type, _ raw: Any?) -> T? {
        guard let raw, let data = try? JSONSerialization.data(withJSONObject: raw) else { return nil }
        return try? JSONDecoder().decode(type, from: data)
    }
}
