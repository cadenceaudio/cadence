import SwiftUI

// Settings load/save and provider drafts (moved out of AdvancedToolsWindowController.swift).
extension AdvancedToolsHubView {
    // MARK: - Actions & Persistence

    func loadCurrentSettings() {
        let storage = StorageManager.shared
        plexUrl = storage.getEnvValue(for: "PLEX_URL") ?? "http://127.0.0.1:32400"
        plexToken = storage.getEnvValue(for: "PLEX_TOKEN") ?? ""
        plexUseHostedWeb = (storage.getEnvValue(for: "PLEX_USE_HOSTED_WEB") ?? "true").lowercased() != "false"
        aiProvider = storage.getEnvValue(for: "AI_PROVIDER") ?? "gemini"
        enableGemini = (storage.getEnvValue(for: "ENABLE_GEMINI") ?? "true").lowercased() != "false"
        geminiKey = storage.getEnvValue(for: "GEMINI_API_KEY") ?? ""
        aiModel = storage.getEnvValue(for: "AI_MODEL") ?? "gemini-3.5-flash"
        enableOpenai = (storage.getEnvValue(for: "ENABLE_OPENAI") ?? "true").lowercased() != "false"
        openaiKey = storage.getEnvValue(for: "OPENAI_API_KEY") ?? ""
        let savedOai = storage.getEnvValue(for: "OPENAI_MODEL") ?? "o3-mini"
        if savedOai == "gpt-4.1-mini" || savedOai == "gpt-4.1" {
            openaiModel = "o3-mini"
        } else {
            openaiModel = savedOai
        }
        enableAnthropic = (storage.getEnvValue(for: "ENABLE_ANTHROPIC") ?? "true").lowercased() != "false"
        anthropicKey = storage.getEnvValue(for: "ANTHROPIC_API_KEY") ?? ""
        anthropicModel = storage.getEnvValue(for: "ANTHROPIC_MODEL") ?? "claude-sonnet-5-5"
        enableLocalLlm = (storage.getEnvValue(for: "ENABLE_LOCAL_LLM") ?? "false").lowercased() == "true"
        localLlmBaseUrl = storage.getEnvValue(for: "LOCAL_LLM_BASE_URL") ?? ""
        localLlmModel = storage.getEnvValue(for: "LOCAL_LLM_MODEL") ?? ""
        localLlmTimeout = storage.getEnvValue(for: "LOCAL_LLM_TIMEOUT") ?? "150"
        localLlmCandidateCap = storage.getEnvValue(for: "LOCAL_LLM_CANDIDATE_CAP") ?? "120"
        let savedReasoning = (storage.getEnvValue(for: "LOCAL_LLM_REASONING_EFFORT") ?? "low").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        localLlmReasoningEffort = ["off", "low", "default"].contains(savedReasoning) ? savedReasoning : "low"
        shootoutPartner = storage.getEnvValue(for: "AI_SHOOTOUT_PARTNER") ?? ""
        defaultDualCompare = (storage.getEnvValue(for: "DEFAULT_DUAL_COMPARE") ?? "true").lowercased() != "false"
        hevyKey = storage.getEnvValue(for: "HEVY_API_KEY") ?? ""
        maxPlaylists = storage.getEnvValue(for: "MAX_AI_PLAYLISTS") ?? "8"
        excludedGenresStr = storage.getEnvValue(for: "EXCLUDED_GENRES") ?? ""
        excludeInstrumentalVersions = (storage.getEnvValue(for: "EXCLUDE_INSTRUMENTAL_VERSIONS") ?? "true").lowercased() != "false"
        userLocation = storage.getEnvValue(for: "USER_LOCATION") ?? ""
        enableDailyPulse = (storage.getEnvValue(for: "ENABLE_DAILY_PULSE") ?? "true").lowercased() != "false"
        enableDailyPulseBiometrics = (storage.getEnvValue(for: "ENABLE_DAILY_PULSE_BIOMETRICS") ?? "true").lowercased() != "false"
        enableStressAwareCuration = (storage.getEnvValue(for: "ENABLE_STRESS_AWARE_CURATION") ?? "false").lowercased() == "true"
        enableLivingPulse = (storage.getEnvValue(for: "ENABLE_LIVING_PULSE") ?? "true").lowercased() != "false"
        pulseAfternoonTime = storage.getEnvValue(for: "PULSE_AFTERNOON_TIME") ?? "13:30"
        pulseEveningTime = storage.getEnvValue(for: "PULSE_EVENING_TIME") ?? "19:30"
        pulseAfternoonEnabled = (storage.getEnvValue(for: "ENABLE_PULSE_AFTERNOON") ?? "true").lowercased() != "false"
        pulseEveningEnabled = (storage.getEnvValue(for: "ENABLE_PULSE_EVENING") ?? "true").lowercased() != "false"
        enablePlaybackGuard = (storage.getEnvValue(for: "ENABLE_PLAYBACK_GUARD") ?? "true").lowercased() != "false"
        cadenceLifecycleModel = storage.getEnvValue(for: "CADENCE_LIFECYCLE_MODEL") ?? "evergreen"
        dailyPulseDuration = Int(storage.getEnvValue(for: "DAILY_PULSE_DURATION") ?? "60") ?? 60
        dailyPulseTime = storage.getEnvValue(for: "DAILY_PULSE_TIME") ?? "07:00"
        dailyPulseModel = storage.getEnvValue(for: "DAILY_PULSE_MODEL") ?? "default"
        let dpModeRaw = (storage.getEnvValue(for: "DAILY_PULSE_CURATION_MODE") ?? state.dailyPulseCurationMode.rawValue).lowercased()
        dailyPulseCurationMode = CurationMode(rawValue: dpModeRaw) ?? .balanced
        dailyPulseWindow = storage.getEnvValue(for: "DAILY_PULSE_WINDOW") ?? "5"
        artistCapPolicy = (storage.getEnvValue(for: "ARTIST_CAP_POLICY") ?? "dynamic").lowercased()
        enableCooldownHistory = (storage.getEnvValue(for: "ENABLE_COOLDOWN_HISTORY") ?? "true").lowercased() != "false"
        artistCooldownDays = max(1, min(90, Int(storage.getEnvValue(for: "ARTIST_COOLDOWN_DAYS") ?? "21") ?? 21))
        cooldownBypassArtistsStr = storage.getEnvValue(for: "COOLDOWN_BYPASS_ARTISTS") ?? ""
        minArtistSeparationTracks = Int(storage.getEnvValue(for: "MIN_ARTIST_SEPARATION_TRACKS") ?? "5") ?? 5
        librarySource = (storage.getEnvValue(for: "LIBRARY_SOURCE") ?? "plex").lowercased()
        enablePlex = (storage.getEnvValue(for: "ENABLE_PLEX") ?? "true").lowercased() != "false"
        enableNavidrome = (storage.getEnvValue(for: "ENABLE_NAVIDROME") ?? (state.enableNavidrome ? "true" : "false")).lowercased() == "true"
        let storedNavUrl = storage.getEnvValue(for: "NAVIDROME_URL") ?? ""
        navidromeUrl = storedNavUrl.isEmpty ? state.navidromeUrl : storedNavUrl
        let storedNavUser = storage.getEnvValue(for: "NAVIDROME_USER") ?? ""
        navidromeUser = storedNavUser.isEmpty ? (state.navidromeUser.isEmpty ? "admin" : state.navidromeUser) : storedNavUser
        navidromePassword = storage.getEnvValue(for: "NAVIDROME_PASSWORD") ?? ""
        navidromeMirrorPush = (storage.getEnvValue(for: "NAVIDROME_MIRROR_PUSH") ?? "false").lowercased() == "true"
        enableJellyfin = (storage.getEnvValue(for: "ENABLE_JELLYFIN") ?? "false").lowercased() == "true"
        jellyfin.url = storage.getEnvValue(for: "JELLYFIN_URL") ?? ""
        jellyfin.apiKey = storage.getEnvValue(for: "JELLYFIN_API_KEY") ?? ""
        jellyfin.user = storage.getEnvValue(for: "JELLYFIN_USER") ?? ""
        enableAudioMuse = (storage.getEnvValue(for: "AUDIOMUSE_ENABLED") ?? "false").lowercased() == "true"
        audioMuseUrl = storage.getEnvValue(for: "AUDIOMUSE_URL") ?? ""
        audioMuseToken = storage.getEnvValue(for: "AUDIOMUSE_TOKEN") ?? ""
        preferAudioMuse = (storage.getEnvValue(for: "PREFER_AUDIOMUSE") ?? "true").lowercased() != "false"
        if enableAudioMuse {
            fetchAudioMuseStatus()
        }

        enableLastFM = (storage.getEnvValue(for: "ENABLE_LASTFM") ?? "false").lowercased() == "true"
        lastfmApiKey = storage.getEnvValue(for: "LASTFM_API_KEY") ?? ""
        lastfmUsername = storage.getEnvValue(for: "LASTFM_USERNAME") ?? ""
        lastfmScrobbleMode = storage.getEnvValue(for: "LASTFM_SCROBBLE_MODE") ?? "hybrid"

        enableListenBrainz = (storage.getEnvValue(for: "ENABLE_LISTENBRAINZ") ?? "false").lowercased() == "true"
        listenbrainzUsername = storage.getEnvValue(for: "LISTENBRAINZ_USERNAME") ?? ""
        listenbrainzUserToken = storage.getEnvValue(for: "LISTENBRAINZ_USER_TOKEN") ?? ""
        listenbrainzMirror.serverUrl = storage.getEnvValue(for: "LISTENBRAINZ_SERVER_URL") ?? ""
        listenbrainzMirror.backupUrl = storage.getEnvValue(for: "LISTENBRAINZ_BACKUP_URL") ?? ""
        listenbrainzMirror.backupUsername = storage.getEnvValue(for: "LISTENBRAINZ_BACKUP_USERNAME") ?? ""
        listenbrainzMirror.backupToken = storage.getEnvValue(for: "LISTENBRAINZ_BACKUP_TOKEN") ?? ""

        // Initialize Draft Provider State (Decoupled Apple Health, Oura, WHOOP, Hevy, Music Sources)
        var pSet: Set<String> = []
        if enablePlex { pSet.insert("plex") }
        if enableNavidrome { pSet.insert("navidrome") }
        if enableJellyfin { pSet.insert("jellyfin") }
        if enableLastFM { pSet.insert("lastfm") }
        if enableListenBrainz { pSet.insert("listenbrainz") }
        if enableAudioMuse { pSet.insert("audiomuse") }
        if !hevyKey.isEmpty || state.hevyConfigured { pSet.insert("hevy") }
        if (storage.getEnvValue(for: "ENABLE_APPLE_HEALTH") ?? "true").lowercased() != "false" { pSet.insert("apple_health") }
        if (storage.getEnvValue(for: "ENABLE_OURA") ?? "true").lowercased() != "false" { pSet.insert("oura") }
        if (storage.getEnvValue(for: "ENABLE_WHOOP") ?? "false").lowercased() == "true" { pSet.insert("whoop") }
        draftEnabledProviders = pSet
        initialProviderState = pSet

        var pInputs: [String: String] = [:]
        pInputs["hevy_key"] = hevyKey
        pInputs["oura_client_id"] = storage.getEnvValue(for: "OURA_CLIENT_ID") ?? ""
        pInputs["oura_client_secret"] = storage.getEnvValue(for: "OURA_CLIENT_SECRET") ?? ""
        pInputs["oura_oauth_token"] = storage.getEnvValue(for: "OURA_OAUTH_REFRESH_TOKEN") ?? storage.getEnvValue(for: "OURA_OAUTH_ACCESS_TOKEN") ?? ""
        pInputs["oura_token"] = storage.getEnvValue(for: "OURA_PERSONAL_ACCESS_TOKEN") ?? storage.getEnvValue(for: "OURA_API_TOKEN") ?? ""
        pInputs["whoop_client_id"] = storage.getEnvValue(for: "WHOOP_CLIENT_ID") ?? ""
        pInputs["whoop_client_secret"] = storage.getEnvValue(for: "WHOOP_CLIENT_SECRET") ?? ""
        pInputs["whoop_token"] = storage.getEnvValue(for: "WHOOP_OAUTH_ACCESS_TOKEN") ?? storage.getEnvValue(for: "WHOOP_ACCESS_TOKEN") ?? storage.getEnvValue(for: "WHOOP_API_TOKEN") ?? ""
        draftProviderInputs = pInputs
        initialProviderInputs = pInputs
        WebRemoteService.shared.refresh()
        loadedEnvValues = currentDesiredNonSecretEnvValues()
        initialSettingsSnapshot = takeCurrentSettingsSnapshot()
    }

