import SwiftUI

/// Extracted transport, volume, speaker badge, and star controls for `FloatingNowPlayingView`.
struct FloatingPlaybackControlsRow: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var store = NowPlayingStore.shared
    let track: NowPlayingTrack
    @Binding var showVolume: Bool
    @Binding var sliderVolume: Double

    var body: some View {
        let isPaused = (track.state == "paused")
        HStack(spacing: 2) {
            Button(action: { store.sendPlaybackCommand("previous", for: track, state: state) }) {
                Image(systemName: "backward.fill")
                    .font(.cadenceSystem(size: 12))
                    .frame(minWidth: 26, minHeight: 26)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("Previous track")

            Button(action: { store.sendPlaybackCommand(isPaused ? "play" : "pause", for: track, state: state) }) {
                Image(systemName: isPaused ? "play.fill" : "pause.fill")
                    .font(.cadenceSystem(size: 15.5))
                    .foregroundColor(state.currentTheme.readableAccent)
                    .frame(minWidth: 28, minHeight: 28)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help(isPaused ? "Play" : "Pause")

            Button(action: { store.sendPlaybackCommand("next", for: track, state: state) }) {
                Image(systemName: "forward.fill")
                    .font(.cadenceSystem(size: 12))
                    .frame(minWidth: 26, minHeight: 26)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("Next track")

            Button(action: {
                if let v = track.volume { sliderVolume = Double(v) }
                showVolume.toggle()
                DispatchQueue.main.async { FloatingNowPlayingWindowController.shared.resizeToFit(animated: true) }
            }) {
                Image(systemName: volumeSymbol(for: track.volume))
                    .font(.cadenceSystem(size: 12.5))
                    .foregroundColor(showVolume ? state.currentTheme.readableAccent : .cadenceSecondaryText)
                    .frame(minWidth: 26, minHeight: 26)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help(track.volume.map { "Volume: \($0)%" } ?? "Adjust volume")
        }
    }

    private func volumeSymbol(for volume: Int?) -> String {
        guard let v = volume else { return "speaker.wave.2" }
        if v <= 0 { return "speaker.slash.fill" }
        if v <= 33 { return "speaker.wave.1.fill" }
        if v <= 66 { return "speaker.wave.2.fill" }
        return "speaker.wave.3.fill"
    }
}

struct FloatingStarStrip: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var store = NowPlayingStore.shared
    let track: NowPlayingTrack
    let onRated: ((Int) -> Void)?

    var body: some View {
        let current = track.effectiveStars
        HStack(spacing: 1) {
            ForEach(1...5, id: \.self) { star in
                let filled = star <= current
                let nextStars = (star == current) ? 0 : star
                Button(action: {
                    store.rateTrack(track, stars: nextStars, state: state)
                    onRated?(nextStars)
                }) {
                    Image(systemName: filled ? "star.fill" : "star")
                        .font(.cadenceSystem(size: 13))
                        .foregroundColor(filled ? .yellow : .cadenceSecondaryText)
                        .frame(minWidth: 25, minHeight: 25)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .help(nextStars == 0 ? "Clear rating" : "Rate \(star) star\(star == 1 ? "" : "s")")
            }
        }
    }
}

struct FloatingInlineVolumeStrip: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var store = NowPlayingStore.shared
    let track: NowPlayingTrack
    @Binding var sliderVolume: Double
    @Binding var isDraggingVolume: Bool

    var body: some View {
        let volBinding = Binding<Double>(
            get: { sliderVolume },
            set: { newVal in
                sliderVolume = newVal
                store.setVolume(Int(newVal.rounded()), for: track, state: state)
            }
        )
        HStack(spacing: 8) {
            Text("Volume:")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
            Slider(value: volBinding, in: 0...100, onEditingChanged: { editing in
                isDraggingVolume = editing
            })
            .tint(state.currentTheme.readableAccent)
            Text("\(Int(sliderVolume.rounded()))%")
                .font(.cadenceSystem(size: 10.5, weight: .medium).monospacedDigit())
                .foregroundColor(.cadenceSecondaryText)
                .frame(minWidth: 32, alignment: .trailing)
        }
        .padding(.top, 2)
    }
}

struct FloatingQuickRateLastBar: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var store = NowPlayingStore.shared
    let track: NowPlayingTrack
    let onRated: (Int) -> Void
    let onDismiss: () -> Void

    @State private var ackStars: Int? = nil

    var body: some View {
        let displayStars = ackStars ?? track.effectiveStars
        HStack(spacing: 8) {
            Image(systemName: ackStars != nil ? "checkmark.circle.fill" : "star.bubble.fill")
                .font(.cadenceSystem(size: 10.5))
                .foregroundColor(ackStars != nil ? .green : state.currentTheme.readableAccent)
            Text(ackStars != nil ? "Saved \(ackStars!)★ — \(track.title)" : "Rate last: \(track.title)")
                .font(.cadenceSystem(size: 11, weight: .medium))
                .foregroundColor(ackStars != nil ? .green : .primary)
                .lineLimit(1)
                .truncationMode(.tail)
                .help("\(track.title) — \(track.artist)")
            Spacer(minLength: 4)
            HStack(spacing: 1) {
                ForEach(1...5, id: \.self) { star in
                    let filled = star <= displayStars
                    Button(action: {
                        ackStars = star
                        store.rateTrack(track, stars: star, state: state)
                        onRated(star)
                    }) {
                        Image(systemName: filled ? "star.fill" : "star")
                            .font(.cadenceSystem(size: 13))
                            .foregroundColor(filled ? .yellow : .cadenceSecondaryText)
                            .frame(minWidth: 25, minHeight: 25)
                            .contentShape(Rectangle())
                    }
                    .buttonStyle(.plain)
                    .help("Rate \(star) star\(star == 1 ? "" : "s")")
                }
            }
            Button(action: onDismiss) {
                Image(systemName: "xmark")
                    .font(.cadenceSystem(size: 9, weight: .semibold))
                    .foregroundColor(.cadenceSecondaryText)
                    .frame(minWidth: 24, minHeight: 24)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("Dismiss")
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(
            RoundedRectangle(cornerRadius: 8)
                .fill((ackStars != nil ? Color.green : state.currentTheme.readableAccent).opacity(0.10))
        )
    }
}

struct FloatingTrackMetadata: View {
    let track: NowPlayingTrack
    var titleSize: CGFloat = 11.5
    var artistSize: CGFloat = 10.5

    var body: some View {
        VStack(alignment: .leading, spacing: 2) {
            MarqueeText(
                text: track.title,
                font: .cadenceSystem(size: titleSize, weight: .semibold),
                color: .primary,
                initialPause: 2.5,
                repeatPause: 22.0
            )
            if !track.artist.isEmpty {
                MarqueeText(
                    text: track.artist,
                    font: .cadenceSystem(size: artistSize),
                    color: .cadenceSecondaryText,
                    initialPause: 2.5,
                    repeatPause: 22.0
                )
            }
        }
    }
}

struct FloatingUnratedNudgeCard: View {
    @ObservedObject var state: AppStateManager
    let track: NowPlayingTrack
    @Binding var ratedFeedbackStars: Int?

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                Image(systemName: "star.bubble.fill")
                    .font(.cadenceSystem(size: 10))
                    .foregroundColor(state.currentTheme.readableAccent)
                Text(ratedFeedbackStars != nil ? "Saved \(ratedFeedbackStars!)★ rating" : "Rate last track")
                    .font(.cadenceSystem(size: 10, weight: .semibold))
                    .foregroundColor(ratedFeedbackStars != nil ? state.currentTheme.readableAccent : .cadenceSecondaryText)
                Spacer()
                Button(action: { FloatingNowPlayingWindowController.shared.dismissNudge() }) {
                    Image(systemName: "xmark")
                        .font(.cadenceSystem(size: 9.5, weight: .semibold))
                        .foregroundColor(.cadenceSecondaryText)
                        .frame(minWidth: 24, minHeight: 24)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .help("Dismiss rating reminder")
            }

            HStack(spacing: 8) {
                TrackArtworkThumbnail(
                    artist: track.artist,
                    album: track.album,
                    ratingKey: track.ratingKey,
                    repoPath: state.repoPath,
                    size: 30
                )
                FloatingTrackMetadata(track: track)
                    .frame(maxWidth: .infinity, alignment: .leading)
                FloatingStarStrip(state: state, track: track) { nextStars in
                    ratedFeedbackStars = nextStars
                    FloatingNowPlayingWindowController.shared.dismissNudge(after: 0.6)
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 9)
        .frame(width: 370)
        .themeCard(theme: state.currentTheme)
        .padding(4)
    }
}
