import SwiftUI

/// Orange "unsaved changes" card shared by Smart Setup and the provider drafts. Matches the
/// Equilibrium settings warning so the two apps read the same.
struct UnsavedChangesBanner: View {
    @ObservedObject var state: AppStateManager
    let title: String
    let message: String
    var saveTitle: String = "Save All Settings"
    var revertHelp: String = "Discard all unsaved edits"
    var saveHelp: String = "Save the changes"
    let onRevert: () -> Void
    let onSave: () -> Void

    var body: some View {
        HStack(spacing: 10) {
            Image(systemName: "exclamationmark.circle.fill")
                .foregroundColor(.orange)
                .font(.cadenceSystem(size: 15))

            VStack(alignment: .leading, spacing: 1) {
                Text(title)
                    .font(.cadenceSystem(size: 11.5, weight: .bold))
                    .foregroundColor(.orange)
                Text(message)
                    .font(.cadenceSystem(size: 10))
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Spacer(minLength: 8)

            Button(action: {
                withAnimation(.easeInOut(duration: 0.15)) { onRevert() }
            }) {
                Text("Revert Changes").lineLimit(1)
            }
            .buttonStyle(.bordered)
            .tint(state.currentTheme.buttonBorderTint)
            .controlSize(.small)
            .fixedSize()
            .help(revertHelp)

            Button(action: {
                withAnimation(.easeInOut(duration: 0.15)) { onSave() }
            }) {
                HStack(spacing: 4) {
                    Image(systemName: "checkmark.circle.fill")
                    Text(saveTitle).lineLimit(1)
                }
                .font(.cadenceSystem(size: 11, weight: .semibold))
            }
            .buttonStyle(.borderedProminent)
            .tint(.orange)
            .controlSize(.small)
            .fixedSize()
            .help(saveHelp)
        }
        .padding(12)
        .background(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .fill(Color.orange.opacity(0.10))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 8, style: .continuous)
                .strokeBorder(Color.orange.opacity(0.30), lineWidth: 1)
        )
    }
}
