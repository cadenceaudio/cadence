import CryptoKit
import Foundation
import Network
import Security

/// HTTPS transport for Client Mode: routes CLI RPC, fast worker ops, artwork, and progress
/// to a paired remote Continuum Host (Mac Host Mode or Linux/Docker --daemon).
public final class RemoteTransportClient: NSObject, URLSessionDelegate {
    public static let shared = RemoteTransportClient()

    final class InFlightWait {
        let semaphore = DispatchSemaphore(value: 0)
        var task: URLSessionDataTask!
        var cancelReason: String?
    }

    let lock = NSLock()
    var activeRequestIds: Set<String> = []
    var activeTasks: [String: URLSessionDataTask] = [:]
    var inFlightWaits: [UUID: InFlightWait] = [:]
    var _session: URLSession?
    var _artSession: URLSession?
    var isSystemAsleep: Bool = false
    var isShuttingDown: Bool = false
    var offlineUntil: Date = .distantPast
    var offlineCooldownSeconds: TimeInterval = 10.0
    var lifecycleInstalled: Bool = false
    var sleepObserver: NSObjectProtocol?
    var wakeObserver: NSObjectProtocol?
    var pathMonitor: NWPathMonitor?

    private var transientTrustFingerprint: String?
    private var lastObservedCertFingerprint: String?
    private let pingCoalesceLock = NSLock()
    private var pingInFlight: Bool = false
    private var pingWaiters: [DispatchSemaphore] = []
    private var lastCoalescedPingResult: Result<(latencyMs: Int, hostName: String, hostOS: String, version: String, schedulerActive: Bool), Error>?

    let delegateQueue: OperationQueue = {
        let q = OperationQueue()
        q.name = "cadence.remote.transport.delegate"
        q.maxConcurrentOperationCount = 8
        q.qualityOfService = .userInitiated
        return q
    }()

    private override init() {
        super.init()
    }

    // MARK: - TLS Trust (System CA / Tailscale HTTPS + SHA-256 Pinning for Self-Signed LAN Certs)

    private static func sha256Fingerprint(of certificate: SecCertificate) -> String {
        let der = SecCertificateCopyData(certificate) as Data
        let digest = SHA256.hash(data: der)
        return digest.map { String(format: "%02X", $0) }.joined(separator: ":")
    }

    private static func normalizeFingerprint(_ raw: String) -> String {
        raw.trimmingCharacters(in: .whitespacesAndNewlines).uppercased()
    }

    public var lastObservedFingerprint: String {
        lock.lock()
        defer { lock.unlock() }
        return lastObservedCertFingerprint ?? ""
    }

    public func urlSession(
        _ session: URLSession,
        didReceive challenge: URLAuthenticationChallenge,
        completionHandler: @escaping (URLSession.AuthChallengeDisposition, URLCredential?) -> Void
    ) {
        guard challenge.protectionSpace.authenticationMethod == NSURLAuthenticationMethodServerTrust,
              let trust = challenge.protectionSpace.serverTrust else {
            completionHandler(.performDefaultHandling, nil)
            return
        }

        // Capture leaf certificate fingerprint for pairing UI / pinning checks, plus full chain for CA pins.
        var chainFPs: [String] = []
        if let chain = SecTrustCopyCertificateChain(trust) as? [SecCertificate], !chain.isEmpty {
            chainFPs = chain.map { Self.normalizeFingerprint(Self.sha256Fingerprint(of: $0)) }
            if let leafFP = chainFPs.first {
                lock.lock()
                lastObservedCertFingerprint = leafFP
                lock.unlock()
            }
        }

        // 1. Standard system-trusted CA (Tailscale HTTPS, Caddy/Cadence Local CA in System Keychain, public CA)
        var trustErr: CFError?
        if SecTrustEvaluateWithError(trust, &trustErr) {
            completionHandler(.useCredential, URLCredential(trust: trust))
            return
        }

        // 2. Pinned self-signed / Local CA certificate fingerprint (leaf or CA in chain)
        let pinned = Self.normalizeFingerprint(CadenceHostRoleStore.shared.currentSnapshot().profile?.pinnedCertSHA256 ?? "")
        lock.lock()
        let transient = Self.normalizeFingerprint(transientTrustFingerprint ?? "")
        lock.unlock()

        if !chainFPs.isEmpty && (transient == "*" || chainFPs.contains(where: { !$0.isEmpty && ($0 == pinned || $0 == transient) })) {
            completionHandler(.useCredential, URLCredential(trust: trust))
            return
        }

        completionHandler(.cancelAuthenticationChallenge, nil)
    }

