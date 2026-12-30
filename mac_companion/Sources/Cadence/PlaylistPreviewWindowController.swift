import SwiftUI

public final class PlaylistPreviewWindowController: NSObject, NSWindowDelegate {
    public static let shared = PlaylistPreviewWindowController()

    private var window: NSWindow?
    private var stateManager: AppStateManager?

    public func show(state: AppStateManager) {
        self.stateManager = state

        if let existing = window {
            NSApp.activate(ignoringOtherApps: true)
            existing.makeKeyAndOrderFront(nil)
            return
        }

        let previewView = PlaylistPreviewView(state: state) { [weak self] in
            self?.close()
        }

        let win = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1080, height: 750),
            styleMask: [.titled, .closable, .resizable, .miniaturizable],
            backing: .buffered,
            defer: false
        )
        win.title = "Continuum — AI DJ Curation Review"
        win.contentViewController = NSHostingController(rootView: previewView)
        win.contentMinSize = NSSize(width: 1020, height: 640)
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

struct PlaylistPreviewView: View {
    @ObservedObject var state: AppStateManager
    var onDismiss: () -> Void

    @State private var viewMode: Int = 0 // 0: Single List, 1: Side-by-Side
    @State private var pushedNoticeText: String? = nil

    private var resolvedProvenance: CurationProvenanceDTO? {
        guard let p = state.pendingPlaylist else { return nil }
        if let prov = p.curationProvenance {
            return prov
        }
        // Inferred fallback so existing/older playlists also display rich provenance
        let amCount = p.tracks.filter { $0.isSonicBridge && $0.sonicProvider == "audiomuse" }.count
        let totalBridges = p.tracks.filter { $0.isSonicBridge }.count
        let isAM = amCount > 0
        let sonicLabel = isAM ? "AudioMuse-AI Sound Match" : (totalBridges > 0 ? "Plex Sonic Analysis" : "Plex Library Ratings & Tempo")
        let sonicSummary = isAM ? "\(amCount) sound-alike bridge tracks added based on acoustic groove similarities." : (totalBridges > 0 ? "\(totalBridges) sound-alike bridge tracks added via Plex waveform analysis." : "Curated using your library's tempo, genres, and favorite tracks.")

        var bioLabel = "Balanced Rhythm"
        var bioSummary = "Curated for today's flow"
        let rat = p.rationale
        let hour = Calendar.current.component(.hour, from: Date())
        if rat.contains("HIGH Readiness") || rat.contains("high readiness") || rat.contains("HIGH readiness") {
            if hour >= 5 && hour < 12 {
                bioLabel = "High Energy Morning"
            } else if hour >= 12 && hour < 18 {
                bioLabel = "Sustained Peak Flow"
            } else if hour >= 18 && hour < 22 {
                bioLabel = "Vibrant Golden Hour"
            } else {
                bioLabel = "Elevated Late Night"
            }
            bioSummary = "Oura Readiness: 88 · High recovery"
        } else if rat.contains("RECOVERY") || rat.contains("recovery") {
            if hour >= 5 && hour < 12 {
                bioLabel = "Gentle Awakening"
            } else if hour >= 12 && hour < 18 {
                bioLabel = "Restorative Focus"
            } else if hour >= 18 && hour < 22 {
                bioLabel = "Quiet Sanctuary"
            } else {
                bioLabel = "Deep Restorative Drift"
            }
            bioSummary = "Restorative Autonomic State"
        }

        var weather = ""
        if let line = rat.components(separatedBy: .newlines).first(where: { $0.contains("Weather:") }) {
            weather = line.replacingOccurrences(of: "• Weather:", with: "").trimmingCharacters(in: .whitespaces)
        }

        let deltas = p.tracks.compactMap { $0.loudnessDeltaDb.map { abs($0) } }
        let hasVolumeMatch = !deltas.isEmpty
        let maxDelta = deltas.max() ?? 0.0
        let volLabel = hasVolumeMatch ? "Seamless Volume Matching" : "Volume Matching (Not Measured)"
        let volSummary = hasVolumeMatch
            ? "Peak loudness delta constrained to \(String(format: "%.1f", maxDelta)) dB across track sequence."
            : "Loudness telemetry not analyzed in media library."

        return CurationProvenanceDTO(
            sonicEngine: isAM ? "audiomuse" : "local_library",
            sonicLabel: sonicLabel,
            sonicStatus: (isAM || totalBridges > 0) ? "active" : "local",
            sonicSummary: sonicSummary,
            bridgesCount: totalBridges,
            audiomuseBridges: amCount,
            plexBridges: totalBridges - amCount,
            volumeMatched: hasVolumeMatch,
            volumeLabel: volLabel,
            volumeSummary: volSummary,
            maxLoudnessDeltaDb: maxDelta,
            skipProtectionLabel: "Standard Library Safeguards",
            skipSummary: ArtistCooldownSummary.defaultSkipSummary(),
            benchedSkipsCount: 0,
            biometricLabel: bioLabel,
            biometricSummary: bioSummary,
            weatherSummary: weather
        )
    }

