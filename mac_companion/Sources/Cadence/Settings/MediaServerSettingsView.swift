import SwiftUI

/// Section 0, Sub-Tab 1: Media Servers & Catalogs
/// Contains unified Plex Media Server, Navidrome (Subsonic) and Jellyfin cards (at most two servers enabled).
public struct MediaServerSettingsView: View {
    @ObservedObject var state: AppStateManager

    // Plex Bindings
    @Binding var enablePlex: Bool
    @Binding var plexUrl: String
    @Binding var plexToken: String
    @Binding var plexUseHostedWeb: Bool
    @Binding var userPins: [String: String]
    @Binding var isTestingPlex: Bool
    @Binding var testPlexMessage: String
    @Binding var testPlexSuccess: Bool?
    @Binding var isDiscoveringServers: Bool
    @Binding var discoveredServers: [[String: Any]]
    @Binding var isPollingPin: Bool
    let onDiscoverServers: () -> Void
    let onTestPlex: () -> Void
    let onStartPinLogin: () -> Void
    let onCancelPinPolling: () -> Void
    let onReloadSettings: () -> Void

    // Navidrome Bindings
    @Binding var enableNavidrome: Bool
    @Binding var navidromeUrl: String
    @Binding var navidromeUser: String
    @Binding var navidromePassword: String
    @Binding var isTestingNavidrome: Bool
    @Binding var testNavidromeMessage: String
    @Binding var testNavidromeSuccess: Bool?
    let onTestNavidrome: () -> Void

    // Jellyfin
    let enableJellyfin: Bool
    @Binding var jellyfin: JellyfinSettingsDraft
    let onTestJellyfin: () -> Void
    let onSyncJellyfin: () -> Void

    let onNavigateToHelp: () -> Void

    public init(
        state: AppStateManager,
        enablePlex: Binding<Bool>,
        plexUrl: Binding<String>,
        plexToken: Binding<String>,
        plexUseHostedWeb: Binding<Bool>,
        userPins: Binding<[String: String]>,
        isTestingPlex: Binding<Bool>,
        testPlexMessage: Binding<String>,
        testPlexSuccess: Binding<Bool?>,
        isDiscoveringServers: Binding<Bool>,
        discoveredServers: Binding<[[String: Any]]>,
        isPollingPin: Binding<Bool>,
        onDiscoverServers: @escaping () -> Void,
        onTestPlex: @escaping () -> Void,
        onStartPinLogin: @escaping () -> Void,
        onCancelPinPolling: @escaping () -> Void,
        onReloadSettings: @escaping () -> Void,
        enableNavidrome: Binding<Bool>,
        navidromeUrl: Binding<String>,
        navidromeUser: Binding<String>,
        navidromePassword: Binding<String>,
        isTestingNavidrome: Binding<Bool>,
        testNavidromeMessage: Binding<String>,
        testNavidromeSuccess: Binding<Bool?>,
        onTestNavidrome: @escaping () -> Void,
        enableJellyfin: Bool,
        jellyfin: Binding<JellyfinSettingsDraft>,
        onTestJellyfin: @escaping () -> Void,
        onSyncJellyfin: @escaping () -> Void,
        onNavigateToHelp: @escaping () -> Void
    ) {
        self.state = state
        self._enablePlex = enablePlex
        self._plexUrl = plexUrl
        self._plexToken = plexToken
        self._plexUseHostedWeb = plexUseHostedWeb
        self._userPins = userPins
        self._isTestingPlex = isTestingPlex
        self._testPlexMessage = testPlexMessage
        self._testPlexSuccess = testPlexSuccess
        self._isDiscoveringServers = isDiscoveringServers
        self._discoveredServers = discoveredServers
        self._isPollingPin = isPollingPin
        self.onDiscoverServers = onDiscoverServers
        self.onTestPlex = onTestPlex
        self.onStartPinLogin = onStartPinLogin
        self.onCancelPinPolling = onCancelPinPolling
        self.onReloadSettings = onReloadSettings
        self._enableNavidrome = enableNavidrome
        self._navidromeUrl = navidromeUrl
        self._navidromeUser = navidromeUser
        self._navidromePassword = navidromePassword
        self._isTestingNavidrome = isTestingNavidrome
        self._testNavidromeMessage = testNavidromeMessage
        self._testNavidromeSuccess = testNavidromeSuccess
        self.onTestNavidrome = onTestNavidrome
        self.enableJellyfin = enableJellyfin
        self._jellyfin = jellyfin
        self.onTestJellyfin = onTestJellyfin
        self.onSyncJellyfin = onSyncJellyfin
        self.onNavigateToHelp = onNavigateToHelp
    }

