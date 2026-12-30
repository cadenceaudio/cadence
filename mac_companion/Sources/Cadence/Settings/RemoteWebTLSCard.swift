import SwiftUI

/// HTTPS switch for Remote Web Access: 2-tier Local Root CA + signed server certificate.
struct RemoteWebTLSCard: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject var web: WebRemoteService
    @State private var confirmRegenerate = false

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("HTTPS").font(.cadenceSystem(size: 9.5, weight: .bold)).foregroundColor(.cadenceSecondaryText)
            Toggle("Use HTTPS (local Root CA + server certificate)", isOn: $web.tls).font(.caption)
                .onChange(of: web.tls) { _ in web.save() }
            Text("Encrypts traffic so others on your Wi-Fi cannot read the pairing key. Install the Continuum Local CA once in macOS System Keychain (Always Trust, then restart Chromium/Electron apps) or iOS Certificate Trust Settings.")
                .font(.caption2).foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
            if web.tls && !web.tlsFingerprint.isEmpty { certificateDetails }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14).themeCard(theme: state.currentTheme)
        .alert("Create a new server certificate?", isPresented: $confirmRegenerate) {
            Button("Cancel", role: .cancel) {}
            Button("Create New Certificate", role: .destructive) { web.regenerateCertificate() }
        } message: { Text("The Continuum Local CA is kept, so devices that already trust it will not warn again. Browsers using a one-time exception will need to accept the new certificate.") }
    }

    private var certificateDetails: some View {
        let canDownload = !web.tlsCAPath.isEmpty || !web.tlsCADerB64.isEmpty || CadenceHostRoleStore.shared.isClientMode
        let sansJoined = web.tlsSANs.joined(separator: ", ")
        return VStack(alignment: .leading, spacing: 6) {
            Grid(alignment: .topLeading, horizontalSpacing: 8, verticalSpacing: 4) {
                if let exp = web.tlsExpires {
                    GridRow {
                        Text("Expires:").font(.caption).foregroundColor(.cadenceSecondaryText)
                        Text(exp, style: .date).font(.caption).lineLimit(1).fixedSize()
                    }
                }
                GridRow {
                    Text("Fingerprint:").font(.caption).foregroundColor(.cadenceSecondaryText)
                    Text(web.tlsFingerprint).font(.system(.caption2, design: .monospaced))
                        .textSelection(.enabled).help(web.tlsFingerprint)
                        .fixedSize(horizontal: false, vertical: true)
                }
                if !web.tlsCAFingerprint.isEmpty {
                    GridRow {
                        Text("CA Fingerprint:").font(.caption).foregroundColor(.cadenceSecondaryText)
                        Text(web.tlsCAFingerprint).font(.system(.caption2, design: .monospaced))
                            .textSelection(.enabled).help(web.tlsCAFingerprint)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
                if !sansJoined.isEmpty {
                    GridRow {
                        Text("Covers (SANs):").font(.caption).foregroundColor(.cadenceSecondaryText)
                        Text(sansJoined).font(.system(.caption2, design: .monospaced))
                            .textSelection(.enabled).help(sansJoined)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
            HStack(spacing: 8) {
                Button("Download Certificate…") { web.exportCertificate() }
                    .controlSize(.small)
                    .disabled(!canDownload)
                Button("Create New Certificate…") { confirmRegenerate = true }
                    .controlSize(.small)
            }
        }
    }
}
