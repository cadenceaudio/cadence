import Foundation
import Combine

/// Operating role for Cadence.app on this Mac.
public enum CadenceOperatingRole: String, CaseIterable, Identifiable {
    case standalone
    case host
    case client

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .standalone: return "Standalone"
        case .host: return "Host Mode"
        case .client: return "Remote Client"
        }
    }

    public var subtitle: String {
        switch self {
        case .standalone:
            return "Runs the full Continuum engine locally on this Mac."
        case .host:
            return "Runs as your always-on Continuum server (24/7 scheduler, Web UI, and Mac Companion host)."
        case .client:
            return "Native Mac app connected over HTTPS to a remote Continuum Host (Mac or Docker)."
        }
    }
}

/// Persisted connection metadata for a paired remote Continuum Host.
/// The companion bearer token itself is stored exclusively in macOS Keychain.
public struct RemoteHostProfile: Codable, Equatable, Sendable {
    public var baseURL: String
    public var fallbackURLs: [String]
    public var hostName: String
    public var hostOS: String
    public var deviceId: String
    public var pinnedCertSHA256: String
    public var pairedAt: Date

    public init(
        baseURL: String,
        fallbackURLs: [String] = [],
        hostName: String,
        hostOS: String = "",
        deviceId: String,
        pinnedCertSHA256: String = "",
        pairedAt: Date = Date()
    ) {
        let cleanBase = baseURL.trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
        self.baseURL = cleanBase
        self.fallbackURLs = Array(NSOrderedSet(array: fallbackURLs
            .map { $0.trimmingCharacters(in: CharacterSet(charactersIn: "/ ")) }
            .filter { !$0.isEmpty && $0 != cleanBase })) as? [String] ?? []
        self.hostName = hostName
        self.hostOS = hostOS
        self.deviceId = deviceId
        self.pinnedCertSHA256 = pinnedCertSHA256
        self.pairedAt = pairedAt
    }

    public var allCandidateURLs: [String] {
        var out = [baseURL]
        for u in fallbackURLs where !u.isEmpty && !out.contains(u) {
            out.append(u)
        }
        return out
    }

    enum CodingKeys: String, CodingKey {
        case baseURL, fallbackURLs, hostName, hostOS, deviceId, pinnedCertSHA256, pairedAt
    }

    public init(from decoder: Decoder) throws {
        let c = try decoder.container(keyedBy: CodingKeys.self)
        self.baseURL = try c.decode(String.self, forKey: .baseURL)
        self.fallbackURLs = try c.decodeIfPresent([String].self, forKey: .fallbackURLs) ?? []
        self.hostName = try c.decode(String.self, forKey: .hostName)
        self.hostOS = try c.decodeIfPresent(String.self, forKey: .hostOS) ?? ""
        self.deviceId = try c.decode(String.self, forKey: .deviceId)
        self.pinnedCertSHA256 = try c.decodeIfPresent(String.self, forKey: .pinnedCertSHA256) ?? ""
        self.pairedAt = try c.decodeIfPresent(Date.self, forKey: .pairedAt) ?? Date()
    }
}

public enum RemoteConnectionStatus: Equatable {
    case idle
    case connected(latencyMs: Int, hostVersion: String)
    case reconnecting
    case offline(String)

    public var isConnected: Bool {
        if case .connected = self { return true }
        return false
    }

    public var statusLabel: String {
        switch self {
        case .idle: return "Idle"
        case .connected(let ms, _): return ms > 0 ? "Connected (\(ms) ms)" : "Connected"
        case .reconnecting: return "Reconnecting…"
        case .offline(let reason): return reason.isEmpty ? "Host Unreachable" : reason
        }
    }
}

/// Central store for Standalone / Host / Client mode with thread-safe snapshots for background IPC.
public final class CadenceHostRoleStore: ObservableObject {
    public static let shared = CadenceHostRoleStore()