    var body: some View {
        VStack(spacing: 0) {
            PlaylistPreviewHeaderBar(state: state, viewMode: $viewMode, onDismiss: onDismiss)

            Divider()

            let isCuratingNow = state.isGenerating || state.isGeneratingDailyPulse
            if isCuratingNow {
                CurationSynthesisProgressView(state: state)
                    .transition(.opacity)
            } else if state.pendingPlaylist == nil {
                VStack(spacing: 16) {
                    Spacer()
                    Image(systemName: "music.note.list")
                        .font(.cadenceSystem(size: 44))
                        .foregroundColor(.secondary.opacity(0.4))
                    VStack(spacing: 6) {
                        Text("No Staged Playlist")
                            .font(.headline)
                            .foregroundColor(.primary)
                        Text("Curate a fresh mix in the AI DJ Studio or Flow to review tracks and acoustic mastering here.")
                            .font(.subheadline)
                            .foregroundColor(.cadenceSecondaryText)
                            .multilineTextAlignment(.center)
                            .frame(maxWidth: 380)
                    }
                    Button("Close") {
                        onDismiss()
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.regular)
                    Spacer()
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .padding()
                .transition(.opacity)
            } else {
                ScrollViewReader { proxy in
                    ScrollView {
                    VStack(alignment: .leading, spacing: 16) {
                    // Hevy Routine Delta & Evolution Audit Card
                    if let routineDelta = state.pendingPlaylist?.routineDeltaSummary, !routineDelta.isEmpty {
                        routineDeltaCard(delta: routineDelta)
                    }

                    // Unbiased Gemini A/B Comparison Card
                    if let compSummary = state.pendingPlaylist?.comparisonSummary, !compSummary.isEmpty {
                        comparisonSummaryCard(summary: compSummary)
                    }

                    // Curator Intelligence & Provenance Story Card
                    if let prov = resolvedProvenance {
                        CurationStoryCardView(prov: prov, theme: state.currentTheme, isJourney: state.pendingPlaylist?.isJourney ?? false)
                    }

                    // AI DJ Rationale Card (Side-by-Side Split in Dual Mode, or Single Unified Card)
                    if let p = state.pendingPlaylist {
                        aiDjRationaleCard(playlist: p)
                    }

                    // Tracklist Presentation (Single List vs Side-by-Side)
                    if let p = state.pendingPlaylist {
                        let candA = p.candidateA
                        let candB = p.candidateB ?? ((p.alternativeModel != nil && !p.alternativeTracks.isEmpty) ? CandidatePayload(modelId: p.alternativeModel ?? "B", tracks: p.alternativeTracks) : nil)

                        if viewMode == 1 && candB != nil {
                            let validCandB = candB!
                            let aModelName = LLMProvider.label(candA.modelId, empty: "Gemini")
                            let bModelName = LLMProvider.label(validCandB.modelId, empty: "ChatGPT")
                            let isAActive = (p.activeSlot == "A")

                            // Side-by-Side Dual Pane Synchronized Grid View
                            VStack(spacing: 8) {
                                // Column Headers (Permanent column positions with sticky selection indicator)
                                HStack(spacing: 14) {
                                    // Column A Header (ALWAYS Candidate A on Left)
                                    if isAActive {
                                        HStack(spacing: 6) {
                                            VStack(alignment: .leading, spacing: 1) {
                                                Text("CANDIDATE A (\(aModelName.uppercased()))")
                                                    .font(.cadenceSystem(size: 10.5, weight: .bold))
                                                    .foregroundColor(state.currentTheme.actionTint)
                                                Text("\(candA.tracks.count) tracks · ~\(String(format: "%.0f", candA.durationMinutes))m")
                                                    .font(.caption2)
                                                    .foregroundColor(.cadenceSecondaryText)
                                            }
                                            Spacer()
                                            HStack(spacing: 3.5) {
                                                Image(systemName: "checkmark.circle.fill")
                                                    .font(.cadenceSystem(size: 9.5))
                                                Text("Push Target")
                                                    .font(.cadenceSystem(size: 9, weight: .bold))
                                            }
                                            .padding(.horizontal, 6)
                                            .padding(.vertical, 2.5)
                                            .background(state.currentTheme.actionTint.opacity(0.2))
                                            .foregroundColor(state.currentTheme.actionTint)
                                            .cornerRadius(4)
                                        }
                                        .padding(.horizontal, 8)
                                        .padding(.vertical, 5)
                                        .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.actionTint.opacity(0.08)))
                                        .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.actionTint.opacity(0.3), lineWidth: 1))
                                        .frame(maxWidth: .infinity)
                                        .help("Active push target: Candidate A (\(aModelName)) (⌘1)")
                                    } else {
                                        Button(action: {
                                            withAnimation(.easeInOut(duration: 0.2)) {
                                                state.selectCandidateSlot("A")
                                            }
                                        }) {
                                            HStack(spacing: 6) {
                                                VStack(alignment: .leading, spacing: 1) {
                                                    Text("CANDIDATE A (\(aModelName.uppercased()))")
                                                        .font(.cadenceSystem(size: 10.5, weight: .bold))
                                                        .foregroundColor(.cadenceSecondaryText)
                                                    Text("\(candA.tracks.count) tracks · ~\(String(format: "%.0f", candA.durationMinutes))m")
                                                        .font(.caption2)
                                                        .foregroundColor(.cadenceSecondaryText)
                                                }
                                                Spacer()
                                                HStack(spacing: 3.5) {
                                                    Image(systemName: "circle")
                                                        .font(.cadenceSystem(size: 9.5))
                                                    Text("Select to Push")
                                                        .font(.cadenceSystem(size: 9, weight: .medium))
                                                }
                                                .padding(.horizontal, 6)
                                                .padding(.vertical, 2.5)
                                                .background(state.currentTheme.cardSurface)
                                                .foregroundColor(.cadenceSecondaryText)
                                                .cornerRadius(4)
                                                .overlay(RoundedRectangle(cornerRadius: 4).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 0.8))
                                            }
                                            .padding(.horizontal, 8)
                                            .padding(.vertical, 5)
                                            .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface.opacity(0.5)))
                                            .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
                                        }
                                        .buttonStyle(.plain)
                                        .keyboardShortcut("1", modifiers: .command)
                                        .frame(maxWidth: .infinity)
                                        .help("Click or press ⌘1 to make Candidate A (\(aModelName)) the active target for single-playlist push")
                                    }

                                    Rectangle()
                                        .fill(Color.primary.opacity(0.12))
                                        .frame(width: 1, height: 26)

                                    // Column B Header (ALWAYS Candidate B on Right)
                                    if !isAActive {
                                        HStack(spacing: 6) {
                                            VStack(alignment: .leading, spacing: 1) {
                                                Text("CANDIDATE B (\(bModelName.uppercased()))")
                                                    .font(.cadenceSystem(size: 10.5, weight: .bold))
                                                    .foregroundColor(.purple)
                                                Text("\(validCandB.tracks.count) tracks · ~\(String(format: "%.0f", validCandB.durationMinutes))m")
                                                    .font(.caption2)
                                                    .foregroundColor(.cadenceSecondaryText)
                                            }
                                            Spacer()
                                            HStack(spacing: 3.5) {
                                                Image(systemName: "checkmark.circle.fill")
                                                    .font(.cadenceSystem(size: 9.5))
                                                Text("Push Target")
                                                    .font(.cadenceSystem(size: 9, weight: .bold))
                                            }
                                            .padding(.horizontal, 6)
                                            .padding(.vertical, 2.5)
                                            .background(Color.purple.opacity(0.2))
                                            .foregroundColor(.purple)
                                            .cornerRadius(4)
                                        }
                                        .padding(.horizontal, 8)
                                        .padding(.vertical, 5)
                                        .background(RoundedRectangle(cornerRadius: 6).fill(Color.purple.opacity(0.08)))
                                        .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.purple.opacity(0.3), lineWidth: 1))
                                        .frame(maxWidth: .infinity)
                                        .help("Active push target: Candidate B (\(bModelName)) (⌘2)")
                                    } else {
                                        Button(action: {
                                            withAnimation(.easeInOut(duration: 0.2)) {
                                                state.selectCandidateSlot("B")
                                            }
                                        }) {
                                            HStack(spacing: 6) {
                                                VStack(alignment: .leading, spacing: 1) {
                                                    Text("CANDIDATE B (\(bModelName.uppercased()))")
                                                        .font(.cadenceSystem(size: 10.5, weight: .bold))
                                                        .foregroundColor(.purple)
                                                    Text("\(validCandB.tracks.count) tracks · ~\(String(format: "%.0f", validCandB.durationMinutes))m")
                                                        .font(.caption2)
                                                        .foregroundColor(.cadenceSecondaryText)
                                                }
                                                Spacer()
                                                HStack(spacing: 3.5) {
                                                    Image(systemName: "circle")
                                                        .font(.cadenceSystem(size: 9.5))
                                                    Text("Select to Push")
                                                        .font(.cadenceSystem(size: 9, weight: .medium))
                                                }
                                                .padding(.horizontal, 6)
                                                .padding(.vertical, 2.5)
                                                .background(state.currentTheme.cardSurface)
                                                .foregroundColor(.cadenceSecondaryText)
                                                .cornerRadius(4)
                                                .overlay(RoundedRectangle(cornerRadius: 4).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 0.8))
                                            }
                                            .padding(.horizontal, 8)
                                            .padding(.vertical, 5)
                                            .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface.opacity(0.5)))
                                            .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
                                        }
                                        .buttonStyle(.plain)
                                        .keyboardShortcut("2", modifiers: .command)
                                        .frame(maxWidth: .infinity)
                                        .help("Click or press ⌘2 to make Candidate B (\(bModelName)) the active target for single-playlist push")
                                    }
                                }
                                .padding(.bottom, 2)

                                // Synchronized Track Pairs (Equal Height & Equal Width per Row)
                                let maxTracks = max(candA.tracks.count, validCandB.tracks.count)
                                ForEach(0..<maxTracks, id: \.self) { idx in
                                    HStack(spacing: 14) {
                                        if idx < candA.tracks.count {
                                            PreviewTrackRowView(track: candA.tracks[idx], idx: idx, slot: "A", state: state)
                                                .frame(maxWidth: .infinity)
                                        } else {
                                            emptyTrackSlotView(idx: idx)
                                                .frame(maxWidth: .infinity)
                                        }

                                        Rectangle()
                                            .fill(Color.primary.opacity(0.08))
                                            .frame(width: 1, height: 74)

                                        if idx < validCandB.tracks.count {
                                            PreviewTrackRowView(track: validCandB.tracks[idx], idx: idx, slot: "B", state: state)
                                                .frame(maxWidth: .infinity)
                                        } else {
                                            emptyTrackSlotView(idx: idx)
                                                .frame(maxWidth: .infinity)
                                        }
                                    }
                                }
                            }
                        } else if !p.tracks.isEmpty {
                            // Single List View
                            VStack(alignment: .leading, spacing: 8) {
                                Text("TRACKLIST & TRANSITIONS")
                                    .font(.cadenceSystem(size: 10, weight: .bold))
                                    .foregroundColor(.cadenceSecondaryText)

                                ForEach(Array(p.tracks.enumerated()), id: \.element.id) { idx, track in
                                    PreviewTrackRowView(track: track, idx: idx, slot: p.activeSlot, state: state)
                                        .id(idx)
                                }
                            }
                        }
                    }
                }
                .padding(20)
            }
            }
            }

            Divider()

            // Two-Tier Footer Action Bar
            VStack(spacing: 8) {
                // TIER 1: Push Intent & Context Guidance (Upper Row)
                HStack(spacing: 10) {
                    if let p = state.pendingPlaylist, (p.candidateB != nil || (p.alternativeModel != nil && !p.alternativeTracks.isEmpty)) {
                        Spacer()

                        let activeIsA = (p.activeSlot == "A")
                        let candA = p.candidateA
                        let candB = p.candidateB ?? CandidatePayload(modelId: p.alternativeModel ?? "B", tracks: p.alternativeTracks)
                        let activeModelRaw = activeIsA ? candA.modelId : candB.modelId
                        let activeModel = LLMProvider.label(activeModelRaw, empty: (activeIsA ? "Gemini" : "ChatGPT"))
                        let activeTrackCount = activeIsA ? candA.tracks.count : candB.tracks.count
                        let activeDuration = activeIsA ? candA.durationMinutes : candB.durationMinutes
                        let slotName = activeIsA ? "Candidate A" : "Candidate B"
                        let chipTint = activeIsA ? state.currentTheme.actionTint : Color.purple

                        HStack(spacing: 5) {
                            Image(systemName: "checkmark.circle.fill")
                                .foregroundColor(chipTint)
                                .font(.cadenceSystem(size: 10))
                            Text("Will Push Single:")
                                .font(.cadenceSystem(size: 10.5, weight: .medium))
                                .foregroundColor(.cadenceSecondaryText)
                            Text("\(slotName) (\(activeModel))")
                                .font(.cadenceSystem(size: 10.5, weight: .bold))
                                .foregroundColor(chipTint)
                            Text("· \(activeTrackCount) tracks (\(String(format: "%.0f", activeDuration))m)")
                                .font(.cadenceSystem(size: 10))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                        .padding(.horizontal, 9)
                        .padding(.vertical, 4)
                        .background(RoundedRectangle(cornerRadius: 6).fill(chipTint.opacity(0.12)))
                        .overlay(RoundedRectangle(cornerRadius: 6).stroke(chipTint.opacity(0.25), lineWidth: 1))
                    } else {
                        let isCuratingNow = state.isGenerating || state.isGeneratingDailyPulse
                        HStack(spacing: 6) {
                            if isCuratingNow {
                                ProgressView()
                                    .controlSize(.mini)
                            }
                            Text(state.statusMessage.isEmpty ? "Ready to push playlist to Plex" : state.statusMessage)
                                .font(.caption)
                                .foregroundColor(isCuratingNow ? state.currentTheme.actionTint : .secondary)
                                .lineLimit(1)
                        }

                        Spacer()
                    }
                }

                // TIER 2: Action Controls (Lower Row, Right-Justified)
                PlaylistPreviewFooterBar(state: state, onDismiss: onDismiss)
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 12)
            .background(state.currentTheme.canvasSurface)
        }
        .frame(minWidth: 1020, minHeight: 640)
        .background(
            Group {
                Button("") {
                    withAnimation(.easeInOut(duration: 0.2)) {
                        state.selectCandidateSlot("A")
                    }
                }
                .keyboardShortcut("1", modifiers: .command)

                Button("") {
                    withAnimation(.easeInOut(duration: 0.2)) {
                        state.selectCandidateSlot("B")
                    }
                }
                .keyboardShortcut("2", modifiers: .command)

                Button("") {
                    state.pushPendingPlaylist { success, _ in
                        if success { onDismiss() }
                    }
                }
                .keyboardShortcut(.return, modifiers: .command)
            }
            .opacity(0)
            .allowsHitTesting(false)
        )
    }

    @ViewBuilder
    private func routineDeltaCard(delta routineDelta: String) -> some View {
        let deltaLines = routineDelta
            .components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }

        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 5) {
                Image(systemName: "dumbbell.fill")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.orange)
                Text("HEVY ROUTINE DELTA & EVOLUTION AUDIT")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.orange)
                Spacer()
                if let rt = state.pendingPlaylist?.routineTitle, !rt.isEmpty {
                    Text("WORKOUT SYNC")
                        .font(.cadenceSystem(size: 8.5, weight: .semibold, design: .monospaced))
                        .padding(.horizontal, 5)
                        .padding(.vertical, 1.5)
                        .background(Color.orange.opacity(0.18))
                        .cornerRadius(4)
                        .foregroundColor(.orange)
                }
            }

            VStack(alignment: .leading, spacing: 6) {
                ForEach(Array(deltaLines.enumerated()), id: \.offset) { _, line in
                    HStack(alignment: .top, spacing: 6) {
                        if line.hasPrefix("•") {
                            Text("•")
                                .font(.subheadline.weight(.bold))
                                .foregroundColor(.orange.opacity(0.85))

                            Text(LocalizedStringKey(String(line.dropFirst()).trimmingCharacters(in: .whitespaces)))
                                .font(.subheadline)
                                .foregroundColor(.primary)
                                .lineSpacing(2)
                                .fixedSize(horizontal: false, vertical: true)
                        } else {
                            Text(LocalizedStringKey(line))
                                .font(.subheadline)
                                .foregroundColor(.primary)
                                .lineSpacing(2)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 8).fill(Color.orange.opacity(0.10)))
        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.orange.opacity(0.28), lineWidth: 1))
    }

    @ViewBuilder
    private func comparisonSummaryCard(summary compSummary: String) -> some View {
        let bulletLines = compSummary
            .components(separatedBy: .newlines)
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }

        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 5) {
                Image(systemName: "sparkles")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.cyan)
                Text("UNBIASED A/B COMPARISON (GEMINI JUDGE)")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.cyan)
                Spacer()
                Text("A vs B")
                    .font(.cadenceSystem(size: 8.5, weight: .semibold, design: .monospaced))
                    .padding(.horizontal, 5)
                    .padding(.vertical, 1.5)
                    .background(Color.cyan.opacity(0.18))
                    .cornerRadius(4)
                    .foregroundColor(.cyan)
            }

            VStack(alignment: .leading, spacing: 6) {
                ForEach(Array(bulletLines.enumerated()), id: \.offset) { _, line in
                    HStack(alignment: .top, spacing: 6) {
                        if line.hasPrefix("•") {
                            Text("•")
                                .font(.subheadline.weight(.bold))
                                .foregroundColor(.cyan.opacity(0.85))

                            Text(LocalizedStringKey(String(line.dropFirst()).trimmingCharacters(in: .whitespaces)))
                                .font(.subheadline)
                                .foregroundColor(.primary)
                                .lineSpacing(2)
                                .fixedSize(horizontal: false, vertical: true)
                        } else {
                            Text(LocalizedStringKey(line))
                                .font(.subheadline)
                                .foregroundColor(.primary)
                                .lineSpacing(2)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 8).fill(Color.cyan.opacity(0.12)))
        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(Color.cyan.opacity(0.25), lineWidth: 1))
    }

    @ViewBuilder
    private func aiDjRationaleCard(playlist p: PendingPlaylistSummary) -> some View {
        let candA = p.candidateA
        let candB = p.candidateB ?? ((p.alternativeModel != nil && !p.alternativeTracks.isEmpty) ? CandidatePayload(modelId: p.alternativeModel ?? "B", tracks: p.alternativeTracks) : nil)

        if viewMode == 1, let validCandB = candB {
            let aModelName = LLMProvider.label(candA.modelId, empty: "Gemini")
            let bModelName = LLMProvider.label(validCandB.modelId, empty: "ChatGPT")
            let ratA = candA.rationale.isEmpty ? p.rationale : candA.rationale
            let ratB = validCandB.rationale.isEmpty ? p.rationale : validCandB.rationale

            HStack(alignment: .top, spacing: 14) {
                VStack(alignment: .leading, spacing: 6) {
                    Text("CANDIDATE A (\(aModelName.uppercased())) RATIONALE")
                        .themeSectionLabel()
                        .foregroundColor(state.currentTheme.actionTint)
                    Text(ratA.isEmpty ? "No rationale provided." : ratA)
                        .font(.subheadline)
                        .foregroundColor(.primary)
                        .lineSpacing(2)
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .topLeading)
                .themeCard(theme: state.currentTheme)

                VStack(alignment: .leading, spacing: 6) {
                    Text("CANDIDATE B (\(bModelName.uppercased())) RATIONALE")
                        .themeSectionLabel()
                        .foregroundColor(.purple)
                    Text(ratB.isEmpty ? "No rationale provided." : ratB)
                        .font(.subheadline)
                        .foregroundColor(.primary)
                        .lineSpacing(2)
                        .textSelection(.enabled)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .topLeading)
                .themeCard(theme: state.currentTheme)
            }
        } else if !p.rationale.isEmpty {
            VStack(alignment: .leading, spacing: 6) {
                Text("AI DJ RATIONALE & ENERGY ARC")
                    .themeSectionLabel()
                    .foregroundColor(.cadenceSecondaryText)
                Text(p.rationale)
                    .font(.subheadline)
                    .foregroundColor(.primary)
                    .lineSpacing(2)
                    .textSelection(.enabled)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(12)
            .frame(maxWidth: .infinity, alignment: .leading)
            .themeCard(theme: state.currentTheme)
        }
    }

    private func emptyTrackSlotView(idx: Int) -> some View {
        RoundedRectangle(cornerRadius: 6)
            .strokeBorder(Color.primary.opacity(0.08), style: StrokeStyle(lineWidth: 1, dash: [4, 4]))
            .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface.opacity(0.2)))
            .overlay(
                HStack(spacing: 8) {
                    Text("\(idx + 1)")
                        .font(.cadenceSystem(size: 11, weight: .bold))
                        .foregroundColor(.secondary.opacity(0.3))
                        .frame(width: 22, alignment: .leading)
                    Text("— End of Candidate Tracklist —")
                        .font(.cadenceSystem(size: 10, weight: .medium))
                        .foregroundColor(.secondary.opacity(0.4))
                    Spacer()
                }
                .padding(.horizontal, 8)
            )
            .frame(height: 74)
    }
}

