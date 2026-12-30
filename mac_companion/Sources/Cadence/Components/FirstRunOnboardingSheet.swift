import SwiftUI
import AppKit

/// A linear 4-step onboarding wizard for Cadence with skip/deferral capability.
/// Guides users through initial setup:
/// 1. Profile & Daily Rhythm ➔ 2. Music Server Connection ➔ 3. Wearables & Strength ➔ 4. AI Engine & Theme.
/// Can also be re-launched on demand from Settings.
public struct FirstRunOnboardingSheet: View {
    @ObservedObject var state: AppStateManager
    var onComplete: () -> Void

    @State private var currentStep: Int = 1
    private let totalSteps = 4

    // Step 1: Profile & Preferences
    @State private var athleteName: String = ""
    @State private var userLocation: String = ""
    @State private var baselineWakeTime: String = "07:00"
    @State private var baselineBedtime: String = "23:00"
    @State private var preferredDuration: Int = 45
    @State private var selectedCurationMode: CurationMode = .balanced

    // Step 2: Music Server Connection
    @State private var selectedServerKind: String = "plex"
    @State private var plexUrl: String = "http://127.0.0.1:32400"
    @State private var plexToken: String = ""
    @State private var navidromeUrl: String = "http://localhost:4533"
    @State private var navidromeUser: String = "admin"
    @State private var navidromePassword: String = ""

    // Step 3: Wearables & Biometrics
    @State private var draftEnableAppleHealth: Bool = true
    @State private var draftEnableOura: Bool = true
    @State private var ouraToken: String = ""
    @State private var draftEnableWhoop: Bool = false
    @State private var whoopToken: String = ""
    @State private var draftEnableHevy: Bool = true
    @State private var draftHevyKey: String = ""

    // Step 4: AI Coach & Palette
    @State private var selectedAiProvider: String = "gemini"
    @State private var geminiKey: String = ""
    @State private var openaiKey: String = ""
    @State private var claudeKey: String = ""
    @State private var localLlmUrl: String = "http://127.0.0.1:1234/v1"
    @State private var localLlmKey: String = ""
    @State private var selectedTheme: ThemePalette = ThemeManager.shared.activePalette
    @State private var showPairRemoteSheet: Bool = false

    public init(state: AppStateManager, onComplete: @escaping () -> Void) {
        self.state = state
        self.onComplete = onComplete
    }