    /// Merges newly arrived non-empty host/vault values into fields that are still untouched/blank
    /// so an async `--vault-status` arrival never gets discarded if the user edited another tab.
    func mergeUntouchedSettingsFromStorage() {
        let storage = StorageManager.shared
        let fillIfUntouched: (inout String, String, String) -> Void = { field, key, defaultVal in
            let current = field.trimmingCharacters(in: .whitespacesAndNewlines)
            let loaded = (loadedEnvValues[key] ?? defaultVal).trimmingCharacters(in: .whitespacesAndNewlines)
            guard current == loaded && (current.isEmpty || current == defaultVal),
                  let incoming = storage.getEnvValue(for: key)?.trimmingCharacters(in: .whitespacesAndNewlines),
                  !incoming.isEmpty else { return }
            field = incoming
            loadedEnvValues[key] = incoming
        }
        fillIfUntouched(&navidromeUrl, "NAVIDROME_URL", "")
        fillIfUntouched(&navidromeUser, "NAVIDROME_USER", "admin")
        fillIfUntouched(&plexUrl, "PLEX_URL", "http://127.0.0.1:32400")
        fillIfUntouched(&jellyfin.url, "JELLYFIN_URL", "")
        fillIfUntouched(&jellyfin.user, "JELLYFIN_USER", "")
        fillIfUntouched(&audioMuseUrl, "AUDIOMUSE_URL", "")
        fillIfUntouched(&lastfmUsername, "LASTFM_USERNAME", "")
        fillIfUntouched(&listenbrainzUsername, "LISTENBRAINZ_USERNAME", "")
        fillIfUntouched(&listenbrainzMirror.serverUrl, "LISTENBRAINZ_SERVER_URL", "")
        fillIfUntouched(&listenbrainzMirror.backupUrl, "LISTENBRAINZ_BACKUP_URL", "")
        fillIfUntouched(&listenbrainzMirror.backupUsername, "LISTENBRAINZ_BACKUP_USERNAME", "")
        fillIfUntouched(&localLlmBaseUrl, "LOCAL_LLM_BASE_URL", "")
        fillIfUntouched(&localLlmModel, "LOCAL_LLM_MODEL", "")
        fillIfUntouched(&userLocation, "USER_LOCATION", "")
    }