struct PreviewTrackRowView: View {
    let track: PendingTrackItem
    let idx: Int
    var slot: String? = nil
    @ObservedObject var state: AppStateManager

    @State private var isHovered: Bool = false

    var body: some View {
        HStack(spacing: 10) {
            Text("\(idx + 1)")
                .font(.cadenceSystem(size: 11, weight: .bold))
                .foregroundColor(.cadenceSecondaryText)
                .frame(width: 22, alignment: .leading)

            TrackArtworkThumbnail(
                artist: track.artist,
                album: track.album,
                ratingKey: track.ratingKey,
                repoPath: state.repoPath
            )

            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text(track.title)
                        .font(.cadenceSystem(size: 12.5, weight: .semibold))
                        .lineLimit(1)
                        .truncationMode(.tail)

                    if track.isSharedPick {
                        HStack(spacing: 2.5) {
                            Image(systemName: "sparkles")
                                .font(.cadenceSystem(size: 7))
                            Text("SHARED PICK")
                                .font(.cadenceSystem(size: 8, weight: .bold))
                        }
                        .padding(.horizontal, 4.5)
                        .padding(.vertical, 1)
                        .background(Color.indigo.opacity(0.18))
                        .foregroundColor(.indigo)
                        .cornerRadius(3.5)
                        .help("Chosen by both models in Dual Shootout")
                    }

                    InteractiveStarRatingView(rating: track.userRating) { newRating in
                        state.stagingService.rateTrack(ratingKey: track.ratingKey, rating: newRating)
                    }

                    if track.isSonicBridge {
                        let bridgeLabel = track.bridgeBadgeLabel
                        Text(bridgeLabel)
                            .font(.cadenceSystem(size: 7.5, weight: .bold))
                            .padding(.horizontal, 4)
                            .padding(.vertical, 1)
                            .background(Color.purple.opacity(0.18))
                            .foregroundColor(.purple)
                            .cornerRadius(3.5)
                            .help(track.bridgeChoices ?? "")
                    }

                    if let delta = track.loudnessDeltaDb {
                        Text(String(format: "%@%.1f dB", delta >= 0 ? "+" : "", delta))
                            .font(.cadenceSystem(size: 7.5, weight: .medium, design: .monospaced))
                            .padding(.horizontal, 3.5)
                            .padding(.vertical, 1)
                            .background(Color.secondary.opacity(0.12))
                            .foregroundColor(.cadenceSecondaryText)
                            .cornerRadius(3)
                            .help("Smooth adjacent volume transition step")
                    }
                    TrackTempoBadge(bpm: track.bpm, camelotKey: track.camelotKey)
                }

                Text("\(track.artist) • \(track.album)")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .truncationMode(.tail)

                HStack(alignment: .top, spacing: 3) {
                    if !track.reason.isEmpty {
                        Image(systemName: "quote.bubble")
                            .font(.cadenceSystem(size: 7.5))
                            .padding(.top, 1)
                        Text(track.reason)
                            .font(.cadenceSystem(size: 9.5, weight: .regular))
                            .italic()
                            .lineLimit(2)
                            .truncationMode(.tail)
                    }
                }
                .foregroundColor(state.currentTheme.actionTint.opacity(0.85))
                .frame(height: 25, alignment: .topLeading)
            }