    public var body: some View {
        VStack(spacing: 0) {
            // Header: Step Progress Bar & Title
            VStack(spacing: 12) {
                HStack {
                    HStack(spacing: 8) {
                        CadenceBrandIconView(size: 24, solidColor: selectedTheme.isMonochrome ? .primary : selectedTheme.actionTint)
                        Text("Continuum Setup Wizard")
                            .font(.system(size: 16, weight: .bold))
                    }

                    Spacer()

                    Text("Step \(currentStep) of \(totalSteps)")
                        .font(.system(size: 11, weight: .semibold, design: .monospaced))
                        .foregroundColor(.cadenceSecondaryText)
                }

                // Segmented Progress Track
                HStack(spacing: 6) {
                    ForEach(1...totalSteps, id: \.self) { step in
                        Capsule()
                            .fill(step <= currentStep ? selectedTheme.actionTint : Color.primary.opacity(0.12))
                            .frame(height: 4)
                    }
                }
            }
            .padding(.horizontal, 24)
            .padding(.top, 20)
            .padding(.bottom, 16)
            .background(Color.cadenceInsetWell(darkAlpha: 0.25))

            Divider()

            // Step Content Body
            ScrollView {
                VStack(alignment: .leading, spacing: 20) {
                    if currentStep == 1 {
                        HStack(spacing: 10) {
                            Image(systemName: "antenna.radiowaves.left.and.right")
                                .foregroundColor(selectedTheme.actionTint)
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Already running a Continuum Host?")
                                    .font(.system(size: 11.5, weight: .semibold))
                                Text("Pair this Mac as a Remote Client to a Mac or Docker Host instead of configuring local servers.")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            Spacer()
                            Button("Connect to Host…") {
                                showPairRemoteSheet = true
                            }
                            .controlSize(.small)
                        }
                        .padding(10)
                        .background(selectedTheme.insetFill)
                        .cornerRadius(8)
                    }
                    switch currentStep {
                    case 1:
                        FirstRunProfileStepView(
                            athleteName: $athleteName,
                            userLocation: $userLocation,
                            baselineWakeTime: $baselineWakeTime,
                            baselineBedtime: $baselineBedtime,
                            preferredDuration: $preferredDuration,
                            selectedCurationMode: $selectedCurationMode,
                            onAutoDetectLocation: { autoDetectLocation() }
                        )
                    case 2:
                        FirstRunServerStepView(
                            state: state,
                            selectedServerKind: $selectedServerKind,
                            plexUrl: $plexUrl,
                            plexToken: $plexToken,
                            navidromeUrl: $navidromeUrl,
                            navidromeUser: $navidromeUser,
                            navidromePassword: $navidromePassword
                        )
                    case 3:
                        FirstRunWearablesStepView(
                            state: state,
                            enableAppleHealth: $draftEnableAppleHealth,
                            enableOura: $draftEnableOura,
                            ouraToken: $ouraToken,
                            enableWhoop: $draftEnableWhoop,
                            whoopToken: $whoopToken,
                            enableHevy: $draftEnableHevy,
                            hevyKey: $draftHevyKey
                        )
                    case 4:
                        FirstRunAICoachStepView(
                            state: state,
                            selectedAiProvider: $selectedAiProvider,
                            geminiKey: $geminiKey,
                            openaiKey: $openaiKey,
                            claudeKey: $claudeKey,
                            localLlmUrl: $localLlmUrl,
                            localLlmKey: $localLlmKey,
                            selectedTheme: $selectedTheme
                        )
                    default:
                        EmptyView()
                    }
                }
                .padding(24)
            }

            Divider()

            // Navigation Footer
            HStack {
                if currentStep > 1 {
                    Button(action: {
                        withAnimation(.easeInOut(duration: 0.2)) {
                            currentStep -= 1
                        }
                    }) {
                        HStack(spacing: 4) {
                            Image(systemName: "chevron.left")
                            Text("Back")
                        }
                        .font(.system(size: 12, weight: .semibold))
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.regular)
                }

                Button("Set Up Later") {
                    skipOnboarding()
                }
                .buttonStyle(.plain)
                .foregroundColor(.cadenceSecondaryText)
                .font(.system(size: 11, weight: .medium))
                .padding(.leading, currentStep > 1 ? 8 : 0)

                Spacer()

                Button(action: {
                    if currentStep < totalSteps {
                        withAnimation(.easeInOut(duration: 0.2)) {
                            currentStep += 1
                        }
                    } else {
                        commitOnboarding()
                    }
                }) {
                    HStack(spacing: 6) {
                        Text(currentStep == totalSteps ? "Complete Setup" : "Continue")
                        Image(systemName: currentStep == totalSteps ? "checkmark.circle.fill" : "chevron.right")
                    }
                    .font(.system(size: 12, weight: .bold))
                }
                .buttonStyle(.borderedProminent)
                .tint(selectedTheme.actionTint)
                .controlSize(.regular)
            }
            .padding(.horizontal, 24)
            .padding(.vertical, 16)
            .background(Color.cadenceInsetWell(darkAlpha: 0.20))
        }
        .frame(width: 580, height: 500)
        .background(state.currentTheme.canvasSurface)
        .onAppear {
            seedInitialValues()
        }
        .sheet(isPresented: $showPairRemoteSheet) {
            PairRemoteHostSheet(state: state, isPresented: $showPairRemoteSheet)
        }
        .onChange(of: showPairRemoteSheet) { open in
            if !open && CadenceHostRoleStore.shared.isClientMode {
                UserDefaults.standard.set(true, forKey: "CadenceHasCompletedOnboarding")
                onComplete()
            }
        }
    }

