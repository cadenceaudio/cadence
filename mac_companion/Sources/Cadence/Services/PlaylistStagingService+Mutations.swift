import Foundation

extension PlaylistStagingService {
    /// Runs a staged-playlist CLI mutation (slot swap, bridge toggle) in order, and holds back
    /// `fetchPendingPlaylist` until the last one finishes, so a refresh can't overwrite the screen
    /// with a file that is about to change. Call on the main thread.
    func runStagedMutation(_ arguments: [String], then done: (() -> Void)? = nil) {
        mutationsInFlight += 1
        let path = repoPath
        mutationQueue.async { [weak self] in
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: arguments)
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.mutationsInFlight -= 1
                done?()
                if self.mutationsInFlight == 0 && self.refetchAfterMutations {
                    self.refetchAfterMutations = false
                    self.fetchPendingPlaylist()
                }
            }
        }
    }

    /// DEBUG line with per-candidate bridge counts, to trace where bridges disappear in the review window.
    func logSlots(_ tag: String, _ p: PendingPlaylistSummary?) {
        guard let p = p else { return }
        func count(_ tracks: [PendingTrackItem]) -> String {
            "\(tracks.count) tracks, \(tracks.filter { $0.isSonicBridge }.count) bridges (\(tracks.filter { $0.sonicProvider == "audiomuse" }.count) path)"
        }
        let b = p.candidateB.map { count($0.tracks) } ?? "none"
        let line = "[\(tag)] active=\(p.activeSlot) A: \(count(p.candidateA.tracks)) | B: \(b)"
        Task { @MainActor in LogManager.shared.log(line, level: .debug, category: "STAGING") }
    }
}
