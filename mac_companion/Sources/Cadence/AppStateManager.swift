import SwiftUI
import AppKit
import Combine
import Network

// MARK: - App Appearance Mode
public enum AppAppearanceMode: String, CaseIterable, Identifiable, Codable {
    case system = "system"
    case dark = "dark"
    case light = "light"

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .system: return "Follow System"
        case .dark: return "Dark Mode"
        case .light: return "Light Mode"
        }
    }

    public var iconName: String {
        switch self {
        case .system: return "circle.lefthalf.filled"
        case .dark: return "moon.fill"
        case .light: return "sun.max.fill"
        }
    }

    public var nsAppearance: NSAppearance? {
        switch self {
        case .system: return nil
        case .dark: return NSAppearance(named: .darkAqua)
        case .light: return NSAppearance(named: .aqua)
        }
    }

    public var colorScheme: ColorScheme? {
        switch self {
        case .system: return nil
        case .dark: return .dark
        case .light: return .light
        }
    }
}

// MARK: - App Switcher & Window Mode
public enum AppSwitcherMode: String, CaseIterable, Identifiable, Codable {
    case always = "always"
    case whenStudioOpen = "whenStudioOpen"
    case menuBarOnly = "menuBarOnly"

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .always: return "Always (⌘+Tab)"
        case .whenStudioOpen: return "When Studio Open"
        case .menuBarOnly: return "Menu Bar Only"
        }
    }

    public var iconName: String {
        switch self {
        case .always: return "command.square.fill"
        case .whenStudioOpen: return "macwindow.on.rectangle"
        case .menuBarOnly: return "menubar.arrow.up.rectangle"
        }
    }
}

public final class AppStateManager: ObservableObject {
    // MARK: - Domain Services
    public let stagingService: PlaylistStagingService
    public let pulseCoordinator: DailyPulseCoordinator
    public let telemetryService: TelemetryPollingService
    public let authCoordinator: AuthCoordinator

    var cancellables = Set<AnyCancellable>()
    private var wakeDebounceWorkItem: DispatchWorkItem?
    private var periodicRefreshTimer: Timer?
    private var networkMonitor: NWPathMonitor?
    private var wasNetworkSatisfied: Bool = true

    // MARK: - App Appearance & Dynamic Styling
    private static let appearanceModeKey = "CadenceAppearanceMode"
    private static let appSwitcherModeKey = "CadenceAppSwitcherMode"

    @Published public var appAppearanceMode: AppAppearanceMode {
        didSet {
            UserDefaults.standard.set(appAppearanceMode.rawValue, forKey: Self.appearanceModeKey)
            applyAppearance()
        }
    }

    @Published public var appSwitcherMode: AppSwitcherMode {
        didSet {
            UserDefaults.standard.set(appSwitcherMode.rawValue, forKey: Self.appSwitcherModeKey)
            applyActivationPolicy()
        }
    }

    public func setAppearanceMode(_ mode: AppAppearanceMode) {
        self.appAppearanceMode = mode
    }

    public func setAppSwitcherMode(_ mode: AppSwitcherMode) {
        self.appSwitcherMode = mode
    }

    public func applyAppearance() {
        let apply = {
            NSApp.appearance = self.appAppearanceMode.nsAppearance
            NotificationCenter.default.post(name: Notification.Name("CadenceAppearanceChanged"), object: self.appAppearanceMode)
        }
        if Thread.isMainThread { apply() } else { DispatchQueue.main.async(execute: apply) }
    }

    public func applyActivationPolicy(isStudioOpen: Bool? = nil) {
        DispatchQueue.main.async {
            let studioOpen = isStudioOpen ?? AdvancedToolsWindowController.shared.isOpen
            let shouldBeRegular: Bool
            switch self.appSwitcherMode {
            case .always:
                shouldBeRegular = true
            case .whenStudioOpen:
                shouldBeRegular = studioOpen
            case .menuBarOnly:
                shouldBeRegular = false
            }

            let targetPolicy: NSApplication.ActivationPolicy = shouldBeRegular ? .regular : .accessory
            if NSApp.activationPolicy() != targetPolicy {
                NSApp.setActivationPolicy(targetPolicy)
            }

            // When transitioning to regular app policy, request dock tile refresh
            if shouldBeRegular {
                NSApp.dockTile.display()
            }
        }
    }

    // MARK: - App-Level Published UI State
    @Published public var currentTheme: ThemePalette = ThemeManager.shared.activePalette {
        didSet { syncCurrentThemeDidSet() }
    }

    @Published public var textScale: AppTextScale = ThemeManager.shared.textScale {
        willSet {
            ThemeManager.shared.textScale = newValue
        }
        didSet {
            ThemeManager.shared.textScale = textScale
        }
    }

    @Published public var textWeight: AppTextWeight = ThemeManager.shared.textWeight {
        didSet { ThemeManager.shared.textWeight = textWeight }
    }

    @Published public var artTintLevel: AppArtTintLevel = ThemeManager.shared.artTintLevel {
        didSet { ThemeManager.shared.artTintLevel = artTintLevel }
    }

    @Published public var interfaceDensity: AppInterfaceDensity = ThemeManager.shared.interfaceDensity {
        didSet { ThemeManager.shared.interfaceDensity = interfaceDensity }
    }


    // Dynamic Source Link Resolution
    public var activeSourceDisplayName: String {
        switch librarySource.lowercased() {
        case "navidrome":
            return "Navidrome"
        case "jellyfin":
            return "Jellyfin"
        case "plex":
            return "Plex Web"
        default:
            return "Plex Web"
        }
    }

