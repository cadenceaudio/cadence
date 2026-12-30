import SwiftUI
import Foundation

public final class AuthCoordinator: ObservableObject {
    @Published public var librarySource: String = "plex"
    @Published public var enablePlex: Bool = true
    @Published public var plexConfigured: Bool = false
    @Published public var enableNavidrome: Bool = false
    @Published public var navidromeConfigured: Bool = false
    @Published public var navidromeUrl: String = ""
    @Published public var navidromeUser: String = ""
    @Published public var navidromeMirrorPush: Bool = false
    @Published public var aiConfigured: Bool = false
    @Published public var aiProvider: String = "gemini"
    @Published public var geminiConfigured: Bool = false
    @Published public var openaiConfigured: Bool = false
    @Published public var enableGemini: Bool = true
    @Published public var enableOpenai: Bool = true
    @Published public var geminiKeyPresent: Bool = false
    @Published public var openaiKeyPresent: Bool = false
    @Published public var anthropic = LLMProviderFlags()
    @Published public var localLlm = LLMProviderFlags()
    @Published public var defaultDualCompare: Bool = true
    @Published public var compareDualLLMs: Bool = true
    @Published public var smartDjAvailable: Bool = true
    @Published public var curationEngine: String = "ai"
    @Published public var serverName: String = "Plex Media Server"
    @Published public var currentUserName: String = "Plex User"
    @Published public var currentUserUuid: String = ""
    @Published public var currentUserEmail: String = ""
    @Published public var currentUserThumb: String = ""
    @Published public var homeUsers: [PlexHomeUserItem] = []
    @Published public var isSwitchingUser: Bool = false
    @Published public var switchUserError: String = ""
    @Published public var serverWebUrl: String = "https://app.plex.tv/desktop"

    /// Names of enabled providers that have a key, in default order.
    public var configuredLLMNames: [String] {
        var names: [String] = []
        if geminiConfigured && enableGemini { names.append("Gemini") }
        if openaiConfigured && enableOpenai { names.append("OpenAI") }
        if anthropic.configured && anthropic.enabled { names.append("Claude") }
        if localLlm.configured && localLlm.enabled { names.append("Local LLM") }
        return names
    }

    /// True when at least two providers are usable, so a Dual Shootout can run.
    public var hasDualLLMCapability: Bool {
        configuredLLMNames.count >= 2
    }

    public var shouldUseDualShootout: Bool {
        guard hasDualLLMCapability else { return false }
        if aiProvider == "smart_local" { return false }
        return defaultDualCompare || compareDualLLMs || aiProvider == "both" || aiProvider == "compare"
    }

    public let repoPath: String
    public var onStatusUpdate: ((String) -> Void)?
    public var onNeedRefreshStatus: (() -> Void)?

    public init(repoPath: String = RepoLocator.shared.repoPath) {
        self.repoPath = repoPath
    }

    public func setLibrarySource(_ source: String) {
        let clean = source.lowercased()
        self.librarySource = clean
        let label = ServerKind(rawValue: clean)?.displayName ?? "Plex"
        onStatusUpdate?("Switched main server to \(label)")

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--set-library-source", clean])
            DispatchQueue.main.async {
                self.onNeedRefreshStatus?()
            }
        }
    }

    public func setEnablePlex(_ enabled: Bool) {
        self.enablePlex = enabled
        StorageManager.shared.setEnvValue(key: "ENABLE_PLEX", value: enabled ? "true" : "false")
        do {
            onStatusUpdate?(enabled ? "Plex Media Server integration enabled" : "Plex Media Server integration disabled (settings retained)")
            onNeedRefreshStatus?()
        }
    }

    public func setProvider(_ provider: String) {
        self.aiProvider = provider
        if provider == "both" || provider == "compare" {
            self.compareDualLLMs = true
        } else {
            self.compareDualLLMs = false
        }
        StorageManager.shared.saveBatch(["AI_PROVIDER": provider]) { [weak self] _ in
            self?.onNeedRefreshStatus?()
        }
    }

    public func setDefaultDualCompare(_ enabled: Bool) {
        self.defaultDualCompare = enabled
        self.compareDualLLMs = enabled
        StorageManager.shared.setEnvValue(key: "DEFAULT_DUAL_COMPARE", value: enabled ? "true" : "false")
        onStatusUpdate?(enabled ? "Dual A/B Shootout enabled as default" : "Single-model curation active")
    }

    public func setEnableGemini(_ enabled: Bool) {
        self.enableGemini = enabled
        self.geminiConfigured = enabled && geminiKeyPresent
        StorageManager.shared.setEnvValue(key: "ENABLE_GEMINI", value: enabled ? "true" : "false")
        onNeedRefreshStatus?()
    }

    public func setEnableAnthropic(_ enabled: Bool) {
        anthropic.enabled = enabled
        anthropic.configured = enabled && anthropic.keyPresent
        StorageManager.shared.setEnvValue(key: "ENABLE_ANTHROPIC", value: enabled ? "true" : "false")
        onNeedRefreshStatus?()
    }

    public func setEnableOpenai(_ enabled: Bool) {
        self.enableOpenai = enabled
        self.openaiConfigured = enabled && openaiKeyPresent
        StorageManager.shared.setEnvValue(key: "ENABLE_OPENAI", value: enabled ? "true" : "false")
        onNeedRefreshStatus?()
    }

    public func switchUser(uuid: String, pin: String? = nil, completion: ((Bool, String) -> Void)? = nil) {
        guard !isSwitchingUser else { return }
        isSwitchingUser = true
        switchUserError = ""
        onStatusUpdate?("Switching Plex profile...")

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = ["cli_actions.py", "--switch-user", uuid]
            if let pin = pin, !pin.isEmpty {
                args.append(contentsOf: ["--pin", pin])
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let success = json.boolValue(forKey: "success")
            let err = json.stringValue(forKey: "error", default: "Failed to switch user")
            let title = json.stringValue(forKey: "title", default: "User")

            DispatchQueue.main.async {
                self.isSwitchingUser = false
                if success {
                    self.currentUserName = title
                    self.onStatusUpdate?("Switched to profile: \(title)")
                    self.onNeedRefreshStatus?()
                } else {
                    self.switchUserError = err
                    self.onStatusUpdate?(err)
                }
                completion?(success, success ? title : err)
            }
        }
    }
}

/// Per-provider LLM flags (key saved, enabled, usable) for providers added after Gemini and OpenAI.
public struct LLMProviderFlags: Equatable {
    public var configured = false
    public var enabled = true
    public var keyPresent = false

    public init(configured: Bool = false, enabled: Bool = true, keyPresent: Bool = false) {
        self.configured = configured
        self.enabled = enabled
        self.keyPresent = keyPresent
    }
}