    private func classifyTLSMismatch(_ error: Error) -> String? {
        let code = (error as NSError).code
        let isTLSReject = code == NSURLErrorCancelled
            || code == NSURLErrorServerCertificateUntrusted
            || code == NSURLErrorSecureConnectionFailed
        guard isTLSReject else { return nil }
        let actual = Self.normalizeFingerprint(lastObservedFingerprint)
        let pinned = Self.normalizeFingerprint(CadenceHostRoleStore.shared.currentSnapshot().profile?.pinnedCertSHA256 ?? "")
        guard !actual.isEmpty, !pinned.isEmpty, actual != pinned else { return nil }
        CadenceHostRoleStore.shared.setTLSMismatch(actual)
        return "TLS certificate fingerprint mismatch"
    }

    // MARK: - Pairing & Probe

    /// Inspects a host URL's TLS certificate and returns its SHA-256 fingerprint (for self-signed LAN hosts).
    public func probeCertificateFingerprint(baseURL: String) -> (fingerprint: String, systemTrusted: Bool, error: String?) {
        guard let url = URL(string: baseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/ ")) + "/api/companion/ping") else {
            return ("", false, "Invalid URL")
        }
        lock.lock()
        lastObservedCertFingerprint = nil
        transientTrustFingerprint = nil
        lock.unlock()

        var req = URLRequest(url: url, timeoutInterval: 8.0)
        req.httpMethod = "GET"
        let res = awaitDataTask(req, timeout: 9.0)
        let sysTrusted = (res.response != nil)
        let errMsg: String? = sysTrusted ? nil : (res.timedOut ? "Connection timed out." : res.error?.localizedDescription)

        lock.lock()
        let fp = lastObservedCertFingerprint ?? ""
        lock.unlock()
        return (fp, sysTrusted, errMsg)
    }

    public func pair(
        baseURL: String,
        code: String,
        trustedFingerprint: String = "",
        extraFallbackURLs: [String] = []
    ) -> Result<(profile: RemoteHostProfile, token: String), Error> {
        let cleanBase = baseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
        guard let url = URL(string: cleanBase + "/api/companion/pair") else {
            return .failure(NSError(domain: "CadenceRemote", code: 1, userInfo: [NSLocalizedDescriptionKey: "Invalid host URL."]))
        }

        lock.lock()
        transientTrustFingerprint = trustedFingerprint.isEmpty ? nil : trustedFingerprint
        lock.unlock()
        defer {
            lock.lock()
            transientTrustFingerprint = nil
            lock.unlock()
        }

        let hostDisplay = ProcessInfo.processInfo.hostName
        let osVer = ProcessInfo.processInfo.operatingSystemVersionString
        let appVer = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "2.0.0"
        let body: [String: Any] = [
            "code": code.trimmingCharacters(in: .whitespacesAndNewlines),
            "name": hostDisplay,
            "client_os": "macOS \(osVer)",
            "app_version": appVer,
        ]
        var req = URLRequest(url: url, timeoutInterval: 15.0)
        req.httpMethod = "POST"
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: body)

