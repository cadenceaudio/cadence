import Foundation

private struct PlayerClockEntry {
    var ratingKey: Int
    var baseOffsetMs: Int
    var baseDate: Date
    var lastServerOffsetMs: Int
    var isPaused: Bool
}

/// Monotonic dead-reckoning playback clock so stale Plexamp ~10s heartbeats never snap the playbar backward.
final class PlayerPlaybackClock {
    private var entries: [String: PlayerClockEntry] = [:]

    func sync(tracks: [NowPlayingTrack], now: Date = Date()) {
        let activeKeys = Set(tracks.map { $0.playerKey })
        entries = entries.filter { activeKeys.contains($0.key) }

        for track in tracks {
            let key = track.playerKey
            let serverOff = max(0, track.viewOffsetMs ?? 0)
            let paused = (track.state == "paused")

            if var entry = entries[key], entry.ratingKey == track.ratingKey {
                let estMs: Int
                if entry.isPaused {
                    estMs = entry.baseOffsetMs
                } else {
                    let elapsed = Int(max(0, now.timeIntervalSince(entry.baseDate)) * 1000.0)
                    estMs = min(track.durationMs ?? Int.max, entry.baseOffsetMs + elapsed)
                }

                if paused {
                    if !entry.isPaused {
                        entry.baseOffsetMs = estMs
                        entry.baseDate = now
                        entry.isPaused = true
                    } else if serverOff != entry.lastServerOffsetMs {
                        entry.baseOffsetMs = serverOff
                        entry.baseDate = now
                    }
                    entry.lastServerOffsetMs = serverOff
                } else {
                    if entry.isPaused {
                        entry.baseOffsetMs = (serverOff != entry.lastServerOffsetMs) ? serverOff : entry.baseOffsetMs
                        entry.baseDate = now
                        entry.isPaused = false
                        entry.lastServerOffsetMs = serverOff
                    } else if serverOff != entry.lastServerOffsetMs {
                        if abs(serverOff - estMs) > 3000 {
                            entry.baseOffsetMs = serverOff
                            entry.baseDate = now
                        }
                        entry.lastServerOffsetMs = serverOff
                    }
                }
                entries[key] = entry
            } else {
                entries[key] = PlayerClockEntry(
                    ratingKey: track.ratingKey,
                    baseOffsetMs: serverOff,
                    baseDate: now,
                    lastServerOffsetMs: serverOff,
                    isPaused: paused
                )
            }
        }
    }

    func setExplicitOffset(track: NowPlayingTrack, offsetMs: Int, now: Date = Date()) {
        let clamped = max(0, offsetMs)
        entries[track.playerKey] = PlayerClockEntry(
            ratingKey: track.ratingKey,
            baseOffsetMs: clamped,
            baseDate: now,
            lastServerOffsetMs: clamped,
            isPaused: (track.state == "paused")
        )
    }

    func anchor(for track: NowPlayingTrack, fallbackDate: Date) -> (offsetMs: Int, syncedAt: Date) {
        if let entry = entries[track.playerKey], entry.ratingKey == track.ratingKey {
            return (entry.baseOffsetMs, entry.baseDate)
        }
        return (track.viewOffsetMs ?? 0, fallbackDate)
    }
}
