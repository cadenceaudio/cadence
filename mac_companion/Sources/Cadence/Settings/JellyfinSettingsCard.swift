import SwiftUI

/// Form values and last test result for the Jellyfin card. One struct keeps the binding threaded
/// through the Music Sources views to a single parameter.
public struct JellyfinSettingsDraft: Equatable {
    public var url = ""
    public var apiKey = ""
    public var user = ""
    public var isTesting = false
    public var message = ""
    public var success: Bool? = nil
    public var isSyncing = false
    public var syncMessage = ""

    public init() {}
}

/// Jellyfin connection card. Whether Jellyfin is enabled is decided by the Music Providers hub (one
/// enable toggle per integration); a disabled Jellyfin collapses to a single row.
/// One Grid keeps labels, controls and help text on shared left edges.
struct JellyfinSettingsCard: View {
    @ObservedObject var state: AppStateManager
    let isEnabled: Bool
    @Binding var draft: JellyfinSettingsDraft
    let onTest: () -> Void
    let onSync: () -> Void

    private let labelWidth: CGFloat = 100

    var body: some View {
        if isEnabled {
            SettingsBubbleCard(
                title: "Jellyfin Music Library",
                subtitle: "Open-source media server. Library sync and playlist target.",
                icon: ServerKind.jellyfin.icon,
                accentColor: ServerKind.jellyfin.brandColor,
                actions: { headerActions }
            ) {
                VStack(alignment: .leading, spacing: 12) {
                    formGrid
                    testRow
                    syncRow
                    statsStrip
                }
            }
        } else {
            collapsedRow
        }
    }

    // MARK: - Header

    @ViewBuilder
    private var headerActions: some View {
        HStack(spacing: 8) {
            if state.mainServer == .jellyfin { MainServerBadge() }
            Button(action: { state.refreshStatus() }) {
                Label("Refresh Stats", systemImage: "arrow.triangle.2.circlepath")
                    .lineLimit(1)
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .tint(state.currentTheme.buttonBorderTint)
            .fixedSize()
        }
    }

    // MARK: - Form

    private var formGrid: some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
            row("Server URL:", help: "Include the port, e.g. http://jellyfin.local:8096.") {
                TextField("http://jellyfin.local:8096", text: $draft.url)
                    .textFieldStyle(NeutralRoundedTextFieldStyle())
            }
            row("API Key:", help: "Create one in Jellyfin: Dashboard > API Keys. Stored with your other credentials.") {
                SecretFieldRow(key: "JELLYFIN_API_KEY", placeholder: "Jellyfin API key", text: $draft.apiKey)
            }
            row("User:", help: "The Jellyfin user Continuum acts as. Playlists are created in this user's library.") {
                TextField("Jellyfin username", text: $draft.user)
                    .textFieldStyle(NeutralRoundedTextFieldStyle())
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder
    private func row<Control: View>(_ title: String, help: String, @ViewBuilder control: () -> Control) -> some View {
        GridRow {
            Text(title)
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
                .multilineTextAlignment(.leading)
                .fixedSize(horizontal: false, vertical: true)
                .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    private var testRow: some View {
        HStack(alignment: .firstTextBaseline, spacing: 10) {
            Button(action: onTest) {
                HStack(spacing: 4) {
                    if draft.isTesting {
                        ProgressView().controlSize(.mini)
                    } else {
                        Image(systemName: "antenna.radiowaves.left.and.right")
                    }
                    Text("Test Jellyfin Connection")
                        .lineLimit(1)
                }
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .tint(state.currentTheme.buttonBorderTint)
            .fixedSize()
            .disabled(draft.isTesting || draft.url.trimmingCharacters(in: .whitespaces).isEmpty)

            if !draft.message.isEmpty {
                HStack(alignment: .firstTextBaseline, spacing: 4) {
                    Image(systemName: draft.success == true ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                    Text(draft.message)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .font(.caption)
                .foregroundColor(draft.success == true ? .green : .red)
                .help(draft.message)
            }
        }
    }

    private var syncRow: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(alignment: .firstTextBaseline, spacing: 10) {
                Button(action: onSync) {
                    HStack(spacing: 4) {
                        if draft.isSyncing {
                            ProgressView().controlSize(.mini)
                        } else {
                            Image(systemName: "arrow.triangle.2.circlepath")
                        }
                        Text(draft.isSyncing ? "Syncing..." : "Sync Library")
                            .lineLimit(1)
                    }
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .tint(state.currentTheme.buttonBorderTint)
                .fixedSize()
                .disabled(draft.isSyncing || draft.isTesting || !state.jellyfin.configured)
                .help("Copy the Jellyfin music library into Cadence. Needed for curating from Jellyfin; Cadence only syncs the main server on its own.")

                if !draft.syncMessage.isEmpty {
                    Text(draft.syncMessage)
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                        .help(draft.syncMessage)
                }
            }
            Text("A first sync of a large library can take several minutes. Save your settings first.")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    // MARK: - Stats

    @ViewBuilder
    private var statsStrip: some View {
        if state.jellyfin.configured {
            Divider().opacity(0.5)
            HStack(spacing: 22) {
                stat("Server", state.isJellyfinActive ? "Online" : "Unreachable", state.isJellyfinActive ? .green : .secondary)
                if let summary = state.providerSummary(for: "jellyfin") {
                    stat("Library", summary.headline, .primary)
                }
                Spacer(minLength: 0)
            }
        }
    }

    private func stat(_ label: String, _ value: String, _ color: Color) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
            Text(value)
                .font(.cadenceSystem(size: 13, weight: .bold))
                .foregroundColor(color)
                .lineLimit(1)
                .minimumScaleFactor(0.8)
                .help(value)
        }
    }

    // MARK: - Collapsed (disabled)

    private var collapsedRow: some View {
        HStack(spacing: 10) {
            Image(systemName: ServerKind.jellyfin.icon)
                .foregroundColor(ServerKind.jellyfin.brandColor)
                .frame(width: 18)
            Text("Jellyfin Music Library")
                .font(.cadenceSystem(size: 12, weight: .semibold))
                .lineLimit(1)
            Text("Off. Turn it on in Music Providers to configure (at most two servers can be on).")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 6)
    }
}