    public var body: some View {
        VStack(spacing: 16) {
            plexCardSection
            navidromeCardSection
            JellyfinSettingsCard(state: state, isEnabled: enableJellyfin, draft: $jellyfin, onTest: onTestJellyfin, onSync: onSyncJellyfin)
        }
    }

    // MARK: - 1. Plex Media Server Unified Card
    private var plexCardSection: some View {
        SettingsBubbleCard(
            title: "Plex Media Server",
            subtitle: "Primary music library, Sonic Analysis neural embeddings, and Home profile switching.",
            icon: "server.rack",
            accentColor: .orange,
            actions: {
                if enablePlex {
                    HStack(spacing: 8) {
                        Button(action: {
                            state.syncPlexOnly(forceFull: false)
                        }) {
                            HStack(spacing: 4) {
                                if state.isSyncing {
                                    ProgressView().controlSize(.mini)
                                } else {
                                    Image(systemName: "bolt.fill")
                                }
                                Text("Incremental Sync")
                            }
                        }
                        .buttonStyle(.borderedProminent)
                        .tint(state.currentTheme.actionTint)
                        .controlSize(.small)
                        .disabled(state.isSyncing)

                        Button(action: {
                            state.syncPlexOnly(forceFull: true)
                        }) {
                            HStack(spacing: 4) {
                                Image(systemName: "arrow.triangle.2.circlepath")
                                Text("Full Re-Sync")
                            }
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .disabled(state.isSyncing)
                    }
                }
            }
        ) {
            VStack(alignment: .leading, spacing: 12) {
                if !enablePlex {
                    HStack(spacing: 8) {
                        Image(systemName: "pause.circle.fill")
                            .foregroundColor(.cadenceSecondaryText)
                        Text("Plex integration is paused.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                        Spacer()
                        Button("Enable Plex") {
                            enablePlex = true
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }
                } else {
                    Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                        GridRow {
                            Text("Server URL:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            HStack {
                                TextField("http://127.0.0.1:32400", text: $plexUrl)
                                    .textFieldStyle(NeutralRoundedTextFieldStyle())

                                Button(action: onDiscoverServers) {
                                    HStack(spacing: 3) {
                                        if isDiscoveringServers {
                                            ProgressView().controlSize(.mini)
                                        } else {
                                            Image(systemName: "magnifyingglass")
                                        }
                                        Text("Discover Servers")
                                    }
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.small)
                                .disabled(isDiscoveringServers)
                            }
                        }

                        if !discoveredServers.isEmpty {
                            GridRow {
                                Color.clear.frame(width: 140, height: 0)
                                VStack(alignment: .leading, spacing: 6) {
                                    Text("Discovered Local & Remote Servers:")
                                        .font(.caption)
                                        .foregroundColor(.cadenceSecondaryText)
                                    ForEach(0..<discoveredServers.count, id: \.self) { idx in
                                        let server = PlexDiscoveredServer(discoveredServers[idx])
                                        let sName = server.name
                                        let sUri = server.uri
                                        HStack {
                                            Image(systemName: "server.rack")
                                                .foregroundColor(.orange)
                                            VStack(alignment: .leading, spacing: 1) {
                                                Text(sName).font(.cadenceSystem(size: 11, weight: .bold))
                                                Text(sUri.isEmpty ? "No address reported" : sUri).font(.caption2).foregroundColor(.cadenceSecondaryText)
                                            }
                                            Spacer()
                                            Button("Select") {
                                                plexUrl = sUri
                                                if let tok = server.token { plexToken = tok }
                                            }
                                            .buttonStyle(.borderedProminent)
                                            .controlSize(.mini)
                                        }
                                        .padding(6)
                                        .background(Color.secondary.opacity(0.08))
                                        .cornerRadius(6)
                                    }
                                }
                            }
                        }

                        GridRow {
                            Text("Token / X-Plex-Token:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            HStack {
                                SecretFieldRow(key: "PLEX_TOKEN", placeholder: "X-Plex-Token", text: $plexToken)
                                ConnectionTestButton(
                                    title: "Test Connection",
                                    iconName: "antenna.radiowaves.left.and.right",
                                    isTesting: isTestingPlex,
                                    onTest: onTestPlex
                                )
                            }
                        }

                        if !testPlexMessage.isEmpty {
                            GridRow {
                                Color.clear.frame(width: 140, height: 0)
                                ConnectionTestButton(
                                    isTesting: isTestingPlex,
                                    message: testPlexMessage,
                                    success: testPlexSuccess,
                                    auxActionTitle: (testPlexMessage.contains("Local Network Privacy") || testPlexMessage.contains("No route to host"))
                                        ? "Open System Settings → Privacy & Security → Local Network" : nil,
                                    onAuxAction: {
                                        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_LocalNetwork") {
                                            NSWorkspace.shared.open(url)
                                        }
                                    },
                                    onTest: {}
                                ).resultView
                            }
                        }
                    }

                    Divider().opacity(0.4)

                    HStack {
                        if isPollingPin {
                            HStack(spacing: 6) {
                                ProgressView().controlSize(.mini)
                                Text("Waiting for authorization in browser...")
                                    .font(.caption)
                                    .foregroundColor(.cyan)
                                Button("Cancel") {
                                    onCancelPinPolling()
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.mini)
                            }
                        } else {
                            Text("Need to log in via browser?")
                                .font(.caption)
                                .foregroundColor(.cadenceSecondaryText)
                            Spacer()
                            Button("1-Click Browser Sign-In (OAuth PIN)") {
                                onStartPinLogin()
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                        }
                    }

                    Divider().opacity(0.4)

                    // Client options
                    VStack(alignment: .leading, spacing: 6) {
                        Toggle("Use Hosted Web Client (app.plex.tv)", isOn: $plexUseHostedWeb)
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                            .onChange(of: plexUseHostedWeb) { newVal in
                                StorageManager.shared.setEnvValue(key: "PLEX_USE_HOSTED_WEB", value: newVal ? "true" : "false")
                            }
                        Text("On by default (recommended). Generates official https://app.plex.tv links for remote access. Turn off to open direct LAN IP/port links.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)

                        Toggle("Auto-open browser when pushing playlist", isOn: $state.autoOpenBrowserOnPush)
                            .font(.cadenceSystem(size: 11, weight: .medium))
                        Text("Off by default (recommended). Playlists push silently directly to your server without popping open browser tabs.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                    }

                    Divider().opacity(0.5)

                    // Unified Catalog Telemetry Strip
                    VStack(alignment: .leading, spacing: 10) {
                        HStack(spacing: 18) {
                            statItem(label: "Tracks Indexed", value: state.libraryStats.totalTracks.formatted(), color: .primary)
                            statItem(label: "Rated Tracks", value: "\(state.libraryStats.ratedTracks.formatted()) ★", color: .orange)
                            statItem(label: "Sonic Analyzed", value: String(format: "%.1f%%", state.libraryStats.sonicCoveragePct), color: .green)
                            statItem(label: "Genre Coverage", value: String(format: "%.1f%%", state.libraryStats.trackGenreCoveragePct), color: .cyan)
                            statItem(label: "Total Music", value: "\(Int(state.libraryStats.totalHours))h", color: .primary)
                            Spacer()
                        }

                        if !state.lastSyncSummary.isEmpty {
                            HStack(spacing: 4) {
                                Image(systemName: "checkmark.circle.fill")
                                    .font(.cadenceSystem(size: 10))
                                    .foregroundColor(.green)
                                Text(state.lastSyncSummary)
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                        }

                        // Home Profiles
                        if !state.homeUsers.isEmpty {
                            PlexHomeUsersListView(
                                state: state,
                                userPins: $userPins,
                                onReloadSettings: onReloadSettings
                            )
                        }
                    }
                    .padding(10)
                    .background(Color.cadenceInsetWell(darkAlpha: 0.2))
                    .cornerRadius(8)
                }
            }
        }
    }

    // MARK: - 2. Navidrome (Subsonic API) Unified Card
    private var navidromeCardSection: some View {
        SettingsBubbleCard(
            title: "Navidrome (Subsonic API)",
            subtitle: "Self-hosted OpenSubsonic server, ratings telemetry, and playlist target.",
            icon: "antenna.radiowaves.left.and.right",
            accentColor: .blue,
            actions: {
                if enableNavidrome {
                    HStack(spacing: 8) {
                        NavidromeSyncButtons(state: state)
                        Button(action: {
                            state.refreshStatus()
                        }) {
                            HStack(spacing: 4) {
                                Image(systemName: "arrow.triangle.2.circlepath")
                                Text("Refresh Stats")
                            }
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }
                }
            }
        ) {
            VStack(alignment: .leading, spacing: 12) {
                if !enableNavidrome {
                    HStack(spacing: 8) {
                        Image(systemName: "pause.circle.fill")
                            .foregroundColor(.cadenceSecondaryText)
                        Text("Navidrome integration is paused.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                        Spacer()
                        Button("Enable Navidrome") {
                            enableNavidrome = true
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }
                } else {
                    Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                        GridRow {
                            Text("Server URL:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            TextField("http://navidrome.local:4533", text: $navidromeUrl)
                                .textFieldStyle(NeutralRoundedTextFieldStyle())
                                .font(.cadenceSystem(size: 11))
                        }

                        GridRow {
                            Text("Username:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            TextField("admin", text: $navidromeUser)
                                .textFieldStyle(NeutralRoundedTextFieldStyle())
                                .font(.cadenceSystem(size: 11))
                        }

                        GridRow {
                            Text("Password:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            HStack {
                                SecretFieldRow(key: "NAVIDROME_PASSWORD", placeholder: "Subsonic Password or App Token", text: $navidromePassword)
                                ConnectionTestButton(
                                    title: "Test Connection",
                                    iconName: "antenna.radiowaves.left.and.right",
                                    isTesting: isTestingNavidrome,
                                    onTest: onTestNavidrome
                                )
                            }
                        }

                        if !testNavidromeMessage.isEmpty {
                            GridRow {
                                Color.clear.frame(width: 140, height: 0)
                                ConnectionTestButton(
                                    isTesting: isTestingNavidrome,
                                    message: testNavidromeMessage,
                                    success: testNavidromeSuccess,
                                    onTest: {}
                                ).resultView
                            }
                        }
                    }

                    Divider().opacity(0.5)

                    // Unified Navidrome Catalog Telemetry Strip
                    VStack(alignment: .leading, spacing: 6) {
                        HStack(spacing: 22) {
                            let nav = state.navidromeStats
                            statItem(label: "Tracks in Library", value: nav.connected ? nav.totalTracks.formatted() : "\u{2014}", color: .primary)
                            statItem(label: "Rated Tracks", value: nav.connected ? "\(nav.ratedTracks.formatted()) ★" : "\u{2014}", color: .orange)
                            statItem(label: "Starred Tracks", value: nav.connected ? "\(nav.starredTracks.formatted()) ♥" : "\u{2014}", color: .red)
                            statItem(label: "Sync Status", value: nav.connected ? (nav.stale ? "Online (Cached)" : "Online") : "Unreachable", color: nav.connected ? (nav.stale ? .orange : .green) : .secondary)
                            Spacer()
                        }
                        if !state.navidromeStats.lastScan.isEmpty {
                            Text("Last Subsonic scan: \(state.navidromeStats.lastScan)")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                        }
                    }
                    .padding(10)
                    .background(Color.cadenceInsetWell(darkAlpha: 0.2))
                    .cornerRadius(8)
                }
            }
        }
    }

    private func statItem(label: String, value: String, color: Color) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(label)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
            Text(value)
                .font(.cadenceSystem(size: 13, weight: .bold))
                .foregroundColor(Color.cadenceReadable(color))
        }
    }
}
