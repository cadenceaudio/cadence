import SwiftUI

public enum MusicSourceSubTab: String, CaseIterable, Identifiable {
    case servers = "Media Servers"
    case graphs = "Sonic & Crowd Graphs"
    case routing = "Routing & Sync Rules"

    public var id: String { rawValue }

    public var iconName: String {
        switch self {
        case .servers: return "server.rack"
        case .graphs: return "waveform.path.ecg"
        case .routing: return "arrow.triangle.branch"
        }
    }
}

/// Root container for Section 0: Music Sources & Sync.
/// Features a top safety draft banner, active providers overview hub, 3-tab segmented sub-navigation,
/// and delegates to modular subviews.
public struct MusicSourcesSyncContainerView: View {
    @ObservedObject var state: AppStateManager

    @Binding var selectedSubTab: MusicSourceSubTab
    @Binding var draftEnabledProviders: Set<String>
    @Binding var draftProviderInputs: [String: String]
    @Binding var initialProviderState: Set<String>
    @Binding var initialProviderInputs: [String: String]
    @Binding var providerSavedFeedback: Bool

    // Server bindings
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

    // Navidrome bindings
    @Binding var enableNavidrome: Bool
    @Binding var navidromeUrl: String
    @Binding var navidromeUser: String
    @Binding var navidromePassword: String
    @Binding var isTestingNavidrome: Bool
    @Binding var testNavidromeMessage: String
    @Binding var testNavidromeSuccess: Bool?
    let onTestNavidrome: () -> Void

    // Jellyfin
    @Binding var enableJellyfin: Bool
    @Binding var jellyfin: JellyfinSettingsDraft
    let onTestJellyfin: () -> Void
    let onSyncJellyfin: () -> Void

    @Binding var librarySource: String
    let onNavigateToHelp: () -> Void

    // AudioMuse bindings
    @Binding var enableAudioMuse: Bool
    @Binding var audioMuseUrl: String
    @Binding var audioMuseToken: String
    @Binding var preferAudioMuse: Bool
    @Binding var isTestingAudioMuse: Bool
    @Binding var testAudioMuseMessage: String
    @Binding var testAudioMuseSuccess: Bool?
    @Binding var audioMuseIsScanning: Bool
    @Binding var audioMuseProgressPct: Double?
    @Binding var audioMuseSummary: String
    @Binding var isFetchingAudioMuseStatus: Bool
    let onTestAudioMuse: () -> Void
    let onFetchAudioMuseStatus: () -> Void

    // Last.fm bindings
    @Binding var enableLastFM: Bool
    @Binding var lastfmApiKey: String
    @Binding var lastfmUsername: String
    @Binding var lastfmScrobbleMode: String
    @Binding var isTestingLastFM: Bool
    @Binding var testLastFMMessage: String
    @Binding var testLastFMSuccess: Bool?
    @Binding var showClearScrobblesAlert: Bool
    @Binding var isClearingScrobbles: Bool
    let onTestLastFM: () -> Void

    // ListenBrainz bindings
    @Binding var enableListenBrainz: Bool
    @Binding var listenbrainzUsername: String
    @Binding var listenbrainzUserToken: String
    @Binding var isTestingListenBrainz: Bool
    @Binding var testListenBrainzMessage: String
    @Binding var testListenBrainzSuccess: Bool?
    @Binding var listenbrainzMirror: ListenBrainzMirrorDraft
    let onTestListenBrainz: () -> Void
    let onTestListenBrainzBackup: () -> Void

    let onToggleProviderDraft: (String) -> Void
    let onCommitProviderChanges: () -> Void

    @State private var vaultTick = 0

    private var hasUncommittedChanges: Bool {
        draftEnabledProviders != initialProviderState || draftProviderInputs != initialProviderInputs
    }