    func currentDesiredNonSecretEnvValues() -> [String: String] {
        let effectiveSource = ServerKind.resolvedMain(requested: librarySource, enabled: draftEnabledProviders)
        let ahEnabled = draftEnabledProviders.contains("apple_health")
        let ouraEnabled = draftEnabledProviders.contains("oura")
        var values: [String: String] = [
            "ENABLE_PLEX": enablePlex ? "true" : "false",
            "LIBRARY_SOURCE": effectiveSource,
            "ENABLE_NAVIDROME": enableNavidrome ? "true" : "false",
            "NAVIDROME_URL": navidromeUrl.trimmingCharacters(in: .whitespaces),
            "NAVIDROME_USER": navidromeUser.trimmingCharacters(in: .whitespaces),
            "NAVIDROME_MIRROR_PUSH": navidromeMirrorPush ? "true" : "false",
            "ENABLE_JELLYFIN": enableJellyfin ? "true" : "false",
            "JELLYFIN_URL": jellyfin.url.trimmingCharacters(in: .whitespaces),
            "JELLYFIN_USER": jellyfin.user.trimmingCharacters(in: .whitespaces),
            "AUDIOMUSE_ENABLED": enableAudioMuse ? "true" : "false",
            "AUDIOMUSE_URL": audioMuseUrl.trimmingCharacters(in: .whitespaces),
            "PREFER_AUDIOMUSE": preferAudioMuse ? "true" : "false",
            "ENABLE_LASTFM": enableLastFM ? "true" : "false",
            "LASTFM_USERNAME": lastfmUsername.trimmingCharacters(in: .whitespaces),
            "LASTFM_SCROBBLE_MODE": lastfmScrobbleMode,
            "ENABLE_LISTENBRAINZ": enableListenBrainz ? "true" : "false",
            "LISTENBRAINZ_USERNAME": listenbrainzUsername.trimmingCharacters(in: .whitespaces),
            "LISTENBRAINZ_SERVER_URL": listenbrainzMirror.serverUrl.trimmingCharacters(in: .whitespaces),
            "LISTENBRAINZ_BACKUP_URL": listenbrainzMirror.backupUrl.trimmingCharacters(in: .whitespaces),
            "LISTENBRAINZ_BACKUP_USERNAME": listenbrainzMirror.backupUsername.trimmingCharacters(in: .whitespaces),
            "PLEX_URL": plexUrl.trimmingCharacters(in: .whitespaces),
            "PLEX_USE_HOSTED_WEB": plexUseHostedWeb ? "true" : "false",
            "AI_PROVIDER": aiProvider,
            "ENABLE_GEMINI": enableGemini ? "true" : "false",
            "AI_MODEL": aiModel,
            "ENABLE_OPENAI": enableOpenai ? "true" : "false",
            "OPENAI_MODEL": openaiModel,
            "ENABLE_ANTHROPIC": enableAnthropic ? "true" : "false",
            "ANTHROPIC_MODEL": anthropicModel,
            "ENABLE_LOCAL_LLM": enableLocalLlm ? "true" : "false",
            "LOCAL_LLM_BASE_URL": localLlmBaseUrl.trimmingCharacters(in: .whitespacesAndNewlines),
            "LOCAL_LLM_MODEL": localLlmModel.trimmingCharacters(in: .whitespacesAndNewlines),
            "LOCAL_LLM_TIMEOUT": localLlmTimeout.trimmingCharacters(in: .whitespacesAndNewlines),
            "LOCAL_LLM_CANDIDATE_CAP": localLlmCandidateCap.trimmingCharacters(in: .whitespacesAndNewlines),
            "LOCAL_LLM_REASONING_EFFORT": localLlmReasoningEffort,
            "AI_SHOOTOUT_PARTNER": shootoutPartner,
            "DEFAULT_DUAL_COMPARE": defaultDualCompare ? "true" : "false",
            "MAX_AI_PLAYLISTS": maxPlaylists.trimmingCharacters(in: .whitespaces),
            "EXCLUDED_GENRES": excludedGenresStr.trimmingCharacters(in: .whitespaces),
            "EXCLUDE_INSTRUMENTAL_VERSIONS": excludeInstrumentalVersions ? "true" : "false",
            "USER_LOCATION": userLocation.trimmingCharacters(in: .whitespaces),
            "ENABLE_DAILY_PULSE": enableDailyPulse ? "true" : "false",
            "ENABLE_DAILY_PULSE_BIOMETRICS": enableDailyPulseBiometrics ? "true" : "false",
            "ENABLE_STRESS_AWARE_CURATION": enableStressAwareCuration ? "true" : "false",
            "ENABLE_LIVING_PULSE": enableLivingPulse ? "true" : "false",
            "PULSE_AFTERNOON_TIME": pulseAfternoonTime.trimmingCharacters(in: .whitespaces),
            "PULSE_EVENING_TIME": pulseEveningTime.trimmingCharacters(in: .whitespaces),
            "ENABLE_PULSE_AFTERNOON": pulseAfternoonEnabled ? "true" : "false",
            "ENABLE_PULSE_EVENING": pulseEveningEnabled ? "true" : "false",
            "ENABLE_PLAYBACK_GUARD": enablePlaybackGuard ? "true" : "false",
            "CADENCE_LIFECYCLE_MODEL": cadenceLifecycleModel,
            "DAILY_PULSE_DURATION": "\(dailyPulseDuration)",
            "DAILY_PULSE_TIME": dailyPulseTime.trimmingCharacters(in: .whitespaces),
            "DAILY_PULSE_MODEL": dailyPulseModel.trimmingCharacters(in: .whitespaces),
            "DAILY_PULSE_CURATION_MODE": dailyPulseCurationMode.rawValue,
            "DAILY_PULSE_WINDOW": dailyPulseWindow.trimmingCharacters(in: .whitespaces),
            "ARTIST_CAP_POLICY": artistCapPolicy,
            "ENABLE_COOLDOWN_HISTORY": enableCooldownHistory ? "true" : "false",
            "ARTIST_COOLDOWN_DAYS": "\(max(1, min(90, artistCooldownDays)))",
            "COOLDOWN_BYPASS_ARTISTS": cooldownBypassArtistsStr.trimmingCharacters(in: .whitespaces),
            "MIN_ARTIST_SEPARATION_TRACKS": "\(minArtistSeparationTracks)",
            "ENABLE_APPLE_HEALTH": ahEnabled ? "true" : "false",
            "ENABLE_OURA": ouraEnabled ? "true" : "false",
            "ENABLE_WHOOP": draftEnabledProviders.contains("whoop") ? "true" : "false",
        ]
        if let ouraCid = draftProviderInputs["oura_client_id"] {
            values["OURA_CLIENT_ID"] = ouraCid.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        if let wCid = draftProviderInputs["whoop_client_id"] {
            values["WHOOP_CLIENT_ID"] = wCid.trimmingCharacters(in: .whitespacesAndNewlines)
        }
        return values
    }

    func toggleProviderDraft(_ id: String) {
        // At most two media servers may be enabled; the UI disables the third toggle, this is the backstop.
        if !draftEnabledProviders.contains(id), !ServerKind.canEnable(id, among: draftEnabledProviders) { return }
        if draftEnabledProviders.contains(id) {
            draftEnabledProviders.remove(id)
        } else {
            draftEnabledProviders.insert(id)
        }
        let isEnabled = draftEnabledProviders.contains(id)
        if id == "plex" { enablePlex = isEnabled }
        if id == "navidrome" { enableNavidrome = isEnabled }
        if id == "jellyfin" { enableJellyfin = isEnabled }
        if id == "lastfm" { enableLastFM = isEnabled }
        if id == "listenbrainz" { enableListenBrainz = isEnabled }
        if id == "audiomuse" { enableAudioMuse = isEnabled }
        // Turning off the main server hands "main" to the remaining enabled server.
        if !isEnabled, ServerKind(rawValue: id) != nil {
            librarySource = ServerKind.resolvedMain(requested: librarySource, enabled: draftEnabledProviders)
        }
    }

    func commitProviderChanges() {
        let storage = StorageManager.shared
        enablePlex = draftEnabledProviders.contains("plex")
        enableNavidrome = draftEnabledProviders.contains("navidrome")
        enableJellyfin = draftEnabledProviders.contains("jellyfin")
        enableLastFM = draftEnabledProviders.contains("lastfm")
        enableListenBrainz = draftEnabledProviders.contains("listenbrainz")
        enableAudioMuse = draftEnabledProviders.contains("audiomuse")
        storage.setEnvValue(key: "AUDIOMUSE_ENABLED", value: enableAudioMuse ? "true" : "false")
        storage.setEnvValue(key: "ENABLE_PLEX", value: enablePlex ? "true" : "false")
        storage.setEnvValue(key: "ENABLE_NAVIDROME", value: enableNavidrome ? "true" : "false")
        storage.setEnvValue(key: "ENABLE_JELLYFIN", value: enableJellyfin ? "true" : "false")
        storage.setEnvValue(key: "LIBRARY_SOURCE", value: ServerKind.resolvedMain(requested: librarySource, enabled: draftEnabledProviders))
        storage.setEnvValue(key: "ENABLE_LASTFM", value: enableLastFM ? "true" : "false")
        storage.setEnvValue(key: "ENABLE_LISTENBRAINZ", value: enableListenBrainz ? "true" : "false")

        let ahEnabled = draftEnabledProviders.contains("apple_health")
        let ouraEnabled = draftEnabledProviders.contains("oura")
        state.syncEquilibrium = ahEnabled || ouraEnabled
        storage.setEnvValue(key: "ENABLE_APPLE_HEALTH", value: ahEnabled ? "true" : "false")
        storage.setEnvValue(key: "ENABLE_OURA", value: ouraEnabled ? "true" : "false")
        storage.setEnvValue(key: "ENABLE_WHOOP", value: draftEnabledProviders.contains("whoop") ? "true" : "false")

        if let ouraCid = draftProviderInputs["oura_client_id"]?.trimmingCharacters(in: .whitespacesAndNewlines), !ouraCid.isEmpty {
            storage.setEnvValue(key: "OURA_CLIENT_ID", value: ouraCid)
        }
        if let ouraSec = draftProviderInputs["oura_client_secret"]?.trimmingCharacters(in: .whitespacesAndNewlines), !ouraSec.isEmpty {
            storage.setEnvValue(key: "OURA_CLIENT_SECRET", value: ouraSec)
        }
        if let ouraTok = draftProviderInputs["oura_token"]?.trimmingCharacters(in: .whitespacesAndNewlines), !ouraTok.isEmpty {
            storage.setEnvValue(key: "OURA_API_TOKEN", value: ouraTok)
        }
        if let wCid = draftProviderInputs["whoop_client_id"]?.trimmingCharacters(in: .whitespacesAndNewlines), !wCid.isEmpty {
            storage.setEnvValue(key: "WHOOP_CLIENT_ID", value: wCid)
        }
        if let wSecret = draftProviderInputs["whoop_client_secret"]?.trimmingCharacters(in: .whitespacesAndNewlines), !wSecret.isEmpty {
            storage.setEnvValue(key: "WHOOP_CLIENT_SECRET", value: wSecret)
        }
        if let whoopTok = draftProviderInputs["whoop_token"]?.trimmingCharacters(in: .whitespacesAndNewlines), !whoopTok.isEmpty {
            storage.setEnvValue(key: "WHOOP_API_TOKEN", value: whoopTok)
            storage.setEnvValue(key: "WHOOP_ACCESS_TOKEN", value: whoopTok)
            storage.setEnvValue(key: "WHOOP_OAUTH_ACCESS_TOKEN", value: whoopTok)
        }
        if let hKey = draftProviderInputs["hevy_key"]?.trimmingCharacters(in: .whitespacesAndNewlines), !hKey.isEmpty {
            hevyKey = hKey
            storage.setEnvValue(key: "HEVY_API_KEY", value: hKey)
            state.refreshStatus()
            state.fetchHevyRoutines()
        }
        initialProviderState = draftEnabledProviders
        initialProviderInputs = draftProviderInputs
        initialSettingsSnapshot = takeCurrentSettingsSnapshot()
        providerSavedFeedback = true
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
            providerSavedFeedback = false
        }
    }

