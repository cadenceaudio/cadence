import AppKit
import SwiftUI

/// Passphrase-gated modal sheet for viewing and copying tokens/passwords stored in `vault.enc`.
/// Always re-verifies the master passphrase via stdin (never argv) and clears RAM on dismiss.
struct VaultSecretInspectorSheet: View {
    @ObservedObject var state: AppStateManager
    @Binding var isPresented: Bool

    @State private var passphrase: String = ""
    @State private var isUnlocking: Bool = false
    @State private var errorMessage: String = ""
    @State private var entries: [(key: String, value: String)] = []
    @State private var revealedKeys: Set<String> = []
    @State private var searchText: String = ""
    @State private var copiedKey: String? = nil

    private var filteredEntries: [(key: String, value: String)] {
        let q = searchText.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !q.isEmpty else { return entries }
        return entries.filter { $0.key.lowercased().contains(q) }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            HStack {
                Image(systemName: "key.viewfinder")
                    .font(.title2)
                    .foregroundColor(state.currentTheme.actionTint)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Inspect Vault Secrets")
                        .font(.title3)
                        .fontWeight(.bold)
                    Text(entries.isEmpty
                         ? "Re-enter your Vault master passphrase to view stored tokens and passwords."
                         : "Showing \(entries.count) decrypted entries in memory only. Cleared automatically when closed.")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                }
                Spacer()
            }

            if entries.isEmpty {
                passphrasePromptBody
            } else {
                secretsListBody
            }

            if !errorMessage.isEmpty {
                Text(errorMessage)
                    .font(.caption)
                    .foregroundColor(.red)
                    .fixedSize(horizontal: false, vertical: true)
            }

            HStack {
                if !entries.isEmpty {
                    Button(revealedKeys.count == entries.count ? "Hide All" : "Reveal All") {
                        if revealedKeys.count == entries.count {
                            revealedKeys.removeAll()
                        } else {
                            revealedKeys = Set(entries.map { $0.key })
                        }
                    }
                    .controlSize(.small)
                }
                Spacer()
                Button("Close") { closeAndWipe() }
                    .keyboardShortcut(.cancelAction)
            }
        }
        .padding(20)
        .frame(width: 560, height: entries.isEmpty ? 220 : 460)
        .onDisappear { wipeMemory() }
    }

    private var passphrasePromptBody: some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 10) {
            GridRow {
                Text("Master Passphrase:")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
                HStack(spacing: 8) {
                    SecureField("Enter vault master passphrase", text: $passphrase)
                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                        .onSubmit { unlockAndInspect() }
                    Button(isUnlocking ? "Verifying…" : "Unlock & View") {
                        unlockAndInspect()
                    }
                    .buttonStyle(.borderedProminent)
                    .disabled(isUnlocking || passphrase.isEmpty)
                }
            }
        }
    }

    private var secretsListBody: some View {
        VStack(alignment: .leading, spacing: 8) {
            TextField("Filter by key name (e.g. PLEX, OURA, GEMINI)…", text: $searchText)
                .textFieldStyle(NeutralRoundedTextFieldStyle())
                .controlSize(.small)

            ScrollView {
                LazyVStack(alignment: .leading, spacing: 6) {
                    ForEach(filteredEntries, id: \.key) { item in
                        secretRow(item.key, item.value)
                    }
                }
                .padding(.vertical, 2)
            }
        }
    }

    private func secretRow(_ key: String, _ value: String) -> some View {
        let isRevealed = revealedKeys.contains(key)
        return HStack(spacing: 8) {
            VStack(alignment: .leading, spacing: 2) {
                Text(key)
                    .font(.system(size: 11, weight: .semibold, design: .monospaced))
                    .lineLimit(1)
                Text(isRevealed ? value : String(repeating: "•", count: min(max(value.count, 8), 24)))
                    .font(.system(size: 11, design: .monospaced))
                    .foregroundColor(isRevealed ? .primary : .cadenceSecondaryText)
                    .textSelection(.enabled)
                    .lineLimit(2)
            }
            Spacer()
            Button(action: {
                if isRevealed { revealedKeys.remove(key) } else { revealedKeys.insert(key) }
            }) {
                Image(systemName: isRevealed ? "eye.slash" : "eye")
            }
            .buttonStyle(.bordered)
            .controlSize(.mini)
            .help(isRevealed ? "Hide value" : "Reveal value")

            Button(copiedKey == key ? "Copied" : "Copy") {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString(value, forType: .string)
                copiedKey = key
                DispatchQueue.main.asyncAfter(deadline: .now() + 1.8) {
                    if copiedKey == key { copiedKey = nil }
                }
            }
            .buttonStyle(.bordered)
            .controlSize(.mini)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 7)
        .background(state.currentTheme.insetFill)
        .cornerRadius(7)
    }

    private func unlockAndInspect() {
        let pw = passphrase
        guard !pw.isEmpty else { return }
        isUnlocking = true
        errorMessage = ""
        let repo = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: repo,
                arguments: ["cli_actions.py", "--vault-inspect"],
                timeout: 15.0,
                stdinData: Data((pw + "\n").utf8)
            )
            let obj = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isUnlocking = false
                if obj["success"] as? Bool == true, let map = obj["secrets"] as? [String: String] {
                    self.passphrase = ""
                    self.entries = map.keys.sorted().map { ($0, map[$0] ?? "") }
                } else {
                    self.errorMessage = (obj["error"] as? String) ?? "Could not decrypt vault."
                }
            }
        }
    }

    private func closeAndWipe() {
        wipeMemory()
        isPresented = false
    }

    private func wipeMemory() {
        passphrase = ""
        entries.removeAll()
        revealedKeys.removeAll()
        searchText = ""
        errorMessage = ""
    }
}