        let waitRes = awaitDataTask(req, timeout: 16.0)
        if waitRes.timedOut {
            return .failure(NSError(domain: "CadenceRemote", code: NSURLErrorTimedOut,
                                    userInfo: [NSLocalizedDescriptionKey: "Pairing request timed out."]))
        }
        if let err = waitRes.error {
            return .failure(err)
        }
        let respData = waitRes.data
        let httpStatus = waitRes.response?.statusCode ?? 0
        guard let data = respData,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return .failure(NSError(domain: "CadenceRemote", code: httpStatus,
                                    userInfo: [NSLocalizedDescriptionKey: "Invalid response from host (HTTP \(httpStatus))."]))
        }
        guard httpStatus == 200, obj["success"] as? Bool == true,
              let token = obj["token"] as? String, !token.isEmpty,
              let deviceId = obj["device_id"] as? String else {
            let msg = (obj["error"] as? String) ?? "Pairing failed (HTTP \(httpStatus))."
            return .failure(NSError(domain: "CadenceRemote", code: httpStatus, userInfo: [NSLocalizedDescriptionKey: msg]))
        }

        let serverFP = (obj["tls_fingerprint"] as? String) ?? ""
        let serverURLs = (obj["host_urls"] as? [String]) ?? []
        let pin = trustedFingerprint.isEmpty ? serverFP : trustedFingerprint
        let profile = RemoteHostProfile(
            baseURL: cleanBase,
            fallbackURLs: extraFallbackURLs + serverURLs,
            hostName: (obj["host_name"] as? String) ?? cleanBase,
            hostOS: (obj["host_os"] as? String) ?? "",
            deviceId: deviceId,
            pinnedCertSHA256: pin,
            pairedAt: Date()
        )
        return .success((profile, token))
    }

    // MARK: - Ping & Health (with coalesced single-flight LAN / IP / Tailscale failover)

    public func ping(force: Bool = true) -> Result<(latencyMs: Int, hostName: String, hostOS: String, version: String, schedulerActive: Bool), Error> {
        if force { resetOfflineCircuitBreaker() }
        if isTransportSuspended {
            return .failure(NSError(domain: "CadenceRemote", code: NSURLErrorCancelled,
                                    userInfo: [NSLocalizedDescriptionKey: "Host unreachable (system asleep)."]))
        }

        // Coalesce concurrent failover probes so simultaneous failures share a single candidate scan.
        pingCoalesceLock.lock()
        if pingInFlight {
            let waiter = DispatchSemaphore(value: 0)
            pingWaiters.append(waiter)
            pingCoalesceLock.unlock()
            _ = waiter.wait(wallTimeout: DispatchWallTime.now() + 25.0)
            pingCoalesceLock.lock()
            let shared = lastCoalescedPingResult
            pingCoalesceLock.unlock()
            return shared ?? .failure(NSError(domain: "CadenceRemote", code: 0, userInfo: [NSLocalizedDescriptionKey: "Host Unreachable"]))
        }
        pingInFlight = true
        pingCoalesceLock.unlock()

        let result = performPingScan()

        pingCoalesceLock.lock()
        lastCoalescedPingResult = result
        let waiters = pingWaiters
        pingWaiters.removeAll()
        pingInFlight = false
        pingCoalesceLock.unlock()
        for w in waiters { w.signal() }
        return result
    }

    private func performPingScan() -> Result<(latencyMs: Int, hostName: String, hostOS: String, version: String, schedulerActive: Bool), Error> {
        let candidates = CadenceHostRoleStore.shared.currentSnapshot().profile?.allCandidateURLs ?? []
        guard !candidates.isEmpty else {
            return .failure(NSError(domain: "CadenceRemote", code: 2, userInfo: [NSLocalizedDescriptionKey: "Not paired with a remote host."]))
        }
        var lastError: Error = NSError(domain: "CadenceRemote", code: 0, userInfo: [NSLocalizedDescriptionKey: "Host Unreachable"])
        var sawTLSMismatch = false
        for candidate in candidates {
            if isTransportSuspended { break }
            guard let req = authorizedRequest(baseOverride: candidate, path: "/api/companion/ping", method: "GET", timeout: 5.0) else { continue }
            let start = CFAbsoluteTimeGetCurrent()
            let res = awaitDataTask(req, timeout: 6.0)
            let ms = Int((CFAbsoluteTimeGetCurrent() - start) * 1000)

            if res.timedOut {
                lastError = NSError(domain: "CadenceRemote", code: NSURLErrorTimedOut, userInfo: [NSLocalizedDescriptionKey: "Ping timed out"])
                continue
            }
            if let err = res.error {
                if let msg = classifyTLSMismatch(err) {
                    sawTLSMismatch = true
                    lastError = NSError(domain: "CadenceRemote", code: NSURLErrorServerCertificateUntrusted, userInfo: [NSLocalizedDescriptionKey: msg])
                } else {
                    lastError = err
                }
                continue
            }
            let status = res.response?.statusCode ?? 0
            let respData = res.data
            guard status == 200, let data = respData,
                  let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                  obj["success"] as? Bool == true else {
                let msg = (respData.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }?["error"] as? String)
                    ?? "Host returned HTTP \(status)"
                let err = NSError(domain: "CadenceRemote", code: status, userInfo: [NSLocalizedDescriptionKey: msg])
                if status == 401 || status == 403 {
                    recordTransportFailure()
                    CadenceHostRoleStore.shared.updateConnectionStatus(.offline(msg))
                    return .failure(err)
                }
                lastError = err
                continue
            }

            recordTransportSuccess()
            CadenceHostRoleStore.shared.promoteActiveBaseURL(candidate)
            let ver = (obj["cadence_version"] as? String) ?? ""
            let hostName = (obj["host_name"] as? String) ?? ""
            let hostOS = (obj["host_os"] as? String) ?? ""
            let sched = (obj["scheduler"] as? [String: Any])?["active"] as? Bool ?? false
            CadenceHostRoleStore.shared.updateConnectionStatus(.connected(latencyMs: ms, hostVersion: ver))
            return .success((ms, hostName, hostOS, ver, sched))
        }
        recordTransportFailure()
        CadenceHostRoleStore.shared.updateConnectionStatus(.offline(sawTLSMismatch ? "TLS certificate changed" : "Host Unreachable"))
        return .failure(lastError)
    }

    // MARK: - Synchronous CLI RPC (replaces local Process in AppStateManager.runPythonSync)

    private static let backgroundPollFlags: Set<String> = [
        "--status", "--web-alerts", "--now-playing", "--living-context", "--prune-caches",
        "--backup-daily-check", "--daily-pulse-check",
    ]

    public func runRemoteCLI(
        arguments: [String],
        timeout: TimeInterval = 35.0,
        stdinData: Data? = nil
    ) -> (output: String, data: Data, exitCode: Int32) {
        let isBackgroundPoll = arguments.contains(where: { Self.backgroundPollFlags.contains($0) })
        if isTransportSuspended || (isBackgroundPoll && isInOfflineCooldown) {
            let msg = isTransportSuspended ? "Remote Host paused during sleep." : "Remote Continuum Host Unreachable (offline cooldown)."
            let errObj: [String: Any] = ["success": false, "error": msg]
            let data = (try? JSONSerialization.data(withJSONObject: errObj)) ?? Data()
            return (String(data: data, encoding: .utf8) ?? "", data, -1)
        }

        let effectiveTimeout = SubprocessTimeoutProfile.effectiveTimeout(for: arguments, requested: timeout)
        let first = runRemoteCLIAttempt(arguments: arguments, timeout: effectiveTimeout, stdinData: stdinData)
        if !first.transportFailed {
            return first.result
        }
        // Try automatic coalesced failover to a fallback URL (LAN IP or Tailscale) before declaring host offline.
        let fallbacks = CadenceHostRoleStore.shared.currentSnapshot().profile?.fallbackURLs ?? []
        if !fallbacks.isEmpty, !isTransportSuspended, case .success = ping(force: false) {
            return runRemoteCLIAttempt(arguments: arguments, timeout: effectiveTimeout, stdinData: stdinData).result
        }
        recordTransportFailure()
        CadenceHostRoleStore.shared.updateConnectionStatus(.offline("Host Unreachable"))
        return first.result
    }

    private func runRemoteCLIAttempt(
        arguments: [String],
        timeout: TimeInterval,
        stdinData: Data?
    ) -> (result: (output: String, data: Data, exitCode: Int32), transportFailed: Bool) {
        let reqId = UUID().uuidString
        guard var req = authorizedRequest(path: "/api/companion/rpc", method: "POST", timeout: timeout + 5.0) else {
            let msg = "{\"success\":false,\"error\":\"Remote host is not configured or token missing.\"}"
            return ((msg, Data(msg.utf8), -1), false)
        }
        var payload: [String: Any] = [
            "argv": arguments,
            "timeout": timeout,
            "request_id": reqId,
        ]
        if let stdinData = stdinData {
            payload["stdin_b64"] = stdinData.base64EncodedString()
        }
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: payload)

        let start = CFAbsoluteTimeGetCurrent()
        let waitRes = awaitDataTask(req, timeout: timeout + 8.0, requestId: reqId)
        if waitRes.timedOut {
            sendCancel(requestId: reqId)
            let errJson = "{\"success\":false,\"error\":\"Remote CLI timed out after \(Int(timeout))s\"}"
            return ((errJson, Data(errJson.utf8), -1), false)
        }

        if let err = waitRes.error {
            if classifyTLSMismatch(err) != nil {
                CadenceHostRoleStore.shared.updateConnectionStatus(.offline("TLS certificate changed"))
                let errObj: [String: Any] = ["success": false, "error": "TLS certificate fingerprint mismatch — trust the new host certificate in Settings › Host & Remote Mac Mode."]
                let data = (try? JSONSerialization.data(withJSONObject: errObj)) ?? Data()
                return ((String(data: data, encoding: .utf8) ?? "", data, -1), false)
            }
            let errObj: [String: Any] = ["success": false, "error": "Remote Continuum Host Unreachable: \(err.localizedDescription)"]
            let data = (try? JSONSerialization.data(withJSONObject: errObj)) ?? Data()
            return ((String(data: data, encoding: .utf8) ?? "", data, -1), true)
        }

        let status = waitRes.response?.statusCode ?? 0
        let respData = waitRes.data
        guard status == 200, let data = respData,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            let msg = (respData.flatMap { try? JSONSerialization.jsonObject(with: $0) as? [String: Any] }?["error"] as? String)
                ?? "Remote Host HTTP \(status)"
            if status == 401 || status == 403 {
                CadenceHostRoleStore.shared.updateConnectionStatus(.offline("Authorization revoked — re-pair"))
            }
            let errObj: [String: Any] = ["success": false, "error": "Remote Host Error: \(msg)"]
            let errData = (try? JSONSerialization.data(withJSONObject: errObj)) ?? Data()
            return ((String(data: errData, encoding: .utf8) ?? "", errData, -1), false)
        }

        recordTransportSuccess()
        let ms = Int((CFAbsoluteTimeGetCurrent() - start) * 1000)
        let curStatus = CadenceHostRoleStore.shared.currentConnectionStatus()
        if case .offline = curStatus {
            CadenceHostRoleStore.shared.updateConnectionStatus(.connected(latencyMs: ms, hostVersion: ""))
        } else if case .idle = curStatus {
            CadenceHostRoleStore.shared.updateConnectionStatus(.connected(latencyMs: ms, hostVersion: ""))
        }

        if let stderr = obj["stderr"] as? String, !stderr.isEmpty {
            DispatchQueue.main.async {
                LogManager.shared.ingestSubprocessOutput(stderr, defaultCategory: "HOST")
            }
        }
        let stdout = (obj["stdout"] as? String) ?? ""
        let exitCode = Int32((obj["exit_code"] as? Int) ?? -1)
        return ((stdout, Data(stdout.utf8), exitCode), false)
    }

    public func cancelActiveRemoteJobs() {
        lock.lock()
        let ids = Array(activeRequestIds)
        let tasks = Array(activeTasks.values)
        lock.unlock()
        for id in ids { sendCancel(requestId: id) }
        for t in tasks { t.cancel() }
    }

    func sendCancel(requestId: String) {
        guard !isTransportSuspended,
              let req = authorizedRequest(path: "/api/companion/rpc/\(requestId)/cancel", method: "POST", timeout: 5.0) else { return }
        activeSession().dataTask(with: req) { _, _, _ in }.resume()
    }

    public func authorizedRequest(baseOverride: String? = nil, path: String, method: String, timeout: TimeInterval) -> URLRequest? {
        let snap = CadenceHostRoleStore.shared.currentSnapshot()
        let base = (baseOverride ?? snap.profile?.baseURL ?? "").trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
        guard !base.isEmpty,
              let token = CompanionKeychainStore.loadToken(), !token.isEmpty,
              let url = URL(string: base + path) else {
            return nil
        }
        var req = URLRequest(url: url, timeoutInterval: timeout)
        req.httpMethod = method
        req.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization")
        return req
    }

    public func makeStreamingSession(delegate: URLSessionDataDelegate) -> URLSession {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.timeoutIntervalForRequest = 60
        cfg.timeoutIntervalForResource = 60 * 60 * 24
        return URLSession(configuration: cfg, delegate: delegate, delegateQueue: nil)
    }
}
