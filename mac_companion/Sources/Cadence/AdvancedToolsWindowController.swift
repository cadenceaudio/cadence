import SwiftUI

struct AdvancedToolsHubView: View {
    @ObservedObject var state: AppStateManager
    var initialSection: StudioSection = .sources
    var initialMusicSubTab: MusicSourceSubTab = .servers
    var initialHelpTopic: HelpTopic? = nil
    var onDismiss: () -> Void

    @State var plexUrl: String = ""
    @State var plexToken: String = ""
    @State var plexUseHostedWeb: Bool = true
    @State var aiProvider: String = "gemini"
    @State var enableGemini: Bool = true
    @State var geminiKey: String = ""
    @State var aiModel: String = "gemini-3.5-flash"
    @State var enableOpenai: Bool = true
    @State var openaiKey: String = ""
    @State var openaiModel: String = "o3-mini"
    @State var enableAnthropic: Bool = true
    @State var anthropicKey: String = ""
    @State var anthropicModel: String = "claude-sonnet-5-5"
    @State var enableLocalLlm: Bool = false
    @State var localLlmBaseUrl: String = ""
    @State var localLlmModel: String = ""
    @State var localLlmApiKey: String = ""
    @State var localLlmTimeout: String = "150"
    @State var localLlmCandidateCap: String = "120"
    @State var localLlmReasoningEffort: String = "low"
    @State var shootoutPartner: String = ""
    @State var defaultDualCompare: Bool = true
    @State var hevyKey: String = ""
    @State var maxPlaylists: String = "8"
    @State var testPlexMessage: String = ""
    @State var testPlexSuccess: Bool? = nil
    @State var testAiMessage: String = ""
    @State var testAiSuccess: Bool? = nil
    @State var testHevyMessage: String = ""
    @State var testHevySuccess: Bool? = nil
    @State var isTestingPlex: Bool = false
    @State var isTestingAi: Bool = false
    @State var isTestingHevy: Bool = false
    @State var isRunningUnitTests: Bool = false
    @State var userPins: [String: String] = [:]

    // Excluded Genres, Location & Daily Pulse
    @State var excludedGenresStr: String = ""
    @State var excludeInstrumentalVersions: Bool = true
    @State var userLocation: String = ""
    @State var enableDailyPulse: Bool = true
    @State var enableDailyPulseBiometrics: Bool = true
    @State var enableStressAwareCuration: Bool = false
    @State var enableLivingPulse: Bool = true
    @State var pulseAfternoonTime: String = "13:30"
    @State var pulseEveningTime: String = "19:30"
    @State var pulseAfternoonEnabled: Bool = true
    @State var pulseEveningEnabled: Bool = true
    @State var enablePlaybackGuard: Bool = true
    @State var cadenceLifecycleModel: String = "evergreen"
    @State var dailyPulseDuration: Int = 60
    @State var dailyPulseTime: String = "07:00"
    @State var dailyPulseModel: String = "default"
    @State var dailyPulseCurationMode: CurationMode = .balanced
    @State var dailyPulseWindow: String = "5"
    @State var isSavedFeedback: Bool = false
    @State var saveErrorMessage: String? = nil
    @State var isCleaningDailyPlaylists: Bool = false
    @State var cleanDailyPlaylistsMessage: String = ""
    @State var showCleanDailyConfirm: Bool = false

    // Artist Diversity & Repetition Guardrails
    @State var artistCapPolicy: String = "dynamic"
    @State var enableCooldownHistory: Bool = true; @State var artistCooldownDays: Int = 21
    @State var minArtistSeparationTracks: Int = 5; @State var cooldownBypassArtistsStr: String = ""

    // Server Discovery
    @State var discoveredServers: [[String: Any]] = []
    @State var isDiscoveringServers: Bool = false
    @State var discoveryMessage: String = ""
    @State var discoverySuccess: Bool? = nil

    // Navigation & Diagnostics View State
    @State var selectedSection: StudioSection = .sources
    @State var selectedMusicSubTab: MusicSourceSubTab = .servers
    @State var requestedHelpTopic: HelpTopic? = nil
    @State var logCategoryFilter: String = "ALL"
    @State var logLineLimit: Int = 100
    @State var logSearchFilter: String = ""
    @State var logAutoScroll: Bool = true

    // Onboarding Wizard & Provider Draft Safety State
    @State var showOnboardingWizard: Bool = false
    @State var draftEnabledProviders: Set<String> = []
    @State var draftProviderInputs: [String: String] = [:]
    @State var initialProviderState: Set<String> = []
    @State var initialProviderInputs: [String: String] = [:]
    @State var providerSavedFeedback: Bool = false
    @State var initialSettingsSnapshot: SmartSetupSnapshot? = nil
    @State var isTestingOura: Bool = false; @State var isSyncingOura: Bool = false; @State var showOuraLegacyPat: Bool = false
    @State var testOuraMessage: String = ""; @State var testOuraSuccess: Bool? = nil
    @State var isTestingWhoop: Bool = false; @State var isSyncingWhoop: Bool = false; @State var testWhoopMessage: String = ""; @State var testWhoopSuccess: Bool? = nil

    var hasUncommittedProviderChanges: Bool {
        draftEnabledProviders != initialProviderState || draftProviderInputs != initialProviderInputs
    }

    // OAuth PIN Polling State
    @State var isPollingPin: Bool = false
    @State var activePinId: Int? = nil
    @State var pollTimer: Timer? = nil
    @State var pollAttempts: Int = 0

