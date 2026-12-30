import SwiftUI

private struct StudioTabBarWidthKey: PreferenceKey {
    static var defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}

/// Renders the Studio segmented tab bar, measures its exact width, and aligns the Now Playing strip to match.
struct StudioTabBarWithNowPlaying<TabBar: View>: View {
    let state: AppStateManager
    @ViewBuilder let tabBar: () -> TabBar

    @State private var tabBarWidth: CGFloat = 0

    var body: some View {
        VStack(spacing: 0) {
            tabBar()
                .background(
                    GeometryReader { geo in
                        Color.clear.preference(key: StudioTabBarWidthKey.self, value: geo.size.width)
                    }
                )
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
            BackgroundJobsStrip(state: state)
            NowPlayingRatingCard(state: state, style: .studioStrip, maxWidth: tabBarWidth > 0 ? tabBarWidth : nil)
        }
        .onPreferenceChange(StudioTabBarWidthKey.self) { w in
            if w > 0 && abs(w - tabBarWidth) > 1 {
                tabBarWidth = w
            }
        }
    }
}

/// Menu Bar Popover & Studio strip showing active Plex (Sonos) / Navidrome playback with 1-5 star controls.
struct NowPlayingRatingCard: View {
    enum DisplayStyle { case popoverCard, studioStrip }

    @ObservedObject var state: AppStateManager
    @ObservedObject private var store = NowPlayingStore.shared
    @ObservedObject private var floatingSettings = FloatingPlayerSettings.shared
    let style: DisplayStyle
    let maxWidth: CGFloat?

    @State private var showRecent: Bool = false
    @State private var showVolumePopover: Bool = false
    @State private var sliderVolume: Double = 50
    @State private var isDraggingVolume: Bool = false

    init(state: AppStateManager, style: DisplayStyle = .popoverCard, maxWidth: CGFloat? = nil) {
        self.state = state
        self.style = style
        self.maxWidth = maxWidth
    }

    var body: some View {
        VStack(spacing: 0) {
            if let primary = store.primaryTrack {
                cardContent(for: primary)
            }
        }
        .onChange(of: store.activeTracks.isEmpty) { isEmpty in
            if isEmpty {
                showRecent = false
                showVolumePopover = false
            }
        }
        .onChange(of: store.primaryTrack?.volume) { newVol in
            if !isDraggingVolume, let v = newVol {
                sliderVolume = Double(v)
            }
        }
    }