    private static let roleKey = "CadenceOperatingRole"
    private static let quietHostKey = "CadenceQuietHostMode"
    private static let profileKey = "CadenceRemoteHostProfile"

    private let lock = NSLock()
    private var _roleSnapshot: CadenceOperatingRole
    private var _profileSnapshot: RemoteHostProfile?
    private var _connectionStatusSnapshot: RemoteConnectionStatus = .idle
    private var _tlsMismatchSnapshot: String? = nil

    @Published public private(set) var role: CadenceOperatingRole
    @Published public var quietHostMode: Bool {
        didSet { UserDefaults.standard.set(quietHostMode, forKey: Self.quietHostKey) }
    }
    @Published public private(set) var profile: RemoteHostProfile?
    @Published public private(set) var connectionStatus: RemoteConnectionStatus = .idle
    @Published public private(set) var tlsMismatchActual: String? = nil

    private init() {
        let rawRole = UserDefaults.standard.string(forKey: Self.roleKey) ?? CadenceOperatingRole.standalone.rawValue
        let loadedRole = CadenceOperatingRole(rawValue: rawRole) ?? .standalone
        let loadedQuiet = UserDefaults.standard.bool(forKey: Self.quietHostKey)
        var loadedProfile: RemoteHostProfile? = nil
        if let data = UserDefaults.standard.data(forKey: Self.profileKey),
           let decoded = try? JSONDecoder().decode(RemoteHostProfile.self, from: data) {
            loadedProfile = decoded
        }
        // Fail safe to standalone if client mode has no profile or token
        let effectiveRole: CadenceOperatingRole = (loadedRole == .client && (loadedProfile == nil || CompanionKeychainStore.loadToken() == nil))
            ? .standalone
            : loadedRole

        self.role = effectiveRole
        self.quietHostMode = loadedQuiet
        self.profile = loadedProfile
        self._roleSnapshot = effectiveRole
        self._profileSnapshot = loadedProfile
    }

    /// Thread-safe snapshot readable from any background queue (used by `runPythonSync` and `PythonIPCWorker`).
    public func currentSnapshot() -> (role: CadenceOperatingRole, profile: RemoteHostProfile?) {
        lock.lock()
        defer { lock.unlock() }
        return (_roleSnapshot, _profileSnapshot)
    }

    public var isClientMode: Bool {
        let snap = currentSnapshot()
        return snap.role == .client && snap.profile != nil
    }

    public var isHostMode: Bool {
        currentSnapshot().role == .host
    }

    /// Thread-safe snapshot of `connectionStatus` readable from background transport queues.
    public func currentConnectionStatus() -> RemoteConnectionStatus {
        lock.lock()
        defer { lock.unlock() }
        return _connectionStatusSnapshot
    }

    public func setRole(_ newRole: CadenceOperatingRole) {
        if newRole == .client && (currentSnapshot().profile == nil || CompanionKeychainStore.loadToken() == nil) {
            return
        }
        lock.lock()
        _roleSnapshot = newRole
        if newRole != .client {
            _connectionStatusSnapshot = .idle
            _tlsMismatchSnapshot = nil
        }
        lock.unlock()
        UserDefaults.standard.set(newRole.rawValue, forKey: Self.roleKey)
        let apply = {
            self.role = newRole
            if newRole != .client {
                self.connectionStatus = .idle
                self.tlsMismatchActual = nil
            }
        }
        if Thread.isMainThread { apply() } else { DispatchQueue.main.async(execute: apply) }
    }

    public func savePairing(profile newProfile: RemoteHostProfile, token: String, activateClient: Bool = true) {
        CompanionKeychainStore.saveToken(token)
        if let encoded = try? JSONEncoder().encode(newProfile) {
            UserDefaults.standard.set(encoded, forKey: Self.profileKey)
        }
        lock.lock()
        _profileSnapshot = newProfile
        _tlsMismatchSnapshot = nil
        if activateClient {
            _roleSnapshot = .client
        }
        lock.unlock()
        if activateClient {
            UserDefaults.standard.set(CadenceOperatingRole.client.rawValue, forKey: Self.roleKey)
        }
        let apply = {
            self.profile = newProfile
            self.tlsMismatchActual = nil
            if activateClient {
                self.role = .client
            }
        }
        if Thread.isMainThread { apply() } else { DispatchQueue.main.async(execute: apply) }
    }

