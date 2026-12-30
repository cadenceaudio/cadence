import Foundation

/// Value-type snapshot of all Smart Setup configuration fields in `AdvancedToolsHubView`.
/// Used to detect unsaved edits across any section and identify which sidebar sections are dirty.
struct SmartSetupSnapshot: Equatable {
    // Section 0: Music Sources & Sync
    var librarySource: String
    var enablePlex: Bool
    var plexUrl: String
    var plexToken: String
    var plexUseHostedWeb: Bool
    var enableNavidrome: Bool
    var navidromeUrl: String
    var navidromeUser: String
    var navidromePassword: String
    var navidromeMirrorPush: Bool
    var enableJellyfin: Bool
    var jellyfinUrl: String
    var jellyfinApiKey: String
    var jellyfinUser: String
    var enableAudioMuse: Bool
    var audioMuseUrl: String
    var audioMuseToken: String
    var preferAudioMuse: Bool
    var enableLastFM: Bool
    var lastfmApiKey: String
    var lastfmUsername: String
    var lastfmScrobbleMode: String
    var enableListenBrainz: Bool
    var listenbrainzUsername: String
    var listenbrainzUserToken: String
    var listenbrainzServerUrl: String
    var listenbrainzBackupUrl: String
    var listenbrainzBackupUsername: String
    var listenbrainzBackupToken: String

    // Section 1: AI Curators & Models
    var aiProvider: String
    var enableGemini: Bool
    var geminiKey: String
    var aiModel: String
    var enableOpenai: Bool
    var openaiKey: String
    var openaiModel: String
    var enableAnthropic: Bool
    var anthropicKey: String
    var anthropicModel: String
    var enableLocalLlm: Bool
    var localLlmBaseUrl: String
    var localLlmModel: String
    var localLlmApiKey: String
    var localLlmTimeout: String
    var localLlmCandidateCap: String
    var localLlmReasoningEffort: String
    var shootoutPartner: String
    var defaultDualCompare: Bool
    var maxPlaylists: String

    // Section 2: Flow & Guardrails
    var excludedGenresStr: String
    var excludeInstrumentalVersions: Bool
    var userLocation: String
    var enableDailyPulse: Bool
    var enableDailyPulseBiometrics: Bool
    var enableStressAwareCuration: Bool
    var enableLivingPulse: Bool
    var pulseAfternoonTime: String
    var pulseEveningTime: String
    var pulseAfternoonEnabled: Bool
    var pulseEveningEnabled: Bool
    var enablePlaybackGuard: Bool
    var cadenceLifecycleModel: String
    var dailyPulseDuration: Int
    var dailyPulseTime: String
    var dailyPulseModel: String
    var dailyPulseCurationMode: CurationMode
    var dailyPulseWindow: String
    var artistCapPolicy: String
    var enableCooldownHistory: Bool
    var artistCooldownDays: Int
    var cooldownBypassArtistsStr: String
    var minArtistSeparationTracks: Int

    // Section 3: Fitness & Biometrics + Provider Drafts
    var hevyKey: String
    var draftEnabledProviders: Set<String>
    var draftProviderInputs: [String: String]

    // Section 8: Remote Web Access
    var remoteWebEnabled: Bool
    var remoteWebPort: Int

    private static let musicProviderIds: Set<String> = ["plex", "navidrome", "jellyfin", "lastfm", "listenbrainz"]
    private static let fitnessProviderIds: Set<String> = ["apple_health", "oura", "whoop", "hevy"]

    func hasSourcesChanges(from other: SmartSetupSnapshot) -> Bool {
        let myMusicProviders = draftEnabledProviders.intersection(Self.musicProviderIds)
        let otherMusicProviders = other.draftEnabledProviders.intersection(Self.musicProviderIds)
        return librarySource != other.librarySource
            || enablePlex != other.enablePlex
            || plexUrl != other.plexUrl
            || plexToken != other.plexToken
            || plexUseHostedWeb != other.plexUseHostedWeb
            || enableNavidrome != other.enableNavidrome
            || navidromeUrl != other.navidromeUrl
            || navidromeUser != other.navidromeUser
            || navidromePassword != other.navidromePassword
            || navidromeMirrorPush != other.navidromeMirrorPush
            || enableJellyfin != other.enableJellyfin
            || jellyfinUrl != other.jellyfinUrl
            || jellyfinApiKey != other.jellyfinApiKey
            || jellyfinUser != other.jellyfinUser
            || enableAudioMuse != other.enableAudioMuse
            || audioMuseUrl != other.audioMuseUrl
            || audioMuseToken != other.audioMuseToken
            || preferAudioMuse != other.preferAudioMuse
            || enableLastFM != other.enableLastFM
            || lastfmApiKey != other.lastfmApiKey
            || lastfmUsername != other.lastfmUsername
            || lastfmScrobbleMode != other.lastfmScrobbleMode
            || enableListenBrainz != other.enableListenBrainz
            || listenbrainzUsername != other.listenbrainzUsername
            || listenbrainzUserToken != other.listenbrainzUserToken
            || listenbrainzServerUrl != other.listenbrainzServerUrl
            || listenbrainzBackupUrl != other.listenbrainzBackupUrl
            || listenbrainzBackupUsername != other.listenbrainzBackupUsername
            || listenbrainzBackupToken != other.listenbrainzBackupToken
            || myMusicProviders != otherMusicProviders
    }

