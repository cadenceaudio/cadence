import SwiftUI
import AppKit
import CoreImage.CIFilterBuiltins

/// Settings pane for browser-based remote control (LAN + Tailscale), pairing and connection history.
struct RemoteWebAccessView: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject var web = WebRemoteService.shared
    @ObservedObject var alertsService = WebAlertsService.shared
    @State private var showKey = false
    @State private var confirmRotate = false

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                header
                HostConnectionSettingsView(state: state)
                serverCard
                if web.enabled {
                    pairingCard
                    devicesCard
                    alertsCard
                    networkCard
                    RemoteWebTLSCard(state: state, web: web)
                    ArtworkCacheCard(state: state)
                    historyCard
                }
            }
            .padding(20)
        }
        .onAppear { web.refresh(); alertsService.start() }
        .alert("Create a new pairing key?", isPresented: $confirmRotate) {
            Button("Cancel", role: .cancel) {}
            Button("Create New Key", role: .destructive) { web.rotateKey() }
        } message: { Text("Every browser and device that is already paired will be signed out.") }
    }

    private var header: some View {
        HStack(alignment: .top, spacing: 12) {
            VStack(alignment: .leading, spacing: 3) {
                Text("Remote Web Access").font(.title3).fontWeight(.bold)
                Text("Control Continuum from any browser on your home network or Tailscale. Access needs the pairing key and an allowed network.")
                    .font(.caption).foregroundColor(.cadenceSecondaryText)
            }
            Spacer()
            HelpSheetButton(state: state, topic: .remoteWeb)
        }
    }

    private var serverCard: some View {
        let isClient = CadenceHostRoleStore.shared.isClientMode
        return VStack(alignment: .leading, spacing: 10) {
            if isClient {
                Text("Managing Web UI settings on your remote Continuum Host (iPad / iPhone / browser access).")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
            HStack {
                Toggle("Allow remote web access", isOn: Binding(get: { web.enabled }, set: { on in
                    web.enabled = on; web.save(); if !isClient { if on { web.start() } else { web.stop() } }
                })).toggleStyle(.switch)
                Spacer()
                Text(web.isRunning ? "Running" : "Stopped").font(.caption).fontWeight(.semibold)
                    .foregroundColor(web.isRunning ? .green : .secondary)
            }
            if web.enabled {
                HStack {
                    Text("Port:").font(.caption).foregroundColor(.cadenceSecondaryText)
                    TextField("8765", value: $web.port, formatter: NumberFormatter()).frame(width: 80)
                    Button("Apply") { web.save() }.controlSize(.small)
                }
                if !web.message.isEmpty { Text(web.message).font(.caption).foregroundColor(.cadenceSecondaryText) }
            }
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
        }
        .padding(14).themeCard(theme: state.currentTheme)
    }

    private var pairingCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            Text("Pair a Browser:").font(.cadenceSystem(size: 9.5, weight: .bold)).foregroundColor(.cadenceSecondaryText)
            HStack(alignment: .top, spacing: 16) {
                if let qr = Self.qrImage(web.pairURL) {
                    Image(nsImage: qr).interpolation(.none).resizable().frame(width: 130, height: 130)
                        .padding(6).background(Color.white).cornerRadius(8)
                }
                VStack(alignment: .leading, spacing: 8) {
                    Text(showKey ? web.pairURL : web.url + "  (key hidden)")
                        .font(.system(.caption, design: .monospaced)).textSelection(.enabled).lineLimit(3)
                    HStack {
                        Button("Copy Pairing Link") { copy(web.pairURL) }
                        Button("Open") { if let u = URL(string: web.pairURL) { NSWorkspace.shared.open(u) } }
                        Button(showKey ? "Hide" : "Show") { showKey.toggle() }
                    }.controlSize(.small)
                    Toggle("Save URL and key to iCloud Drive", isOn: $web.icloudMirror).font(.caption)
                        .onChange(of: web.icloudMirror) { _ in web.save() }
                    if web.icloudMirror {
                        Text(web.icloudPath).font(.system(size: 10, design: .monospaced)).foregroundColor(.cadenceSecondaryText).lineLimit(2)
                    }
                    Button("Create New Key…") { confirmRotate = true }.controlSize(.small)
                }
            }
        }
        .padding(14).themeCard(theme: state.currentTheme)
    }

    private var devicesCard: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Text("Paired Devices:").font(.cadenceSystem(size: 9.5, weight: .bold)).foregroundColor(.cadenceSecondaryText)
                Spacer()
                Button("Pair a New Device") { web.createPairCode() }.controlSize(.small)
                if !web.pairedDevices.isEmpty {
                    DestructiveActionButton(
                        title: "Sign Out All",
                        icon: nil,
                        confirmationTitle: "Sign Out All Devices?",
                        confirmationMessage: "This will revoke all active web sessions across all paired devices.",
                        confirmButtonTitle: "Sign Out All",
                        style: .bordered,
                        controlSize: .small,
                        action: { web.revokeAllDevices() }
                    )
                }
            }
            if let exp = web.pairExpires, exp > Date(), !web.pairCode.isEmpty {
                HStack(alignment: .center, spacing: 16) {
                    if let qr = Self.qrImage(web.pairLink) {
                        Image(nsImage: qr).interpolation(.none).resizable().frame(width: 110, height: 110)
                            .padding(5).background(Color.white).cornerRadius(8)
                    }
                    VStack(alignment: .leading, spacing: 4) {
                        Text(web.pairCode).font(.system(size: 28, weight: .bold, design: .monospaced)).textSelection(.enabled)
                        Text("Scan the code, or type it on the sign-in page. Works once, expires \(exp, style: .relative).")
                            .font(.caption).foregroundColor(.cadenceSecondaryText)
                    }
                }
            }
            if web.pairedDevices.isEmpty { Text("No devices paired with a code yet.").font(.caption).foregroundColor(.cadenceSecondaryText) }
            ForEach(web.pairedDevices) { d in
                PairedDeviceRow(
                    device: d,
                    onToggleEdit: { web.setDeviceEdit(d.id, canEdit: $0) },
                    onRevoke: { web.revokeDevice(d.id) }
                )
            }
        }
        .padding(14).themeCard(theme: state.currentTheme)
    }

    private var alertsCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("Alerts:").font(.cadenceSystem(size: 9.5, weight: .bold)).foregroundColor(.cadenceSecondaryText)
                Spacer()
                Button("Refresh") { alertsService.poll() }.controlSize(.small)
            }
            Text("Notify me when:").font(.caption).foregroundColor(.cadenceSecondaryText)
            ForEach(alertsService.kinds, id: \.key) { k in
                Toggle(k.label, isOn: Binding(get: { !alertsService.muted.contains(k.key) },
                                              set: { alertsService.setMuted(k.key, !$0) })).font(.caption)
            }
            Divider()
            if alertsService.alerts.isEmpty { Text("No alerts.").font(.caption).foregroundColor(.cadenceSecondaryText) }
            ForEach(alertsService.alerts.prefix(8)) { a in
                HStack(alignment: .top) {
                    Text(Date(timeIntervalSince1970: a.ts), style: .time).foregroundColor(.cadenceSecondaryText).frame(width: 64, alignment: .leading)
                    Text(a.text)
                }.font(.system(size: 10.5, design: .monospaced))
            }
        }
        .padding(14).themeCard(theme: state.currentTheme)
    }

    private var networkCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Allowed Networks:").font(.cadenceSystem(size: 9.5, weight: .bold)).foregroundColor(.cadenceSecondaryText)
            Text("One subnet per line. Requests from anywhere else are refused. Defaults cover this Mac, home networks and Tailscale (100.64.0.0/10).")
                .font(.caption).foregroundColor(.cadenceSecondaryText)
            Toggle("Tailscale only (refuse home-network connections)", isOn: $web.tailscaleOnly).font(.caption)
                .onChange(of: web.tailscaleOnly) { _ in web.save() }
            TextEditor(text: $web.subnetsText).font(.system(size: 11, design: .monospaced)).frame(height: 110)
            DisclosureGroup("Tailscale HTTPS (optional)") {
                VStack(alignment: .leading, spacing: 8) {
                    Text("Publishes the page at your tailnet name with HTTPS, and checks your Tailscale login.")
                        .font(.caption).foregroundColor(.cadenceSecondaryText)
                    Toggle("Require this Tailscale login", isOn: $web.trustTailscaleServe).font(.caption)
                    TextField("you@example.com", text: $web.tailscaleOwner).textFieldStyle(NeutralRoundedTextFieldStyle())
                    HStack {
                        Button("Enable HTTPS") { web.tailscaleServe(enable: true) }
                        Button("Remove HTTPS") { web.tailscaleServe(enable: false) }
                    }.controlSize(.small)
                }.padding(.top, 6)
            }.font(.caption)
            Button("Save Network Settings") { web.save() }.controlSize(.small)
        }
        .padding(14).themeCard(theme: state.currentTheme)
    }

    private var historyCard: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("Connection History:").font(.cadenceSystem(size: 9.5, weight: .bold)).foregroundColor(.cadenceSecondaryText)
                Spacer()
                Button("Refresh") { web.loadLog() }.controlSize(.small)
                DestructiveActionButton(
                    title: "Clear",
                    icon: nil,
                    confirmationTitle: "Clear Connection History?",
                    confirmationMessage: "All past remote web connection logs will be permanently deleted.",
                    confirmButtonTitle: "Clear History",
                    style: .bordered,
                    controlSize: .small,
                    action: { web.clearLog() }
                )
            }
            if web.devices.isEmpty { Text("No connections yet.").font(.caption).foregroundColor(.cadenceSecondaryText) }
            ForEach(web.devices) { d in
                HStack {
                    Text(d.device).fontWeight(.semibold)
                    Text(d.ip).foregroundColor(.cadenceSecondaryText)
                    Spacer()
                    Text(d.lastSeen).font(.caption).foregroundColor(.cadenceSecondaryText)
                    if d.failed > 0 { Text("\(d.failed) failed").font(.caption).foregroundColor(.red) }
                }.font(.caption)
            }
            Divider()
            ForEach(web.entries.prefix(40)) { e in
                HStack(spacing: 8) {
                    Text(e.ts).foregroundColor(.cadenceSecondaryText).frame(width: 140, alignment: .leading)
                    Text("\(e.device) · \(e.ip)").frame(width: 190, alignment: .leading)
                    Text(e.action).lineLimit(1)
                    Spacer()
                    Text(e.result.replacingOccurrences(of: "_", with: " ") + (e.count > 1 ? " ×\(e.count)" : ""))
                        .foregroundColor(e.result == "ok" ? .green : .red)
                }.font(.system(size: 10.5, design: .monospaced))
            }
        }
        .padding(14).themeCard(theme: state.currentTheme)
    }

    private func copy(_ s: String) {
        NSPasteboard.general.clearContents(); NSPasteboard.general.setString(s, forType: .string)
    }

    static func qrImage(_ text: String) -> NSImage? {
        guard !text.isEmpty else { return nil }
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(text.utf8)
        guard let out = filter.outputImage?.transformed(by: CGAffineTransform(scaleX: 8, y: 8)) else { return nil }
        let rep = NSCIImageRep(ciImage: out)
        let img = NSImage(size: rep.size)
        img.addRepresentation(rep)
        return img
    }
}
