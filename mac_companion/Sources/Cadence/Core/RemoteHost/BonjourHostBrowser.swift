import Darwin
import Foundation

/// A Continuum Host discovered on the local network via Bonjour / mDNS (`_cadence._tcp`).
public struct DiscoveredCadenceHost: Identifiable, Equatable {
    public let id: String
    public let name: String
    public let port: Int
    public let scheme: String
    public let localHostname: String
    public let ipAddress: String
    public let fqdn: String
    public let tailscaleURL: String
    public let version: String
    public let hostOS: String
    public let fingerprintPrefix: String

    /// Ordered candidate URLs: custom FQDN -> mDNS .local -> LAN IPv4 -> Tailscale MagicDNS.
    public var orderedURLs: [String] {
        var out: [String] = []
        let add: (String) -> Void = { raw in
            let clean = raw.trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
            if !clean.isEmpty && !out.contains(clean) { out.append(clean) }
        }
        if !fqdn.isEmpty {
            if fqdn.lowercased().hasPrefix("http://") || fqdn.lowercased().hasPrefix("https://") {
                add(fqdn)
            } else {
                add("\(scheme)://\(fqdn)")
            }
        }
        if !localHostname.isEmpty {
            add("\(scheme)://\(localHostname):\(port)")
        }
        if !ipAddress.isEmpty {
            add("\(scheme)://\(ipAddress):\(port)")
        }
        if !tailscaleURL.isEmpty {
            add(tailscaleURL)
        }
        return out
    }

    public var primaryURL: String {
        orderedURLs.first ?? ""
    }

    public var fallbackURLs: [String] {
        Array(orderedURLs.dropFirst())
    }

    public var subtitleSummary: String {
        var parts: [String] = []
        if !primaryURL.isEmpty { parts.append(primaryURL) }
        if !ipAddress.isEmpty && !primaryURL.contains(ipAddress) {
            parts.append("IP \(ipAddress)")
        }
        if !tailscaleURL.isEmpty { parts.append("Tailscale ready") }
        if !version.isEmpty { parts.append("v\(version)") }
        return parts.joined(separator: " · ")
    }
}

/// Discovers Continuum Hosts advertising `_cadence._tcp` on the local network via Bonjour.
public final class BonjourHostBrowser: NSObject, ObservableObject, NetServiceBrowserDelegate, NetServiceDelegate {
    @Published public private(set) var hosts: [DiscoveredCadenceHost] = []
    @Published public private(set) var isScanning: Bool = false
    @Published public private(set) var errorMessage: String = ""

    private let browser = NetServiceBrowser()
    private var resolving: [NetService] = []

    public override init() {
        super.init()
        browser.delegate = self
    }

    public func start() {
        stop()
        DispatchQueue.main.async {
            self.hosts = []
            self.errorMessage = ""
            self.isScanning = true
        }
        browser.searchForServices(ofType: "_cadence._tcp.", inDomain: "local.")
    }

    public func stop() {
        browser.stop()
        for svc in resolving {
            svc.stop()
            svc.delegate = nil
        }
        resolving.removeAll()
        DispatchQueue.main.async {
            self.isScanning = false
        }
    }

    // MARK: - NetServiceBrowserDelegate

    public func netServiceBrowser(_ browser: NetServiceBrowser, didFind service: NetService, moreComing: Bool) {
        service.delegate = self
        resolving.append(service)
        service.resolve(withTimeout: 6.0)
    }

    public func netServiceBrowser(_ browser: NetServiceBrowser, didRemove service: NetService, moreComing: Bool) {
        resolving.removeAll { $0 == service }
        let name = service.name
        DispatchQueue.main.async {
            self.hosts.removeAll { $0.id == name }
        }
    }

    public func netServiceBrowser(_ browser: NetServiceBrowser, didNotSearch errorDict: [String: NSNumber]) {
        DispatchQueue.main.async {
            self.isScanning = false
            self.errorMessage = "Local network discovery unavailable (check macOS Local Network permission)."
        }
    }

    // MARK: - NetServiceDelegate

    public func netServiceDidResolveAddress(_ sender: NetService) {
        let txt = Self.parseTXTRecord(sender.txtRecordData())
        let scheme = (txt["scheme"] ?? "https").lowercased() == "http" ? "http" : "https"
        let port = sender.port > 0 ? sender.port : 8765
        let resolvedHost = (sender.hostName ?? "").trimmingCharacters(in: CharacterSet(charactersIn: "."))
        let localHost = (txt["host"]?.isEmpty == false ? txt["host"]! : resolvedHost)
        let resolvedIP = Self.firstIPv4Address(from: sender.addresses ?? [])
        let ipAddr = (txt["ip"]?.isEmpty == false ? txt["ip"]! : resolvedIP)

        let discovered = DiscoveredCadenceHost(
            id: sender.name,
            name: sender.name,
            port: port,
            scheme: scheme,
            localHostname: localHost,
            ipAddress: ipAddr,
            fqdn: txt["fqdn"] ?? "",
            tailscaleURL: txt["ts"] ?? "",
            version: txt["ver"] ?? "",
            hostOS: txt["os"] ?? "",
            fingerprintPrefix: txt["fp"] ?? ""
        )

        DispatchQueue.main.async {
            if let idx = self.hosts.firstIndex(where: { $0.id == discovered.id }) {
                self.hosts[idx] = discovered
            } else {
                self.hosts.append(discovered)
                self.hosts.sort { $0.name.localizedCaseInsensitiveCompare($1.name) == .orderedAscending }
            }
        }
    }

    public func netService(_ sender: NetService, didNotResolve errorDict: [String: NSNumber]) {
        resolving.removeAll { $0 == sender }
    }

    // MARK: - Helpers

    private static func parseTXTRecord(_ data: Data?) -> [String: String] {
        guard let data = data else { return [:] }
        let dict = NetService.dictionary(fromTXTRecord: data)
        var out: [String: String] = [:]
        for (k, v) in dict {
            if let str = String(data: v, encoding: .utf8) {
                out[k.lowercased()] = str
            }
        }
        return out
    }

    private static func firstIPv4Address(from addresses: [Data]) -> String {
        for addrData in addresses {
            var ip = ""
            addrData.withUnsafeBytes { ptr in
                guard let sa = ptr.baseAddress?.assumingMemoryBound(to: sockaddr.self),
                      sa.pointee.sa_family == sa_family_t(AF_INET) else { return }
                var sin = ptr.baseAddress!.assumingMemoryBound(to: sockaddr_in.self).pointee
                var buf = [CChar](repeating: 0, count: Int(INET_ADDRSTRLEN))
                if inet_ntop(AF_INET, &sin.sin_addr, &buf, socklen_t(INET_ADDRSTRLEN)) != nil {
                    ip = String(cString: buf)
                }
            }
            if !ip.isEmpty && !ip.hasPrefix("127.") {
                return ip
            }
        }
        return ""
    }
}