    public func clearRemotePairing() {
        CompanionKeychainStore.deleteToken()
        UserDefaults.standard.removeObject(forKey: Self.profileKey)
        UserDefaults.standard.set(CadenceOperatingRole.standalone.rawValue, forKey: Self.roleKey)
        lock.lock()
        _profileSnapshot = nil
        _roleSnapshot = .standalone
        _connectionStatusSnapshot = .idle
        _tlsMismatchSnapshot = nil
        lock.unlock()
        let apply = {
            self.profile = nil
            self.role = .standalone
            self.connectionStatus = .idle
            self.tlsMismatchActual = nil
        }
        if Thread.isMainThread { apply() } else { DispatchQueue.main.async(execute: apply) }
    }

    public func promoteActiveBaseURL(_ workingURL: String) {
        let clean = workingURL.trimmingCharacters(in: CharacterSet(charactersIn: "/ "))
        guard !clean.isEmpty else { return }
        lock.lock()
        guard var current = _profileSnapshot, current.baseURL != clean else {
            lock.unlock()
            return
        }
        var rest = current.allCandidateURLs.filter { $0 != clean }
        if !rest.contains(current.baseURL) { rest.insert(current.baseURL, at: 0) }
        current.baseURL = clean
        current.fallbackURLs = rest
        _profileSnapshot = current
        lock.unlock()
        if let encoded = try? JSONEncoder().encode(current) {
            UserDefaults.standard.set(encoded, forKey: Self.profileKey)
        }
        let updated = current
        DispatchQueue.main.async { self.profile = updated }
    }

    /// Updates the pinned leaf certificate SHA-256 on the active paired host profile.
    public func updatePinnedCertSHA256(_ newFingerprint: String) {
        let clean = newFingerprint.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !clean.isEmpty else { return }
        lock.lock()
        _tlsMismatchSnapshot = nil
        guard var current = _profileSnapshot else {
            lock.unlock()
            DispatchQueue.main.async { self.tlsMismatchActual = nil }
            return
        }
        let changed = current.pinnedCertSHA256.uppercased() != clean.uppercased()
        if changed {
            current.pinnedCertSHA256 = clean
            _profileSnapshot = current
        }
        lock.unlock()
        if changed, let encoded = try? JSONEncoder().encode(current) {
            UserDefaults.standard.set(encoded, forKey: Self.profileKey)
        }
        let updated = current
        let apply = {
            if changed { self.profile = updated }
            self.tlsMismatchActual = nil
        }
        if Thread.isMainThread { apply() } else { DispatchQueue.main.async(execute: apply) }
    }

    public func setTLSMismatch(_ actualFingerprint: String?) {
        let clean = actualFingerprint?.trimmingCharacters(in: .whitespacesAndNewlines)
        let normalized = (clean?.isEmpty == false) ? clean : nil
        lock.lock()
        let changed = _tlsMismatchSnapshot != normalized
        _tlsMismatchSnapshot = normalized
        lock.unlock()
        guard changed else { return }
        let apply = {
            if self.tlsMismatchActual != normalized {
                self.tlsMismatchActual = normalized
            }
        }
        if Thread.isMainThread { apply() } else { DispatchQueue.main.async(execute: apply) }
    }

    public func updateConnectionStatus(_ newStatus: RemoteConnectionStatus) {
        lock.lock()
        _connectionStatusSnapshot = newStatus
        lock.unlock()
        let apply = {
            if self.connectionStatus != newStatus {
                self.connectionStatus = newStatus
            }
        }
        if Thread.isMainThread { apply() } else { DispatchQueue.main.async(execute: apply) }
    }
}
