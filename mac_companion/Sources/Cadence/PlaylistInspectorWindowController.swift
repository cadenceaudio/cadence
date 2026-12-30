import SwiftUI

public final class PlaylistInspectorWindowController: NSObject, NSWindowDelegate {
    public static let shared = PlaylistInspectorWindowController()

    private var window: NSWindow?
    private var stateManager: AppStateManager?

    public func show(playlist: ActiveAIPlaylistItem, tracks: [PendingTrackItem] = [], state: AppStateManager) {
        self.stateManager = state

        if let existing = window {
            let inspectorView = PlaylistInspectorView(playlist: playlist, initialTracks: tracks, state: state) { [weak self] in
                self?.close()
            }
            existing.contentViewController = NSHostingController(rootView: inspectorView)
            existing.title = "Continuum — Playlist Inspector: \(playlist.title)"
            NSApp.activate(ignoringOtherApps: true)
            existing.makeKeyAndOrderFront(nil)
            return
        }

        let inspectorView = PlaylistInspectorView(playlist: playlist, initialTracks: tracks, state: state) { [weak self] in
            self?.close()
        }

        let win = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 860, height: 680),
            styleMask: [.titled, .closable, .resizable, .miniaturizable],
            backing: .buffered,
            defer: false
        )
        win.title = "Continuum — Playlist Inspector: \(playlist.title)"
        win.contentViewController = NSHostingController(rootView: inspectorView)
        win.contentMinSize = NSSize(width: 680, height: 560)
        win.delegate = self
        win.center()
        win.isReleasedWhenClosed = false

        self.window = win
        NSApp.activate(ignoringOtherApps: true)
        win.makeKeyAndOrderFront(nil)
    }

    public func close() {
        window?.orderOut(nil)
        window = nil
    }

    public func windowWillClose(_ notification: Notification) {
        window = nil
    }
}

struct PlaylistInspectorView: View {
    let playlist: ActiveAIPlaylistItem
    let initialTracks: [PendingTrackItem]
    let state: AppStateManager
    var onDismiss: () -> Void

    @State private var localTracks: [PendingTrackItem] = []
    @State private var isLoading: Bool = false

    private var resolvedTracks: [PendingTrackItem] {
        if !localTracks.isEmpty {
            return localTracks
        }
        if let cached = state.playlistTracksCache[playlist.ratingKey], !cached.isEmpty {
            return cached
        }
        return initialTracks
    }

    private var durationMinutes: Int {
        if playlist.durationMs > 0 {
            return Int(Double(playlist.durationMs) / 60000.0)
        }
        let totalMs = resolvedTracks.reduce(0) { $0 + $1.durationMs }
        return Int(Double(totalMs) / 60000.0)
    }

    private var generatedEpoch: Double {
        playlist.updatedAt > 0 ? playlist.updatedAt : playlist.addedAt
    }