    func hasAICuratorsChanges(from other: SmartSetupSnapshot) -> Bool {
        aiProvider != other.aiProvider
            || enableGemini != other.enableGemini
            || geminiKey != other.geminiKey
            || aiModel != other.aiModel
            || enableOpenai != other.enableOpenai
            || openaiKey != other.openaiKey
            || openaiModel != other.openaiModel
            || enableAnthropic != other.enableAnthropic
            || anthropicKey != other.anthropicKey
            || anthropicModel != other.anthropicModel
            || enableLocalLlm != other.enableLocalLlm
            || localLlmBaseUrl != other.localLlmBaseUrl
            || localLlmModel != other.localLlmModel
            || localLlmApiKey != other.localLlmApiKey
            || localLlmTimeout != other.localLlmTimeout
            || localLlmCandidateCap != other.localLlmCandidateCap
            || localLlmReasoningEffort != other.localLlmReasoningEffort
            || shootoutPartner != other.shootoutPartner
            || defaultDualCompare != other.defaultDualCompare
            || maxPlaylists != other.maxPlaylists
    }

    func hasDailyPulseChanges(from other: SmartSetupSnapshot) -> Bool {
        excludedGenresStr != other.excludedGenresStr
            || excludeInstrumentalVersions != other.excludeInstrumentalVersions
            || userLocation != other.userLocation
            || enableDailyPulse != other.enableDailyPulse
            || enableDailyPulseBiometrics != other.enableDailyPulseBiometrics
            || enableStressAwareCuration != other.enableStressAwareCuration
            || enableLivingPulse != other.enableLivingPulse
            || pulseAfternoonTime != other.pulseAfternoonTime
            || pulseEveningTime != other.pulseEveningTime
            || pulseAfternoonEnabled != other.pulseAfternoonEnabled
            || pulseEveningEnabled != other.pulseEveningEnabled
            || enablePlaybackGuard != other.enablePlaybackGuard
            || cadenceLifecycleModel != other.cadenceLifecycleModel
            || dailyPulseDuration != other.dailyPulseDuration
            || dailyPulseTime != other.dailyPulseTime
            || dailyPulseCurationMode != other.dailyPulseCurationMode
            || dailyPulseWindow != other.dailyPulseWindow
            || artistCapPolicy != other.artistCapPolicy
            || enableCooldownHistory != other.enableCooldownHistory
            || artistCooldownDays != other.artistCooldownDays
            || cooldownBypassArtistsStr != other.cooldownBypassArtistsStr
            || minArtistSeparationTracks != other.minArtistSeparationTracks
    }

    func hasFitnessChanges(from other: SmartSetupSnapshot) -> Bool {
        let myFitnessProviders = draftEnabledProviders.intersection(Self.fitnessProviderIds)
        let otherFitnessProviders = other.draftEnabledProviders.intersection(Self.fitnessProviderIds)
        return hevyKey != other.hevyKey
            || myFitnessProviders != otherFitnessProviders
            || draftProviderInputs != other.draftProviderInputs
    }

    func hasRemoteWebChanges(from other: SmartSetupSnapshot) -> Bool {
        remoteWebEnabled != other.remoteWebEnabled
            || remoteWebPort != other.remoteWebPort
    }

    func dirtySections(from other: SmartSetupSnapshot) -> Set<StudioSection> {
        var dirty: Set<StudioSection> = []
        if hasSourcesChanges(from: other) { dirty.insert(.sources) }
        if hasAICuratorsChanges(from: other) { dirty.insert(.aiCurators) }
        if hasDailyPulseChanges(from: other) { dirty.insert(.dailyPulse) }
        if hasFitnessChanges(from: other) { dirty.insert(.fitness) }
        if hasRemoteWebChanges(from: other) { dirty.insert(.remoteWeb) }
        return dirty
    }
}