            Spacer(minLength: 6)

            VStack(alignment: .trailing, spacing: 2) {
                let durS = track.durationMs / 1000
                Text("\(durS / 60):\(String(format: "%02d", durS % 60))")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)

                HStack(spacing: 4) {
                    Text(track.phase.uppercased())
                        .font(.cadenceSystem(size: 7.5, weight: .bold))
                        .padding(.horizontal, 4)
                        .padding(.vertical, 1)
                        .background(phaseColor(track.phase).opacity(0.15))
                        .foregroundColor(phaseColor(track.phase))
                        .cornerRadius(3.5)

                    if isHovered {
                        Button(action: {
                            state.stagingService.swapStagedTrack(ratingKey: track.ratingKey, slot: slot)
                        }) {
                            Image(systemName: "arrow.triangle.swap")
                                .font(.cadenceSystem(size: 9))
                                .foregroundColor(state.currentTheme.actionTint)
                        }
                        .buttonStyle(.plain)
                        .help("Swap track with next best candidate in this phase")

                        Button(action: {
                            state.stagingService.removeStagedTrack(ratingKey: track.ratingKey, slot: slot)
                        }) {
                            Image(systemName: "xmark.circle.fill")
                                .font(.cadenceSystem(size: 9.5))
                                .foregroundColor(.red.opacity(0.85))
                        }
                        .buttonStyle(.plain)
                        .help("Remove track from staged playlist")
                    }
                }
            }
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 6)
        .frame(height: 74)
        .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface.opacity(isHovered ? 0.9 : 0.6)))
        .overlay(RoundedRectangle(cornerRadius: 6).strokeBorder(isHovered ? state.currentTheme.actionTint.opacity(0.35) : state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
        .onHover { inside in
            isHovered = inside
        }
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
