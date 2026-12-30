import AppKit
import SwiftUI

/// Settings card for switching between Standalone, Host Mode (dedicated Mac or Docker),
/// and Remote Client Mode (native Mac app backed by a remote Host over LAN/Tailscale HTTPS).
struct HostConnectionSettingsView: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var roleStore = CadenceHostRoleStore.shared
    @ObservedObject private var companion = HostCompanionService.shared

    @State private var showPairSheet: Bool = false

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            headerRow
            HStack(alignment: .top, spacing: 6) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .font(.caption2)
                    .foregroundColor(.orange)
                    .padding(.top, 1)
                Text("Private LAN / VPN only — never expose Continuum to the public internet. Provided as-is under GPLv3 with no warranty or liability.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
            rolePickerRow
            if roleStore.role == .host {
                hostModeBody
            } else if roleStore.role == .client {
                clientModeBody
            } else {
                standaloneModeBody
            }
            if !companion.feedbackMessage.isEmpty {
                Text(companion.feedbackMessage)
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(14)
        .themeCard(theme: state.currentTheme)
        .onAppear { companion.refresh() }
        .sheet(isPresented: $showPairSheet) {
            PairRemoteHostSheet(
                state: state,
                isPresented: $showPairSheet,
                initialURL: roleStore.profile?.baseURL ?? ""
            )
        }
    }

    private var headerRow: some View {
        HStack {
            VStack(alignment: .leading, spacing: 2) {
                Text("Host & Remote Mac Mode")
                    .font(.headline)
                Text("Run Continuum locally, turn this Mac into an always-on Host, or connect this native Mac app to a remote Continuum Host (Mac or Docker).")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer()
            HostModeStatusPill(state: state)
        }
    }

    private var rolePickerRow: some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 8) {
            GridRow {
                Text("Operating Mode:")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
                Picker("", selection: Binding(
                    get: { roleStore.role },
                    set: { handleRoleSelection($0) }
                )) {
                    ForEach(CadenceOperatingRole.allCases) { r in
                        Text(r.displayName).tag(r)
                    }
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .frame(maxWidth: 340)
            }
        }
    }

    @ViewBuilder
    private var standaloneModeBody: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text(CadenceOperatingRole.standalone.subtitle)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
            HStack(spacing: 8) {
                Button("Pair With a Remote Host…") {
                    openPairSheet()
                }
                .controlSize(.small)
                if let existing = roleStore.profile {
                    Button("Reconnect to \(existing.hostName)") {
                        companion.activateExistingClientMode(state: state)
                    }
                    .controlSize(.small)
                }
            }
        }
    }

    @ViewBuilder
    private var hostModeBody: some View {
        VStack(alignment: .leading, spacing: 10) {
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 8) {
                GridRow {
                    Text("Host Name:")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                    HStack(spacing: 8) {
                        TextField("Mac Studio", text: $companion.hostName)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                            .frame(maxWidth: 220)
                        Button("Save") { companion.activateHostMode(state: state) }
                            .controlSize(.small)
                            .disabled(companion.isBusy)
                    }
                }
                GridRow {
                    Text("Custom URL / FQDN:")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                    VStack(alignment: .leading, spacing: 2) {
                        TextField("https://cadence.home.internal (or host:port)", text: $companion.publicFQDN)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                            .frame(maxWidth: 280)
                        Text("Used for mDNS (_cadence._tcp), pairing links, and iCloud remote.json. Omit port for Caddy/nginx (:443).")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                GridRow {
                    Text("Host Addresses:")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                    VStack(alignment: .leading, spacing: 3) {
                        ForEach(companion.hostURLs, id: \.self) { url in
                            HStack(spacing: 6) {
                                Text(url)
                                    .font(.system(.caption, design: .monospaced))
                                    .textSelection(.enabled)
                                    .lineLimit(1)
                                Button("Copy") { copyText(url) }
                                    .controlSize(.mini)
                            }
                        }
                        if !companion.tlsEnabled {
                            Text("HTTPS is required for Mac Companions. Enable HTTPS below or use Tailscale Serve.")
                                .font(.caption2)
                                .foregroundColor(.orange)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
                GridRow {
                    Text("Quiet Host:")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                    VStack(alignment: .leading, spacing: 2) {
                        Toggle("Keep Floating Mini Player off on this host Mac", isOn: $roleStore.quietHostMode)
                            .font(.caption)
                            .onChange(of: roleStore.quietHostMode) { quiet in
                                if quiet { FloatingPlayerSettings.shared.mode = .off }
                            }
                        Text("Recommended for a dedicated Mac mini so playback overlays stay on your laptop.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }

            Divider()

            HStack {
                Text("Paired Mac Companions:")
                    .font(.cadenceSystem(size: 9.5, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Spacer()
                Button("Pair a Mac Companion…") {
                    companion.createCompanionPairCode()
                }
                .controlSize(.small)
                if !companion.pairedCompanions.isEmpty {
                    DestructiveActionButton(
                        title: "Revoke All",
                        icon: nil,
                        confirmationTitle: "Revoke All Paired Macs?",
                        confirmationMessage: "Every paired Mac Companion will be disconnected and must pair again.",
                        confirmButtonTitle: "Revoke All",
                        style: .bordered,
                        controlSize: .small,
                        action: { companion.revokeAllCompanions() }
                    )
                }
            }

            if let exp = companion.companionPairExpires, exp > Date(), !companion.companionPairCode.isEmpty {
                HStack(spacing: 12) {
                    Text(companion.companionPairCode)
                        .font(.system(size: 24, weight: .bold, design: .monospaced))
                        .textSelection(.enabled)
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Enter this code + host URL on your client Mac (expires \(exp, style: .relative)).")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                        if !companion.tlsFingerprint.isEmpty {
                            Text("TLS SHA-256: \(companion.tlsFingerprint)")
                                .font(.system(size: 9.5, design: .monospaced))
                                .foregroundColor(.cadenceSecondaryText)
                                .lineLimit(1)
                                .truncationMode(.middle)
                                .help(companion.tlsFingerprint)
                        }
                    }
                    Spacer()
                    Button("Copy Code") { copyText(companion.companionPairCode) }
                        .controlSize(.small)
                }
                .padding(10)
                .background(state.currentTheme.insetFill)
                .cornerRadius(8)
            }

            if companion.pairedCompanions.isEmpty {
                Text("No Mac Companions paired yet. You can also run Continuum on Linux/Docker via docker/docker-compose.yml.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
            } else {
                ForEach(companion.pairedCompanions) { dev in
                    HStack(spacing: 8) {
                        Image(systemName: "laptopcomputer")
                            .foregroundColor(.cadenceSecondaryText)
                        VStack(alignment: .leading, spacing: 1) {
                            Text(dev.name).font(.caption).fontWeight(.semibold)
                            Text("Last seen \(dev.lastSeen, style: .relative) ago\(dev.appVersion.isEmpty ? "" : " · v\(dev.appVersion)")")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Spacer()
                        DestructiveActionButton(
                            title: "Revoke",
                            icon: nil,
                            confirmationTitle: "Revoke \(dev.name)?",
                            confirmationMessage: "This Mac will immediately lose access to the Continuum Host.",
                            confirmButtonTitle: "Revoke",
                            style: .bordered,
                            controlSize: .mini,
                            action: { companion.revokeCompanion(dev.id) }
                        )
                    }
                }
            }
        }
    }

    @ViewBuilder
    private var clientModeBody: some View {
        VStack(alignment: .leading, spacing: 10) {
            if let prof = roleStore.profile {
                Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 6) {
                    GridRow {
                        Text("Connected Host:")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                        Text("\(prof.hostName)\(prof.hostOS.isEmpty ? "" : " (\(prof.hostOS))")")
                            .font(.caption)
                            .fontWeight(.semibold)
                    }
                    GridRow {
                        Text("Host URL:")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                        Text(prof.baseURL)
                            .font(.system(.caption, design: .monospaced))
                            .textSelection(.enabled)
                    }
                    if !prof.fallbackURLs.isEmpty {
                        GridRow {
                            Text("Failover URLs:")
                                .font(.caption)
                                .foregroundColor(.cadenceSecondaryText)
                            Text(prof.fallbackURLs.joined(separator: " · "))
                                .font(.system(size: 10, design: .monospaced))
                                .foregroundColor(.cadenceSecondaryText)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                    GridRow {
                        Text("Status:")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                        Text(roleStore.connectionStatus.statusLabel)
                            .font(.caption)
                            .fontWeight(.semibold)
                            .foregroundColor(roleStore.connectionStatus.isConnected ? .green : .orange)
                    }
                }
                if let actualFP = roleStore.tlsMismatchActual {
                    tlsMismatchBanner(actualFingerprint: actualFP)
                }
                Text("Local scheduler and local web server are paused. All Studio actions, Vault settings, and iPad Web devices below manage your remote Host.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }

            HStack(spacing: 8) {
                Button("Test Connection") {
                    companion.testRemoteConnection()
                }
                .controlSize(.small)
                Button("Switch Host…") {
                    openPairSheet()
                }
                .controlSize(.small)
                Button("Switch to Local") {
                    companion.activateStandaloneMode(state: state)
                }
                .controlSize(.small)
                Spacer()
                DestructiveActionButton(
                    title: "Unpair Host",
                    icon: nil,
                    confirmationTitle: "Unpair Remote Host?",
                    confirmationMessage: "Removes the saved host token from this Mac's Keychain and returns to Standalone mode.",
                    confirmButtonTitle: "Unpair",
                    style: .bordered,
                    controlSize: .small,
                    action: {
                        RemoteEventStream.shared.stop()
                        roleStore.clearRemotePairing()
                        ArtworkCacheEngine.clearMemoryCache()
                        StorageManager.shared.resetAndRefreshForRoleChange()
                        ModelCatalogService.shared.resetAndRefreshForRoleChange()
                        HostCompanionService.shared.reloadAllClientStores(state: state)
                    }
                )
            }
        }
    }

    private func handleRoleSelection(_ next: CadenceOperatingRole) {
        switch next {
        case .standalone:
            companion.activateStandaloneMode(state: state)
        case .host:
            companion.activateHostMode(state: state)
        case .client:
            if roleStore.profile != nil && CompanionKeychainStore.loadToken() != nil {
                companion.activateExistingClientMode(state: state)
            } else {
                openPairSheet()
            }
        }
    }

    private func openPairSheet() {
        showPairSheet = true
    }

    private func copyText(_ s: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(s, forType: .string)
    }

    private func tlsMismatchBanner(actualFingerprint: String) -> some View {
        let prefix = String(actualFingerprint.prefix(23))
        return VStack(alignment: .leading, spacing: 6) {
            Text("Host TLS certificate changed")
                .font(.caption)
                .fontWeight(.semibold)
                .foregroundColor(.orange)
            Text("The remote Host is now presenting SHA-256 \(prefix)… (for example after upgrading to a Local Root CA or regenerating its certificate).")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
                .help(actualFingerprint)
            Button("Trust New Certificate & Reconnect") {
                roleStore.updatePinnedCertSHA256(actualFingerprint)
                RemoteTransportClient.shared.reconnectAfterTrustUpdate()
                RemoteEventStream.shared.stop()
                RemoteEventStream.shared.start()
                companion.testRemoteConnection()
                HostCompanionService.shared.reloadAllClientStores(state: state)
                WebRemoteService.shared.refresh()
            }
            .controlSize(.small)
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(Color.orange.opacity(0.10))
        .cornerRadius(8)
    }
}
