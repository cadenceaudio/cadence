import AppKit
import Foundation

/// Shared observer-counted Now Playing store syncing Popover & Studio windows via a single 3s diff-guarded poll.
public final class NowPlayingStore: ObservableObject {
    public static let shared = NowPlayingStore()

    @Published public var activeTracks: [NowPlayingTrack] = []
    @Published public var recentTracks: [NowPlayingTrack] = []
    @Published public var selectedPlayerKey: String? = nil
    @Published public var pendingUnratedNudge: NowPlayingTrack? = nil
    @Published public var lastSyncedAt: Date = Date()

    public var primaryTrack: NowPlayingTrack? {
        if let key = selectedPlayerKey,
           let match = activeTracks.first(where: { $0.playerKey == key }) {
            return match
        }
        return activeTracks.first
    }

    private var foregroundObserverCount: Int = 0
    private var backgroundObserverCount: Int = 0
    private var totalObservers: Int { foregroundObserverCount + backgroundObserverCount }
    private var pollTimer: Timer?
    private var currentPollInterval: TimeInterval = 3.0
    private var idlePollStreak: Int = 0
    private var isFetching: Bool = false
    private var isSystemAsleep: Bool = false
    private var repoPath: String = ""
    private var pendingStates: [String: (state: String, until: Date)] = [:]
    private var pendingVolumes: [String: (volume: Int, until: Date)] = [:]
    private var pendingRatings: [Int: (stars: Int, rating10: Double, until: Date)] = [:]
    private var pendingOffsets: [String: (offsetMs: Int, until: Date)] = [:]
    private var commandEpoch: Int = 0
    private var volumeDebounceWork: DispatchWorkItem?
    private var observedPrimary: (track: NowPlayingTrack, firstSeenAt: Date)? = nil
    private var promptedNudgeKeys: Set<Int> = []
    private let playbackClock = PlayerPlaybackClock()
    weak var lastStatusState: AppStateManager?
    var activePlaybackWarning: String? = nil