    public var body: some View {
        ScrollView {
            VStack(spacing: 16) {
                // Top Provider Ecosystem Hub
                providerEcosystemHubCard

                // Pinned Sub-Navigation Tab Bar (Option A)
                subNavigationSegmentedBar

                // Sub-View Content
                switch selectedSubTab {
                case .servers:
                    MediaServerSettingsView(
                        state: state,
                        enablePlex: $enablePlex,
                        plexUrl: $plexUrl,
                        plexToken: $plexToken,
                        plexUseHostedWeb: $plexUseHostedWeb,
                        userPins: $userPins,
                        isTestingPlex: $isTestingPlex,
                        testPlexMessage: $testPlexMessage,
                        testPlexSuccess: $testPlexSuccess,
                        isDiscoveringServers: $isDiscoveringServers,
                        discoveredServers: $discoveredServers,
                        isPollingPin: $isPollingPin,
                        onDiscoverServers: onDiscoverServers,
                        onTestPlex: onTestPlex,
                        onStartPinLogin: onStartPinLogin,
                        onCancelPinPolling: onCancelPinPolling,
                        onReloadSettings: onReloadSettings,
                        enableNavidrome: $enableNavidrome,
                        navidromeUrl: $navidromeUrl,
                        navidromeUser: $navidromeUser,
                        navidromePassword: $navidromePassword,
                        isTestingNavidrome: $isTestingNavidrome,
                        testNavidromeMessage: $testNavidromeMessage,
                        testNavidromeSuccess: $testNavidromeSuccess,
                        onTestNavidrome: onTestNavidrome,
                        enableJellyfin: enableJellyfin,
                        jellyfin: $jellyfin,
                        onTestJellyfin: onTestJellyfin,
                        onSyncJellyfin: onSyncJellyfin,
                        onNavigateToHelp: onNavigateToHelp
                    )
                case .graphs:
                    SonicCrowdGraphsSettingsView(
                        state: state,
                        enableAudioMuse: $enableAudioMuse,
                        audioMuseUrl: $audioMuseUrl,
                        audioMuseToken: $audioMuseToken,
                        preferAudioMuse: $preferAudioMuse,
                        isTestingAudioMuse: $isTestingAudioMuse,
                        testAudioMuseMessage: $testAudioMuseMessage,
                        testAudioMuseSuccess: $testAudioMuseSuccess,
                        audioMuseIsScanning: $audioMuseIsScanning,
                        audioMuseProgressPct: $audioMuseProgressPct,
                        audioMuseSummary: $audioMuseSummary,
                        isFetchingAudioMuseStatus: $isFetchingAudioMuseStatus,
                        onTestAudioMuse: onTestAudioMuse,
                        onFetchAudioMuseStatus: onFetchAudioMuseStatus,
                        enableLastFM: $enableLastFM,
                        lastfmApiKey: $lastfmApiKey,
                        lastfmUsername: $lastfmUsername,
                        lastfmScrobbleMode: $lastfmScrobbleMode,
                        isTestingLastFM: $isTestingLastFM,
                        testLastFMMessage: $testLastFMMessage,
                        testLastFMSuccess: $testLastFMSuccess,
                        showClearScrobblesAlert: $showClearScrobblesAlert,
                        isClearingScrobbles: $isClearingScrobbles,
                        onTestLastFM: onTestLastFM,
                        enableListenBrainz: $enableListenBrainz,
                        listenbrainzUsername: $listenbrainzUsername,
                        listenbrainzUserToken: $listenbrainzUserToken,
                        isTestingListenBrainz: $isTestingListenBrainz,
                        testListenBrainzMessage: $testListenBrainzMessage,
                        testListenBrainzSuccess: $testListenBrainzSuccess,
                        listenbrainzMirror: $listenbrainzMirror,
                        onTestListenBrainz: onTestListenBrainz,
                        onTestListenBrainzBackup: onTestListenBrainzBackup
                    )
                case .routing:
                    MusicRoutingAndSyncSettingsView(
                        state: state,
                        librarySource: $librarySource,
                        enablePlex: $enablePlex,
                        enableNavidrome: $enableNavidrome,
                        enableJellyfin: $enableJellyfin,
                        plexUrl: $plexUrl,
                        navidromeUrl: $navidromeUrl,
                        jellyfinUrl: jellyfin.url
                    )
                }
            }
            .padding(20)
        }
        .onReceive(NotificationCenter.default.publisher(for: .cadenceVaultSnapshotDidChange)) { _ in vaultTick += 1 }
    }

