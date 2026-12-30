import SwiftUI

/// Shown when nothing is staged for review.
struct StagedQueueEmptyView: View {
    @ObservedObject var state: AppStateManager

    var body: some View {
    VStack(spacing: 14) {
        Spacer()
        Image(systemName: "checkmark.seal.fill")
            .font(.cadenceSystem(size: 42))
            .foregroundColor(state.currentTheme.actionTint.opacity(0.8))

        Text("Suggestions Queue Up-To-Date")
            .font(.title3.bold())
            .foregroundColor(.primary)

        Text("No pending suggestions awaiting review or push. Staged playlists generated via the AI DJ or Flow will queue here for review before pushing to your music servers.")
            .font(.subheadline)
            .foregroundColor(.cadenceSecondaryText)
            .multilineTextAlignment(.center)
            .frame(maxWidth: 480)

        HStack(spacing: 12) {
            Button(action: {
                state.activeStudioTab = 0
            }) {
                HStack(spacing: 5) {
                    Image(systemName: "sparkles")
                    Text("Open AI DJ & Shootout")
                }
                .font(.cadenceSystem(size: 11, weight: .semibold))
            }
            .buttonStyle(.borderedProminent)
            .tint(state.currentTheme.actionTint)
            .controlSize(.regular)

            Button(action: {
                state.activeStudioTab = 1
            }) {
                HStack(spacing: 5) {
                    Image(systemName: "sun.max.fill")
                    Text("Go to Flow")
                }
                .font(.cadenceSystem(size: 11, weight: .semibold))
            }
            .buttonStyle(.bordered)
            .tint(state.currentTheme.buttonBorderTint)
            .controlSize(.regular)
        }
        .padding(.top, 8)

        Spacer()
    }
    .frame(maxWidth: .infinity, maxHeight: .infinity)
    .padding(24)
    .background(state.currentTheme.canvasSurface)
}
}