    func saveSettings() {
        let storage = StorageManager.shared
        let desired = currentDesiredNonSecretEnvValues()

        // Diff-only batch: never overwrite untouched keys (prevents unhydrated/blank fields in
        // Remote Client Mode from wiping NAVIDROME_URL or other settings on the Host).
        var batch: [String: String] = [:]
        for (key, value) in desired {
            let prev = loadedEnvValues[key]
            if prev == value { continue }
            // Never wipe a host value with "" unless it was actually non-empty when loaded.
            if value.isEmpty && (prev == nil || prev!.isEmpty) { continue }
            batch[key] = value
        }

        // Only send non-empty secret inputs (empty secret field == unchanged).
        let addSecret: (String, String) -> Void = { key, raw in
            let clean = raw.trimmingCharacters(in: .whitespacesAndNewlines)
            if !clean.isEmpty { batch[key] = clean }
        }
        addSecret("NAVIDROME_PASSWORD", navidromePassword)
        addSecret("JELLYFIN_API_KEY", jellyfin.apiKey)
        addSecret("AUDIOMUSE_TOKEN", audioMuseToken)
        addSecret("LASTFM_API_KEY", lastfmApiKey)
        addSecret("LISTENBRAINZ_USER_TOKEN", listenbrainzUserToken)
        addSecret("LISTENBRAINZ_BACKUP_TOKEN", listenbrainzMirror.backupToken)
        addSecret("PLEX_TOKEN", plexToken)
        addSecret("GEMINI_API_KEY", geminiKey)
        addSecret("OPENAI_API_KEY", openaiKey)
        addSecret("ANTHROPIC_API_KEY", anthropicKey)
        addSecret("LOCAL_LLM_API_KEY", localLlmApiKey)
        addSecret("HEVY_API_KEY", draftProviderInputs["hevy_key"] ?? hevyKey)
        if let ouraSec = draftProviderInputs["oura_client_secret"] { addSecret("OURA_CLIENT_SECRET", ouraSec) }
        if let ouraTok = draftProviderInputs["oura_token"] { addSecret("OURA_API_TOKEN", ouraTok) }
        if let wSecret = draftProviderInputs["whoop_client_secret"] { addSecret("WHOOP_CLIENT_SECRET", wSecret) }
        if let whoopTok = draftProviderInputs["whoop_token"] {
            addSecret("WHOOP_API_TOKEN", whoopTok)
            addSecret("WHOOP_ACCESS_TOKEN", whoopTok)
            addSecret("WHOOP_OAUTH_ACCESS_TOKEN", whoopTok)
        }

        let ahEnabled = draftEnabledProviders.contains("apple_health")
        let ouraEnabled = draftEnabledProviders.contains("oura")
        state.syncEquilibrium = ahEnabled || ouraEnabled
        if let hKey = draftProviderInputs["hevy_key"] { hevyKey = hKey }
        if enablePlex { draftEnabledProviders.insert("plex") } else { draftEnabledProviders.remove("plex") }
        if enableNavidrome { draftEnabledProviders.insert("navidrome") } else { draftEnabledProviders.remove("navidrome") }
        if enableLastFM { draftEnabledProviders.insert("lastfm") } else { draftEnabledProviders.remove("lastfm") }
        if enableListenBrainz { draftEnabledProviders.insert("listenbrainz") } else { draftEnabledProviders.remove("listenbrainz") }

        state.dailyPulseEnabled = enableDailyPulse
        state.dailyPulseDuration = dailyPulseDuration
        state.dailyPulseTime = dailyPulseTime
        state.dailyPulseModel = dailyPulseModel
        state.setDailyPulseCurationMode(dailyPulseCurationMode)
        state.defaultDualCompare = defaultDualCompare
        state.compareDualLLMs = defaultDualCompare
        state.setEnableGemini(enableGemini)
        state.setEnableOpenai(enableOpenai)
        state.authCoordinator.setEnableAnthropic(enableAnthropic)
        saveErrorMessage = nil
        WebRemoteService.shared.save()

        let finishSaveSuccess = {
            self.loadedEnvValues = desired
            self.initialProviderState = self.draftEnabledProviders
            self.initialProviderInputs = self.draftProviderInputs
            self.initialSettingsSnapshot = self.takeCurrentSettingsSnapshot()
            self.state.refreshStatus()
            self.state.checkAutoDailyPulse(forceRetry: true)
            self.state.fetchHevyRoutines()
            withAnimation(.easeInOut(duration: 0.2)) {
                self.isSavedFeedback = true
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
                withAnimation(.easeInOut(duration: 0.2)) {
                    self.isSavedFeedback = false
                }
            }
        }
        if batch.isEmpty {
            finishSaveSuccess()
        } else {
            storage.saveBatch(batch) { errors in
                if errors.isEmpty {
                    finishSaveSuccess()
                } else {
                    let target = CadenceHostRoleStore.shared.isClientMode ? "remote host" : "settings"
                    let detail = errors.values.joined(separator: "; ")
                    self.saveErrorMessage = "Failed to save to \(target): \(detail)"
                }
            }
        }
    }
}