    private func autoDetectLocation() {
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: state.repoPath,
                arguments: ["cli_actions.py", "--weather-status"]
            )
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                  let city = json["city"] as? String, !city.isEmpty else {
                return
            }
            let region = json["region"] as? String ?? ""
            DispatchQueue.main.async {
                self.userLocation = region.isEmpty ? city : "\(city), \(region)"
            }
        }
    }

    private func seedInitialValues() {
        let savedName = StorageManager.shared.getEnvValue(for: "ATHLETE_NAME") ?? ""
        athleteName = savedName.isEmpty ? state.currentUserName : savedName
        userLocation = StorageManager.shared.getEnvValue(for: "USER_LOCATION") ?? ""
        baselineWakeTime = StorageManager.shared.getEnvValue(for: "BASELINE_WAKE_TIME") ?? "07:00"
        baselineBedtime = StorageManager.shared.getEnvValue(for: "BASELINE_BEDTIME") ?? "23:00"
        selectedServerKind = (StorageManager.shared.getEnvValue(for: "LIBRARY_SOURCE") ?? "plex").lowercased()
        plexUrl = StorageManager.shared.getEnvValue(for: "PLEX_URL") ?? "http://127.0.0.1:32400"
        plexToken = StorageManager.shared.getEnvValue(for: "PLEX_TOKEN") ?? ""
        navidromeUrl = StorageManager.shared.getEnvValue(for: "NAVIDROME_URL") ?? "http://localhost:4533"
        navidromeUser = StorageManager.shared.getEnvValue(for: "NAVIDROME_USER") ?? "admin"
        navidromePassword = StorageManager.shared.getEnvValue(for: "NAVIDROME_PASSWORD") ?? ""
        draftHevyKey = StorageManager.shared.getEnvValue(for: "HEVY_API_KEY") ?? ""
        geminiKey = StorageManager.shared.getEnvValue(for: "GEMINI_API_KEY") ?? ""
        openaiKey = StorageManager.shared.getEnvValue(for: "OPENAI_API_KEY") ?? ""
        claudeKey = StorageManager.shared.getEnvValue(for: "ANTHROPIC_API_KEY") ?? ""
        localLlmUrl = StorageManager.shared.getEnvValue(for: "LOCAL_LLM_BASE_URL").flatMap { $0.isEmpty ? nil : $0 } ?? "http://127.0.0.1:1234/v1"
        localLlmKey = StorageManager.shared.getEnvValue(for: "LOCAL_LLM_API_KEY") ?? ""
        let storedProvider = (StorageManager.shared.getEnvValue(for: "AI_PROVIDER") ?? "").lowercased()
        let localEnabled = (StorageManager.shared.getEnvValue(for: "ENABLE_LOCAL_LLM") ?? "false").lowercased() == "true"
        if storedProvider == "local" || (localEnabled && geminiKey.isEmpty && openaiKey.isEmpty && claudeKey.isEmpty) {
            selectedAiProvider = "local"
        } else if ["gemini", "openai", "anthropic"].contains(storedProvider) {
            selectedAiProvider = storedProvider
        } else if geminiKey.isEmpty && openaiKey.isEmpty && claudeKey.isEmpty {
            selectedAiProvider = "smart_dj"
        } else {
            selectedAiProvider = "gemini"
        }
        ouraToken = StorageManager.shared.getEnvValue(for: "OURA_API_TOKEN") ?? ""
        whoopToken = StorageManager.shared.getEnvValue(for: "WHOOP_API_TOKEN") ?? ""
        draftEnableAppleHealth = (StorageManager.shared.getEnvValue(for: "ENABLE_APPLE_HEALTH") ?? "true").lowercased() != "false"
        draftEnableOura = (StorageManager.shared.getEnvValue(for: "ENABLE_OURA") ?? "true").lowercased() != "false"
        draftEnableWhoop = (StorageManager.shared.getEnvValue(for: "ENABLE_WHOOP") ?? "false").lowercased() == "true"
        draftEnableHevy = state.hevyConfigured
        selectedTheme = state.currentTheme
    }

    private func skipOnboarding() {
        UserDefaults.standard.set(true, forKey: "CadenceHasCompletedOnboarding")
        onComplete()
    }

    private func commitOnboarding() {
        UserDefaults.standard.set(true, forKey: "CadenceHasCompletedOnboarding")
        let storage = StorageManager.shared

        // Persist chosen music server configuration
        if selectedServerKind == "plex" {
            storage.setEnvValue(key: "ENABLE_PLEX", value: "true")
            storage.setEnvValue(key: "LIBRARY_SOURCE", value: "plex")
            let trimmedPlexUrl = plexUrl.trimmingCharacters(in: .whitespaces)
            if !trimmedPlexUrl.isEmpty { storage.setEnvValue(key: "PLEX_URL", value: trimmedPlexUrl) }
            if !plexToken.isEmpty {
                storage.setEnvValue(key: "PLEX_TOKEN", value: plexToken.trimmingCharacters(in: .whitespaces))
            }
        } else if selectedServerKind == "navidrome" {
            storage.setEnvValue(key: "ENABLE_NAVIDROME", value: "true")
            storage.setEnvValue(key: "LIBRARY_SOURCE", value: "navidrome")
            let trimmedNavUrl = navidromeUrl.trimmingCharacters(in: .whitespaces)
            let trimmedNavUser = navidromeUser.trimmingCharacters(in: .whitespaces)
            if !trimmedNavUrl.isEmpty { storage.setEnvValue(key: "NAVIDROME_URL", value: trimmedNavUrl) }
            if !trimmedNavUser.isEmpty { storage.setEnvValue(key: "NAVIDROME_USER", value: trimmedNavUser) }
            if !navidromePassword.isEmpty {
                storage.setEnvValue(key: "NAVIDROME_PASSWORD", value: navidromePassword)
            }
        } else if selectedServerKind == "jellyfin" {
            storage.setEnvValue(key: "ENABLE_JELLYFIN", value: "true")
            storage.setEnvValue(key: "LIBRARY_SOURCE", value: "jellyfin")
        }

        storage.setEnvValue(key: "ATHLETE_NAME", value: athleteName.trimmingCharacters(in: .whitespaces))
        storage.setEnvValue(key: "USER_LOCATION", value: userLocation.trimmingCharacters(in: .whitespaces))
        storage.setEnvValue(key: "BASELINE_WAKE_TIME", value: baselineWakeTime.trimmingCharacters(in: .whitespaces))
        storage.setEnvValue(key: "BASELINE_BEDTIME", value: baselineBedtime.trimmingCharacters(in: .whitespaces))
        storage.setEnvValue(key: "ENABLE_APPLE_HEALTH", value: draftEnableAppleHealth ? "true" : "false")
        storage.setEnvValue(key: "ENABLE_OURA", value: draftEnableOura ? "true" : "false")
        storage.setEnvValue(key: "ENABLE_WHOOP", value: draftEnableWhoop ? "true" : "false")
        if !ouraToken.isEmpty {
            storage.setEnvValue(key: "OURA_API_TOKEN", value: ouraToken.trimmingCharacters(in: .whitespacesAndNewlines))
        }
        if !draftHevyKey.isEmpty {
            storage.setEnvValue(key: "HEVY_API_KEY", value: draftHevyKey.trimmingCharacters(in: .whitespacesAndNewlines))
        }
        for (provider, envKey, value) in [("gemini", "GEMINI_API_KEY", geminiKey), ("openai", "OPENAI_API_KEY", openaiKey), ("anthropic", "ANTHROPIC_API_KEY", claudeKey)] where !value.isEmpty {
            storage.setEnvValue(key: envKey, value: value.trimmingCharacters(in: .whitespacesAndNewlines))
            if provider == selectedAiProvider { storage.setEnvValue(key: "AI_PROVIDER", value: provider) }
        }
        if selectedAiProvider == "local" {
            storage.setEnvValue(key: "ENABLE_LOCAL_LLM", value: "true")
            let trimmedUrl = localLlmUrl.trimmingCharacters(in: .whitespacesAndNewlines)
            if !trimmedUrl.isEmpty {
                storage.setEnvValue(key: "LOCAL_LLM_BASE_URL", value: trimmedUrl)
            }
            let trimmedLocalKey = localLlmKey.trimmingCharacters(in: .whitespacesAndNewlines)
            if !trimmedLocalKey.isEmpty {
                storage.setEnvValue(key: "LOCAL_LLM_API_KEY", value: trimmedLocalKey)
            }
            storage.setEnvValue(key: "AI_PROVIDER", value: "local")
        } else if selectedAiProvider == "smart_dj" {
            if (StorageManager.shared.getEnvValue(for: "ENABLE_LOCAL_LLM") ?? "").isEmpty {
                storage.setEnvValue(key: "ENABLE_LOCAL_LLM", value: "false")
            }
        }
        if !whoopToken.isEmpty {
            storage.setEnvValue(key: "WHOOP_API_TOKEN", value: whoopToken.trimmingCharacters(in: .whitespacesAndNewlines))
        }
        state.targetDurationMinutes = preferredDuration
        state.curationMode = selectedCurationMode
        state.currentTheme = selectedTheme
        state.refreshStatus()
        onComplete()
    }
}
