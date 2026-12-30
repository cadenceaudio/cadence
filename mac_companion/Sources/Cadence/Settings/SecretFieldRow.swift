import SwiftUI

/// Masked secret field. Secrets are never loaded into the UI: when one is stored the field is
/// empty with a "Saved ••••" placeholder. Typing a value replaces it on Save; an untouched field
/// writes nothing. The only way to delete a stored secret is the explicit Clear button.
struct SecretFieldRow: View {
    let key: String
    let placeholder: String
    @Binding var text: String

    @State private var isStored: Bool = false
    @State private var confirmClear: Bool = false
    @State private var clearError: String?

    private var showsSavedState: Bool { isStored && text.isEmpty }

    var body: some View {
        HStack(spacing: 8) {
            RevealableSecureField(
                placeholder: showsSavedState ? "Saved \u{2022}\u{2022}\u{2022}\u{2022}  Type to Replace" : placeholder,
                text: $text
            )
            if showsSavedState {
                Button("Clear\u{2026}", role: .destructive) { confirmClear = true }
                    .controlSize(.small)
                    .fixedSize()
                    .help("Remove the saved value from the encrypted vault")
            }
        }
        .onAppear(perform: syncStoredState)
        .onReceive(NotificationCenter.default.publisher(for: .cadenceVaultSnapshotDidChange)) { _ in syncStoredState() }
        .confirmationDialog("Remove the saved value?", isPresented: $confirmClear, titleVisibility: .visible) {
            Button("Clear Saved Value", role: .destructive) {
                StorageManager.shared.clearSecret(key) { errors in
                    clearError = errors[key]
                    syncStoredState()
                }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text("This deletes the stored secret for \(key). You will need to enter it again to use this integration.")
        }
        .help(clearError ?? "")
    }

    private func syncStoredState() {
        isStored = StorageManager.shared.isSecretStored(key)
    }
}
