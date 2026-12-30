import SwiftUI

extension AdvancedToolsHubView {
    func takeCurrentSettingsSnapshot() -> SmartSetupSnapshot {
        SmartSetupSnapshot(
            librarySource: librarySource,
            enablePlex: enablePlex,
            plexUrl: plexUrl,
            plexToken: plexToken,
            plexUseHostedWeb: plexUseHostedWeb,
            enableNavidrome: enableNavidrome,
            navidromeUrl: navidromeUrl,
            navidromeUser: navidromeUser,
            navidromePassword: navidromePassword,
            navidromeMirrorPush: navidromeMirrorPush,
            enableJellyfin: enableJellyfin,
            jellyfinUrl: jellyfin.url,
            jellyfinApiKey: jellyfin.apiKey,
            jellyfinUser: jellyfin.user,
            enableAudioMuse: enableAudioMuse,
            audioMuseUrl: audioMuseUrl,
            audioMuseToken: audioMuseToken,
            preferAudioMuse: preferAudioMuse,
            enableLastFM: enableLastFM,
            lastfmApiKey: lastfmApiKey,
            lastfmUsername: lastfmUsername,
            lastfmScrobbleMode: lastfmScrobbleMode,
            enableListenBrainz: enableListenBrainz,
            listenbrainzUsername: listenbrainzUsername,
            listenbrainzUserToken: listenbrainzUserToken,
            listenbrainzServerUrl: listenbrainzMirror.serverUrl,
            listenbrainzBackupUrl: listenbrainzMirror.backupUrl,
            listenbrainzBackupUsername: listenbrainzMirror.backupUsername,
            listenbrainzBackupToken: listenbrainzMirror.backupToken,
            aiProvider: aiProvider,
            enableGemini: enableGemini,
            geminiKey: geminiKey,
            aiModel: aiModel,
            enableOpenai: enableOpenai,
            openaiKey: openaiKey,
            openaiModel: openaiModel,
            enableAnthropic: enableAnthropic,
            anthropicKey: anthropicKey,
            anthropicModel: anthropicModel,
            enableLocalLlm: enableLocalLlm,
            localLlmBaseUrl: localLlmBaseUrl,
            localLlmModel: localLlmModel,
            localLlmApiKey: localLlmApiKey,
            localLlmTimeout: localLlmTimeout,
            localLlmCandidateCap: localLlmCandidateCap,
            localLlmReasoningEffort: localLlmReasoningEffort,
            shootoutPartner: shootoutPartner,
            defaultDualCompare: defaultDualCompare,
            maxPlaylists: maxPlaylists,
            excludedGenresStr: excludedGenresStr,
            excludeInstrumentalVersions: excludeInstrumentalVersions,
            userLocation: userLocation,
            enableDailyPulse: enableDailyPulse,
            enableDailyPulseBiometrics: enableDailyPulseBiometrics,
            enableStressAwareCuration: enableStressAwareCuration,
            enableLivingPulse: enableLivingPulse,
            pulseAfternoonTime: pulseAfternoonTime,
            pulseEveningTime: pulseEveningTime,
            pulseAfternoonEnabled: pulseAfternoonEnabled,
            pulseEveningEnabled: pulseEveningEnabled,
            enablePlaybackGuard: enablePlaybackGuard,
            cadenceLifecycleModel: cadenceLifecycleModel,
            dailyPulseDuration: dailyPulseDuration,
            dailyPulseTime: dailyPulseTime,
            dailyPulseModel: dailyPulseModel,
            dailyPulseCurationMode: dailyPulseCurationMode,
            dailyPulseWindow: dailyPulseWindow,
            artistCapPolicy: artistCapPolicy,
            enableCooldownHistory: enableCooldownHistory,
            artistCooldownDays: artistCooldownDays,
            cooldownBypassArtistsStr: cooldownBypassArtistsStr,
            minArtistSeparationTracks: minArtistSeparationTracks,
            hevyKey: hevyKey,
            draftEnabledProviders: draftEnabledProviders,
            draftProviderInputs: draftProviderInputs,
            remoteWebEnabled: WebRemoteService.shared.enabled,
            remoteWebPort: WebRemoteService.shared.port
        )
    }

    var hasUnsavedChanges: Bool {
        guard let initial = initialSettingsSnapshot else {
            return hasUncommittedProviderChanges
        }
        return takeCurrentSettingsSnapshot() != initial || hasUncommittedProviderChanges
    }

    var dirtySections: Set<StudioSection> {
        guard let initial = initialSettingsSnapshot else { return [] }
        return takeCurrentSettingsSnapshot().dirtySections(from: initial)
    }

    @ViewBuilder
    var smartSetupUnsavedChangesBanner: some View {
        if hasUnsavedChanges {
            let changedTitles = [StudioSection.sources, .aiCurators, .dailyPulse, .fitness, .remoteWeb]
                .filter { dirtySections.contains($0) }
                .map { $0.title }
            let sectionHint = changedTitles.isEmpty ? "Smart Setup" : changedTitles.joined(separator: ", ")

            UnsavedChangesBanner(
                state: state,
                title: "Unsaved Settings Changes",
                message: "Modified in \(sectionHint). Click 'Save All Settings' to commit, or 'Revert Changes' to cancel.",
                revertHelp: "Discard all unsaved edits and reload saved settings from credentials.env",
                saveHelp: "Save all Smart Setup and provider changes to credentials.env",
                onRevert: { loadCurrentSettings() },
                onSave: { saveSettings() }
            )
            .padding(.horizontal, 20)
            .padding(.top, 12)
        }
    }
}
