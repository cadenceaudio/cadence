import SwiftUI

/// One paired web device: name, last seen, an Edit switch, and Revoke.
struct PairedDeviceRow: View {
    let device: WebRemoteService.PairedDevice
    let onToggleEdit: (Bool) -> Void
    let onRevoke: () -> Void

    var body: some View {
        HStack(spacing: 8) {
            Text(device.name).fontWeight(.semibold).lineLimit(1).fixedSize()
            Text("last seen \(device.lastSeen, style: .relative) ago")
                .font(.caption).foregroundColor(.cadenceSecondaryText).lineLimit(1)
            Spacer()
            Toggle("Edit", isOn: Binding(get: { device.canEdit }, set: onToggleEdit))
                .toggleStyle(.switch)
                .controlSize(.mini)
                .fixedSize()
                .help("Let this device change settings, delete playlists, and edit the queue. Read-only devices can still browse, generate, and sync.")
            DestructiveActionButton(
                title: "Revoke",
                icon: nil,
                confirmationTitle: "Revoke Device '\(device.name)'?",
                confirmationMessage: "This device will be immediately signed out and must re-pair to connect.",
                confirmButtonTitle: "Revoke",
                style: .bordered,
                controlSize: .small,
                action: onRevoke
            )
        }
        .font(.caption)
    }
}
