import SwiftUI
import AppKit

/// Security & Cloud Vault management view (Zero-Plaintext PBKDF2 + HMAC-SHA256 Encryption & Local macOS Keychain).
public struct SecuritySectionView: View {
    @ObservedObject var state: AppStateManager

    @State private var masterPassphrase: String = ""
    @State private var confirmPassphrase: String = ""
    @State private var unlockPassphrase: String = ""
    @State private var showPassphrase: Bool = false
    @State private var isCopied: Bool = false
    @State private var showResetConfirm: Bool = false
    @State private var showPurgeConfirm: Bool = false
    @State private var showSecretInspector: Bool = false
    @State private var errorMessage: String? = nil
    @State private var successMessage: String? = nil

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 20) {
                // Header
                HStack(spacing: 12) {
                    Image(systemName: "lock.shield.fill")
                        .font(.cadenceSystem(size: 28))
                        .foregroundColor(state.currentTheme.actionTint)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Zero-Plaintext Security, Vault & Backups")
                            .font(.title2)
                            .fontWeight(.bold)
                        Text("Local PBKDF2 + HMAC-SHA256 encrypted vault with macOS Keychain unlock, and rolling backups to your shared drive.")
                            .font(.subheadline)
                            .foregroundColor(.cadenceSecondaryText)
                    }
                    Spacer()
                    statusBadge
                    HelpSheetButton(state: state, topic: .security)
                }
                .padding(.bottom, 4)

                if let err = errorMessage {
                    HStack(spacing: 8) {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .foregroundColor(.red)
                        Text(err)
                            .font(.caption)
                            .foregroundColor(.red)
                        Spacer()
                    }
                    .padding(10)
                    .background(RoundedRectangle(cornerRadius: 8).fill(Color.red.opacity(0.12)))
                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.red.opacity(0.25), lineWidth: 1))
                }

                if let succ = successMessage {
                    HStack(spacing: 8) {
                        Image(systemName: "checkmark.circle.fill")
                            .foregroundColor(.green)
                        Text(succ)
                            .font(.caption)
                            .foregroundColor(.green)
                        Spacer()
                    }
                    .padding(10)
                    .background(RoundedRectangle(cornerRadius: 8).fill(Color.green.opacity(0.12)))
                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.green.opacity(0.25), lineWidth: 1))
                }

                Divider()

                switch state.vaultState {
                case "UNLOCKED":
                    unlockedView
                case "LOCKED":
                    lockedView
                default:
                    uninitializedView
                }

                Divider()

                BackupSectionCardView(state: state)

                Spacer(minLength: 24)
            }
            .padding(24)
        }
        .onAppear {
            state.refreshVaultStatus()
            state.refreshBackupStatus()
        }
        .sheet(isPresented: $showSecretInspector) {
            VaultSecretInspectorSheet(state: state, isPresented: $showSecretInspector)
        }
    }

    // MARK: - Status Badge
    private var statusBadge: some View {
        HStack(spacing: 6) {
            Circle()
                .fill(statusColor)
                .frame(width: 8, height: 8)
            Text(statusLabel)
                .font(.cadenceSystem(size: 11, weight: .bold))
                .foregroundColor(statusColor)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 5)
        .background(Capsule().fill(statusColor.opacity(0.12)))
    }

    private var statusColor: Color {
        switch state.vaultState {
        case "UNLOCKED": return .green
        case "LOCKED": return .orange
        default: return .secondary
        }
    }

    private var statusLabel: String {
        switch state.vaultState {
        case "UNLOCKED": return "VAULT UNLOCKED"
        case "LOCKED": return "VAULT LOCKED"
        default: return "NOT INITIALIZED"
        }
    }

    // MARK: - State: UNLOCKED
    private var unlockedView: some View {
        VStack(alignment: .leading, spacing: 16) {
            VStack(alignment: .leading, spacing: 6) {
                Text("VAULT STATUS: ACTIVE & SECURED")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)

                HStack(spacing: 10) {
                    Image(systemName: "checkmark.shield.fill")
                        .foregroundColor(.green)
                        .font(.title3)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Decrypted in RAM · Zero Plaintext on Disk")
                            .font(.headline)
                        Text(CadenceHostRoleStore.shared.isClientMode
                             ? "Host credentials stay strictly in the remote Host's process memory. Only your Mac Companion bearer token is stored in this Mac's Keychain."
                             : "Credentials are held strictly in process memory. Spotlight cannot index these keys. Master passphrase is saved in your local macOS Keychain.")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                    }
                }
                .padding(14)
                .background(RoundedRectangle(cornerRadius: 10).fill(Color.green.opacity(0.08)))
                .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color.green.opacity(0.25), lineWidth: 1))
            }

            VaultKeysCategorizedView(keys: state.vaultConfiguredKeys)

            VStack(alignment: .leading, spacing: 4) {
                Text("Vault Archive Location:")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Text(state.vaultPath)
                    .font(.cadenceSystem(size: 10, design: .monospaced))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
            }

            Divider()

            HStack(spacing: 12) {
                Button(action: { showSecretInspector = true }) {
                    HStack(spacing: 6) {
                        Image(systemName: "key.viewfinder")
                        Text("View Stored Secrets…")
                    }
                }
                .buttonStyle(.bordered)

                Button(action: { showPurgeConfirm = true }) {
                    HStack(spacing: 6) {
                        Image(systemName: "trash.fill")
                        Text("Purge Legacy Plaintext Files")
                    }
                }
                .buttonStyle(.bordered)
                .confirmationDialog("Purge Plaintext Credentials?", isPresented: $showPurgeConfirm) {
                    Button("Securely Shred Plaintext Files", role: .destructive) {
                        state.purgePlaintextCredentials { ok, msg in
                            if ok {
                                successMessage = msg
                            } else {
                                errorMessage = msg
                            }
                        }
                    }
                    Button("Cancel", role: .cancel) {}
                } message: {
                    Text("This will securely shred credentials.env and legacy .env files from Application Support and the repository so Spotlight and local backups cannot see them.")
                        .fixedSize(horizontal: false, vertical: true)
                }

                Button(action: { showResetConfirm = true }) {
                    HStack(spacing: 6) {
                        Image(systemName: "arrow.counterclockwise")
                        Text("Reset Vault...")
                    }
                }
                .buttonStyle(.bordered)
                .confirmationDialog("Reset Credential Vault?", isPresented: $showResetConfirm) {
                    Button("Reset Vault (Create Backup)", role: .destructive) {
                        state.resetVault { ok, msg in
                            if ok {
                                successMessage = msg
                            } else {
                                errorMessage = msg
                            }
                        }
                    }
                    Button("Cancel", role: .cancel) {}
                } message: {
                    let keysSummary = state.vaultConfiguredKeys.isEmpty ? "None" : state.vaultConfiguredKeys.joined(separator: ", ")
                    Text("This moves vault.enc to vault.enc.bak and clears your local Keychain. The following active stored keys will be removed: \(keysSummary). Your music database, history, and playlists will NOT be touched.")
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    // MARK: - State: LOCKED
    private var lockedView: some View {
        VStack(alignment: .leading, spacing: 16) {
            HStack(spacing: 10) {
                Image(systemName: "lock.fill")
                    .foregroundColor(.orange)
                    .font(.title3)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Existing Encrypted Vault Detected (`vault.enc`)")
                        .font(.headline)
                    Text("Enter your Master Passphrase once to unlock on this Mac. The key will be securely saved into your local macOS Keychain.")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
            .padding(14)
            .background(RoundedRectangle(cornerRadius: 10).fill(Color.orange.opacity(0.08)))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color.orange.opacity(0.25), lineWidth: 1))

            VStack(alignment: .leading, spacing: 6) {
                Text("Master Vault Passphrase:")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)

                HStack {
                    if showPassphrase {
                        TextField("Enter Master Passphrase", text: $unlockPassphrase)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                    } else {
                        SecureField("Enter Master Passphrase", text: $unlockPassphrase)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                    }
                    Button(action: { showPassphrase.toggle() }) {
                        Image(systemName: showPassphrase ? "eye.slash" : "eye")
                    }
                    .buttonStyle(.plain)
                }
            }

            HStack(spacing: 12) {
                Button(action: handleUnlock) {
                    HStack(spacing: 6) {
                        if state.isVaultBusy {
                            ProgressView().controlSize(.small)
                        } else {
                            Image(systemName: "key.fill")
                        }
                        Text("Unlock & Save to Keychain")
                    }
                }
                .buttonStyle(.borderedProminent)
                .tint(state.currentTheme.actionTint)
                .disabled(unlockPassphrase.trimmingCharacters(in: .whitespaces).isEmpty || state.isVaultBusy)

                Button(action: { showResetConfirm = true }) {
                    Text("Forgot Passphrase? Reset Vault")
                }
                .buttonStyle(.bordered)
                .confirmationDialog("Reset Credential Vault?", isPresented: $showResetConfirm) {
                    Button("Reset Vault (Create Backup)", role: .destructive) {
                        state.resetVault { ok, msg in
                            if ok {
                                successMessage = msg
                            } else {
                                errorMessage = msg
                            }
                        }
                    }
                    Button("Cancel", role: .cancel) {}
                } message: {
                    let keysSummary = state.vaultConfiguredKeys.isEmpty ? "None" : state.vaultConfiguredKeys.joined(separator: ", ")
                    Text("If you forgot your passphrase, resetting creates a backup (vault.enc.bak) and clears the local Keychain. The following stored keys will be removed: \(keysSummary). Your music library data is safe.")
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    // MARK: - State: UNINITIALIZED
    private var uninitializedView: some View {
        VStack(alignment: .leading, spacing: 18) {
            VStack(alignment: .leading, spacing: 6) {
                Text("Create Encrypted Local Vault:")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)

                Text("Consolidate all API keys and tokens into a single PBKDF2 + HMAC-SHA256 encrypted file (`vault.enc`) on your Mac. Unlocked automatically via local macOS Keychain without ever writing plaintext files.")
                    .font(.callout)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }

            // Password Manager Reminder Callout
            HStack(spacing: 10) {
                Image(systemName: "key.horizontal.fill")
                    .foregroundColor(.blue)
                    .font(.title3)
                VStack(alignment: .leading, spacing: 2) {
                    Text("Save this Master Passphrase in your Password Manager")
                        .font(.cadenceSystem(size: 12, weight: .bold))
                    Text("Add an entry in Apple Passwords, 1Password, or Bitwarden under 'Continuum Master Vault'. You will need this passphrase once whenever setting up a new Mac.")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer()
                if !masterPassphrase.isEmpty {
                    Button(action: {
                        NSPasteboard.general.clearContents()
                        NSPasteboard.general.setString(masterPassphrase, forType: .string)
                        isCopied = true
                        DispatchQueue.main.asyncAfter(deadline: .now() + 2) { isCopied = false }
                    }) {
                        Label(isCopied ? "Copied!" : "Copy", systemImage: isCopied ? "checkmark" : "doc.on.doc")
                    }
                    .controlSize(.small)
                }
            }
            .padding(14)
            .background(RoundedRectangle(cornerRadius: 10).fill(Color.blue.opacity(0.08)))
            .overlay(RoundedRectangle(cornerRadius: 10).stroke(Color.blue.opacity(0.25), lineWidth: 1))

            VStack(alignment: .leading, spacing: 8) {
                Text("Choose Master Passphrase:")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)

                HStack {
                    if showPassphrase {
                        TextField("Passphrase (min 8 characters)", text: $masterPassphrase)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                    } else {
                        SecureField("Passphrase (min 8 characters)", text: $masterPassphrase)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                    }
                    Button(action: { showPassphrase.toggle() }) {
                        Image(systemName: showPassphrase ? "eye.slash" : "eye")
                    }
                    .buttonStyle(.plain)
                }

                SecureField("Confirm Passphrase", text: $confirmPassphrase)
                    .textFieldStyle(NeutralRoundedTextFieldStyle())

                if !masterPassphrase.isEmpty || !confirmPassphrase.isEmpty {
                    if masterPassphrase.count < 8 {
                        let remaining = 8 - masterPassphrase.count
                        Text("\(remaining) more character\(remaining == 1 ? "" : "s") required")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                    } else if masterPassphrase != confirmPassphrase {
                        Text("Passphrases do not match")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }

            Button(action: handleCreateVault) {
                HStack(spacing: 6) {
                    if state.isVaultBusy {
                        ProgressView().controlSize(.small)
                    } else {
                        Image(systemName: "lock.shield.fill")
                    }
                    Text("Create Vault & Encrypt Current Keys")
                }
            }
            .buttonStyle(.borderedProminent)
            .tint(state.currentTheme.actionTint)
            .disabled(
                masterPassphrase.count < 8 ||
                masterPassphrase != confirmPassphrase ||
                state.isVaultBusy
            )
        }
    }

    private func handleUnlock() {
        errorMessage = nil
        successMessage = nil
        state.unlockVault(passphrase: unlockPassphrase) { ok, msg in
            if ok {
                successMessage = "Vault unlocked successfully!"
                unlockPassphrase = ""
            } else {
                errorMessage = msg
            }
        }
    }

    private func handleCreateVault() {
        guard masterPassphrase == confirmPassphrase else {
            errorMessage = "Passphrases do not match."
            return
        }
        guard masterPassphrase.count >= 8 else {
            errorMessage = "Passphrase must be at least 8 characters."
            return
        }
        errorMessage = nil
        successMessage = nil

        var keys: [String: String] = [:]
        let candidateKeys = [
            "PLEX_URL", "PLEX_TOKEN", "PLEX_SERVER_NAME", "PLEX_MUSIC_SECTION_ID", "PLEX_USE_HOSTED_WEB",
            "AUDIOMUSE_URL", "AUDIOMUSE_TOKEN",
            "GEMINI_API_KEY", "OPENAI_API_KEY", "HEVY_API_KEY",
            "USER_LOCATION", "AI_PROVIDER", "AI_MODEL"
        ]
        for k in candidateKeys {
            if let val = StorageManager.shared.getEnvValue(for: k), !val.isEmpty {
                keys[k] = val
            }
        }

        state.saveVaultCredentials(keys: keys, passphrase: masterPassphrase) { ok, msg in
            if ok {
                successMessage = "Cloud Vault initialized successfully! Keys encrypted with PBKDF2 + HMAC-SHA256."
                masterPassphrase = ""
                confirmPassphrase = ""
            } else {
                errorMessage = msg
            }
        }
    }
}
