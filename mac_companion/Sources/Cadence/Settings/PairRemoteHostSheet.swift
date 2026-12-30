import SwiftUI

/// Modal pairing sheet with live Bonjour/mDNS discovery (`_cadence._tcp`), automatic FQDN -> .local -> IP
/// fallback ordering, TLS SHA-256 fingerprint pinning, and manual URL entry for Tailscale/remote hosts.
struct PairRemoteHostSheet: View {
    @ObservedObject var state: AppStateManager
    @Binding var isPresented: Bool
    @StateObject private var browser = BonjourHostBrowser()

    @State private var pairHostURL: String
    @State private var extraFallbackURLs: [String] = []
    @State private var pairCode: String = ""
    @State private var probedFingerprint: String = ""
    @State private var probedSystemTrusted: Bool = false
    @State private var trustSelfSigned: Bool = false
    @State private var pairError: String = ""
    @State private var isPairing: Bool = false
    @State private var selectedDiscoveredId: String? = nil

    init(state: AppStateManager, isPresented: Binding<Bool>, initialURL: String = "") {
        self.state = state
        self._isPresented = isPresented
        self._pairHostURL = State(initialValue: initialURL)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            Text("Pair With a Remote Continuum Host")
                .font(.title3)
                .fontWeight(.bold)
            Text("Select a Continuum Host discovered on your local network or enter an HTTPS URL (LAN, custom FQDN, or Tailscale), then paste the 8-character Mac Companion code.")
                .font(.caption)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)

            discoveredHostsSection
            manualEntryGrid
            tlsStatusSection

            if !pairError.isEmpty {
                Text(pairError)
                    .font(.caption)
                    .foregroundColor(.red)
                    .fixedSize(horizontal: false, vertical: true)
            }