    private func cardContent(for primary: NowPlayingTrack) -> some View {
        let isStrip = (style == .studioStrip)
        return VStack(alignment: .leading, spacing: isStrip ? 6 : 8) {
            trackRow(primary, isPrimary: true)
            if showRecent && !store.recentTracks.isEmpty {
                Divider().opacity(0.25)
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(store.recentTracks.prefix(5)) { item in
                        trackRow(item, isPrimary: false)
                    }
                }
            }
        }
        .padding(.horizontal, isStrip ? 12 : 10)
        .padding(.vertical, isStrip ? 7 : 10)
        .themeCard(theme: state.currentTheme)
        .frame(maxWidth: isStrip ? maxWidth : nil)
        .padding(.horizontal, isStrip ? (maxWidth == nil ? 16 : 0) : 12)
        .padding(.bottom, isStrip ? 6 : 0)
    }

    @ViewBuilder
    private func trackRow(_ track: NowPlayingTrack, isPrimary: Bool) -> some View {
        let isStrip = (style == .studioStrip)
        if isPrimary && !isStrip {
            popoverPrimaryBlock(track)
        } else {
            horizontalTrackRow(track, isPrimary: isPrimary, isStrip: isStrip)
        }
    }

    private func popoverPrimaryBlock(_ track: NowPlayingTrack) -> some View {
        HStack(alignment: .center, spacing: 12) {
            TrackArtworkThumbnail(
                artist: track.artist,
                album: track.album,
                ratingKey: track.ratingKey,
                repoPath: state.repoPath,
                size: 88
            )

            VStack(alignment: .leading, spacing: 7) {
                HStack(alignment: .top, spacing: 8) {
                    VStack(alignment: .leading, spacing: 2) {
                        MarqueeText(
                            text: track.title,
                            font: .cadenceSystem(size: 13.5, weight: .semibold),
                            color: .primary
                        )
                        if !track.artist.isEmpty {
                            MarqueeText(
                                text: track.artist,
                                font: .cadenceSystem(size: 11),
                                color: .cadenceSecondaryText
                            )
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)

                    HStack(spacing: 3) {
                        if let speaker = track.playerLabel, !speaker.isEmpty {
                            speakerPillOrMenu(speaker, track: track)
                        }
                        if !store.recentTracks.isEmpty {
                            recentToggleButton
                        }
                        popOutFloatingButton
                    }
                }

                if track.hasTrackPosition {
                    let anchor = store.clockAnchor(for: track)
                    NowPlayingProgressBar(
                        offsetMs: anchor.offsetMs,
                        durationMs: track.durationMs ?? 0,
                        isPaused: track.state == "paused",
                        syncedAt: anchor.syncedAt,
                        accent: state.currentTheme.readableAccent,
                        onSeek: track.canControl ? { ms in store.seekTo(offsetMs: ms, for: track, state: state) } : nil
                    )
                }

                HStack(alignment: .center, spacing: 8) {
                    if track.canControl {
                        playbackControls(for: track, large: true)
                    } else {
                        Text("Player asleep")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText.opacity(0.75))
                            .help("Remote playback controls return automatically when the player wakes")
                    }
                    Spacer(minLength: 8)
                    starStrip(for: track, large: true)
                }
            }
        }
    }

    private func horizontalTrackRow(_ track: NowPlayingTrack, isPrimary: Bool, isStrip: Bool) -> some View {
        HStack(alignment: .center, spacing: 8) {
            TrackArtworkThumbnail(
                artist: track.artist,
                album: track.album,
                ratingKey: track.ratingKey,
                repoPath: state.repoPath,
                size: isPrimary ? (isStrip ? 30 : 34) : 24
            )
            VStack(alignment: .leading, spacing: 2) {
                Text(track.title)
                    .font(.cadenceSystem(size: isPrimary ? 11.5 : 10.5, weight: .semibold))
                    .lineLimit(isPrimary ? 1 : 2)
                    .help(track.title)
                HStack(spacing: 6) {
                    if !track.artist.isEmpty {
                        let sub = (isStrip && isPrimary && !(track.album ?? "").isEmpty)
                            ? "\(track.artist) • \(track.album ?? "")"
                            : track.artist
                        Text(sub)
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .lineLimit(1)
                    }
                    if isPrimary, let speaker = track.playerLabel, !speaker.isEmpty {
                        speakerPillOrMenu(speaker, track: track)
                    }
                }
            }
            Spacer(minLength: 8)
            if isPrimary && track.canControl {
                playbackControls(for: track, large: false)
                Divider().frame(height: 14).opacity(0.35)
            }
            starStrip(for: track, large: false)
            if isPrimary && !store.recentTracks.isEmpty {
                recentToggleButton
            }
            if isPrimary {
                popOutFloatingButton
            }
        }
    }

    private var recentToggleButton: some View {
        Button(action: { showRecent.toggle() }) {
            Image(systemName: showRecent ? "clock.fill" : "clock")
                .font(.cadenceSystem(size: 11))
                .foregroundColor(showRecent ? state.currentTheme.readableAccent : .cadenceSecondaryText)
                .frame(minWidth: 24, minHeight: 24)
        }
        .buttonStyle(.plain)
        .help(showRecent ? "Hide recently played tracks" : "Rate recently played tracks")
    }

    private var popOutFloatingButton: some View {
        let isFloating = (floatingSettings.mode == .alwaysFloating)
        return Button(action: {
            floatingSettings.mode = isFloating ? .off : .alwaysFloating
        }) {
            Image(systemName: isFloating ? "pip.exit" : "pip.enter")
                .font(.cadenceSystem(size: 11))
                .foregroundColor(isFloating ? state.currentTheme.readableAccent : .cadenceSecondaryText)
                .frame(minWidth: 24, minHeight: 24)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(isFloating ? "Hide Floating Mini Player" : "Pop out Floating Mini Player")
    }

    @ViewBuilder
    private func speakerPillOrMenu(_ speaker: String, track: NowPlayingTrack) -> some View {
        if store.activeTracks.count > 1 {
            Menu {
                ForEach(store.activeTracks) { item in
                    Button(action: { store.selectedPlayerKey = item.playerKey }) {
                        if item.playerKey == track.playerKey {
                            Label("\(item.playerLabel ?? item.source) — \(item.title)", systemImage: "checkmark")
                        } else {
                            Text("\(item.playerLabel ?? item.source) — \(item.title)")
                        }
                    }
                }
            } label: {
                speakerPill(speaker, paused: track.state == "paused")
                    .fixedSize(horizontal: true, vertical: false)
            }
            .menuStyle(.borderlessButton)
            .fixedSize(horizontal: true, vertical: false)
            .help("Switch active player (\(store.activeTracks.count) playing)")
        } else {
            speakerPill(speaker, paused: track.state == "paused")
                .fixedSize(horizontal: true, vertical: false)
        }
    }

    private func speakerPill(_ speaker: String, paused: Bool) -> some View {
        HStack(spacing: 3) {
            Image(systemName: paused ? "pause.fill" : "speaker.wave.2.fill")
                .font(.cadenceSystem(size: 8))
            Text(speaker)
                .font(.cadenceSystem(size: 9, weight: .medium))
                .lineLimit(1)
        }
        .padding(.horizontal, 6)
        .padding(.vertical, 2)
        .background(state.currentTheme.readableAccent.opacity(0.14))
        .foregroundColor(state.currentTheme.readableAccent)
        .clipShape(Capsule())
        .help(paused ? "\(speaker) (Paused)" : "Playing on \(speaker)")
    }

    private func playbackControls(for track: NowPlayingTrack, large: Bool = false) -> some View {
        let isPaused = (track.state == "paused")
        let skipSize: CGFloat = large ? 12 : 10
        let playSize: CGFloat = large ? 15 : 11.5
        let volSize: CGFloat = large ? 12.5 : 10.5
        let hit: CGFloat = large ? 26 : 24
        return HStack(spacing: large ? 2 : 1) {
            Button(action: { store.sendPlaybackCommand("previous", for: track, state: state) }) {
                Image(systemName: "backward.fill")
                    .font(.cadenceSystem(size: skipSize))
                    .foregroundColor(.primary)
                    .frame(minWidth: hit, minHeight: hit)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("Previous track")

            Button(action: { store.sendPlaybackCommand(isPaused ? "play" : "pause", for: track, state: state) }) {
                Image(systemName: isPaused ? "play.fill" : "pause.fill")
                    .font(.cadenceSystem(size: playSize))
                    .foregroundColor(state.currentTheme.readableAccent)
                    .frame(minWidth: large ? 28 : 24, minHeight: large ? 28 : 24)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help(isPaused ? "Play" : "Pause")

            Button(action: { store.sendPlaybackCommand("next", for: track, state: state) }) {
                Image(systemName: "forward.fill")
                    .font(.cadenceSystem(size: skipSize))
                    .foregroundColor(.primary)
                    .frame(minWidth: hit, minHeight: hit)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("Next track")

            Button(action: {
                if let v = track.volume { sliderVolume = Double(v) }
                showVolumePopover.toggle()
            }) {
                Image(systemName: volumeSymbol(for: track.volume))
                    .font(.cadenceSystem(size: volSize))
                    .foregroundColor(showVolumePopover ? state.currentTheme.readableAccent : .cadenceSecondaryText)
                    .frame(minWidth: hit, minHeight: hit)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help(track.volume.map { "Volume: \($0)%" } ?? "Adjust volume")
            .popover(isPresented: $showVolumePopover, arrowEdge: .bottom) {
                volumePopover(for: track)
            }
        }
    }

    private func volumeSymbol(for volume: Int?) -> String {
        guard let v = volume else { return "speaker.wave.2" }
        if v <= 0 { return "speaker.slash.fill" }
        if v <= 33 { return "speaker.wave.1.fill" }
        if v <= 66 { return "speaker.wave.2.fill" }
        return "speaker.wave.3.fill"
    }

    private func volumePopover(for track: NowPlayingTrack) -> some View {
        let volBinding = Binding<Double>(
            get: { sliderVolume },
            set: { newVal in
                sliderVolume = newVal
                store.setVolume(Int(newVal.rounded()), for: track, state: state)
            }
        )
        return HStack(spacing: 8) {
            Button(action: { stepVolume(-5, for: track) }) {
                Image(systemName: "minus")
                    .font(.cadenceSystem(size: 10, weight: .semibold))
                    .foregroundColor(.primary)
                    .frame(minWidth: 24, minHeight: 24)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("Decrease volume 5%")

            Slider(value: volBinding, in: 0...100, onEditingChanged: { editing in
                isDraggingVolume = editing
            })
            .tint(state.currentTheme.readableAccent)
            .frame(width: 120)

            Button(action: { stepVolume(5, for: track) }) {
                Image(systemName: "plus")
                    .font(.cadenceSystem(size: 10, weight: .semibold))
                    .foregroundColor(.primary)
                    .frame(minWidth: 24, minHeight: 24)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("Increase volume 5%")

            Text("\(Int(sliderVolume.rounded()))%")
                .font(.cadenceSystem(size: 11, weight: .medium).monospacedDigit())
                .foregroundColor(.cadenceSecondaryText)
                .frame(minWidth: 34, alignment: .trailing)
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 8)
    }

    private func stepVolume(_ delta: Int, for track: NowPlayingTrack) {
        let next = max(0, min(100, Int(sliderVolume.rounded()) + delta))
        sliderVolume = Double(next)
        store.setVolume(next, for: track, state: state, immediate: true)
    }

    private func starStrip(for track: NowPlayingTrack, large: Bool = false) -> some View {
        let current = track.effectiveStars
        let starSize: CGFloat = large ? 13 : 11
        let hit: CGFloat = large ? 25 : 24
        return HStack(spacing: 1) {
            ForEach(1...5, id: \.self) { star in
                let filled = star <= current
                let nextStars = (star == current) ? 0 : star
                Button(action: { store.rateTrack(track, stars: nextStars, state: state) }) {
                    Image(systemName: filled ? "star.fill" : "star")
                        .font(.cadenceSystem(size: starSize))
                        .foregroundColor(filled ? .yellow : .cadenceSecondaryText)
                        .frame(minWidth: hit, minHeight: hit)
                        .contentShape(Rectangle())
                }
                .buttonStyle(.plain)
                .help(nextStars == 0 ? "Clear rating" : "Rate \(star) star\(star == 1 ? "" : "s")")
            }
        }
    }
}
