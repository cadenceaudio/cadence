import Foundation

extension AppDelegate {
    /// Boots Remote Client SSE stream or Host Mode supervision cleanly on app launch.
    func bootstrapHostOrClientLifecycle(stateManager: AppStateManager) {
        let stream = RemoteEventStream.shared
        stream.onPulseGenerated = { [weak stateManager] title, trackCount, destinations, pushed in
            if pushed {
                let summary = destinations.isEmpty ? "your music server" : destinations.joined(separator: " & ")
                NotificationService.shared.notifyPlaylistPushed(
                    title: title,
                    summary: summary,
                    trackCount: trackCount,
                    isDailyPulse: true
                )
            } else {
                NotificationService.shared.notifyDailyPulseShift(
                    title: title,
                    detail: "\(trackCount) tracks staged on remote host"
                )
            }
            stateManager?.refreshStatus()
        }
        stream.onHevyCurated = { [weak stateManager] count in
            NotificationService.shared.notifyHevyCuration(
                title: "Fit • Workout Mixes Updated",
                detail: "\(count) workout routine mix(es) curated on remote host."
            )
            stateManager?.refreshStatus()
        }
        stream.onHostStatusChanged = { [weak stateManager] in
            stateManager?.refreshStatus()
        }

        let store = CadenceHostRoleStore.shared
        RemoteTransportClient.shared.startLifecycleMonitoring()
        if store.isClientMode {
            stream.start()
            HostCompanionService.shared.testRemoteConnection()
            HostCompanionService.shared.syncActiveThemeToHost()
        } else if store.isHostMode {
            // Ensure Host Mode server is supervised even if `enabled` wasn't toggled manually
            WebRemoteService.shared.start()
            if store.quietHostMode {
                FloatingPlayerSettings.shared.mode = .off
            }
        }
    }

    func shutdownHostOrClientLifecycle() {
        RemoteEventStream.shared.stop()
        RemoteTransportClient.shared.shutdown()
    }
}
