import SwiftUI

/// Compact non-activating SwiftUI view rendered inside `FloatingNowPlayingWindowController`.
struct FloatingNowPlayingView: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var store = NowPlayingStore.shared
    @ObservedObject private var settings = FloatingPlayerSettings.shared
    @Environment(\.accessibilityReduceMotion) private var reduceMotion

    @State private var showRecent = false
    @State private var showVolume = false
    @State private var sliderVolume: Double = 50
    @State private var isDraggingVolume = false
    @State private var isHovering = false
    @State private var isExpanded = false
    @State private var isPinnedExpanded = false
    @State private var hoverWorkItem: DispatchWorkItem? = nil
    @State private var ratedFeedbackStars: Int? = nil
    @State private var pulseBreath = false
    @State private var pulseTimeoutWork: DispatchWorkItem? = nil
    @State private var quickRateLastTrack: NowPlayingTrack? = nil

    private var showsExpandedFloating: Bool {
        !settings.autoShrink || isExpanded || isPinnedExpanded || showRecent || showVolume
    }

    private var isVisualNudgeActive: Bool {
        settings.mode == .alwaysFloating && settings.unratedVisualNudge && store.pendingUnratedNudge != nil
    }

    var body: some View {
        Group {
            if settings.mode == .unratedNudge, let track = store.pendingUnratedNudge {
                FloatingUnratedNudgeCard(state: state, track: track, ratedFeedbackStars: $ratedFeedbackStars)
            } else if let primary = store.primaryTrack {
                floatingPlayerCard(primary)
            } else {
                idlePillCard
            }
        }
        .onAppear { syncVisualNudgePulse(isVisualNudgeActive) }
        .onHover(perform: handleHoverChange)
        .onChange(of: isVisualNudgeActive) { active in
            syncVisualNudgePulse(active)
        }
        .onChange(of: store.activeTracks.isEmpty) { empty in
            if empty {
                showRecent = false
                showVolume = false
                isExpanded = false
                isPinnedExpanded = false
            }
        }
        .onChange(of: store.primaryTrack?.volume) { newVol in
            if !isDraggingVolume, let v = newVol {
                sliderVolume = Double(v)
            }
        }
        .onChange(of: store.pendingUnratedNudge?.ratingKey) { _ in
            ratedFeedbackStars = nil
        }
        .onChange(of: settings.autoShrink) { _ in
            DispatchQueue.main.async {
                FloatingNowPlayingWindowController.shared.resizeToFit(animated: true)
            }
        }
        .onChange(of: showsExpandedFloating) { _ in
            DispatchQueue.main.async {
                FloatingNowPlayingWindowController.shared.resizeToFit(animated: true)
            }
        }
    }

    // MARK: - Visual Nudge & Hover Handling

    private func syncVisualNudgePulse(_ active: Bool) {
        pulseTimeoutWork?.cancel()
        pulseTimeoutWork = nil
        if active {
            if !reduceMotion {
                pulseBreath = false
                withAnimation(.easeInOut(duration: 2.2).repeatForever(autoreverses: true)) {
                    pulseBreath = true
                }
            }
            let timeout = DispatchWorkItem {
                store.dismissUnratedNudge()
            }
            pulseTimeoutWork = timeout
            DispatchQueue.main.asyncAfter(deadline: .now() + 60.0, execute: timeout)
        } else {
            withAnimation(.easeOut(duration: 0.2)) {
                pulseBreath = false
            }
        }
    }

    private func acknowledgeVisualNudge(captureQuickRate: Bool) {
        guard let nudged = store.pendingUnratedNudge else { return }
        pulseTimeoutWork?.cancel()
        pulseTimeoutWork = nil
        if captureQuickRate && settings.unratedVisualNudge {
            quickRateLastTrack = nudged
        }
        store.dismissUnratedNudge()
    }

    private func handleHoverChange(_ hovering: Bool) {
        isHovering = hovering
        if settings.mode == .unratedNudge {
            FloatingNowPlayingWindowController.shared.setHovering(hovering)
            return
        }
        guard settings.mode == .alwaysFloating else { return }
        if hovering {
            acknowledgeVisualNudge(captureQuickRate: true)
        }
        guard settings.autoShrink else { return }
        hoverWorkItem?.cancel()
        if hovering {
            let work = DispatchWorkItem {
                withAnimation(.easeInOut(duration: 0.20)) { isExpanded = true }
                DispatchQueue.main.async {
                    FloatingNowPlayingWindowController.shared.resizeToFit(animated: true)
                }
            }
            hoverWorkItem = work
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.08, execute: work)
        } else {
            let work = DispatchWorkItem {
                guard !isPinnedExpanded && !showRecent && !showVolume else { return }
                withAnimation(.easeInOut(duration: 0.20)) { isExpanded = false }
                DispatchQueue.main.async {
                    FloatingNowPlayingWindowController.shared.resizeToFit(animated: true)
                }
            }
            hoverWorkItem = work
            DispatchQueue.main.asyncAfter(deadline: .now() + 0.45, execute: work)
        }
    }

    private func expandFromClick() {
        acknowledgeVisualNudge(captureQuickRate: true)
        hoverWorkItem?.cancel()
        hoverWorkItem = nil
        withAnimation(.easeInOut(duration: 0.20)) {
            isExpanded = true
            isPinnedExpanded = true
        }
        DispatchQueue.main.async {
            FloatingNowPlayingWindowController.shared.resizeToFit(animated: true)
        }
    }

    // MARK: - Always Floating Mini Player

    @ViewBuilder
    private func floatingPlayerCard(_ primary: NowPlayingTrack) -> some View {
        Group {
            if showsExpandedFloating {
                expandedFloatingContent(primary)
            } else {
                shrunkFloatingContent(primary)
            }
        }
        .background(
            FloatingWindowDragArea(
                onTap: showsExpandedFloating ? { acknowledgeVisualNudge(captureQuickRate: true) } : expandFromClick,
                onDragFinished: { FloatingNowPlayingWindowController.shared.commitUserDraggedFrame() }
            )
        )
        .overlay(visualNudgeOverlay)
        .themeCard(theme: state.currentTheme)
        .padding(4)
        .contextMenu { floatingContextMenu }
    }

    @ViewBuilder
    private var visualNudgeOverlay: some View {
        if isVisualNudgeActive {
            let fillAlpha = reduceMotion ? 0.12 : (pulseBreath ? 0.17 : 0.04)
            let strokeAlpha = reduceMotion ? 0.45 : (pulseBreath ? 0.60 : 0.16)
            state.currentTheme.shape(for: .card)
                .fill(state.currentTheme.readableAccent.opacity(fillAlpha))
                .overlay(
                    state.currentTheme.shape(for: .card)
                        .strokeBorder(state.currentTheme.readableAccent.opacity(strokeAlpha), lineWidth: 1.25)
                )
                .allowsHitTesting(false)
        }
    }

    private func shrunkFloatingContent(_ primary: NowPlayingTrack) -> some View {
        HStack(spacing: 9) {
            TrackArtworkThumbnail(
                artist: primary.artist,
                album: primary.album,
                ratingKey: primary.ratingKey,
                repoPath: state.repoPath,
                size: 36
            )
            FloatingTrackMetadata(track: primary, titleSize: 12, artistSize: 10.5)
                .frame(maxWidth: .infinity, alignment: .leading)
            HStack(spacing: 5) {
                if isVisualNudgeActive {
                    Image(systemName: "star.fill")
                        .font(.cadenceSystem(size: 9))
                        .foregroundColor(state.currentTheme.readableAccent)
                }
                Circle()
                    .fill(primary.state == "paused" ? Color.orange.opacity(0.85) : state.currentTheme.readableAccent)
                    .frame(width: 6, height: 6)
            }
        }
        .allowsHitTesting(false)
        .padding(.horizontal, 10)
        .padding(.vertical, 8)
        .frame(width: 250)
        .help(isVisualNudgeActive ? "Last track is unrated · Hover or click to rate" : "Hover or click to expand controls · Drag anywhere to move")
    }

    private func expandedFloatingContent(_ primary: NowPlayingTrack) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .center, spacing: 12) {
                TrackArtworkThumbnail(
                    artist: primary.artist,
                    album: primary.album,
                    ratingKey: primary.ratingKey,
                    repoPath: state.repoPath,
                    size: 88
                )
                .allowsHitTesting(false)

                VStack(alignment: .leading, spacing: 7) {
                    // Top row: Title/Artist on left, utilities on right
                    HStack(alignment: .top, spacing: 8) {
                        FloatingTrackMetadata(track: primary, titleSize: 13.5, artistSize: 11)
                            .frame(maxWidth: .infinity, alignment: .leading)
                            .allowsHitTesting(false)

                        HStack(spacing: 3) {
                            if settings.autoShrink {
                                Button(action: {
                                    isPinnedExpanded.toggle()
                                    if !isPinnedExpanded && !isHovering && !showRecent && !showVolume {
                                        withAnimation(.easeInOut(duration: 0.20)) { isExpanded = false }
                                        DispatchQueue.main.async {
                                            FloatingNowPlayingWindowController.shared.resizeToFit(animated: true)
                                        }
                                    }
                                }) {
                                    Image(systemName: isPinnedExpanded ? "pin.fill" : "pin")
                                        .font(.cadenceSystem(size: 10.5))
                                        .foregroundColor(isPinnedExpanded ? state.currentTheme.readableAccent : .cadenceSecondaryText)
                                        .frame(minWidth: 24, minHeight: 24)
                                        .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                                .help(isPinnedExpanded ? "Unpin expanded view (auto-shrink on mouse leave)" : "Keep expanded")
                            }
                            if !store.recentTracks.isEmpty {
                                Button(action: {
                                    showRecent.toggle()
                                    DispatchQueue.main.async { FloatingNowPlayingWindowController.shared.resizeToFit(animated: true) }
                                }) {
                                    Image(systemName: showRecent ? "clock.fill" : "clock")
                                        .font(.cadenceSystem(size: 11))
                                        .foregroundColor(showRecent ? state.currentTheme.readableAccent : .cadenceSecondaryText)
                                        .frame(minWidth: 24, minHeight: 24)
                                        .contentShape(Rectangle())
                                }
                                .buttonStyle(.plain)
                                .help(showRecent ? "Hide recently played tracks" : "Rate recently played tracks")
                            }
                            closeFloatingButton
                        }
                    }

                    // Middle row: scrubbable progress bar with elapsed & remaining time
                    if primary.hasTrackPosition {
                        let anchor = store.clockAnchor(for: primary)
                        NowPlayingProgressBar(
                            offsetMs: anchor.offsetMs,
                            durationMs: primary.durationMs ?? 0,
                            isPaused: primary.state == "paused",
                            syncedAt: anchor.syncedAt,
                            accent: state.currentTheme.readableAccent,
                            onSeek: primary.canControl ? { ms in store.seekTo(offsetMs: ms, for: primary, state: state) } : nil
                        )
                    }

                    // Bottom row: Transport controls on left, 1-5 stars on right
                    HStack(alignment: .center, spacing: 8) {
                        if primary.canControl {
                            FloatingPlaybackControlsRow(
                                state: state,
                                track: primary,
                                showVolume: $showVolume,
                                sliderVolume: $sliderVolume
                            )
                        } else {
                            Text("Player asleep")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText.opacity(0.75))
                                .help("Remote playback controls return automatically when the player wakes")
                        }
                        Spacer(minLength: 8)
                        FloatingStarStrip(state: state, track: primary, onRated: nil)
                    }
                }
            }

            if let lastTrack = quickRateLastTrack, lastTrack.ratingKey != primary.ratingKey {
                FloatingQuickRateLastBar(
                    state: state,
                    track: lastTrack,
                    onRated: { _ in
                        DispatchQueue.main.asyncAfter(deadline: .now() + 1.4) {
                            quickRateLastTrack = nil
                            FloatingNowPlayingWindowController.shared.resizeToFit(animated: true)
                        }
                    },
                    onDismiss: {
                        quickRateLastTrack = nil
                        DispatchQueue.main.async {
                            FloatingNowPlayingWindowController.shared.resizeToFit(animated: true)
                        }
                    }
                )
            }

            if showVolume && primary.canControl {
                FloatingInlineVolumeStrip(
                    state: state,
                    track: primary,
                    sliderVolume: $sliderVolume,
                    isDraggingVolume: $isDraggingVolume
                )
            }

            if showRecent && !store.recentTracks.isEmpty {
                Divider().opacity(0.25)
                VStack(alignment: .leading, spacing: 6) {
                    ForEach(store.recentTracks.prefix(5)) { item in
                        HStack(spacing: 8) {
                            TrackArtworkThumbnail(
                                artist: item.artist,
                                album: item.album,
                                ratingKey: item.ratingKey,
                                repoPath: state.repoPath,
                                size: 22
                            )
                            FloatingTrackMetadata(track: item, titleSize: 11, artistSize: 10)
                                .frame(maxWidth: .infinity, alignment: .leading)
                            FloatingStarStrip(state: state, track: item, onRated: nil)
                        }
                    }
                }
            }
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 10)
        .frame(width: 490)
    }

    private var idlePillCard: some View {
        HStack(spacing: 8) {
            Image(systemName: "music.note")
                .font(.cadenceSystem(size: 11))
                .foregroundColor(.cadenceSecondaryText)
            Text("Nothing playing")
                .font(.cadenceSystem(size: 11.5, weight: .medium))
                .foregroundColor(.cadenceSecondaryText)
            Spacer()
            closeFloatingButton
        }
        .padding(.horizontal, 12)
        .padding(.vertical, 8)
        .frame(width: 260)
        .background(
            FloatingWindowDragArea(
                onTap: nil,
                onDragFinished: { FloatingNowPlayingWindowController.shared.commitUserDraggedFrame() }
            )
        )
        .themeCard(theme: state.currentTheme)
        .padding(4)
        .contextMenu { floatingContextMenu }
    }

    @ViewBuilder
    private var floatingContextMenu: some View {
        if store.activeTracks.count > 1 {
            Menu("Switch Player") {
                ForEach(store.activeTracks) { item in
                    Button(action: { store.selectedPlayerKey = item.playerKey }) {
                        if item.playerKey == store.primaryTrack?.playerKey {
                            Label("\(item.playerLabel ?? item.source) — \(item.title)", systemImage: "checkmark")
                        } else {
                            Text("\(item.playerLabel ?? item.source) — \(item.title)")
                        }
                    }
                }
            }
            Divider()
        } else if let label = store.primaryTrack?.playerLabel, !label.isEmpty {
            Text("Playing on \(label)")
            Divider()
        }
        Menu("Snap to Corner") {
            ForEach(FloatingPlayerCorner.allCases) { corner in
                Button(action: { FloatingNowPlayingWindowController.shared.snapToCorner(corner) }) {
                    Label(corner.displayName, systemImage: corner.iconName)
                }
            }
        }
        Toggle("Auto-Shrink to Art & Title", isOn: $settings.autoShrink)
        Toggle("Visual Nudge for Unrated Track", isOn: $settings.unratedVisualNudge)
        Divider()
        Button("Hide Mini Player") { settings.mode = .off }
    }

    // MARK: - Subviews

    private var closeFloatingButton: some View {
        Button(action: { settings.mode = .off }) {
            Image(systemName: "xmark")
                .font(.cadenceSystem(size: 9.5, weight: .semibold))
                .foregroundColor(.cadenceSecondaryText)
                .opacity(isHovering ? 1.0 : 0.45)
                .frame(minWidth: 24, minHeight: 24)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help("Hide Floating Mini Player (sets mode to Off)")
    }
}