    // MARK: - Draft Safety Bar
    private var draftSafetyBar: some View {
        HStack(spacing: 10) {
            Image(systemName: "exclamationmark.circle.fill")
                .foregroundColor(.orange)
            VStack(alignment: .leading, spacing: 1) {
                Text("Unsaved Provider Changes")
                    .font(.cadenceSystem(size: 11.5, weight: .bold))
                    .foregroundColor(.orange)
                Text("Toggling master sources alters draft state only. Click save to commit or revert to cancel.")
                    .font(.cadenceSystem(size: 10))
                    .foregroundColor(.cadenceSecondaryText)
            }

            Spacer()

            Button("Revert Changes") {
                withAnimation(.easeInOut(duration: 0.15)) {
                    draftEnabledProviders = initialProviderState
                    draftProviderInputs = initialProviderInputs
                    enablePlex = initialProviderState.contains("plex")
                    enableNavidrome = initialProviderState.contains("navidrome")
                    enableJellyfin = initialProviderState.contains("jellyfin")
                    enableLastFM = initialProviderState.contains("lastfm")
                    enableListenBrainz = initialProviderState.contains("listenbrainz")
                    enableAudioMuse = initialProviderState.contains("audiomuse")
                }
            }
            .buttonStyle(.bordered)
            .controlSize(.small)

            Button(action: onCommitProviderChanges) {
                HStack(spacing: 4) {
                    Image(systemName: "checkmark")
                    Text("Save Provider Settings")
                }
                .font(.cadenceSystem(size: 11, weight: .bold))
            }
            .buttonStyle(.borderedProminent)
            .tint(state.currentTheme.actionTint)
            .controlSize(.small)
        }
        .padding(10)
        .background(Color.orange.opacity(0.12))
        .cornerRadius(8)
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.orange.opacity(0.3), lineWidth: 1))
    }

    // MARK: - Provider Ecosystem Hub Card
    private var providerEcosystemHubCard: some View {
        SettingsBubbleCard(
            title: "Pluggable Music Providers & Ecosystem Hub",
            subtitle: "Master source switches and connection status across Continuum's modular provider registry.",
            icon: "square.grid.2x2.fill",
            accentColor: .indigo,
            actions: { HelpSheetButton(state: state, topic: .ecosystem) }
        ) {
            VStack(alignment: .leading, spacing: 12) {
                Text("Toggle which music catalogs and intelligence graphs are active. Credentials are preserved safely when toggling. At most two media servers can be enabled; the main server is chosen in Routing.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)

                VStack(spacing: 12) {
                    // 1. Plex
                    providerRow(
                        id: "plex",
                        name: "Plex Media Server",
                        icon: "server.rack",
                        color: .orange,
                        isConnected: state.isPlexActive,
                        isConfigured: state.isPlexConfigured,
                        subText: plexUrl.isEmpty ? nil : plexUrl
                    )

                    Divider().opacity(0.4)

                    // 2. Navidrome
                    providerRow(
                        id: "navidrome",
                        name: "Navidrome (Subsonic API)",
                        icon: "antenna.radiowaves.left.and.right",
                        color: .blue,
                        isConnected: state.isNavidromeActive || state.navidromeStats.connected,
                        isConfigured: state.isNavidromeConfigured,
                        subText: navidromeUrl.isEmpty ? nil : navidromeUrl
                    )

                    Divider().opacity(0.4)

                    // 3. Jellyfin
                    providerRow(
                        id: "jellyfin",
                        name: "Jellyfin Music Server",
                        icon: ServerKind.jellyfin.icon,
                        color: ServerKind.jellyfin.brandColor,
                        isConnected: state.isJellyfinActive,
                        isConfigured: state.isJellyfinConfigured,
                        subText: jellyfin.url.isEmpty ? nil : jellyfin.url
                    )

                    Divider().opacity(0.4)

                    // 5. Last.fm
                    providerRow(
                        id: "lastfm",
                        name: "Last.fm (Cultural Graph)",
                        icon: "chart.line.uptrend.xyaxis.circle.fill",
                        color: .red,
                        isConnected: lastfmKeySaved,
                        isConfigured: lastfmKeySaved,
                        subText: lastfmUsername.isEmpty ? nil : "@\(lastfmUsername)"
                    )

                    Divider().opacity(0.4)

                    // 6. ListenBrainz
                    providerRow(
                        id: "listenbrainz",
                        name: "ListenBrainz (Open Crowd Graph & MBID)",
                        icon: "brain.head.profile",
                        color: .orange,
                        isConnected: !listenbrainzUsername.isEmpty || !listenbrainzMirror.serverUrl.isEmpty || !listenbrainzMirror.backupUrl.isEmpty,
                        isConfigured: !listenbrainzUsername.isEmpty || !listenbrainzUserToken.isEmpty || !listenbrainzMirror.serverUrl.isEmpty || !listenbrainzMirror.backupUrl.isEmpty,
                        subText: !listenbrainzUsername.isEmpty ? "@\(listenbrainzUsername)" : (listenbrainzMirror.serverUrl.isEmpty ? nil : "Custom Primary")
                    )

                    Divider().opacity(0.4)

                    // 7. AudioMuse-AI (sonic intelligence)
                    providerRow(
                        id: "audiomuse",
                        name: "AudioMuse-AI (Sonic Intelligence)",
                        icon: "waveform.path.ecg",
                        color: .purple,
                        isConnected: enableAudioMuse && (testAudioMuseSuccess == true || !audioMuseSummary.isEmpty),
                        isConfigured: !audioMuseUrl.isEmpty,
                        subText: audioMuseUrl.isEmpty ? nil : audioMuseUrl
                    )
                }
                .padding(10)
                .background(Color.cadenceInsetWell(darkAlpha: 0.2))
                .cornerRadius(6)
            }
        }
    }

    /// Secrets are never loaded into the UI, so "configured" also counts a key stored in the vault.
    private var lastfmKeySaved: Bool {
        _ = vaultTick
        return !lastfmApiKey.isEmpty || StorageManager.shared.isSecretStored("LASTFM_API_KEY")
    }

    private func providerRow(
        id: String,
        name: String,
        icon: String,
        color: Color,
        isConnected: Bool,
        isConfigured: Bool,
        subText: String? = nil
    ) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 10) {
                Toggle("", isOn: Binding(
                    get: { draftEnabledProviders.contains(id) },
                    set: { _ in
                        onToggleProviderDraft(id)
                    }
                ))
                .labelsHidden()
                .disabled(!ServerKind.canEnable(id, among: draftEnabledProviders))
                .help(ServerKind.canEnable(id, among: draftEnabledProviders) ? "" : "At most two servers can be enabled. Turn another server off first.")

                Image(systemName: icon)
                    .foregroundColor(color)
                    .frame(width: 18)

                VStack(alignment: .leading, spacing: 1) {
                    Text(name)
                        .font(.cadenceSystem(size: 12, weight: .semibold))
                    if let sub = subText {
                        Text(sub)
                            .font(.cadenceSystem(size: 9.5))
                            .foregroundColor(.cadenceSecondaryText)
                    }
                }

                Spacer()

                if draftEnabledProviders.contains(id), id == ServerKind.resolvedMain(requested: librarySource, enabled: draftEnabledProviders) {
                    MainServerBadge()
                }

                if isConnected {
                    Text("CONNECTED")
                        .font(.cadenceSystem(size: 9, weight: .bold))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.green.opacity(0.15))
                        .foregroundColor(.green)
                        .cornerRadius(4)
                } else if isConfigured {
                    Text("CONFIGURED")
                        .font(.cadenceSystem(size: 9, weight: .bold))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.green.opacity(0.15))
                        .foregroundColor(.green)
                        .cornerRadius(4)
                } else {
                    Text("NOT CONFIGURED")
                        .font(.cadenceSystem(size: 9, weight: .medium))
                        .foregroundColor(.cadenceSecondaryText)
                }
            }

            if draftEnabledProviders.contains(id), let summary = state.providerSummary(for: id), summary.status != "disabled" {
                ProviderDataHighlightCard(summary: summary, accentColor: color, showsSectionHeader: false)
                    .padding(.leading, 28)
            }
        }
    }

    // MARK: - Sub-Navigation Segmented Bar (Option A)
    private var subNavigationSegmentedBar: some View {
        HStack(spacing: 6) {
            ForEach(MusicSourceSubTab.allCases) { tab in
                let isSelected = (selectedSubTab == tab)
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.15)) {
                        selectedSubTab = tab
                    }
                }) {
                    HStack(spacing: 6) {
                        Image(systemName: tab.iconName)
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                        Text(tab.rawValue)
                            .font(.cadenceSystem(size: 11.5, weight: isSelected ? .bold : .medium))

                        // Live badge count
                        if tab == .servers {
                            let serverCount = (enablePlex ? 1 : 0) + (enableNavidrome ? 1 : 0) + (enableJellyfin ? 1 : 0)
                            Text("\(serverCount)")
                                .font(.cadenceSystem(size: 9, weight: .bold))
                                .padding(.horizontal, 5)
                                .padding(.vertical, 1)
                                .background(isSelected ? Color.white.opacity(0.2) : Color.secondary.opacity(0.2))
                                .cornerRadius(10)
                        } else if tab == .graphs {
                            let graphCount = (enableAudioMuse ? 1 : 0) + (enableLastFM ? 1 : 0) + (enableListenBrainz ? 1 : 0)
                            Text("\(graphCount)")
                                .font(.cadenceSystem(size: 9, weight: .bold))
                                .padding(.horizontal, 5)
                                .padding(.vertical, 1)
                                .background(isSelected ? Color.white.opacity(0.2) : Color.secondary.opacity(0.2))
                                .cornerRadius(10)
                        }
                    }
                    .padding(.horizontal, 12)
                    .padding(.vertical, 7)
                    .frame(maxWidth: .infinity)
                    .background(
                        RoundedRectangle(cornerRadius: 7)
                            .fill(isSelected ? state.currentTheme.actionTint.opacity(0.25) : Color.secondary.opacity(0.08))
                    )
                    .overlay(
                        RoundedRectangle(cornerRadius: 7)
                            .stroke(isSelected ? state.currentTheme.actionTint : Color.secondary.opacity(0.2), lineWidth: 1)
                    )
                    .foregroundColor(isSelected ? .primary : .secondary)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(4)
        .background(Color.cadenceInsetWell(darkAlpha: 0.18))
        .cornerRadius(9)
    }
}
