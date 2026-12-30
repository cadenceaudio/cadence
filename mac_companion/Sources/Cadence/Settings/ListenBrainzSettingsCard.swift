import SwiftUI

/// Form values and last test status for Primary Server Override and Backup Mirror (Koito / Self-Hosted).
public struct ListenBrainzMirrorDraft: Equatable {
    public var serverUrl = ""
    public var backupUrl = ""
    public var backupUsername = ""
    public var backupToken = ""
    public var isTestingBackup = false
    public var backupTestMessage = ""
    public var backupTestSuccess: Bool? = nil

    public init() {}
}

/// ListenBrainz connection card extracted from SonicCrowdGraphsSettingsView.
/// Uses a single Grid so labels, controls, and help text align on shared left edges.
struct ListenBrainzSettingsCard: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var webAlerts = WebAlertsService.shared

    @Binding var enableListenBrainz: Bool
    @Binding var username: String
    @Binding var userToken: String
    @Binding var isTesting: Bool
    @Binding var testMessage: String
    @Binding var testSuccess: Bool?
    @Binding var mirror: ListenBrainzMirrorDraft
    let onTestPrimary: () -> Void
    let onTestBackup: () -> Void

    @State private var isBackupExpanded = false
    @State private var showProvenancePopover = false
    @State private var useCustomPrimary = false

    private let labelWidth: CGFloat = 140

    var body: some View {
        SettingsBubbleCard(
            title: "ListenBrainz (Open Crowd Graph & MBIDs)",
            subtitle: "Zero-OAuth open scrobble ingestion, collaborative recommendations, and deterministic MusicBrainz IDs.",
            icon: "brain.head.profile",
            accentColor: .orange,
            actions: { headerActions }
        ) {
            if enableListenBrainz {
                enabledContent
            } else {
                collapsedRow
            }
        }
        .onAppear {
            useCustomPrimary = !mirror.serverUrl.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            if !mirror.backupUrl.isEmpty || !mirror.backupUsername.isEmpty || !mirror.backupToken.isEmpty {
                isBackupExpanded = true
            }
        }
        .onChange(of: mirror.serverUrl) { newVal in
            if !newVal.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                useCustomPrimary = true
            }
        }
    }

    @ViewBuilder
    private var headerActions: some View {
        if enableListenBrainz, let prov = webAlerts.listenbrainzProvenance, prov.fallbackActive {
            Button(action: { showProvenancePopover.toggle() }) {
                HStack(spacing: 4) {
                    Image(systemName: "arrow.triangle.branch")
                        .font(.caption2)
                    Text(prov.providerSource == "koito_backup" ? "Using Koito Backup" : "Using Backup Mirror")
                        .font(.caption2.weight(.semibold))
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(Color.orange.opacity(0.18))
                .foregroundColor(.orange)
                .clipShape(Capsule())
            }
            .buttonStyle(.plain)
            .help("Click to see why Primary ListenBrainz was bypassed")
            .popover(isPresented: $showProvenancePopover, arrowEdge: .bottom) {
                provenancePopover(prov)
            }
        }
    }

    private func provenancePopover(_ prov: WebAlertsService.ListenBrainzProvenance) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            Label("Backup Mirror Active", systemImage: "arrow.triangle.branch")
                .font(.caption.weight(.bold))
                .foregroundColor(.orange)
            Text(prov.fallbackMessage.isEmpty ? "Primary ListenBrainz was bypassed automatically." : prov.fallbackMessage)
                .font(.caption2)
                .foregroundColor(.primary)
                .fixedSize(horizontal: false, vertical: true)
            if !prov.activeUrl.isEmpty {
                Text("Active endpoint: \(prov.activeUrl)")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(12)
        .frame(width: 280, alignment: .leading)
        .background(state.currentTheme.cardSurface)
    }

    private var collapsedRow: some View {
        HStack(spacing: 8) {
            Image(systemName: "pause.circle.fill")
                .foregroundColor(.cadenceSecondaryText)
            Text("ListenBrainz is paused.")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
            Spacer()
            Button("Enable ListenBrainz") { enableListenBrainz = true }
                .buttonStyle(.bordered)
                .tint(state.currentTheme.buttonBorderTint)
                .controlSize(.small)
        }
    }

    private var enabledContent: some View {
        VStack(alignment: .leading, spacing: 12) {
            primaryGrid
            statusFeedback(isBusy: isTesting, success: testSuccess, message: testMessage)
            if let lbHealth = webAlerts.scrobbleHealth["listenbrainz"], lbHealth.stale {
                ScrobbleHealthBannerView(health: lbHealth, isRechecking: isTesting, onRecheck: onTestPrimary)
            }
            Divider().opacity(0.25)
            backupDisclosure
            if let lbSummary = state.providerSummary(for: "listenbrainz") {
                ProviderDataHighlightCard(summary: lbSummary, accentColor: .orange)
            }
        }
    }

    private var primaryModeBinding: Binding<Bool> {
        Binding(
            get: { useCustomPrimary },
            set: { isCustom in
                useCustomPrimary = isCustom
                if !isCustom { mirror.serverUrl = "" }
            }
        )
    }

    private var primaryGrid: some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 8) {
            gridRow("Primary Mode:", help: useCustomPrimary ? "Use Koito or a self-hosted ListenBrainz server as your primary source (works without listenbrainz.org)." : "Connect to official api.listenbrainz.org/1/ for crowd graphs, MBIDs, and personal listens.") {
                HStack(spacing: 8) {
                    Picker("", selection: primaryModeBinding) {
                        Text("Official ListenBrainz").tag(false)
                        Text("Custom / Koito").tag(true)
                    }
                    .pickerStyle(.segmented)
                    .labelsHidden()
                    Button("Test Connection", action: onTestPrimary)
                        .buttonStyle(.bordered)
                        .tint(state.currentTheme.buttonBorderTint)
                        .disabled(isTesting)
                        .fixedSize()
                }
            }
            if useCustomPrimary {
                gridRow("Primary Server URL:", help: "Enter a Koito URL (e.g. http://koito.test:4110) or custom ListenBrainz v1 base URL.") {
                    TextField("http://koito.test:4110", text: $mirror.serverUrl)
                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                }
            }
            gridRow(useCustomPrimary ? "Username (Optional):" : "Username:", help: useCustomPrimary ? "Required for ListenBrainz-compatible mirrors; optional for Koito." : "Tier 1 Public Read requires only your username (no token needed).") {
                TextField(useCustomPrimary ? "Optional for Koito (required for LB mirrors)" : "Your ListenBrainz username (Tier 1 Public Read)", text: $username)
                    .textFieldStyle(NeutralRoundedTextFieldStyle())
            }
            gridRow("User Token (Optional):", help: useCustomPrimary ? "Koito API key or mirror user token for authenticated validation." : "Unlocks explicit Loved/Hated feedback syncing and higher rate limits.") {
                SecretFieldRow(key: "LISTENBRAINZ_USER_TOKEN", placeholder: useCustomPrimary ? "Koito API key or mirror user token" : "User Token from listenbrainz.org/settings", text: $userToken)
            }
        }
    }

    private var backupDisclosure: some View {
        DisclosureGroup(isExpanded: $isBackupExpanded) {
            VStack(alignment: .leading, spacing: 10) {
                Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 8) {
                    gridRow("Backup Server URL:", help: "Supports Koito (/apis/web/v1) and ListenBrainz-compatible mirrors. Activates automatically if Primary errors or goes stale.") {
                        HStack(spacing: 8) {
                            TextField("http://koito.test:4110", text: $mirror.backupUrl)
                                .textFieldStyle(NeutralRoundedTextFieldStyle())
                            Button("Test Backup", action: onTestBackup)
                                .buttonStyle(.bordered)
                                .tint(state.currentTheme.buttonBorderTint)
                                .disabled(mirror.isTestingBackup || mirror.backupUrl.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                                .fixedSize()
                        }
                    }
                    gridRow("Backup Username:", help: "Optional. Defaults to your primary ListenBrainz username when left blank.") {
                        TextField("Optional backup username", text: $mirror.backupUsername)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                    }
                    gridRow("Backup Token:", help: "Stored in the encrypted Credential Vault. Used for token validation and authenticated mirror reads.") {
                        SecretFieldRow(key: "LISTENBRAINZ_BACKUP_TOKEN", placeholder: "Koito or mirror API key (stored in Vault)", text: $mirror.backupToken)
                    }
                }
                statusFeedback(isBusy: mirror.isTestingBackup, success: mirror.backupTestSuccess, message: mirror.backupTestMessage)
            }
            .padding(.top, 8)
        } label: {
            HStack(spacing: 6) {
                Image(systemName: "externaldrive.connected.to.line.below")
                    .foregroundColor(.orange)
                    .font(.caption)
                Text("Backup Mirror (Koito / Self-Hosted)")
                    .font(.caption.weight(.semibold))
                if !mirror.backupUrl.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
                    Text("Configured")
                        .font(.caption2.weight(.medium))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.green.opacity(0.15))
                        .foregroundColor(.green)
                        .clipShape(Capsule())
                        .fixedSize(horizontal: true, vertical: false)
                }
            }
        }
    }

    @ViewBuilder
    private func gridRow<Control: View>(_ label: String, help: String, @ViewBuilder control: () -> Control) -> some View {
        GridRow {
            Text(label)
                .lineLimit(1)
                .frame(width: labelWidth, alignment: .leading)
            control()
                .gridColumnAlignment(.leading)
        }
        GridRow {
            Color.clear.frame(width: labelWidth, height: 0)
            Text(help)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
                .multilineTextAlignment(.leading)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    @ViewBuilder
    private func statusFeedback(isBusy: Bool, success: Bool?, message: String) -> some View {
        if !message.isEmpty {
            HStack(spacing: 6) {
                if isBusy {
                    ProgressView().controlSize(.mini)
                } else if let success {
                    Image(systemName: success ? "checkmark.circle.fill" : "exclamationmark.circle.fill")
                        .foregroundColor(success ? .green : .red)
                }
                LinkifiedText(message)
                    .font(.caption)
                    .foregroundColor(success == true ? .green : (success == false ? .red : .secondary))
            }
            .padding(.top, 2)
        }
    }
}
