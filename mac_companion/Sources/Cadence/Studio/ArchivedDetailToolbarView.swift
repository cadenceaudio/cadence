import SwiftUI

public struct ArchivedDetailToolbarView: View {
    let arch: ArchivedPlaylistItem
    @ObservedObject var state: AppStateManager
    var onDelete: () -> Void
    var onRepush: () -> Void
    @Binding var repushNoticeMessage: String?
    @Binding var showRepushNotice: Bool

    public init(
        arch: ArchivedPlaylistItem,
        state: AppStateManager,
        onDelete: @escaping () -> Void,
        onRepush: @escaping () -> Void,
        repushNoticeMessage: Binding<String?>,
        showRepushNotice: Binding<Bool>
    ) {
        self.arch = arch
        self.state = state
        self.onDelete = onDelete
        self.onRepush = onRepush
        self._repushNoticeMessage = repushNoticeMessage
        self._showRepushNotice = showRepushNotice
    }

    public var body: some View {
        HStack(spacing: 6) {
            Button(action: onDelete) {
                Image(systemName: "trash")
                    .font(.cadenceSystem(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .help("Delete this archived generation record")

            PlaylistExportMenuButton(
                state: state,
                controlSize: .small,
                isDisabled: false,
                defaultTitle: arch.title,
                archiveId: arch.archiveId,
                onExportNotice: { notice in
                    repushNoticeMessage = notice
                    showRepushNotice = true
                }
            )

            Button(action: onRepush) {
                HStack(spacing: 5) {
                    if state.isRepushingArchive {
                        ProgressView().controlSize(.mini)
                        Text("Re-pushing...")
                    } else {
                        Image(systemName: "arrow.up.circle.fill")
                        Text("Re-push to Server")
                    }
                }
                .font(.cadenceSystem(size: 10, weight: .semibold))
            }
            .buttonStyle(.borderedProminent)
            .tint(state.currentTheme.actionTint)
            .controlSize(.small)
            .disabled(state.isRepushingArchive)
            .help("Re-publish this archived playlist back to your connected music servers.")
        }
    }
}
