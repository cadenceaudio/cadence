import AppKit
import Foundation
import SwiftUI
import UniformTypeIdentifiers

/// Supervises the Python remote-web server (`cli_actions.py --web-server`) and mirrors its settings.
/// All Python IPC runs off the main thread; published state is updated on the main queue.
public final class WebRemoteService: ObservableObject {
    public static let shared = WebRemoteService()

    public struct AccessEntry: Identifiable {
        public let id = UUID()
        let ts: String, ip: String, device: String, action: String, result: String, count: Int
    }
    public struct DeviceSummary: Identifiable {
        public var id: String { ip + device }
        let ip: String, device: String, lastSeen: String, ok: Int, failed: Int
    }

    @Published public var enabled = false
    @Published public var port = 8765
    @Published public var subnetsText = ""
    @Published public var trustTailscaleServe = false
    @Published public var tailscaleOwner = ""
    @Published public var icloudMirror = true
    @Published public var tailscaleOnly = false
    @Published public var tls = false
    @Published public var tlsFingerprint = ""
    @Published public var tlsCAFingerprint = ""
    @Published public var tlsExpires: Date? = nil
    @Published public var tlsCertPath = ""
    @Published public var tlsCAPath = ""
    @Published public var tlsCADerB64 = ""
    @Published public var tlsSANs: [String] = []
    @Published public var url = ""
    @Published public var pairURL = ""
    @Published public var icloudPath = ""
    @Published public var isRunning = false
    @Published public var message = ""
    @Published public var entries: [AccessEntry] = []
    @Published public var devices: [DeviceSummary] = []
    public struct PairedDevice: Identifiable { public let id: String; let name: String; let lastSeen: Date; let canEdit: Bool }
    @Published public var pairedDevices: [PairedDevice] = []
    @Published public var pairCode = ""
    @Published public var pairLink = ""
    @Published public var pairExpires: Date? = nil

    private var process: Process?
    private var userStopped = false
    private let queue = DispatchQueue(label: "cadence.webremote", qos: .userInitiated)

    private var repoPath: String { RepoLocator.shared.repoPath }

    // MARK: IPC
    private func cli(_ args: [String], _ done: @escaping ([String: Any]) -> Void) {
        let repo = repoPath
        queue.async {
            let res = AppStateManager.runPythonSync(repoPath: repo, arguments: ["cli_actions.py"] + args)
            let line = res.output.split(separator: "\n").last(where: { $0.hasPrefix("{") }).map(String.init) ?? ""
            let obj = (try? JSONSerialization.jsonObject(with: Data(line.utf8))) as? [String: Any]
                ?? ["success": false, "error": "Internal CLI Fault (exit \(res.exitCode))"]
            DispatchQueue.main.async { done(obj) }
        }
    }

    private func apply(_ r: [String: Any]) {
        guard r["success"] as? Bool == true, let s = r["settings"] as? [String: Any] else {
            message = (r["error"] as? String) ?? "Could not read settings"; return
        }
        enabled = s["enabled"] as? Bool ?? false
        port = s["port"] as? Int ?? 8765
        subnetsText = (s["allowed_subnets"] as? [String] ?? []).joined(separator: "\n")
        trustTailscaleServe = s["trust_tailscale_serve"] as? Bool ?? false
        tailscaleOwner = s["tailscale_owner"] as? String ?? ""
        icloudMirror = s["icloud_mirror"] as? Bool ?? true
        tailscaleOnly = s["tailscale_only"] as? Bool ?? false
        tls = s["tls"] as? Bool ?? false
        url = r["url"] as? String ?? ""
        pairURL = r["pair_url"] as? String ?? ""
        icloudPath = r["icloud_path"] as? String ?? ""
        if CadenceHostRoleStore.shared.isClientMode {
            isRunning = enabled
        }
    }

    public func refresh() {
        cli(["--web-info"]) { [weak self] r in self?.apply(r) }
        loadLog()
        loadDevices()
        loadTLS()
    }