    private init() {
        let ws = NSWorkspace.shared.notificationCenter
        ws.addObserver(forName: NSWorkspace.willSleepNotification, object: nil, queue: .main) { [weak self] _ in
            self?.isSystemAsleep = true
        }
        ws.addObserver(forName: NSWorkspace.didWakeNotification, object: nil, queue: .main) { [weak self] _ in
            guard let self = self else { return }
            self.isSystemAsleep = false
            if self.totalObservers > 0 {
                DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) { [weak self] in
                    self?.refresh()
                }
            }
        }
    }

    public func clockAnchor(for track: NowPlayingTrack) -> (offsetMs: Int, syncedAt: Date) {
        playbackClock.anchor(for: track, fallbackDate: lastSyncedAt)
    }

    public func beginObserving(repoPath: String, background: Bool = false) {
        if !repoPath.isEmpty { self.repoPath = repoPath }
        if background {
            backgroundObserverCount += 1
        } else {
            foregroundObserverCount += 1
            idlePollStreak = 0
        }
        let targetInterval: TimeInterval = (foregroundObserverCount > 0 || !activeTracks.isEmpty || idlePollStreak < 2) ? 3.0 : 12.0
        reschedulePollTimer(interval: targetInterval)
        refresh()
    }

    public func endObserving(background: Bool = false) {
        if background {
            backgroundObserverCount = max(0, backgroundObserverCount - 1)
        } else {
            foregroundObserverCount = max(0, foregroundObserverCount - 1)
        }
        if totalObservers == 0 {
            pollTimer?.invalidate()
            pollTimer = nil
            idlePollStreak = 0
        } else if foregroundObserverCount == 0 && activeTracks.isEmpty && idlePollStreak >= 2 {
            reschedulePollTimer(interval: 12.0)
        }
    }

    public func dismissUnratedNudge() {
        pendingUnratedNudge = nil
    }

    private func reschedulePollTimer(interval: TimeInterval) {
        if pollTimer != nil && abs(currentPollInterval - interval) < 0.1 {
            return
        }
        pollTimer?.invalidate()
        currentPollInterval = interval
        let timer = Timer(timeInterval: interval, repeats: true) { [weak self] _ in
            self?.refresh()
        }
        RunLoop.main.add(timer, forMode: .common)
        pollTimer = timer
    }

    public func refresh() {
        guard !isFetching, !isSystemAsleep, !repoPath.isEmpty else { return }
        isFetching = true
        let repo = repoPath
        let fetchEpoch = commandEpoch
        DispatchQueue.global(qos: .utility).async {
            let res = PythonIPCWorker.shared.callOrCLI(
                repoPath: repo,
                op: "now_playing",
                cliArguments: ["cli_actions.py", "--now-playing"],
                timeout: 10.0
            )
            let decoded = res.exitCode == 0 ? (try? JSONDecoder().decode(NowPlayingResponse.self, from: res.data)) : nil
            DispatchQueue.main.async {
                self.isFetching = false
                guard fetchEpoch == self.commandEpoch else { return }
                guard let decoded, decoded.success else { return }
                let prevObserved = self.observedPrimary
                let nextActive = self.applyingPendingOverrides(decoded.active)
                let nextRecent = self.applyingPendingRatingOverrides(decoded.recent)
                self.playbackClock.sync(tracks: nextActive)
                self.lastSyncedAt = Date()
                if self.activeTracks != nextActive {
                    self.activeTracks = nextActive
                }
                if nextActive.isEmpty {
                    self.clearActivePlaybackWarning()
                }
                if self.recentTracks != nextRecent {
                    self.recentTracks = nextRecent
                }
                if let nudge = self.pendingUnratedNudge,
                   (nextActive + nextRecent).first(where: { $0.ratingKey == nudge.ratingKey })?.effectiveStars ?? 0 > 0 {
                    self.pendingUnratedNudge = nil
                }
                self.evaluateUnratedNudge(prevObserved: prevObserved, newPrimary: self.primaryTrack, recent: nextRecent)
                self.updateAdaptivePolling()
            }
        }
    }

    private func evaluateUnratedNudge(
        prevObserved: (track: NowPlayingTrack, firstSeenAt: Date)?,
        newPrimary: NowPlayingTrack?,
        recent: [NowPlayingTrack]
    ) {
        if let prev = prevObserved, newPrimary?.ratingKey != prev.track.ratingKey {
            let recentMatch = recent.first(where: { $0.ratingKey == prev.track.ratingKey })
            let alreadyRated = (prev.track.effectiveStars > 0) || ((recentMatch?.effectiveStars ?? 0) > 0)
            let playedLongEnough = Date().timeIntervalSince(prev.firstSeenAt) >= 30.0
            let completedInRecent = (recentMatch != nil && recentMatch?.effectiveStars == 0)
            if !alreadyRated && !promptedNudgeKeys.contains(prev.track.ratingKey) && (playedLongEnough || completedInRecent) {
                promptedNudgeKeys.insert(prev.track.ratingKey)
                pendingUnratedNudge = recentMatch ?? prev.track
            }
        }
        if let np = newPrimary {
            if let prev = prevObserved, prev.track.ratingKey == np.ratingKey {
                observedPrimary = (np, prev.firstSeenAt)
            } else {
                observedPrimary = (np, Date())
            }
        } else {
            observedPrimary = nil
        }
    }

    private func updateAdaptivePolling() {
        if activeTracks.isEmpty {
            idlePollStreak += 1
        } else {
            idlePollStreak = 0
        }
        guard totalObservers > 0 else { return }
        let desiredInterval: TimeInterval = (foregroundObserverCount > 0 || !activeTracks.isEmpty || idlePollStreak < 2) ? 3.0 : 12.0
        reschedulePollTimer(interval: desiredInterval)
    }

    public func rateTrack(_ track: NowPlayingTrack, stars: Int, state: AppStateManager) {
        let prevStars = track.effectiveStars
        let prev10 = track.userRating ?? 0.0
        let r10 = Double(stars * 2)
        commandEpoch += 1
        pendingRatings[track.ratingKey] = (stars, r10, Date().addingTimeInterval(6.0))
        updateLocalRating(ratingKey: track.ratingKey, stars: stars, rating10: r10)

        let repo = !state.repoPath.isEmpty ? state.repoPath : repoPath
        guard !repo.isEmpty else { return }
        let rk = track.ratingKey
        DispatchQueue.global(qos: .userInitiated).async {
            let res = PythonIPCWorker.shared.callOrCLI(
                repoPath: repo,
                op: "rate_track",
                params: ["rating_key": rk, "rating": r10, "scale": "10"],
                cliArguments: ["cli_actions.py", "--rate-track", "\(rk)", String(format: "%.1f", r10), "--rating-scale=10"]
            )
            let obj = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let ok = res.exitCode == 0 && ((obj?["success"] as? Bool) ?? true)
            DispatchQueue.main.async {
                if ok {
                    self.clearActivePlaybackWarning()
                    let msg = stars > 0 ? "Rated \"\(track.title)\" \(stars)★" : "Cleared rating for \"\(track.title)\""
                    state.setStatus(msg, kind: .success)
                } else {
                    self.pendingRatings.removeValue(forKey: rk)
                    self.updateLocalRating(ratingKey: rk, stars: prevStars, rating10: prev10)
                    state.setStatus("Failed to save rating for \"\(track.title)\"", kind: .error)
                }
            }
        }
    }

    public func seekTo(offsetMs: Int, for track: NowPlayingTrack, state: AppStateManager) {
        guard track.canControl,
              let backend = track.controlBackend,
              let target = track.controlTarget else { return }
        let repo = !state.repoPath.isEmpty ? state.repoPath : repoPath
        guard !repo.isEmpty else { return }

        let maxMs = track.durationMs ?? offsetMs
        let clamped = max(0, min(maxMs, offsetMs))
        let key = track.playerKey
        let trackId = track.id
        commandEpoch += 1
        pendingOffsets[key] = (clamped, Date().addingTimeInterval(4.0))
        updateLocalOffset(id: trackId, offsetMs: clamped)
        playbackClock.setExplicitOffset(track: track, offsetMs: clamped)
        lastSyncedAt = Date()

        DispatchQueue.global(qos: .userInitiated).async {
            let res = PythonIPCWorker.shared.callOrCLI(
                repoPath: repo,
                op: "playback_control",
                params: ["command": "seek_to", "backend": backend, "target": target, "offset_ms": clamped],
                cliArguments: ["cli_actions.py", "--playback-control=seek_to", "--control-backend=\(backend)", "--control-target=\(target)", "--control-offset-ms=\(clamped)"]
            )
            let obj = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let ok = res.exitCode == 0 && (obj?["success"] as? Bool == true)
            let errMsg = (obj?["error"] as? String) ?? "Seek failed"
            DispatchQueue.main.async {
                if ok {
                    self.clearActivePlaybackWarning()
                    if let offNum = obj?["offset_ms"] as? NSNumber {
                        let actual = offNum.intValue
                        self.pendingOffsets[key] = (actual, Date().addingTimeInterval(4.0))
                        self.updateLocalOffset(id: trackId, offsetMs: actual)
                        if let updated = self.activeTracks.first(where: { $0.id == trackId }) {
                            self.playbackClock.setExplicitOffset(track: updated, offsetMs: actual)
                        }
                        self.lastSyncedAt = Date()
                    }
                    DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
                        self.refresh()
                    }
                } else {
                    self.pendingOffsets.removeValue(forKey: key)
                    self.reportPlaybackError(errMsg, for: track, state: state)
                }
            }
        }
    }

    public func sendPlaybackCommand(_ command: String, for track: NowPlayingTrack, state: AppStateManager) {
        guard track.canControl,
              let backend = track.controlBackend,
              let target = track.controlTarget else { return }
        let repo = !state.repoPath.isEmpty ? state.repoPath : repoPath
        guard !repo.isEmpty else { return }

        let prevState = track.state
        let key = track.playerKey
        let isPlayPause = (command == "play" || command == "pause" || command == "toggle")
        commandEpoch += 1
        if isPlayPause {
            let nextState: String
            if command == "play" {
                nextState = "playing"
            } else if command == "pause" {
                nextState = "paused"
            } else {
                nextState = (prevState == "paused") ? "playing" : "paused"
            }
            pendingStates[key] = (nextState, Date().addingTimeInterval(5.0))
            updateLocalPlaybackState(id: track.id, state: nextState)
            playbackClock.sync(tracks: activeTracks)
        }

        let trackId = track.id
        DispatchQueue.global(qos: .userInitiated).async {
            let res = PythonIPCWorker.shared.callOrCLI(
                repoPath: repo,
                op: "playback_control",
                params: ["command": command, "backend": backend, "target": target],
                cliArguments: ["cli_actions.py", "--playback-control=\(command)", "--control-backend=\(backend)", "--control-target=\(target)"]
            )
            let obj = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let ok = res.exitCode == 0 && (obj?["success"] as? Bool == true)
            let errMsg = (obj?["error"] as? String) ?? "Playback command failed"
            DispatchQueue.main.async {
                if ok {
                    self.clearActivePlaybackWarning()
                    if let returnedState = obj?["state"] as? String, !returnedState.isEmpty {
                        self.pendingStates[key] = (returnedState, Date().addingTimeInterval(5.0))
                        self.updateLocalPlaybackState(id: trackId, state: returnedState)
                        self.playbackClock.sync(tracks: self.activeTracks)
                    }
                    if (command == "seek_forward" || command == "seek_backward"),
                       let offsetNum = obj?["offset_ms"] as? NSNumber {
                        self.updateLocalOffset(id: trackId, offsetMs: offsetNum.intValue)
                        if let updated = self.activeTracks.first(where: { $0.id == trackId }) {
                            self.playbackClock.setExplicitOffset(track: updated, offsetMs: offsetNum.intValue)
                        }
                        self.lastSyncedAt = Date()
                    }
                    let delay: TimeInterval = isPlayPause ? 2.0 : 0.7
                    DispatchQueue.main.asyncAfter(deadline: .now() + delay) {
                        self.refresh()
                    }
                } else {
                    if isPlayPause {
                        self.pendingStates.removeValue(forKey: key)
                        self.updateLocalPlaybackState(id: trackId, state: prevState)
                    }
                    self.reportPlaybackError(errMsg, for: track, state: state)
                }
            }
        }
    }

    public func setVolume(_ volume: Int, for track: NowPlayingTrack, state: AppStateManager, immediate: Bool = false) {
        guard track.canControl,
              let backend = track.controlBackend,
              let target = track.controlTarget else { return }
        let repo = !state.repoPath.isEmpty ? state.repoPath : repoPath
        guard !repo.isEmpty else { return }

        let clamped = max(0, min(100, volume))
        let key = track.playerKey
        let trackId = track.id
        commandEpoch += 1
        pendingVolumes[key] = (clamped, Date().addingTimeInterval(4.0))
        updateLocalVolume(id: trackId, volume: clamped)

        volumeDebounceWork?.cancel()
        let work = DispatchWorkItem { [weak self] in
            DispatchQueue.global(qos: .userInitiated).async {
                let res = PythonIPCWorker.shared.callOrCLI(
                    repoPath: repo,
                    op: "playback_control",
                    params: ["command": "volume", "backend": backend, "target": target, "volume": clamped],
                    cliArguments: ["cli_actions.py", "--playback-control=volume", "--control-backend=\(backend)", "--control-target=\(target)", "--control-volume=\(clamped)"],
                    timeout: 10.0
                )
                let obj = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
                let ok = res.exitCode == 0 && (obj?["success"] as? Bool == true)
                let errMsg = (obj?["error"] as? String) ?? "Volume adjustment failed"
                DispatchQueue.main.async {
                    if ok {
                        self?.clearActivePlaybackWarning()
                    } else {
                        self?.pendingVolumes.removeValue(forKey: key)
                        self?.reportPlaybackError(errMsg, for: track, state: state)
                    }
                }
            }
        }
        volumeDebounceWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + (immediate ? 0.0 : 0.14), execute: work)
    }

    private func applyingPendingOverrides(_ tracks: [NowPlayingTrack]) -> [NowPlayingTrack] {
        let now = Date()
        return applyingPendingRatingOverrides(tracks, now: now).map { track in
            var t = track
            let key = track.playerKey
            if let hold = pendingStates[key] {
                if now >= hold.until || t.state == hold.state {
                    pendingStates.removeValue(forKey: key)
                } else {
                    t.state = hold.state
                }
            }
            if let vHold = pendingVolumes[key] {
                if now >= vHold.until || t.volume == vHold.volume {
                    pendingVolumes.removeValue(forKey: key)
                } else {
                    t.volume = vHold.volume
                }
            }
            if let oHold = pendingOffsets[key] {
                let serverOff = t.viewOffsetMs ?? 0
                if now >= oHold.until || abs(serverOff - oHold.offsetMs) <= 4000 {
                    pendingOffsets.removeValue(forKey: key)
                } else {
                    t.viewOffsetMs = oHold.offsetMs
                }
            }
            return t
        }
    }

    private func applyingPendingRatingOverrides(_ tracks: [NowPlayingTrack], now: Date = Date()) -> [NowPlayingTrack] {
        tracks.map { track in
            var t = track
            if let rHold = pendingRatings[track.ratingKey] {
                if now >= rHold.until || t.effectiveStars == rHold.stars {
                    pendingRatings.removeValue(forKey: track.ratingKey)
                } else {
                    t.ratingStars = rHold.stars
                    t.userRating = rHold.rating10
                }
            }
            return t
        }
    }

    private func updateLocalPlaybackState(id: String, state: String?) {
        for idx in activeTracks.indices where activeTracks[idx].id == id && activeTracks[idx].state != state {
            activeTracks[idx].state = state
        }
    }

    private func updateLocalVolume(id: String, volume: Int) {
        for idx in activeTracks.indices where activeTracks[idx].id == id && activeTracks[idx].volume != volume {
            activeTracks[idx].volume = volume
        }
    }

    private func updateLocalOffset(id: String, offsetMs: Int) {
        for idx in activeTracks.indices where activeTracks[idx].id == id {
            activeTracks[idx].viewOffsetMs = max(0, offsetMs)
        }
    }

    private func updateLocalRating(ratingKey: Int, stars: Int, rating10: Double) {
        for idx in activeTracks.indices where activeTracks[idx].ratingKey == ratingKey {
            activeTracks[idx].ratingStars = stars
            activeTracks[idx].userRating = rating10
        }
        for idx in recentTracks.indices where recentTracks[idx].ratingKey == ratingKey {
            recentTracks[idx].ratingStars = stars
            recentTracks[idx].userRating = rating10
        }
        if pendingUnratedNudge?.ratingKey == ratingKey {
            if stars > 0 {
                pendingUnratedNudge = nil
            } else {
                pendingUnratedNudge?.ratingStars = stars
                pendingUnratedNudge?.userRating = rating10
            }
        }
    }
}