            HStack {
                Button("Cancel") { isPresented = false }
                    .keyboardShortcut(.cancelAction)
                Spacer()
                Button(isPairing ? "Pairing…" : "Pair & Connect") { performPair() }
                    .buttonStyle(.borderedProminent)
                    .disabled(isPairing
                              || pairHostURL.trimmingCharacters(in: .whitespaces).isEmpty
                              || pairCode.trimmingCharacters(in: .whitespaces).isEmpty)
            }
        }
        .padding(20)
        .frame(width: 520)
        .onAppear { browser.start() }
        .onDisappear { browser.stop() }
    }

    private var discoveredHostsSection: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack {
                Text("Discovered on Local Network (Bonjour / mDNS):")
                    .font(.cadenceSystem(size: 9.5, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Spacer()
                if browser.isScanning {
                    ProgressView().controlSize(.mini)
                }
                Button("Rescan") { browser.start() }
                    .controlSize(.mini)
            }
            if !browser.errorMessage.isEmpty {
                Text(browser.errorMessage)
                    .font(.caption2)
                    .foregroundColor(.orange)
                    .fixedSize(horizontal: false, vertical: true)
            } else if browser.hosts.isEmpty {
                Text("Scanning for _cadence._tcp hosts… (Hosts on Tailscale or another VLAN can be entered manually below.)")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            } else {
                VStack(spacing: 6) {
                    ForEach(browser.hosts) { host in
                        discoveredHostRow(host)
                    }
                }
            }
        }
        .padding(10)
        .background(state.currentTheme.insetFill)
        .cornerRadius(8)
    }

    private func discoveredHostRow(_ host: DiscoveredCadenceHost) -> some View {
        let isSelected = selectedDiscoveredId == host.id
        return Button(action: { selectDiscoveredHost(host) }) {
            HStack(spacing: 8) {
                Image(systemName: host.hostOS.lowercased() == "linux" ? "shippingbox.fill" : "macmini.fill")
                    .foregroundColor(isSelected ? state.currentTheme.actionTint : .cadenceSecondaryText)
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 6) {
                        Text(host.name).font(.caption).fontWeight(.semibold).lineLimit(1)
                        if !host.fqdn.isEmpty {
                            Text("FQDN").font(.system(size: 8.5, weight: .bold))
                                .padding(.horizontal, 4).padding(.vertical, 1)
                                .background(Color.green.opacity(0.15)).foregroundColor(.green)
                                .cornerRadius(4)
                        }
                    }
                    Text(host.subtitleSummary)
                        .font(.system(size: 10, design: .monospaced))
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                        .truncationMode(.middle)
                }
                Spacer()
                if isSelected {
                    Image(systemName: "checkmark.circle.fill")
                        .foregroundColor(state.currentTheme.actionTint)
                }
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 6)
            .background(isSelected ? state.currentTheme.actionTint.opacity(0.12) : Color.clear)
            .cornerRadius(6)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
    }

    private var manualEntryGrid: some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 10) {
            GridRow {
                Text("Host URL:")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
                HStack(spacing: 6) {
                    TextField("https://MacStudio.local:8765 or https://192.168.1.105:8765", text: $pairHostURL)
                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                        .onChange(of: pairHostURL) { _ in
                            pairError = ""
                        }
                    Button("Check TLS") { probeHostCert() }
                        .controlSize(.small)
                        .disabled(pairHostURL.trimmingCharacters(in: .whitespaces).isEmpty || isPairing)
                }
            }
            GridRow {
                Text("Pairing Code:")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
                TextField("XXXX-XXXX", text: $pairCode)
                    .textFieldStyle(NeutralRoundedTextFieldStyle())
                    .font(.system(.body, design: .monospaced))
            }
        }
    }

    @ViewBuilder
    private var tlsStatusSection: some View {
        if !probedFingerprint.isEmpty && !probedSystemTrusted {
            VStack(alignment: .leading, spacing: 6) {
                Text("Self-Signed LAN Certificate Detected")
                    .font(.caption)
                    .fontWeight(.semibold)
                    .foregroundColor(.orange)
                Text("SHA-256: \(probedFingerprint)")
                    .font(.system(size: 10, design: .monospaced))
                    .textSelection(.enabled)
                Toggle("Trust and pin this host's certificate fingerprint", isOn: $trustSelfSigned)
                    .font(.caption)
            }
            .padding(10)
            .background(Color.orange.opacity(0.08))
            .cornerRadius(8)
        } else if probedSystemTrusted {
            Label("TLS certificate trusted by macOS.", systemImage: "checkmark.shield.fill")
                .font(.caption)
                .foregroundColor(.green)
        }
    }

    private func selectDiscoveredHost(_ host: DiscoveredCadenceHost) {
        selectedDiscoveredId = host.id
        pairHostURL = host.primaryURL
        extraFallbackURLs = host.fallbackURLs
        probedFingerprint = ""
        probedSystemTrusted = false
        trustSelfSigned = false
        pairError = ""
        probeHostCert()
    }

    private func probeHostCert() {
        let url = pairHostURL.trimmingCharacters(in: .whitespacesAndNewlines)
        pairError = ""
        let fallbacks = extraFallbackURLs
        DispatchQueue.global(qos: .userInitiated).async {
            var res = RemoteTransportClient.shared.probeCertificateFingerprint(baseURL: url)
            var workingURL = url
            // If primary (.local or FQDN) failed to resolve, automatically test IP/fallback URL!
            if res.fingerprint.isEmpty && !res.systemTrusted {
                for alt in fallbacks {
                    let altRes = RemoteTransportClient.shared.probeCertificateFingerprint(baseURL: alt)
                    if altRes.systemTrusted || !altRes.fingerprint.isEmpty {
                        res = altRes
                        workingURL = alt
                        break
                    }
                }
            }
            DispatchQueue.main.async {
                if workingURL != url {
                    self.extraFallbackURLs = [url] + fallbacks.filter { $0 != workingURL }
                    self.pairHostURL = workingURL
                }
                self.probedFingerprint = res.fingerprint
                self.probedSystemTrusted = res.systemTrusted
                if res.fingerprint.isEmpty, let err = res.error {
                    self.pairError = err
                }
            }
        }
    }

    private func performPair() {
        let url = pairHostURL.trimmingCharacters(in: .whitespacesAndNewlines)
        let code = pairCode.trimmingCharacters(in: .whitespacesAndNewlines)
        guard url.lowercased().hasPrefix("https://") || url.contains("127.0.0.1") || url.contains("localhost") else {
            pairError = "Use an https:// URL (built-in HTTPS, Tailscale Serve, or Caddy) for Mac Companion connections."
            return
        }
        isPairing = true
        pairError = ""
        let pinned = trustSelfSigned ? probedFingerprint : ""
        let fallbacks = extraFallbackURLs
        DispatchQueue.global(qos: .userInitiated).async {
            if pinned.isEmpty && !self.probedSystemTrusted {
                let probe = RemoteTransportClient.shared.probeCertificateFingerprint(baseURL: url)
                if !probe.systemTrusted && !probe.fingerprint.isEmpty {
                    DispatchQueue.main.async {
                        self.isPairing = false
                        self.probedFingerprint = probe.fingerprint
                        self.probedSystemTrusted = false
                        self.pairError = "Verify the SHA-256 fingerprint above and check Trust to pin this self-signed certificate."
                    }
                    return
                }
            }

            let result = RemoteTransportClient.shared.pair(
                baseURL: url,
                code: code,
                trustedFingerprint: pinned,
                extraFallbackURLs: fallbacks
            )
            DispatchQueue.main.async {
                self.isPairing = false
                switch result {
                case .success(let paired):
                    WebRemoteService.shared.stop()
                    PythonIPCWorker.shared.stop()
                    ArtworkCacheEngine.clearMemoryCache()
                    CadenceHostRoleStore.shared.savePairing(profile: paired.profile, token: paired.token, activateClient: true)
                    StorageManager.shared.resetAndRefreshForRoleChange()
                    ModelCatalogService.shared.resetAndRefreshForRoleChange()
                    ThemeManager.shared.reloadThemeForRoleChange()
                    RemoteEventStream.shared.start()
                    HostCompanionService.shared.syncActiveThemeToHost()
                    HostCompanionService.shared.testRemoteConnection()
                    self.isPresented = false
                    HostCompanionService.shared.reloadAllClientStores(state: self.state)
                    WebRemoteService.shared.refresh()
                case .failure(let err):
                    let latestFP = RemoteTransportClient.shared.lastObservedFingerprint
                    if !latestFP.isEmpty && !pinned.isEmpty && latestFP.uppercased() != pinned.uppercased() {
                        self.probedFingerprint = latestFP
                        self.probedSystemTrusted = false
                        self.trustSelfSigned = false
                        self.pairError = "Host certificate changed (new SHA-256 shown above). Verify, check Trust, and click Pair & Connect again."
                    } else {
                        self.pairError = err.localizedDescription
                    }
                }
            }
        }
    }
}
