import Foundation

extension NowPlayingStore {
    func clearActivePlaybackWarning() {
        lastStatusState?.clearStatusIfMatching(activePlaybackWarning)
        activePlaybackWarning = nil
    }

    func reportPlaybackError(_ errMsg: String, for track: NowPlayingTrack, state: AppStateManager) {
        let low = errMsg.lowercased()
        let isUnresponsive = low.contains("timed out") || low.contains("timeout")
            || low.contains("asleep") || low.contains("unreachable") || low.contains("didn't respond")
        let label = (track.playerLabel?.isEmpty == false) ? (track.playerLabel ?? "Player") : "Player"
        let msg = isUnresponsive ? "\(label) didn't respond (asleep or locked)" : errMsg
        lastStatusState = state
        activePlaybackWarning = msg
        state.setTransientStatus(msg, kind: isUnresponsive ? .warning : .error, clearAfter: isUnresponsive ? 6.0 : 8.0)
        if isUnresponsive {
            for idx in activeTracks.indices where activeTracks[idx].id == track.id {
                activeTracks[idx].controllable = false
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.5) { [weak self] in
                self?.refresh()
            }
        }
    }
}