    // MARK: HTTPS (2-tier local Root CA + signed server leaf certificate)
    private func applyTLS(_ r: [String: Any]) {
        tlsFingerprint = r["fingerprint"] as? String ?? ""
        tlsCAFingerprint = r["ca_fingerprint"] as? String ?? ""
        tlsExpires = (r["expires"] as? Double).map { Date(timeIntervalSince1970: $0) }
        tlsCertPath = r["cert_path"] as? String ?? ""
        tlsCAPath = r["ca_path"] as? String ?? ""
        tlsCADerB64 = r["ca_der_b64"] as? String ?? ""
        tlsSANs = r["sans"] as? [String] ?? []
    }

    public func loadTLS() {
        cli(["--web-tls-status"]) { [weak self] r in self?.applyTLS(r) }
    }

    public func regenerateCertificate() {
        let previousFP = tlsFingerprint.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
        cli(["--web-tls-regenerate"]) { [weak self] r in
            guard let self = self else { return }
            self.applyTLS(r)
            if r["success"] as? Bool == true {
                if CadenceHostRoleStore.shared.isClientMode {
                    let profile = CadenceHostRoleStore.shared.currentSnapshot().profile
                    let currentPin = (profile?.pinnedCertSHA256 ?? "")
                        .trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
                    let newFP = self.tlsFingerprint.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
                    let baseURL = profile?.baseURL ?? ""
                    if !previousFP.isEmpty && currentPin == previousFP && !newFP.isEmpty && !baseURL.isEmpty {
                        self.queue.async { [weak self] in
                            let probe = RemoteTransportClient.shared.probeCertificateFingerprint(baseURL: baseURL)
                            let liveFP = probe.fingerprint.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
                            DispatchQueue.main.async {
                                guard let self = self else { return }
                                if liveFP == newFP || probe.systemTrusted {
                                    CadenceHostRoleStore.shared.updatePinnedCertSHA256(self.tlsFingerprint)
                                    RemoteTransportClient.shared.reconnectAfterTrustUpdate()
                                    self.message = "New server certificate created. Devices trusting the Continuum Local CA do not need to re-install it."
                                } else {
                                    self.message = "New certificate created on Host. Restart the Host server to activate it."
                                }
                                self.refresh()
                            }
                        }
                        return
                    }
                } else if self.isRunning {
                    self.restart()
                }
                self.message = "New server certificate created. Devices trusting the Continuum Local CA do not need to re-install it."
                self.refresh()
            } else {
                self.message = r["error"] as? String ?? "Could not create a certificate."
            }
        }
    }

    public func exportCertificate() {
        let savePanelBlock: (Data) -> Void = { [weak self] der in
            DispatchQueue.main.async { [weak self] in
                let panel = NSSavePanel()
                panel.title = "Save Continuum Local CA Certificate"
                panel.message = "Save the Continuum Local CA (.cer) to install in macOS System Keychain or iOS Certificate Trust Settings."
                panel.nameFieldStringValue = "cadence-ca.cer"
                panel.allowedContentTypes = [UTType(filenameExtension: "cer") ?? .data]
                panel.canCreateDirectories = true
                panel.begin { [weak self] response in
                    guard response == .OK, let dest = panel.url else { return }
                    do {
                        try der.write(to: dest, options: .atomic)
                        self?.message = "Saved certificate to \(dest.lastPathComponent)."
                    } catch {
                        self?.message = "Could not save certificate: \(error.localizedDescription)"
                    }
                }
            }
        }

        if CadenceHostRoleStore.shared.isClientMode {
            let fallbackB64 = tlsCADerB64
            queue.async { [weak self] in
                if let der = RemoteTransportClient.shared.fetchRemoteCertDER(), !der.isEmpty {
                    savePanelBlock(der)
                } else if !fallbackB64.isEmpty, let der = Data(base64Encoded: fallbackB64, options: .ignoreUnknownCharacters), !der.isEmpty {
                    savePanelBlock(der)
                } else {
                    DispatchQueue.main.async { self?.message = "No TLS certificate available on Host." }
                }
            }
            return
        }

        if !tlsCADerB64.isEmpty, let der = Data(base64Encoded: tlsCADerB64, options: .ignoreUnknownCharacters), !der.isEmpty {
            savePanelBlock(der)
            return
        }

        let path = tlsCAPath
        guard !path.isEmpty,
              let pem = try? String(contentsOfFile: path, encoding: .ascii) else {
            message = "No TLS certificate available to export."
            return
        }
        let b64 = pem.split(whereSeparator: \.isNewline)
            .filter { !$0.hasPrefix("-----") }
            .joined()
        guard let der = Data(base64Encoded: b64, options: .ignoreUnknownCharacters), !der.isEmpty else {
            message = "Could not decode TLS certificate."
            return
        }
        savePanelBlock(der)
    }

