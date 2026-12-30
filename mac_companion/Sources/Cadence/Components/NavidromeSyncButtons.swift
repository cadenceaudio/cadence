import SwiftUI

/// Incremental Sync / Full Re-Sync for the Navidrome library (same controls as the Plex card).
/// Syncs Navidrome into its own cache, so it works whichever server is the main one.
struct NavidromeSyncButtons: View {
    @ObservedObject var state: AppStateManager

    var body: some View {
        HStack(spacing: 8) {
            Button(action: { state.syncNavidromeLibrary(forceFull: false) }) {
                HStack(spacing: 4) {
                    if state.isSyncing {
                        ProgressView().controlSize(.mini)
                    } else {
                        Image(systemName: "bolt.fill")
                    }
                    Text("Incremental Sync")
                }
            }
            .buttonStyle(.borderedProminent)
            .tint(state.currentTheme.actionTint)
            .controlSize(.small)
            .disabled(state.isSyncing)
            .help("Fetch only songs added or changed since the last Navidrome sync")

            Button(action: { state.syncNavidromeLibrary(forceFull: true) }) {
                HStack(spacing: 4) {
                    Image(systemName: "arrow.triangle.2.circlepath")
                    Text("Full Re-Sync")
                }
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(state.isSyncing)
            .help("Re-read the whole Navidrome library, ignoring the last sync point")
        }
        .fixedSize()
    }
}