    // Library Source State
    @State var librarySource: String = "plex"
    @State var enablePlex: Bool = true

    // Navidrome / Subsonic Integration State
    @State var enableNavidrome: Bool = false
    @State var navidromeUrl: String = ""
    @State var navidromeUser: String = "admin"
    @State var navidromePassword: String = ""
    @State var navidromeMirrorPush: Bool = true
    @State var isTestingNavidrome: Bool = false
    @State var testNavidromeMessage: String = ""
    @State var testNavidromeSuccess: Bool? = nil

    // Jellyfin Integration State
    @State var enableJellyfin: Bool = false
    @State var jellyfin = JellyfinSettingsDraft()

    // AudioMuse-AI Sonic Provider State
    @State var enableAudioMuse: Bool = false
    @State var audioMuseUrl: String = ""
    @State var audioMuseToken: String = ""
    @State var preferAudioMuse: Bool = true
    @State var isTestingAudioMuse: Bool = false
    @State var testAudioMuseMessage: String = ""
    @State var testAudioMuseSuccess: Bool? = nil
    @State var audioMuseIsScanning: Bool = false
    @State var audioMuseProgressPct: Double? = nil
    @State var audioMuseSummary: String = ""
    @State var isFetchingAudioMuseStatus: Bool = false

    // Last.fm Cultural Graph & Collaborative Provider State
    @State var enableLastFM: Bool = false
    @State var lastfmApiKey: String = ""
    @State var lastfmUsername: String = ""
    @State var lastfmScrobbleMode: String = "hybrid"
    @State var isTestingLastFM: Bool = false
    @State var testLastFMMessage: String = ""
    @State var testLastFMSuccess: Bool? = nil
    @State var showClearScrobblesAlert: Bool = false
    @State var isClearingScrobbles: Bool = false

    // ListenBrainz Open Collaborative & Telemetry Provider State
    @State var enableListenBrainz: Bool = false
    @State var listenbrainzUsername: String = ""
    @State var listenbrainzUserToken: String = ""
    @State var isTestingListenBrainz: Bool = false
    @State var testListenBrainzMessage: String = ""
    @State var testListenBrainzSuccess: Bool? = nil
    @State var listenbrainzMirror = ListenBrainzMirrorDraft()
    @State var loadedEnvValues: [String: String] = [:]

    var body: some View {
        VStack(spacing: 0) {
            hubHeaderBar
            Divider()
            studioNavigationBar
            Divider()
            studioTabContent
        }
        .frame(minWidth: 1020, minHeight: 720)
        .background(state.currentTheme.canvasSurface)
        .tint(state.currentTheme.actionTint)
        .trackUnsavedSetup(dirty: hasUnsavedChanges, save: { saveSettings() }, revert: { loadCurrentSettings() })
        .preferredColorScheme(state.appAppearanceMode.colorScheme)
        .environment(\.cadenceTextScale, state.textScale)
        .environment(\.cadenceStudioSpacing, StudioSpacing.resolve(density: state.interfaceDensity, textScale: state.textScale))
        .sheet(isPresented: $showOnboardingWizard) {
            FirstRunOnboardingSheet(state: state) {
                showOnboardingWizard = false
                loadCurrentSettings()
            }
        }
        .onAppear {
            selectedSection = initialSection
            selectedMusicSubTab = initialMusicSubTab
            requestedHelpTopic = initialHelpTopic
            loadCurrentSettings()
            // Vault-held values (usernames, "Saved" markers) arrive async; apply them cleanly even if another tab was touched.
            StorageManager.shared.refreshVaultSnapshot {
                if !hasUnsavedChanges { loadCurrentSettings() } else { mergeUntouchedSettingsFromStorage() }
            }
            if LogManager.shared.latestDiagnostics == nil {
                LogManager.shared.runDiagnosticsCheck(repoPath: state.repoPath)
            }
            NowPlayingStore.shared.beginObserving(repoPath: state.repoPath)
            if initialSection == .themeStudio {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.1) {
                    NotificationCenter.default.post(name: Notification.Name("CadenceOpenCustomThemeEditor"), object: nil)
                }
            }
        }
        .onDisappear {
            NowPlayingStore.shared.endObserving()
        }
        .onReceive(NotificationCenter.default.publisher(for: .cadenceVaultSnapshotDidChange)) { _ in
            if !hasUnsavedChanges { loadCurrentSettings() } else { mergeUntouchedSettingsFromStorage() }
        }
        .onReceive(NotificationCenter.default.publisher(for: Notification.Name("CadenceSelectStudioSection"))) { note in
            if let sec = note.object as? StudioSection {
                withAnimation {
                    state.activeStudioTab = 5
                    selectedSection = sec
                }
                if sec == .themeStudio {
                    DispatchQueue.main.asyncAfter(deadline: .now() + 0.08) {
                        NotificationCenter.default.post(name: Notification.Name("CadenceOpenCustomThemeEditor"), object: nil)
                    }
                }
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: Notification.Name("CadenceSelectMusicSubTab"))) { note in
            if let subTab = note.object as? MusicSourceSubTab {
                withAnimation {
                    state.activeStudioTab = 5
                    selectedSection = .sources
                    selectedMusicSubTab = subTab
                }
            }
        }
        .onReceive(NotificationCenter.default.publisher(for: Notification.Name("CadenceSelectHelpTopic"))) { note in
            if let topic = note.object as? HelpTopic {
                withAnimation {
                    state.activeStudioTab = 5
                    selectedSection = .help
                    requestedHelpTopic = topic
                }
            }
        }
    }
}