    public func save() {
        let subnets = subnetsText.split(whereSeparator: { $0 == "\n" || $0 == "," })
            .map { $0.trimmingCharacters(in: .whitespaces) }.filter { !$0.isEmpty }
        let patch: [String: Any] = ["enabled": enabled, "port": port, "allowed_subnets": subnets,
                                    "trust_tailscale_serve": trustTailscaleServe, "tailscale_owner": tailscaleOwner,
                                    "icloud_mirror": icloudMirror, "tailscale_only": tailscaleOnly, "tls": tls]
        guard let data = try? JSONSerialization.data(withJSONObject: patch),
              let json = String(data: data, encoding: .utf8) else { return }
        cli(["--web-set", json]) { [weak self] r in
            guard r["success"] as? Bool != false else {
                self?.message = r["error"] as? String ?? "Could not save settings."
                self?.refresh()  // put the controls back to what is actually saved
                return
            }
            self?.apply(r)
            self?.message = "Saved."
            self?.loadTLS()
            if self?.isRunning == true { self?.restart() }
        }
    }

    public func rotateKey() {
        cli(["--web-rotate-key"]) { [weak self] r in
            self?.apply(r)
            if r["success"] as? Bool == false {
                self?.message = r["error"] as? String ?? "Key not changed."
            } else if r["icloud_saved"] as? Bool == true {
                self?.message = "New key created and saved to iCloud Drive. Paired devices must pair again."
            } else {
                self?.message = "New key created. It was NOT saved to iCloud (\(r["icloud_error"] as? String ?? "mirroring off")). Paired devices must pair again."
            }
            self?.loadDevices()
        }
    }

    public func loadLog() {
        cli(["--web-access-log"]) { [weak self] r in
            let rows = r["entries"] as? [[String: Any]] ?? []
            self?.entries = rows.prefix(100).map {
                AccessEntry(ts: $0["ts"] as? String ?? "", ip: $0["ip"] as? String ?? "", device: $0["device"] as? String ?? "",
                            action: ($0["method"] as? String ?? "") + " " + ($0["action"] as? String ?? ""),
                            result: $0["result"] as? String ?? "", count: $0["count"] as? Int ?? 1)
            }
            let devs = r["devices"] as? [[String: Any]] ?? []
            self?.devices = devs.map {
                DeviceSummary(ip: $0["ip"] as? String ?? "", device: $0["device"] as? String ?? "",
                              lastSeen: $0["last_seen"] as? String ?? "", ok: $0["ok"] as? Int ?? 0, failed: $0["failed"] as? Int ?? 0)
            }
        }
    }

    // MARK: Per-device pairing
    public func createPairCode() {
        cli(["--web-pair-code"]) { [weak self] r in
            guard r["success"] as? Bool == true else { self?.message = "Could not create a code."; return }
            self?.pairCode = r["code"] as? String ?? ""
            let links = r["pair_urls"] as? [String: String] ?? [:]
            self?.pairLink = links["custom"] ?? links["tailscale"] ?? links["lan"] ?? ""
            self?.pairExpires = Date().addingTimeInterval(TimeInterval(r["ttl"] as? Int ?? 300))
        }
    }

    public func loadDevices() {
        cli(["--web-devices"]) { [weak self] r in
            self?.pairedDevices = (r["devices"] as? [[String: Any]] ?? []).map {
                PairedDevice(id: $0["id"] as? String ?? "", name: $0["name"] as? String ?? "Device",
                             lastSeen: Date(timeIntervalSince1970: $0["last_seen"] as? Double ?? 0),
                             canEdit: $0["can_edit"] as? Bool ?? true)
            }
        }
    }

    /// Edit lets a device change settings, delete playlists, and edit the queue; takes effect on its next request.
    public func setDeviceEdit(_ id: String, canEdit: Bool) {
        cli(["--web-set-device-edit", id, "--can-edit", canEdit ? "true" : "false"]) { [weak self] r in
            if r["success"] as? Bool != true { self?.message = "Could not change Edit for that device." }
            self?.loadDevices()
        }
    }