    var body: some View {
        VStack(spacing: 0) {
            // Header Bar (3-tier layout so title, metadata, and actions never clip at narrow widths)
            VStack(alignment: .leading, spacing: 8) {
                HStack(alignment: .top, spacing: 10) {
                    Image(systemName: "music.note.list")
                        .foregroundColor(state.currentTheme.actionTint)
                        .font(.title2)
                        .padding(.top, 1)

                    Text(playlist.title)
                        .font(.headline)
                        .lineLimit(3)
                        .fixedSize(horizontal: false, vertical: true)
                        .help(playlist.title)

                    Spacer(minLength: 12)

                    Button("Done") {
                        onDismiss()
                    }
                    .keyboardShortcut(.cancelAction)
                    .fixedSize()
                }

                HStack(spacing: 6) {
                    let count = resolvedTracks.isEmpty ? playlist.trackCount : resolvedTracks.count
                    Text("\(count) tracks · ~\(durationMinutes)m")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                        .fixedSize()

                    if generatedEpoch > 0 {
                        Text("· Last generated \(HevyRoutineDateFormatting.shortLabel(epoch: generatedEpoch, includeTime: true))")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                            .lineLimit(1)
                            .fixedSize()
                            .help("Last generated: \(HevyRoutineDateFormatting.fullTooltip(epoch: generatedEpoch))")
                    }

                    if playlist.title.contains("Gemini") {
                        badgeText("Gemini", color: state.currentTheme.actionTint)
                    } else if playlist.title.contains("ChatGPT") {
                        badgeText("ChatGPT", color: .green)
                    } else if playlist.title.contains("Daily") || playlist.title.contains("[Continuum]") || playlist.title.contains("[Cadence]") {
                        badgeText("Flow", color: state.currentTheme.actionTint)
                    } else if playlist.title.contains("Hevy") || playlist.title.contains("Continuum Fit") {
                        badgeText("Fit", color: .orange)
                    }

                    Spacer(minLength: 0)
                }

                HStack(spacing: 8) {
                    ActivePlaylistRatingControl(state: state, playlist: playlist)
                        .fixedSize()

                    Spacer(minLength: 8)

                    if !playlist.webUrl.isEmpty {
                        let isNavidrome = playlist.webUrl.contains("/#/app/playlist") || (state.enableNavidrome && !state.navidromeUrl.isEmpty && playlist.webUrl.contains(state.navidromeUrl.trimmingCharacters(in: CharacterSet(charactersIn: "/"))))
                        let labelText = isNavidrome ? "Open in Navidrome" : "Open in Plex"
                        let iconName = isNavidrome ? "music.note.house.fill" : "safari.fill"

                        Button(action: {
                            state.openInBrowser(playlist.webUrl)
                        }) {
                            HStack(spacing: 4) {
                                Image(systemName: iconName)
                                Text(labelText)
                                    .lineLimit(1)
                                    .fixedSize()
                            }
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }

                    if let prov = playlist.curationProvenance {
                        Button(action: {
                            CurationProvenanceWindowController.shared.show(provenance: prov, playlistTitle: playlist.title)
                        }) {
                            HStack(spacing: 4) {
                                Image(systemName: "chart.line.uptrend.xyaxis.circle.fill")
                                Text("Provenance Audit ↗")
                                    .lineLimit(1)
                                    .fixedSize()
                            }
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }

                    PlaylistExportMenuButton(
                        state: state,
                        controlSize: .small,
                        isDisabled: false,
                        defaultTitle: playlist.title,
                        archiveId: playlist.ratingKey,
                        onExportNotice: { _ in }
                    )
                    .fixedSize()
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
            .artTintedSurface(artist: resolvedTracks.first?.artist, album: resolvedTracks.first?.album, ratingKey: resolvedTracks.first?.ratingKey, state: state, baseColor: Color(NSColor.windowBackgroundColor))

            Divider()

            // Main Content Area
            ScrollView {
                VStack(alignment: .leading, spacing: 16) {
                    // Summary / Rationale Card
                    if !playlist.summary.isEmpty {
                        VStack(alignment: .leading, spacing: 8) {
                            Text("AI DJ SUMMARY & ARCHIVE METADATA")
                                .font(.system(size: 10, weight: .bold))
                                .foregroundColor(.cadenceSecondaryText)
                            Text(formatSubduedSummary(playlist.summary))
                                .font(.subheadline)
                                .lineSpacing(3)
                                .foregroundColor(.primary)
                                .textSelection(.enabled)
                        }
                        .padding(12)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(RoundedRectangle(cornerRadius: 8).fill(state.currentTheme.cardSurface))
                        .overlay(RoundedRectangle(cornerRadius: 8).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
                    }

                    // Full Tracklist
                    VStack(alignment: .leading, spacing: 8) {
                        HStack {
                            Text("FULL TRACKLIST & GENERATION DETAILS")
                                .font(.system(size: 10, weight: .bold))
                                .foregroundColor(.cadenceSecondaryText)
                            Spacer()
                            if isLoading || state.loadingPlaylistTracks.contains(playlist.ratingKey) {
                                HStack(spacing: 4) {
                                    ProgressView().controlSize(.mini)
                                    Text("Fetching track details...")
                                        .font(.caption2)
                                        .foregroundColor(.cadenceSecondaryText)
                                }
                            }
                        }

                        if resolvedTracks.isEmpty && (isLoading || state.loadingPlaylistTracks.contains(playlist.ratingKey)) {
                            VStack(spacing: 12) {
                                ProgressView()
                                Text("Loading tracks from Plex & Generation Archive...")
                                    .font(.subheadline)
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                            .frame(maxWidth: .infinity, minHeight: 180)
                        } else if resolvedTracks.isEmpty {
                            VStack(spacing: 8) {
                                Image(systemName: "music.note")
                                    .font(.largeTitle)
                                    .foregroundColor(.cadenceSecondaryText)
                                Text("No tracks found in playlist.")
                                    .font(.subheadline)
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                            .frame(maxWidth: .infinity, minHeight: 180)
                        } else {
                            ForEach(Array(resolvedTracks.enumerated()), id: \.element.id) { idx, track in
                                HStack(spacing: 12) {
                                    // Track Number (#)
                                    Text("\(idx + 1)")
                                        .font(.system(size: 11, weight: .bold))
                                        .foregroundColor(.cadenceSecondaryText)
                                        .frame(width: 24, alignment: .leading)

                                    TrackArtworkThumbnail(
                                        artist: track.artist,
                                        album: track.album,
                                        ratingKey: track.ratingKey,
                                        repoPath: state.repoPath
                                    )

                                    // Title, Artist, Album, Badges
                                    VStack(alignment: .leading, spacing: 2) {
                                        HStack(spacing: 6) {
                                            Text(track.title)
                                                .font(.system(size: 13, weight: .semibold))

                                            // Interactive Star Rating
                                            InteractiveStarRatingView(rating: track.userRating) { newRating in
                                                state.stagingService.rateTrack(ratingKey: track.ratingKey, rating: newRating)
                                            }

                                            // Sonic Bridge Badge
                                            if track.isSonicBridge {
                                                let bridgeLabel = track.bridgeBadgeLabel
                                                Text(bridgeLabel)
                                                    .font(.system(size: 8, weight: .bold))
                                                    .padding(.horizontal, 4)
                                                    .padding(.vertical, 1)
                                                    .background(Color.purple.opacity(0.18))
                                                    .foregroundColor(.purple)
                                                    .cornerRadius(4)
                                                    .help(track.bridgeChoices ?? "")
                                            }
                                        }

                                        Text("\(track.artist) • \(track.album)")
                                            .font(.caption)
                                            .foregroundColor(.cadenceSecondaryText)

                                        // AI DJ Rationale Quote Bubble
                                        if !track.reason.isEmpty {
                                            HStack(spacing: 3) {
                                                Image(systemName: "quote.bubble")
                                                    .font(.system(size: 8))
                                                Text(track.reason)
                                                    .font(.system(size: 10, weight: .regular))
                                                    .italic()
                                            }
                                            .foregroundColor(state.currentTheme.actionTint.opacity(0.85))
                                            .padding(.top, 1)
                                        }
                                    }

                                    Spacer()

                                    // Duration & Phase
                                    VStack(alignment: .trailing, spacing: 2) {
                                        let durS = track.durationMs / 1000
                                        Text("\(durS / 60):\(String(format: "%02d", durS % 60))")
                                            .font(.caption)
                                            .foregroundColor(.cadenceSecondaryText)

                                        Text(track.phase.uppercased())
                                            .font(.system(size: 8, weight: .bold))
                                            .padding(.horizontal, 4)
                                            .padding(.vertical, 1)
                                            .background(phaseColor(track.phase).opacity(0.15))
                                            .foregroundColor(phaseColor(track.phase))
                                            .cornerRadius(4)
                                    }
                                }
                                .padding(8)
                                .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface.opacity(0.6)))
                                .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
                            }
                        }
                    }
                }
                .padding(20)
            }

            Divider()

            // Footer Bar
            HStack(spacing: 12) {
                DestructiveActionButton(
                    title: "Delete Playlist",
                    iconName: "trash",
                    confirmationTitle: "Delete Playlist?",
                    confirmationMessage: "Are you sure you want to permanently delete \"\(playlist.title)\" from your Plex server? This action cannot be undone.",
                    confirmButtonTitle: "Delete",
                    style: .bordered,
                    size: .regular,
                    action: {
                        let ratingKey = playlist.ratingKey
                        onDismiss()
                        state.deletePlaylist(ratingKey: ratingKey)
                    }
                )

                Spacer()

                Text("\(resolvedTracks.count) tracks total")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)

                if !playlist.webUrl.isEmpty {
                    let isNavidrome = playlist.webUrl.contains("/#/app/playlist") || (state.enableNavidrome && !state.navidromeUrl.isEmpty && playlist.webUrl.contains(state.navidromeUrl.trimmingCharacters(in: CharacterSet(charactersIn: "/"))))
                    let labelText = isNavidrome ? "Open in Navidrome" : "Open in Plex"
                    let iconName = isNavidrome ? "music.note.house.fill" : "safari.fill"

                    Button(action: {
                        state.openInBrowser(playlist.webUrl)
                    }) {
                        HStack(spacing: 4) {
                            Image(systemName: iconName)
                            Text(labelText)
                        }
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.regular)
                }

                Button("Close") {
                    onDismiss()
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.regular)
                .tint(state.currentTheme.actionTint)
            }
            .padding()
            .background(state.currentTheme.canvasSurface)
        }
        .frame(minWidth: 680, minHeight: 560)
        .onAppear {
            loadTracksIfNeeded()
        }
    }

    private func loadTracksIfNeeded() {
        if resolvedTracks.isEmpty {
            isLoading = true
            state.stagingService.fetchPlaylistTracks(ratingKey: playlist.ratingKey, title: playlist.title) { fetched in
                self.isLoading = false
                self.localTracks = fetched
            }
        }
    }

    private func badgeText(_ label: String, color: Color) -> some View {
        Text(label)
            .font(.system(size: 9.5, weight: .semibold))
            .lineLimit(1)
            .fixedSize()
            .padding(.horizontal, 5)
            .padding(.vertical, 1.5)
            .background(color.opacity(0.12))
            .foregroundColor(color)
            .cornerRadius(4)
    }

    private func phaseColor(_ phase: String) -> Color {
        switch phase.lowercased() {
        case "warmup": return Color.blue
        case "peak": return Color.red
        case "cooldown": return Color.green
        case "intro": return Color.teal
        case "flow": return Color.purple
        case "discovery": return Color.orange
        case "outro": return Color.indigo
        default: return state.currentTheme.actionTint
        }
    }
}
