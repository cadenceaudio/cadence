import SwiftUI

/// Playlists "set aside" while something else is staged. Automatic runs never publish or change these.
final class StagedQueueService: ObservableObject {
    static let shared = StagedQueueService()

    struct Item: Identifiable {
        let id: String, title: String, origin: String, tracks: Int, minutes: Int
    }

    @Published var items: [Item] = []
    private let queue = DispatchQueue(label: "cadence.stagedqueue", qos: .userInitiated)

    private func cli(_ args: [String], _ done: @escaping ([String: Any]) -> Void) {
        let repo = RepoLocator.shared.repoPath
        queue.async {
            let res = AppStateManager.runPythonSync(repoPath: repo, arguments: ["cli_actions.py"] + args)
            let line = res.output.split(separator: "\n").last(where: { $0.hasPrefix("{") }).map(String.init) ?? ""
            let obj = (try? JSONSerialization.jsonObject(with: Data(line.utf8))) as? [String: Any] ?? ["success": false]
            DispatchQueue.main.async { done(obj) }
        }
    }

    func refresh() {
        cli(["--queue-list"]) { [weak self] r in
            self?.items = (r["queue"] as? [[String: Any]] ?? []).map {
                Item(id: $0["id"] as? String ?? "", title: $0["title"] as? String ?? "Untitled",
                     origin: $0["origin"] as? String ?? "", tracks: $0["track_count"] as? Int ?? 0,
                     minutes: Int($0["duration_minutes"] as? Double ?? 0))
            }
        }
    }

    func act(_ args: [String], state: AppStateManager) {
        cli(args) { [weak self] _ in
            self?.refresh()
            state.fetchPendingPlaylist()
        }
    }
}

struct StagedQueueSection: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject var queue = StagedQueueService.shared

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("SET ASIDE (\(queue.items.count))")
                    .font(.cadenceSystem(size: 9.5, weight: .bold)).foregroundColor(.cadenceSecondaryText)
                Spacer()
                if state.pendingPlaylist != nil {
                    Button("Set Aside Current") { queue.act(["--queue-park"], state: state) }
                        .controlSize(.small)
                        .help("Move the staged playlist out of the way. Automatic runs never publish it.")
                }
            }
            if queue.items.isEmpty {
                Text("Nothing set aside. Automatic runs also set a staged playlist aside while they publish, then put it back.")
                    .font(.caption).foregroundColor(.cadenceSecondaryText)
            }
            ForEach(queue.items) { item in
                HStack {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(item.title).fontWeight(.semibold).lineLimit(1)
                        Text("\(item.tracks) tracks · \(item.minutes) min").font(.caption).foregroundColor(.cadenceSecondaryText)
                    }
                    Spacer()
                    Button("Make Active") { queue.act(["--queue-activate", item.id], state: state) }.controlSize(.small)
                    Button("Discard", role: .destructive) { queue.act(["--queue-discard", item.id], state: state) }.controlSize(.small)
                }
                .padding(10).themeCard(theme: state.currentTheme, cornerRadius: 8)
            }
        }
        .padding(.top, 6)
        .onAppear { queue.refresh() }
        .onChange(of: state.pendingPlaylist?.title) { _ in queue.refresh() }
    }
}