    public func revokeDevice(_ id: String) { cli(["--web-revoke-device", id]) { [weak self] _ in self?.loadDevices() } }
    public func revokeAllDevices() { cli(["--web-revoke-all"]) { [weak self] _ in self?.loadDevices() } }

    public func clearLog() { cli(["--web-clear-log"]) { [weak self] _ in self?.loadLog() } }

    // MARK: Process supervision
    public func startIfEnabled() {
        if CadenceHostRoleStore.shared.isClientMode {
            refresh()
            return
        }
        cli(["--web-info"]) { [weak self] r in
            self?.apply(r)
            if self?.enabled == true || CadenceHostRoleStore.shared.isHostMode {
                self?.start()
            }
        }
    }

    public func start() {
        guard !CadenceHostRoleStore.shared.isClientMode else { return }
        guard process == nil else { return }
        userStopped = false
        let task = Process()
        task.executableURL = PythonIPCClient.resolvePythonExecutable()
        task.currentDirectoryURL = URL(fileURLWithPath: repoPath)
        task.arguments = ["cli_actions.py", "--web-server"]
        task.standardInput = FileHandle.nullDevice
        let out = Pipe(), err = Pipe()
        task.standardOutput = out
        task.standardError = err
        task.terminationHandler = { [weak self] t in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.process = nil
                self.isRunning = false
                if !self.userStopped { self.message = "Remote server stopped (exit \(t.terminationStatus))." }
            }
        }
        do { try task.run() } catch { message = "Could not start the remote server."; return }
        process = task
        isRunning = true
        message = "Remote server started."
        // Drain both pipes to EOF so the child can never block on a full pipe.
        for pipe in [out, err] {
            DispatchQueue.global(qos: .utility).async { _ = pipe.fileHandleForReading.readDataToEndOfFile() }
        }
    }

    public func stop() {
        userStopped = true
        process?.terminate()
    }

    public func restart() {
        guard !CadenceHostRoleStore.shared.isClientMode else { return }
        stop()
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.6) { [weak self] in self?.start() }
    }

    // MARK: Tailscale helper (optional HTTPS front end)
    public func tailscaleServe(enable: Bool) {
        if CadenceHostRoleStore.shared.isClientMode {
            queue.async { [weak self] in
                let res = RemoteTransportClient.shared.setRemoteTailscaleServe(enable: enable)
                DispatchQueue.main.async {
                    self?.message = res.message
                    if res.ok { self?.refresh() }
                }
            }
            return
        }
        let port = self.port
        let target = tls ? "https+insecure://127.0.0.1:\(port)" : "http://127.0.0.1:\(port)"
        queue.async {
            let bin = ["/usr/local/bin/tailscale", "/opt/homebrew/bin/tailscale",
                       "/Applications/Tailscale.app/Contents/MacOS/Tailscale"].first { FileManager.default.isExecutableFile(atPath: $0) }
            var msg = "Tailscale was not found."
            if let bin = bin {
                let t = Process()
                t.executableURL = URL(fileURLWithPath: bin)
                t.arguments = enable ? ["serve", "--bg", target] : ["serve", "reset"]
                let o = Pipe(), e = Pipe()
                t.standardOutput = o; t.standardError = e
                do {
                    try t.run()
                    var od = Data(), ed = Data()
                    let g = DispatchGroup()
                    g.enter(); DispatchQueue.global().async { od = o.fileHandleForReading.readDataToEndOfFile(); g.leave() }
                    g.enter(); DispatchQueue.global().async { ed = e.fileHandleForReading.readDataToEndOfFile(); g.leave() }
                    g.wait(); t.waitUntilExit()
                    let text = String(data: od + ed, encoding: .utf8) ?? ""
                    msg = text.trimmingCharacters(in: .whitespacesAndNewlines)
                    if msg.isEmpty { msg = enable ? "Tailscale HTTPS enabled." : "Tailscale HTTPS removed." }
                } catch { msg = "Could not run Tailscale." }
            }
            DispatchQueue.main.async { self.message = msg }
        }
    }
}
