import SwiftUI

/// Maintenance control for migrating existing server playlists to Navibeat-safe 2-level folder titles.
public struct PlaylistTitleNormalizationSection: View {
    @ObservedObject var state: AppStateManager
    @State private var isRunning: Bool = false
    @State private var statusMessage: String?
    @State private var changes: [(server: String, oldTitle: String, newTitle: String)] = []

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 12) {
                Image(systemName: "folder.badge.gearshape")
                    .foregroundColor(.indigo)
                    .font(.cadenceSystem(size: 14))
                VStack(alignment: .leading, spacing: 2) {
                    Text("Navibeat-Safe Playlist Names")
                        .font(.cadenceSystem(size: 12, weight: .semibold))
                    Text("Caps `-` folder splits at 2 levels (Fit categories) and converts extra leaf dashes/hyphens to `·` and `‑`.")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer()
                HStack(spacing: 6) {
                    Button("Preview") { runNormalization(dryRun: true) }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .disabled(isRunning)
                    Button("Normalize Existing") { runNormalization(dryRun: false) }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .disabled(isRunning)
                }
            }
            if let statusMessage {
                Text(statusMessage)
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if !changes.isEmpty {
                changesPreviewList
            }
        }
    }

    private var changesPreviewList: some View {
        VStack(alignment: .leading, spacing: 3) {
            ForEach(Array(changes.prefix(8).enumerated()), id: \.offset) { _, item in
                Text("\(item.server.capitalized): \(item.oldTitle) → \(item.newTitle)")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(2)
                    .help("\(item.oldTitle) → \(item.newTitle)")
            }
            if changes.count > 8 {
                Text("+ \(changes.count - 8) more")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
            }
        }
        .padding(.leading, 26)
    }

    private func runNormalization(dryRun: Bool) {
        var args = ["cli_actions.py", "--normalize-playlist-titles"]
        if dryRun { args.append("--dry-run") }
        let jobTitle = dryRun ? "Previewing Navibeat-safe playlist names" : "Normalizing existing playlist names"
        let started = BackgroundJobCenter.shared.run(
            id: "normalize-playlist-titles",
            title: jobTitle,
            tab: 5,
            repoPath: state.repoPath,
            arguments: args
        ) { [state] res in
            isRunning = false
            let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let ok = res.exitCode == 0 && root?["success"] as? Bool == true
            let rawChanges = (root?["changes"] as? [[String: Any]]) ?? []
            changes = rawChanges.map {
                (
                    server: ($0["server"] as? String) ?? "",
                    oldTitle: ($0["old_title"] as? String) ?? "",
                    newTitle: ($0["new_title"] as? String) ?? ""
                )
            }
            let collisions = ((root?["skipped_collisions"] as? [[String: Any]]) ?? []).count
            let suffix = collisions > 0 ? " (\(collisions) skipped due to existing target name)" : ""
            let msg: String
            if !ok {
                let errs = (root?["errors"] as? [[String: Any]]) ?? []
                msg = (errs.first?["error"] as? String) ?? (root?["error"] as? String) ?? "Normalization failed"
            } else if changes.isEmpty {
                msg = "All existing Continuum playlists already match Navibeat-safe naming\(suffix)."
            } else if dryRun {
                msg = "Preview: \(changes.count) playlist(s) would be renamed\(suffix)."
            } else {
                msg = "Renamed \(changes.count) playlist(s) in place\(suffix)."
                state.fetchActivePlaylists()
            }
            statusMessage = msg
            state.setStatus("Playlist Names: \(msg)", kind: ok ? .success : .error)
        }
        if started {
            isRunning = true
            statusMessage = dryRun ? "Checking existing playlists…" : "Renaming playlists…"
        }
    }
}
