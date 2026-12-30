import SwiftUI

/// Review-window switch: keep or drop the sonic bridge tracks in the playlist that will be pushed.
/// Off removes them; On places them again with your current Sonic Bridges settings.
struct StagedBridgesToggle: View {
    @ObservedObject var state: AppStateManager
    @State private var isBusy = false

    private var count: Int { state.pendingPlaylist?.tracks.filter { $0.isSonicBridge }.count ?? 0 }

    var body: some View {
        HStack(spacing: 6) {
            Toggle("Bridges", isOn: Binding(
                get: { count > 0 },
                set: { include in
                    isBusy = true
                    state.stagingService.setStagedBridges(include: include, slot: state.pendingPlaylist?.activeSlot) { isBusy = false }
                }
            ))
            .toggleStyle(.switch)
            .controlSize(.small)
            .lineLimit(1)
            .fixedSize()
            .disabled(isBusy)
            Text(count > 0 ? "\(count) in mix" : "none")
                .font(.cadenceSystem(size: 10))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .fixedSize()
        }
        .help("Include or exclude sonic bridge tracks in this staged playlist. Turning it on again places bridges with your current Sonic Bridges settings; if none are found it stays off.")
    }
}