    public var activeSourceWebUrl: String {
        switch librarySource.lowercased() {
        case "navidrome":
            let clean = navidromeUrl.trimmingCharacters(in: .whitespacesAndNewlines)
            return clean.isEmpty ? "http://localhost:4533" : clean
        case "jellyfin":
            let clean = (StorageManager.shared.getEnvValue(for: "JELLYFIN_URL") ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            return clean.isEmpty ? "http://localhost:8096" : clean
        case "plex":
            return serverWebUrl.isEmpty ? "https://app.plex.tv/desktop" : serverWebUrl
        default:
            return serverWebUrl.isEmpty ? "https://app.plex.tv/desktop" : serverWebUrl
        }
    }
    @Published public var statusMessage: String = "Ready"
    @Published public var statusKind: StatusKind = .idle
    @Published public var pushConfirmation: PushConfirmationNotice? = nil
    @Published public var customPromptText: String = ""
    @Published public var targetDurationMinutes: Int = 45
    @Published public var activeCurationDuration: Int = 45
    @Published public var includeWarmup: Bool = true
    @Published public var selectedHevyRoutineId: String = ""
    @Published public var selectedRoutineTitle: String? = nil
    @Published public var dailyPulseUseBiometrics: Bool = true
    @Published public var popoverWidth: CGFloat = 400
    @Published public var popoverHeight: CGFloat = 580
    @Published public var selectedVibeKey: String? = nil
    @Published public var audiomuseSummary: AudioMuseSummaryDTO? = nil

    @Published public var curationMode: CurationMode = {
        if let saved = UserDefaults.standard.string(forKey: "CadenceCurationMode"),
           let mode = CurationMode(rawValue: saved) {
            return mode
        }
        if let envVal = StorageManager.shared.getEnvValue(for: "CURATION_MODE"),
           let mode = CurationMode(rawValue: envVal.lowercased()) {
            return mode
        }
        return .balanced
    }() {
        didSet {
            UserDefaults.standard.set(curationMode.rawValue, forKey: "CadenceCurationMode")
            StorageManager.shared.setEnvValue(key: "CURATION_MODE", value: curationMode.rawValue)
        }
    }

    @Published public var autoOpenBrowserOnPush: Bool = false {
        didSet {
            UserDefaults.standard.set(autoOpenBrowserOnPush, forKey: "CadenceAutoOpenBrowserOnPush")
        }
    }

    @Published public var isPinned: Bool = false {
        didSet {
            UserDefaults.standard.set(isPinned, forKey: "CadencePinned")
            NotificationCenter.default.post(name: Notification.Name("CadencePinChanged"), object: isPinned)
        }
    }

    // MARK: - Published Properties Forwarded from Services
    @Published public var pendingPlaylist: PendingPlaylistSummary? = nil
    @Published public var activeAIPlaylists: [ActiveAIPlaylistItem] = []
    @Published public var playlistsLoadError: String? = nil
    @Published public var playlistTracksCache: [String: [PendingTrackItem]] = [:]
    @Published public var loadingPlaylistTracks: Set<String> = []
    @Published public var isGenerating: Bool = false
    @Published public var isPushing: Bool = false

    @Published public var isGeneratingDailyPulse: Bool = false
    @Published public var dailyPulseEnabled: Bool = true
    @Published public var dailyPulseDuration: Int = 60
    @Published public var dailyPulseTime: String = "07:00"
    @Published public var dailyPulseModel: String = "default"
    @Published public var dailyPulseCurationMode: CurationMode = .balanced
    @Published public var dailyPulseCompletedToday: Bool = false
    @Published public var dailyPulsePendingOfflinePush: Bool = false
    @Published public var livingPulseEnabled: Bool = true
    @Published public var activeCircadianPhase: String = "morning"
    @Published public var circadianPhasesCompleted: [String] = []
    @Published public var circadianSchedule: [CircadianPhaseSlot] = CircadianPhaseSlot.defaults
    @Published public var lastCircadianPhase: String = "morning"
    @Published public var dailyPulseHistory: [DailyPulseHistoryEntry] = []
    @Published public var archivedPlaylists: [ArchivedPlaylistItem] = []
    @Published public var isRepushingArchive: Bool = false
    @Published public var aiPlaylistRetentionLimit: Int = 20

    @Published public var libraryStats: LibraryStatsSummary = .init()
    @Published public var plexLibraryStats: LibraryStatsSummary = .init()
    @Published public var navidromeLibraryStats: LibraryStatsSummary = .init()
    @Published public var navidromeStats: NavidromeStatsSummary = .init()
    @Published public var ratingsSyncStatus: RatingsSyncStatusSummary = .init()
    @Published public var ratingsSyncDetails: RatingsSyncDetailsState = .init()
    @Published public var isSyncingRatings: Bool = false
    @Published public var pushToPlex: Bool = true
    @Published public var pushToNavidrome: Bool = false
    @Published public var jellyfin = JellyfinStatus()

    public var configuredDestinationSummary: String {
        var dests: [String] = []
        if pushToPlex { dests.append("Plex") }
        if pushToNavidrome { dests.append("Navidrome") }
        if jellyfin.pushEnabled { dests.append("Jellyfin") }
        if dests.isEmpty { return "your configured music servers" }
        if dests.count == 1 { return dests[0] }
        if dests.count == 2 { return "\(dests[0]) and \(dests[1])" }
        return "\(dests[0..<dests.count - 1].joined(separator: ", ")), and \(dests.last!)"
    }
    @Published public var dailyPulseRetentionDays: Int = 5
    @Published public var enablePlaylisty: Bool = false
    @Published public var playlistyHandoffMode: String = "plif_preview"
    @Published public var playlistyShortcutName: String = "Cadence to Apple Music"
    @Published public var autoExportICloudPlaylists: Bool = false
    @Published public var icloudPlaylistRetention = ICloudPlaylistRetentionConfig()
    @Published public var cadenceLifecycleModel: String = StorageManager.shared.getEnvValue(for: "CADENCE_LIFECYCLE_MODEL") ?? "evergreen"

    public var isRollingDailyLifecycle: Bool {
        cadenceLifecycleModel.lowercased() == "rolling"
    }

    public func setCadenceLifecycleModel(_ model: String) {
        let clean = ["evergreen", "evergreen_shifts", "rolling"].contains(model.lowercased()) ? model.lowercased() : "evergreen"
        self.cadenceLifecycleModel = clean
        StorageManager.shared.setEnvValue(key: "CADENCE_LIFECYCLE_MODEL", value: clean)
        if self.vaultState == "UNLOCKED" {
            self.saveVaultCredentials(keys: ["CADENCE_LIFECYCLE_MODEL": clean])
        }
        self.refreshStatus()
    }

    @Published public var sonicBridgeMode: String = {
        if let env = StorageManager.shared.getEnvValue(for: "SONIC_BRIDGE_MODE"), !env.isEmpty {
            return env.lowercased()
        }
        return "balanced"
    }()

    @Published public var dailyPulseBridgeMode: String = {
        if let env = StorageManager.shared.getEnvValue(for: "DAILY_PULSE_BRIDGE_MODE"), !env.isEmpty {
            return env.lowercased()
        }
        return "balanced"
    }()

    public func setSonicBridgeMode(_ mode: String) {
        let valid = ["off", "subtle", "balanced", "expressive", "acoustic_flow"].contains(mode.lowercased()) ? mode.lowercased() : "balanced"
        self.sonicBridgeMode = valid
        StorageManager.shared.setEnvValue(key: "SONIC_BRIDGE_MODE", value: valid)
        if self.vaultState == "UNLOCKED" {
            self.saveVaultCredentials(keys: ["SONIC_BRIDGE_MODE": valid])
        }
    }

    public func setDailyPulseBridgeMode(_ mode: String) {
        let valid = ["off", "subtle", "balanced", "expressive", "acoustic_flow"].contains(mode.lowercased()) ? mode.lowercased() : "balanced"
        self.dailyPulseBridgeMode = valid
        StorageManager.shared.setEnvValue(key: "DAILY_PULSE_BRIDGE_MODE", value: valid)
        if self.vaultState == "UNLOCKED" {
            self.saveVaultCredentials(keys: ["DAILY_PULSE_BRIDGE_MODE": valid])
        }
    }

    @Published public var cadenceFitBridgeMode: String = {
        if let env = StorageManager.shared.getEnvValue(for: "CADENCE_FIT_BRIDGE_MODE"), !env.isEmpty {
            return env.lowercased()
        }
        return "subtle"
    }()

    @Published public var cadenceFitModel: String = {
        if let env = StorageManager.shared.getEnvValue(for: "CADENCE_FIT_MODEL"), !env.isEmpty {
            return env.trimmingCharacters(in: .whitespaces)
        }
        return "default"
    }()
    @Published public var equilibriumAvailable: Bool = false
    @Published public var syncEquilibrium: Bool = true
    @Published public var equilibriumSummary: String = ""
    @Published public var equilibriumReadiness: String = ""
    @Published public var equilibriumSourcePath: String = ""
    @Published public var equilibriumSourceTier: String = ""
    @Published public var equilibriumSourceAgeHours: Double = 0.0
    @Published public var equilibriumSourceMtimeEpoch: Int? = nil
    @Published public var equilibriumSourceAgeDays: Int? = nil
    @Published public var readinessBasis: String = ""
    @Published public var readinessWakeTime: String? = nil
    @Published public var readinessSleepStart: String? = nil
    @Published public var equilibriumContributors: [String] = []
    @Published public var ouraReadinessScore: Int? = nil
    @Published public var ouraSleepScore: Int? = nil
    @Published public var ouraTotalSleepHours: Double? = nil
    @Published public var ouraTempDeviationC: Double? = nil
    @Published public var ouraOAuthConnected: Bool = false
    @Published public var ouraConfigured: Bool = false
    @Published public var appleHealthAvailable: Bool = false
    @Published public var readinessIsSynthetic: Bool = false
    @Published public var readinessSourceMode: String = ""
    @Published public var weatherSummary: String = ""
    @Published public var weatherDetails: [String: Any]? = nil
    @Published public var excludedGenres: [String] = []
    @Published public var artistCapPolicy: String = "dynamic"
    @Published public var enableCooldownHistory: Bool = true
    @Published public var minArtistSeparationTracks: Int = 5
    @Published public var aiUsage: AIUsageSummary = .init()
    @Published public var aiDailyRequestLimit: Int = 100
    @Published public var hevyConfigured: Bool = false
    @Published public var hevyKeySource: String = "none"
    @Published public var hevyRoutines: [HevyRoutineItem] = []
    @Published public var workoutAlignmentTitle: String = "Rest / Active Recovery"
    @Published public var workoutAlignmentSubtitle: String = "Autonomous circadian pacing"
    @Published public var workoutAlignmentIcon: String = "bed.double.fill"
    @Published public var workoutAlignmentTint: String = "teal"
    @Published public var workoutLastTrainedAt: Int? = nil
    @Published public var workoutDaysSinceTrained: Int? = nil
    @Published public var lastContextRefreshEpoch: Int? = nil
    @Published public var hevyFolders: [HevyFolderItem] = []
    @Published public var hevyCategoryTags: [HevyFolderItem] = []
    @Published public var hevyUnassignedCount: Int = 0
    @Published public var hevyDurationPaddingPct: Int = 25
    @Published public var hevyAutoCurateEnabled: Bool = true
    @Published public var fitGenreState: CadenceFitGenreState = CadenceFitGenreState()
    @Published public var lastHevySyncSummary: String = ""
    @Published public var lastHevySyncEpoch: Int = 0
    @Published public var activeStudioTab: Int = 0
    @Published public var playlistsStudioSegment: Int = 0
    @Published public var pendingArchiveFocusId: String? = nil
    @Published public var shootoutTelemetry: ShootoutTelemetrySummary = ShootoutTelemetrySummary()
    @Published public var isLoadingShootoutHistory: Bool = false
    @Published public var isSyncing: Bool = false
    @Published public var lastSyncSummary: String = ""

    // MARK: - Capabilities Envelope & Music Providers
    @Published public var capabilities: CapabilitiesEnvelopeDTO? = nil
    @Published public var providerSummaries: [String: ProviderDataSummaryDTO] = [:]

    public var isNetworkReachable: Bool {
        wasNetworkSatisfied
    }

    public var isPlexConfigured: Bool {
        (capabilities?.isConfigured("plex") ?? false) || plexConfigured
    }

    public var isPlexActive: Bool {
        (capabilities?.isActive("plex") ?? false) || (plexConfigured && isNetworkReachable)
    }

    public var isNavidromeConfigured: Bool {
        (capabilities?.isConfigured("navidrome") ?? false) || navidromeConfigured
    }

    public var isNavidromeActive: Bool {
        (capabilities?.isActive("navidrome") ?? false) || (navidromeConfigured && isNetworkReachable)
    }

    public var hasAnyMusicProvider: Bool {
        (capabilities?.totalConfigured ?? 0) > 0 || plexConfigured || navidromeConfigured
    }

    public var isFitnessEnabled: Bool {
        hevyConfigured
    }

    public var isBiometricsEnabled: Bool {
        equilibriumAvailable
    }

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

    // MARK: - Zero-Plaintext Credential Vault State
    @Published public var vaultState: String = "UNINITIALIZED" // "UNINITIALIZED", "LOCKED", "UNLOCKED"
    @Published public var vaultPath: String = ""
    @Published public var vaultConfiguredKeys: [String] = []
    @Published public var vaultHasBackup: Bool = false
    @Published public var vaultStatusMessage: String? = nil
    @Published public var isVaultBusy: Bool = false

    // MARK: - App Backup State
    @Published public var backupEnabled: Bool = true
    @Published public var backupDirectory: String = ""
    @Published public var lastBackupFile: String = ""
    @Published public var lastBackupAt: String = ""
    @Published public var lastBackupSizeKb: Double = 0.0
    @Published public var backupCount: Int = 0
    @Published public var isBackupBusy: Bool = false
    @Published public var backupStatusMessage: String? = nil

    public var hasDualLLMCapability: Bool {
        authCoordinator.hasDualLLMCapability
    }

    public var configuredLLMNames: [String] {
        authCoordinator.configuredLLMNames
    }

    public var shouldUseDualShootout: Bool {
        authCoordinator.shouldUseDualShootout
    }

    @Published public var isCuratingDual: Bool = false

    public var activeCurationIsDual: Bool {
        guard authCoordinator.hasDualLLMCapability else { return false }
        if isGeneratingDailyPulse {
            return authCoordinator.shouldUseDualShootout
        }
        if isGenerating {
            return isCuratingDual
        }
        return (pendingPlaylist?.candidateB != nil || (pendingPlaylist?.alternativeModel != nil && !(pendingPlaylist?.alternativeTracks.isEmpty ?? true)))
    }

    public let repoPath: String

    // MARK: - Initialization & Service Wiring

    public init(repoPath: String = RepoLocator.shared.repoPath) {
        self.repoPath = repoPath
        self.stagingService = PlaylistStagingService(repoPath: repoPath)
        self.pulseCoordinator = DailyPulseCoordinator(repoPath: repoPath)
        self.telemetryService = TelemetryPollingService(repoPath: repoPath)
        self.authCoordinator = AuthCoordinator(repoPath: repoPath)

        self.isPinned = UserDefaults.standard.bool(forKey: "CadencePinned")

        self.autoOpenBrowserOnPush = UserDefaults.standard.bool(forKey: "CadenceAutoOpenBrowserOnPush")

        self.popoverWidth = AppLayoutConfig.shared.effectiveWidth
        self.popoverHeight = AppLayoutConfig.shared.effectiveHeight

        let savedAppearance = UserDefaults.standard.string(forKey: Self.appearanceModeKey) ?? "dark"
        self.appAppearanceMode = AppAppearanceMode(rawValue: savedAppearance) ?? .dark

        let savedSwitcher = UserDefaults.standard.string(forKey: Self.appSwitcherModeKey) ?? "always"
        self.appSwitcherMode = AppSwitcherMode(rawValue: savedSwitcher) ?? .always

        wireServiceObservers()
        refreshStatus()
        applyAppearance()
        applyActivationPolicy()
        pulseCoordinator.onNeedRefreshStatus = { [weak self] in
            self?.telemetryService.fetchHevyRoutines()
            self?.stagingService.fetchActivePlaylists()
        }
        pulseCoordinator.startSchedulerAndMonitors()
        startWakeAndTelemetryLifecycle()
    }

    deinit {
        periodicRefreshTimer?.invalidate()
        networkMonitor?.cancel()
        wakeDebounceWorkItem?.cancel()
    }

    private func wireServiceObservers() {
        wireThemeObserver()
        // Forward changes from stagingService
        stagingService.$pendingPlaylist.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$pendingPlaylist)
        stagingService.$activeAIPlaylists.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$activeAIPlaylists)
        stagingService.$playlistsLoadError.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$playlistsLoadError)
        stagingService.$playlistTracksCache.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$playlistTracksCache)
        stagingService.$loadingPlaylistTracks.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$loadingPlaylistTracks)
        stagingService.$isGenerating.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$isGenerating)
        stagingService.$isCuratingDual.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$isCuratingDual)
        stagingService.$isPushing.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$isPushing)

        // Forward changes from pulseCoordinator
        pulseCoordinator.$isGeneratingDailyPulse.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$isGeneratingDailyPulse)
        pulseCoordinator.$dailyPulseEnabled.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$dailyPulseEnabled)
        pulseCoordinator.$dailyPulseDuration.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$dailyPulseDuration)
        pulseCoordinator.$dailyPulseTime.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$dailyPulseTime)
        pulseCoordinator.$dailyPulseModel.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$dailyPulseModel)
        pulseCoordinator.$dailyPulseCurationMode.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$dailyPulseCurationMode)
        pulseCoordinator.$dailyPulseCompletedToday.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$dailyPulseCompletedToday)
        pulseCoordinator.$dailyPulsePendingOfflinePush.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$dailyPulsePendingOfflinePush)

        // Forward changes from telemetryService
        telemetryService.$libraryStats.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$libraryStats)
        telemetryService.$plexLibraryStats.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$plexLibraryStats)
        telemetryService.$navidromeLibraryStats.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$navidromeLibraryStats)
        telemetryService.$navidromeStats.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$navidromeStats)
        telemetryService.$ratingsSyncStatus.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$ratingsSyncStatus)
        telemetryService.$equilibriumAvailable.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$equilibriumAvailable)
        telemetryService.$syncEquilibrium.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$syncEquilibrium)
        telemetryService.$equilibriumSummary.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$equilibriumSummary)
        telemetryService.$equilibriumReadiness.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$equilibriumReadiness)
        telemetryService.$equilibriumSourcePath.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$equilibriumSourcePath)
        telemetryService.$equilibriumSourceTier.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$equilibriumSourceTier)
        telemetryService.$equilibriumSourceAgeHours.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$equilibriumSourceAgeHours)
        telemetryService.$equilibriumSourceMtimeEpoch.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$equilibriumSourceMtimeEpoch)
        telemetryService.$equilibriumSourceAgeDays.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$equilibriumSourceAgeDays)
        telemetryService.$readinessBasis.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$readinessBasis)
        telemetryService.$readinessWakeTime.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$readinessWakeTime)
        telemetryService.$readinessSleepStart.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$readinessSleepStart)
        telemetryService.$equilibriumContributors.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$equilibriumContributors)
        telemetryService.$ouraReadinessScore.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$ouraReadinessScore)
        telemetryService.$ouraSleepScore.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$ouraSleepScore)
        telemetryService.$ouraTotalSleepHours.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$ouraTotalSleepHours)
        telemetryService.$ouraTempDeviationC.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$ouraTempDeviationC)
        telemetryService.$ouraOAuthConnected.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$ouraOAuthConnected)
        telemetryService.$ouraConfigured.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$ouraConfigured)
        telemetryService.$appleHealthAvailable.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$appleHealthAvailable)
        telemetryService.$readinessIsSynthetic.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$readinessIsSynthetic)
        telemetryService.$readinessSourceMode.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$readinessSourceMode)
        telemetryService.$weatherSummary.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$weatherSummary)
        telemetryService.$weatherDetails.receive(on: DispatchQueue.main).assign(to: &$weatherDetails)
        telemetryService.$excludedGenres.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$excludedGenres)
        telemetryService.$aiUsage.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$aiUsage)
        telemetryService.$aiDailyRequestLimit.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$aiDailyRequestLimit)
        telemetryService.$hevyConfigured.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$hevyConfigured)
        telemetryService.$hevyKeySource.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$hevyKeySource)
        telemetryService.$hevyRoutines.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$hevyRoutines)
        telemetryService.$workoutAlignmentTitle.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$workoutAlignmentTitle)
        telemetryService.$workoutAlignmentSubtitle.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$workoutAlignmentSubtitle)
        telemetryService.$workoutAlignmentIcon.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$workoutAlignmentIcon)
        telemetryService.$workoutAlignmentTint.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$workoutAlignmentTint)
        telemetryService.$workoutLastTrainedAt.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$workoutLastTrainedAt)
        telemetryService.$workoutDaysSinceTrained.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$workoutDaysSinceTrained)
        telemetryService.$lastContextRefreshEpoch.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$lastContextRefreshEpoch)
        telemetryService.$hevyFolders.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$hevyFolders)
        telemetryService.$hevyCategoryTags.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$hevyCategoryTags)
        telemetryService.$hevyUnassignedCount.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$hevyUnassignedCount)
        telemetryService.$hevyDurationPaddingPct.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$hevyDurationPaddingPct)
        telemetryService.$hevyAutoCurateEnabled.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$hevyAutoCurateEnabled)
        telemetryService.$lastHevySyncSummary.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$lastHevySyncSummary)
        telemetryService.$lastHevySyncEpoch.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$lastHevySyncEpoch)
        telemetryService.$isSyncing.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$isSyncing)
        telemetryService.$lastSyncSummary.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$lastSyncSummary)

        // Forward changes from authCoordinator
        authCoordinator.$librarySource.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$librarySource)
        authCoordinator.$enablePlex.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$enablePlex)
        authCoordinator.$plexConfigured.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$plexConfigured)
        authCoordinator.$enableNavidrome.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$enableNavidrome)
        authCoordinator.$navidromeConfigured.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$navidromeConfigured)
        authCoordinator.$navidromeUrl.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$navidromeUrl)
        authCoordinator.$navidromeUser.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$navidromeUser)
        authCoordinator.$navidromeMirrorPush.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$navidromeMirrorPush)
        authCoordinator.$aiConfigured.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$aiConfigured)
        authCoordinator.$aiProvider.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$aiProvider)
        authCoordinator.$geminiConfigured.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$geminiConfigured)
        authCoordinator.$openaiConfigured.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$openaiConfigured)
        authCoordinator.$enableGemini.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$enableGemini)
        authCoordinator.$enableOpenai.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$enableOpenai)
        authCoordinator.$geminiKeyPresent.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$geminiKeyPresent)
        authCoordinator.$openaiKeyPresent.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$openaiKeyPresent)
        authCoordinator.$anthropic.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$anthropic)
        authCoordinator.$defaultDualCompare.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$defaultDualCompare)
        authCoordinator.$compareDualLLMs.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$compareDualLLMs)
        authCoordinator.$smartDjAvailable.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$smartDjAvailable)
        authCoordinator.$curationEngine.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$curationEngine)
        authCoordinator.$serverName.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$serverName)
        authCoordinator.$currentUserName.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$currentUserName)
        authCoordinator.$currentUserUuid.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$currentUserUuid)
        authCoordinator.$currentUserEmail.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$currentUserEmail)
        authCoordinator.$currentUserThumb.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$currentUserThumb)
        authCoordinator.$homeUsers.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$homeUsers)
        authCoordinator.$isSwitchingUser.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$isSwitchingUser)
        authCoordinator.$switchUserError.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$switchUserError)
        authCoordinator.$serverWebUrl.removeDuplicates().receive(on: DispatchQueue.main).assign(to: &$serverWebUrl)

        // Status messages and callbacks
        stagingService.onStatusUpdate = { [weak self] msg in
            self?.setStatus(msg)
        }
        stagingService.onOpenBrowser = { [weak self] url in
            self?.openInBrowser(url)
        }
        stagingService.onNeedRefreshStatus = { [weak self] in
            self?.refreshStatus()
        }
        stagingService.onPushCompleted = { [weak self] title, dests, trackCount, webUrl in
            self?.triggerPushConfirmation(
                title: title,
                destinations: dests,
                trackCount: trackCount,
                webUrl: webUrl,
                navidromeUrl: self?.navidromeUrl
            )
        }

        pulseCoordinator.onStatusUpdate = { [weak self] msg in
            self?.setStatus(msg)
        }
        pulseCoordinator.onPulseGenerated = { [weak self] showPreview in
            guard let self = self else { return }
            self.stagingService.fetchPendingPlaylist {
                self.stagingService.fetchActivePlaylists()
                self.refreshStatus()
                if showPreview {
                    PlaylistPreviewWindowController.shared.show(state: self)
                }
            }
        }
        pulseCoordinator.onPushCompleted = { [weak self] title, dests, trackCount, webUrl in
            self?.triggerPushConfirmation(
                title: title,
                destinations: dests,
                trackCount: trackCount,
                webUrl: webUrl,
                navidromeUrl: self?.navidromeUrl,
                isDailyPulse: true
            )
        }
        pulseCoordinator.getLibrarySource = { [weak self] in
            self?.authCoordinator.librarySource ?? "plex"
        }
        pulseCoordinator.getHasDualLLMCapability = { [weak self] in
            self?.authCoordinator.hasDualLLMCapability ?? false
        }
        pulseCoordinator.getShouldUseDualShootout = { [weak self] in
            self?.authCoordinator.shouldUseDualShootout ?? false
        }
        pulseCoordinator.getActiveAIProvider = { [weak self] in
            self?.authCoordinator.aiProvider ?? "gemini"
        }

        telemetryService.onStatusUpdate = { [weak self] msg in
            self?.setStatus(msg)
        }
        telemetryService.onNeedRefreshStatus = { [weak self] in
            self?.refreshStatus()
        }

        authCoordinator.onStatusUpdate = { [weak self] msg in
            self?.setStatus(msg)
        }
        authCoordinator.onNeedRefreshStatus = { [weak self] in
            self?.refreshStatus()
        }
    }

    // MARK: - Wake, Network Reconnect & Telemetry Lifecycle

    public func startWakeAndTelemetryLifecycle() {
        // 1. Observe system wake-from-sleep
        NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didWakeNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            self?.scheduleWakeReconnect(delay: 3.2, reason: "Mac wake-from-sleep")
        }

        // 2. Observe network path transitions on Main to avoid cross-thread races on wake state
        let monitor = NWPathMonitor()
        monitor.pathUpdateHandler = { [weak self] path in
            DispatchQueue.main.async {
                guard let self = self else { return }
                let isSatisfied = (path.status == .satisfied)
                if isSatisfied && !self.wasNetworkSatisfied {
                    self.scheduleWakeReconnect(delay: 2.5, reason: "Network reconnected")
                }
                self.wasNetworkSatisfied = isSatisfied
            }
        }
        monitor.start(queue: DispatchQueue.global(qos: .utility))
        self.networkMonitor = monitor

        // 3. 15-minute background telemetry keep-alive timer
        periodicRefreshTimer?.invalidate()
        periodicRefreshTimer = Timer.scheduledTimer(withTimeInterval: 900.0, repeats: true) { [weak self] _ in
            Task { @MainActor [weak self] in
                self?.reconnectAndRefreshAll(reason: "15m periodic keep-alive")
            }
        }

        // 4. Initial cache pruning on boot
        pruneAgedCaches()
    }

    public func scheduleWakeReconnect(delay: Double, reason: String) {
        wakeDebounceWorkItem?.cancel()
        let workItem = DispatchWorkItem { [weak self] in
            Task { @MainActor [weak self] in
                self?.reconnectAndRefreshAll(reason: reason)
            }
        }
        wakeDebounceWorkItem = workItem
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: workItem)
    }

    @MainActor
    public func reconnectAndRefreshAll(reason: String) {
        LogManager.shared.log("[Lifecycle] Triggering auto-reconnect & telemetry hydration (reason: \(reason))", level: .info, category: "LIFECYCLE")
        if CadenceHostRoleStore.shared.isClientMode {
            DispatchQueue.global(qos: .userInitiated).async { [weak self] in
                guard case .success = RemoteTransportClient.shared.ping(force: true) else { return }
                Task { @MainActor [weak self] in self?.fanOutReconnectRefreshes() }
            }
            return
        }
        fanOutReconnectRefreshes()
    }

    @MainActor
    private func fanOutReconnectRefreshes() {
        refreshStatus()
        telemetryService.fetchHevyRoutines()
        stagingService.fetchActivePlaylists()
        stagingService.fetchPendingPlaylist()
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) { [weak self] in
            self?.pulseCoordinator.scheduleCoalescedAutoCheck(forceRetry: true, reason: "reconnect_refresh")
        }
        if !CadenceHostRoleStore.shared.isClientMode { telemetryService.syncPlayLedgerIfDue() }
        pruneAgedCaches()
    }

    public func pruneAgedCaches(maxAgeDays: Int = 30) {
        let path = self.repoPath
        DispatchQueue.global(qos: .utility).async { [weak self] in
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--prune-caches", "--max-age-days", "\(maxAgeDays)"])
            self?.checkDailyBackup()
        }
    }

    // MARK: - Delegated Actions

    public func setLibrarySource(_ source: String) {
        authCoordinator.setLibrarySource(source)
    }

    public func setEnablePlex(_ enabled: Bool) {
        authCoordinator.setEnablePlex(enabled)
    }

    public func setProvider(_ provider: String) {
        authCoordinator.setProvider(provider)
    }

    public func setDefaultDualCompare(_ enabled: Bool) {
        authCoordinator.setDefaultDualCompare(enabled)
    }

    public func switchUser(uuid: String, pin: String? = nil, completion: ((Bool, String) -> Void)? = nil) {
        authCoordinator.switchUser(uuid: uuid, pin: pin, completion: completion)
    }

    public func fetchPendingPlaylist() {
        stagingService.fetchPendingPlaylist()
    }

    public func fetchActivePlaylists() {
        stagingService.fetchActivePlaylists()
    }

    public func fetchPlaylistTracks(ratingKey: String, completion: (([PendingTrackItem]) -> Void)? = nil) {
        stagingService.fetchPlaylistTracks(ratingKey: ratingKey, completion: completion)
    }

    public func fetchHevyRoutines() {
        telemetryService.fetchHevyRoutines()
        fetchFitGenreSettings()
    }

    public func syncPlexLibrary(forceFull: Bool = false) {
        telemetryService.syncPlexLibrary(librarySource: librarySource, forceFull: forceFull)
    }

    /// Syncs Navidrome into its own cache even when Plex (or Jellyfin) is the main server.
    public func syncNavidromeLibrary(forceFull: Bool = false) {
        telemetryService.syncPlexLibrary(librarySource: "navidrome", forceFull: forceFull, command: "--sync-navidrome")
    }

    public func pushButtonLabel(candidateModel: String? = nil) -> String {
        let modelPrefix = candidateModel.map { " \(LLMProvider.label($0))" } ?? ""

        let targets = activeServers.map(\.displayName)

        if targets.count > 1 {
            return "Push\(modelPrefix) (\(targets.joined(separator: " + ")))"
        } else if let single = targets.first {
            return "Push\(modelPrefix) to \(single)"
        } else {
            return "Push\(modelPrefix) to Servers"
        }
    }

    public func pushPendingPlaylist(completion: ((Bool, String) -> Void)? = nil) {
        stagingService.pushPendingPlaylist(
            librarySource: librarySource,
            serverWebUrl: serverWebUrl,
            autoOpenBrowserOnPush: autoOpenBrowserOnPush,
            completion: completion
        )
    }

    public func pushBothPlaylists(completion: ((Bool, String) -> Void)? = nil) {
        stagingService.pushBothPlaylists(
            librarySource: librarySource,
            serverWebUrl: serverWebUrl,
            autoOpenBrowserOnPush: autoOpenBrowserOnPush,
            completion: completion
        )
    }

    public func triggerPushConfirmation(
        title: String,
        destinations: [String],
        trackCount: Int,
        webUrl: String? = nil,
        navidromeUrl: String? = nil,
        isDailyPulse: Bool = false
    ) {
        let dests = destinations.isEmpty ? ["Plex"] : destinations
        let summary = dests.joined(separator: " & ")
        let notice = PushConfirmationNotice(
            title: title,
            destinationSummary: summary,
            destinations: dests,
            trackCount: trackCount,
            webUrl: webUrl,
            navidromeUrl: navidromeUrl
        )
        DispatchQueue.main.async { [weak self] in
            guard let self = self else { return }
            self.pushConfirmation = notice
            NotificationService.shared.notifyPlaylistPushed(title: title, summary: summary, trackCount: trackCount, isDailyPulse: isDailyPulse)

            // Auto-dismiss in-app banner after 9 seconds
            DispatchQueue.main.asyncAfter(deadline: .now() + 9.0) { [weak self] in
                if self?.pushConfirmation?.id == notice.id {
                    withAnimation(.easeOut(duration: 0.25)) {
                        self?.pushConfirmation = nil
                    }
                }
            }
        }
    }

    public func selectCandidateSlot(_ slot: String) {
        stagingService.selectCandidateSlot(slot)
    }

    public func swapToAlternativePlaylist() {
        stagingService.swapToAlternativePlaylist()
    }

    public func clearPendingPlaylist() {
        stagingService.clearPendingPlaylist()
    }

    public func deletePlaylist(ratingKey: String, title: String? = nil, completion: ((Bool, String) -> Void)? = nil) {
        stagingService.deletePlaylist(ratingKey: ratingKey, title: title) { [weak self] success, msg in
            self?.telemetryService.fetchHevyRoutines()
            completion?(success, msg)
        }
    }

    public func deletePlaylistsBulk(items: [[String: String]], completion: ((Bool, String) -> Void)? = nil) {
        stagingService.deletePlaylistsBulk(items: items) { [weak self] success, msg in
            self?.telemetryService.fetchHevyRoutines()
            completion?(success, msg)
        }
    }

    public func setHevyDurationPaddingPct(_ pct: Int) {
        telemetryService.setHevyDurationPaddingPct(pct)
    }

    public func setHevyAutoCurateEnabled(_ enabled: Bool) {
        telemetryService.setHevyAutoCurateEnabled(enabled)
    }

    @Published public var curatingHevyRoutineIds: Set<String> = []
    @Published public var lastCuratedHevyRoutineId: String? = nil

    public func openStagedQueueInStudio() {
        self.playlistsStudioSegment = 0
        self.activeStudioTab = 4
    }

    public func fetchArchivedPlaylists(completion: (() -> Void)? = nil) {
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--list-archived-playlists"])
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                  let list = json["archived_playlists"] as? [[String: Any]] else {
                DispatchQueue.main.async { completion?() }
                return
            }

            let items = list.map { it in
                var provDTO: CurationProvenanceDTO? = nil
                if let provDict = it["curation_provenance"] as? [String: Any],
                   let provData = try? JSONSerialization.data(withJSONObject: provDict),
                   let decoded = try? JSONDecoder().decode(CurationProvenanceDTO.self, from: provData) {
                    provDTO = decoded
                }
                let rawRating = it.stringValue(forKey: "user_rating").trimmingCharacters(in: .whitespacesAndNewlines)
                let rawPulseId = it.stringValue(forKey: "pulse_entry_id").trimmingCharacters(in: .whitespacesAndNewlines)
                return ArchivedPlaylistItem(
                    archiveId: it.stringValue(forKey: "archive_id"),
                    playlistId: it.stringValue(forKey: "playlist_id"),
                    title: it.stringValue(forKey: "title", default: "Archived Playlist"),
                    displayTitle: it.stringValue(forKey: "display_title"),
                    model: it.stringValue(forKey: "model"),
                    summary: it.stringValue(forKey: "summary"),
                    pushedAt: it.stringValue(forKey: "pushed_at"),
                    trackCount: it.intValue(forKey: "track_count"),
                    durationMs: it.intValue(forKey: "duration_ms"),
                    curationProvenance: provDTO,
                    destinations: (it["destinations"] as? [String]) ?? [],
                    pushedToServer: it.boolValue(forKey: "pushed_to_server", default: true),
                    userRating: rawRating.isEmpty ? nil : rawRating,
                    pulseEntryId: rawPulseId.isEmpty ? nil : rawPulseId
                )
            }

            DispatchQueue.main.async {
                self.archivedPlaylists = items
                completion?()
            }
        }
    }

    public func repushArchivedPlaylist(archiveId: String, titleOverride: String? = nil, completion: @escaping (Bool, String) -> Void) {
        isRepushingArchive = true
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = ["cli_actions.py", "--repush-archived-playlist", archiveId]
            if let t = titleOverride?.trimmingCharacters(in: .whitespacesAndNewlines), !t.isEmpty {
                args.append(contentsOf: ["--title-override", t])
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let ok = json.boolValue(forKey: "success")
            let msg = json.stringValue(forKey: "message", default: ok ? "Playlist re-pushed successfully." : (json.stringValue(forKey: "error", default: "Failed to re-push playlist.")))

            DispatchQueue.main.async {
                self.isRepushingArchive = false
                self.stagingService.fetchActivePlaylists()
                self.fetchArchivedPlaylists()
                completion(ok, msg)
            }
        }
    }

    public func deleteArchivedPlaylists(archiveIds: [String], completion: @escaping (Bool, String) -> Void) {
        guard !archiveIds.isEmpty else { return }
        let path = self.repoPath
        let idsJoined = archiveIds.joined(separator: ",")
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--delete-archived-playlists", idsJoined])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let ok = json.boolValue(forKey: "success")
            let deletedCount = json.intValue(forKey: "deleted_count")
            let msg = ok ? "Deleted \(deletedCount) archive(s)." : "Failed to delete archives."

            DispatchQueue.main.async {
                self.fetchArchivedPlaylists()
                completion(ok, msg)
            }
        }
    }

    public func clearAllArchivedPlaylists(completion: @escaping (Bool, String) -> Void) {
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--clear-archived-playlists"])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let ok = json.boolValue(forKey: "success")
            let deletedCount = json.intValue(forKey: "deleted_count")
            let msg = ok ? "Cleared \(deletedCount) archived playlist(s)." : "Failed to clear generation archive."

            DispatchQueue.main.async {
                self.fetchArchivedPlaylists()
                completion(ok, msg)
            }
        }
    }

    public func fetchShootoutHistory(completion: (() -> Void)? = nil) {
        isLoadingShootoutHistory = true
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--shootout-history"])
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                  json.boolValue(forKey: "success"),
                  let telem = json["shootout_telemetry"] as? [String: Any] else {
                DispatchQueue.main.async {
                    self.isLoadingShootoutHistory = false
                    completion?()
                }
                return
            }

            var recentItems: [ShootoutSessionItem] = []
            if let list = telem["recent_shootouts"] as? [[String: Any]] {
                recentItems = list.map { item in
                    let rawDests = (item["destinations"] as? [String]) ?? []
                    let dests = rawDests.isEmpty ? ["Plex"] : rawDests
                    return ShootoutSessionItem(
                        timestamp: item.stringValue(forKey: "timestamp"),
                        prompt: item.stringValue(forKey: "prompt", default: "AI Curation"),
                        routineTitle: item.stringValue(forKey: "routine_title"),
                        decision: item.stringValue(forKey: "decision", default: "A"),
                        winnerModel: item.stringValue(forKey: "winner_model", default: "gemini"),
                        candidateAModel: item.stringValue(forKey: "candidate_a_model", default: "gemini"),
                        candidateBModel: item.stringValue(forKey: "candidate_b_model", default: "chatgpt"),
                        sharedPicksCount: item.intValue(forKey: "shared_picks_count"),
                        trackCount: item.intValue(forKey: "track_count"),
                        comparisonSummary: item.stringValue(forKey: "comparison_summary"),
                        destinations: dests
                    )
                }
            }

            let summary = ShootoutTelemetrySummary(
                totalShootouts: telem.intValue(forKey: "total_shootouts"),
                geminiWins: telem.intValue(forKey: "gemini_wins"),
                geminiWinRatePct: telem.doubleValue(forKey: "gemini_win_rate_pct"),
                chatgptWins: telem.intValue(forKey: "chatgpt_wins"),
                chatgptWinRatePct: telem.doubleValue(forKey: "chatgpt_win_rate_pct"),
                claudeWins: telem.intValue(forKey: "claude_wins"),
                claudeWinRatePct: telem.doubleValue(forKey: "claude_win_rate_pct"),
                localWins: telem.intValue(forKey: "local_wins"),
                localWinRatePct: telem.doubleValue(forKey: "local_win_rate_pct"),
                bothPushed: telem.intValue(forKey: "both_pushed"),
                bothPushedPct: telem.doubleValue(forKey: "both_pushed_pct"),
                averageSharedPicks: telem.doubleValue(forKey: "average_shared_picks"),
                totalTracksCurated: telem.intValue(forKey: "total_tracks_curated"),
                recentShootouts: recentItems
            )

            DispatchQueue.main.async {
                self.shootoutTelemetry = summary
                self.isLoadingShootoutHistory = false
                completion?()
            }
        }
    }

    public func clearShootoutHistory(completion: (() -> Void)? = nil) {
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--clear-shootout-history"])
            self.fetchShootoutHistory(completion: completion)
        }
    }

    public func generatePlaylist(
        prompt: String,
        duration: Int = 45,
        routineTitle: String? = nil,
        preset: String? = nil,
        isReroll: Bool = false,
        forceSingle: Bool = false,
        forceDual: Bool = false,
        excludeKeys: [Int] = [],
        excludeSignatures: [String] = [],
        useSelectedRoutine: Bool = true,
        completion: (() -> Void)? = nil
    ) {
        self.activeCurationDuration = duration
        self.targetDurationMinutes = duration
        let activePreset = preset ?? selectedVibeKey
        VibePresetHistoryStore.shared.recordUsage(presetId: activePreset, prompt: prompt)
        let dualShootout = forceSingle ? false : (forceDual ? true : shouldUseDualShootout)
        self.isCuratingDual = dualShootout
        stagingService.generatePlaylist(
            prompt: prompt,
            duration: duration,
            curationMode: curationMode,
            aiConfigured: aiConfigured,
            aiProvider: aiProvider,
            shouldUseDualShootout: dualShootout,
            forceSingle: forceSingle,
            routineTitle: routineTitle ?? (useSelectedRoutine ? selectedRoutineTitle : nil),
            preset: activePreset,
            includeWarmup: includeWarmup,
            isReroll: isReroll,
            excludeKeys: excludeKeys,
            excludeSignatures: excludeSignatures,
            sonicBridgeMode: sonicBridgeMode,
            completion: completion
        )
    }

    public func regeneratePendingPlaylist() {
        guard let pending = pendingPlaylist else { return }
        let promptToUse = pending.prompt.isEmpty ? (customPromptText.isEmpty ? pending.title : customPromptText) : pending.prompt
        let durationToUse = pending.targetDurationMinutes > 0 ? pending.targetDurationMinutes : targetDurationMinutes

        let prevKeys = pending.tracks.compactMap { Int($0.ratingKey) }
        let prevSigs = pending.tracks.map { track -> String in
            let a = track.artist.lowercased().replacingOccurrences(of: "[^a-z0-9]", with: "", options: .regularExpression)
            let t = track.title.lowercased().replacingOccurrences(of: "[^a-z0-9]", with: "", options: .regularExpression)
            return "\(a)::\(t)"
        }

        generatePlaylist(
            prompt: promptToUse.isEmpty ? "Upbeat high energy workout" : promptToUse,
            duration: durationToUse,
            routineTitle: pending.routineTitle ?? selectedRoutineTitle,
            isReroll: true,
            excludeKeys: prevKeys,
            excludeSignatures: prevSigs
        )
    }

    public func generateDailyPulse(stageOnly: Bool = false) {
        pulseCoordinator.generateDailyPulse(stageOnly: stageOnly)
    }

    public func clearDailyPulseHistory() {
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--clear-daily-pulse-history"])
            DispatchQueue.main.async {
                self.dailyPulseHistory = []
                self.pulseCoordinator.dailyPulseHistory = []
            }
        }
    }

    public func setDailyPulseModel(_ model: String) {
        pulseCoordinator.setDailyPulseModel(model)
    }

    public func setDailyPulseCurationMode(_ mode: CurationMode) {
        pulseCoordinator.setDailyPulseCurationMode(mode)
    }

    public func setDailyPulseEnabled(_ enabled: Bool) {
        pulseCoordinator.setDailyPulseEnabled(enabled)
    }

    public func setDailyPulseDuration(_ minutes: Int) {
        pulseCoordinator.setDailyPulseDuration(minutes)
    }

    public func setDailyPulseTime(_ timeStr: String) {
        pulseCoordinator.setDailyPulseTime(timeStr)
    }

    public func checkAutoDailyPulse(forceRetry: Bool = false) {
        pulseCoordinator.checkAutoDailyPulse(forceRetry: forceRetry)
    }

    public func formatDurationLabel(_ minutes: Int) -> String {
        pulseCoordinator.formatDurationLabel(minutes)
    }

    public func formatScheduleTimeDisplay(_ time24: String) -> String {
        pulseCoordinator.formatScheduleTimeDisplay(time24)
    }

    public func setAiDailyRequestLimit(_ limit: Int) {
        telemetryService.setAiDailyRequestLimit(limit)
    }

    public func resetAiUsage() {
        telemetryService.resetAiUsage()
    }

    // MARK: - Utility Functions

    public func snapDuration(_ mins: Int) -> Int {
        let valid = [10, 15, 20, 30, 45, 60, 75, 90, 120, 150, 180, 240, 300, 360, 420, 480]
        return valid.min(by: { abs($0 - mins) < abs($1 - mins) }) ?? mins
    }

    public func snapSliderDuration(_ rawValue: Double) -> Int {
        if rawValue <= 120.0 {
            let snapped = Int((rawValue / 15.0).rounded()) * 15
            return max(15, min(120, snapped))
        } else {
            let snapped = Int((rawValue / 30.0).rounded()) * 30
            return max(150, min(480, snapped))
        }
    }

    public func composeRoutinePrompt(routine: HevyRoutineItem, userModifier: String = "") -> String {
        var parts: [String] = []
        parts.append("\(routine.title) strength workout")

        var details: [String] = []
        if !routine.muscleSummary.isEmpty {
            details.append("Focus: \(routine.muscleSummary)")
        }
        if !routine.exercises.isEmpty {
            let topEx = routine.exercises.prefix(4).joined(separator: ", ")
            details.append("Exercises: \(topEx)")
        }
        if !equilibriumSummary.isEmpty {
            details.append("Athlete Recovery: \(equilibriumSummary)")
        }
        let cleanMod = userModifier.trimmingCharacters(in: .whitespacesAndNewlines)
        if !cleanMod.isEmpty {
            details.append("Musical Direction: \(cleanMod)")
        }
        if !details.isEmpty {
            parts.append("(\(details.joined(separator: " | ")))")
        }
        return parts.joined(separator: " ")
    }

    public func updateSize(width: CGFloat, height: CGFloat) {
        let clampedW = max(440, min(800, width))
        let clampedH = max(AppLayoutConfig.shared.activeMinHeight, min(1000, height))
        self.popoverWidth = clampedW
        self.popoverHeight = clampedH
        NotificationCenter.default.post(
            name: Notification.Name("CadenceResizePopover"),
            object: NSSize(width: clampedW, height: clampedH)
        )
    }

    public func saveSize() {
        AppLayoutConfig.shared.saveActivePopoverSize(width: popoverWidth, height: popoverHeight, notifyApp: false)
    }

    public func openInBrowser(_ targetUrl: String? = nil) {
        var destination = (targetUrl != nil && !targetUrl!.isEmpty) ? targetUrl! : activeSourceWebUrl
        if destination.contains("plexamp://") {
            destination = activeSourceWebUrl
        }
        if let u = URL(string: destination) {
            NSWorkspace.shared.open(u)
        }
    }

    public func setPushToPlex(_ enabled: Bool) {
        self.pushToPlex = enabled
        StorageManager.shared.setEnvValue(key: "PUSH_TO_PLEX", value: enabled ? "true" : "false")
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            _ = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--toggle-push-plex", enabled ? "on" : "off"])
            DispatchQueue.main.async { self.refreshStatus() }
        }
    }

    public func setPushToNavidrome(_ enabled: Bool) {
        self.pushToNavidrome = enabled
        self.navidromeMirrorPush = enabled
        StorageManager.shared.setEnvValue(key: "PUSH_TO_NAVIDROME", value: enabled ? "true" : "false")
        StorageManager.shared.setEnvValue(key: "NAVIDROME_MIRROR_PUSH", value: enabled ? "true" : "false")
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            _ = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--toggle-push-navidrome", enabled ? "on" : "off"])
            DispatchQueue.main.async { self.refreshStatus() }
        }
    }

    public func setDailyPulseRetentionDays(_ days: Int) {
        let clamped = max(1, min(30, days))
        self.dailyPulseRetentionDays = clamped
        StorageManager.shared.setEnvValue(key: "DAILY_PULSE_WINDOW", value: "\(clamped)")
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            _ = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--set-retention-days", "\(clamped)"])
            DispatchQueue.main.async { self.refreshStatus() }
        }
    }

    public func setAIPlaylistRetentionLimit(_ limit: Int) {
        let clamped = max(0, min(100, limit))
        self.aiPlaylistRetentionLimit = clamped
        StorageManager.shared.setEnvValue(key: "AI_PLAYLIST_RETENTION_LIMIT", value: "\(clamped)")
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            _ = AppStateManager.runPythonSync(repoPath: self.repoPath, arguments: ["cli_actions.py", "--set-ai-playlist-retention", "\(clamped)"])
            DispatchQueue.main.async { self.refreshStatus() }
        }
    }

    public func setEnableGemini(_ enabled: Bool) {
        authCoordinator.setEnableGemini(enabled)
    }

    public func setEnableOpenai(_ enabled: Bool) {
        authCoordinator.setEnableOpenai(enabled)
    }

    // MARK: - AudioMuse Song Path, Sonic Depth & Autocomplete

    public func searchLibraryTracks(query: String, completion: @escaping ([LibraryTrackItemDTO]) -> Void) {
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: [
                "cli_actions.py",
                "--search-library-tracks",
                "--query", query,
            ])
            let dto = try? JSONDecoder().decode(LibraryTrackSearchResponseDTO.self, from: res.data)
            let tracks = dto?.tracks ?? []
            DispatchQueue.main.async {
                completion(tracks)
            }
        }
    }

    public func generateSongPath(
        startKey: Int,
        endKey: Int? = nil,
        targetMood: String? = nil,
        journeyStyle: String = "direct_blend",
        steps: Int = 10,
        ancestryDive: Double = 0.3,
        completion: (() -> Void)? = nil
    ) {
        guard !isGenerating else { return }
        isGenerating = true
        isCuratingDual = false
        setStatus("Crafting Song Path Journey...", kind: .inProgress)

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = [
                "cli_actions.py",
                "--generate-song-path",
                "--start-key", "\(startKey)",
                "--journey-style", journeyStyle,
                "--journey-steps", "\(steps)",
                "--ancestry-dive", String(format: "%.2f", ancestryDive),
            ]
            if let ek = endKey {
                args.append(contentsOf: ["--end-key", "\(ek)"])
            }
            if let mood = targetMood, !mood.isEmpty {
                args.append(contentsOf: ["--end-mood", mood.lowercased()])
            }

            _ = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            DispatchQueue.main.async {
                self.isGenerating = false
                self.setStatus("Song Path Ready", kind: .success)
                self.stagingService.fetchPendingPlaylist {
                    self.refreshStatus()
                    completion?()
                }
            }
        }
    }

    public func generateSonicDepth(
        seedKey: Int,
        depthMode: String = "close_match",
        limit: Int = 15,
        spread: Double = 0.5,
        completion: (() -> Void)? = nil
    ) {
        guard !isGenerating else { return }
        isGenerating = true
        isCuratingDual = false
        setStatus("Exploring Sonic Depth...", kind: .inProgress)

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let args = [
                "cli_actions.py",
                "--generate-sonic-depth",
                "--seed-key", "\(seedKey)",
                "--depth-mode", depthMode,
                "--depth-limit", "\(limit)",
                "--radial-spread", String(format: "%.2f", spread),
            ]

            _ = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            DispatchQueue.main.async {
                self.isGenerating = false
                self.setStatus("Sonic Depth Mix Ready", kind: .success)
                self.stagingService.fetchPendingPlaylist {
                    self.refreshStatus()
                    completion?()
                }
            }
        }
    }

    public func fetchAudioMuseSummary(completion: ((AudioMuseSummaryDTO?) -> Void)? = nil) {
        let path = self.repoPath
        DispatchQueue.global(qos: .utility).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--audiomuse-summary"])
            struct WrapDTO: Codable {
                let success: Bool?
                let summary: AudioMuseSummaryDTO?
            }
            let wrap = try? JSONDecoder().decode(WrapDTO.self, from: res.data)
            DispatchQueue.main.async {
                self.audiomuseSummary = wrap?.summary
                completion?(wrap?.summary)
            }
        }
    }
}
