import SwiftUI

/// Retention and scope controls for `iCloud Drive/Cadence/Playlists/` shown inside `PlaylistySyncSettingsCard`.
public struct ICloudPlaylistRetentionSection: View {
    @ObservedObject var state: AppStateManager

    @State private var isPruning = false
    @State private var showPruneConfirm = false
    @State private var pruneStatusMessage: String? = nil

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        Group {
            GridRow {
                Text("Auto-Export Scope:")
                    .font(.cadenceSystem(size: 11, weight: .medium))

                VStack(alignment: .leading, spacing: 3) {
                    Picker("", selection: Binding(
                        get: { state.icloudPlaylistRetention.scope },
                        set: { state.setICloudPlaylistRetention(scope: $0) }
                    )) {
                        Text("All Published Mixes").tag("all")
                        Text("Flow & AI DJ").tag("daily_and_ai")
                        Text("Daily Continuous & Shifts Only").tag("continuous_only")
                    }
                    .pickerStyle(.menu)
                    .labelsHidden()

                    Text("Auto-export writes `.plif` & `.m3u8` to `Playlists/latest/` only (skipping placeholder titles). Manual sends still queue to `inbox/`.")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }

            GridRow {
                Text("iCloud Retention:")
                    .font(.cadenceSystem(size: 11, weight: .medium))

                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 8) {
                        Picker("Keep:", selection: Binding(
                            get: { state.icloudPlaylistRetention.maxCount },
                            set: { state.setICloudPlaylistRetention(maxCount: $0) }
                        )) {
                            Text("Keep 5").tag(5)
                            Text("Keep 10").tag(10)
                            Text("Keep 15").tag(15)
                            Text("Keep 25").tag(25)
                            Text("Keep 50").tag(50)
                            Text("Unlimited").tag(0)
                        }
                        .pickerStyle(.menu)
                        .labelsHidden()

                        Picker("Max Age:", selection: Binding(
                            get: { state.icloudPlaylistRetention.maxAgeDays },
                            set: { state.setICloudPlaylistRetention(maxAgeDays: $0) }
                        )) {
                            Text("7 days").tag(7)
                            Text("14 days").tag(14)
                            Text("30 days").tag(30)
                            Text("Never expire").tag(0)
                        }
                        .pickerStyle(.menu)
                        .labelsHidden()

                        Button(action: { showPruneConfirm = true }) {
                            if isPruning {
                                ProgressView().controlSize(.mini)
                            } else {
                                Text("Prune Now…")
                            }
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .disabled(isPruning)
                    }

                    Text(retentionSummaryText)
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)

                    if let msg = pruneStatusMessage {
                        Text(msg)
                            .font(.caption2)
                            .foregroundColor(.secondary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
        .alert("Prune iCloud Playlists?", isPresented: $showPruneConfirm) {
            Button("Cancel", role: .cancel) {}
            Button("Prune", role: .destructive) { runPrune() }
        } message: {
            Text("Delete playlist files in iCloud Drive/Cadence/Playlists (latest, inbox, processed) exceeding your keep limit or max age? Signed Shortcuts are not touched.")
        }
    }

    private var retentionSummaryText: String {
        let cfg = state.icloudPlaylistRetention
        let pWord = cfg.playlistCount == 1 ? "playlist" : "playlists"
        let fWord = cfg.fileCount == 1 ? "file" : "files"
        return "Currently \(cfg.playlistCount) \(pWord) (\(cfg.fileCount) \(fWord)) in iCloud Drive. Auto-pruned on each export."
    }

    private func runPrune() {
        isPruning = true
        pruneStatusMessage = nil
        state.pruneICloudPlaylistsNow { _, message in
            isPruning = false
            pruneStatusMessage = message
        }
    }
}
