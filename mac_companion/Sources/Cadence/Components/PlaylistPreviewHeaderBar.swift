import SwiftUI

struct PlaylistPreviewHeaderBar: View {
    @ObservedObject var state: AppStateManager
    @Binding var viewMode: Int
    var onDismiss: () -> Void

    private var isCuratingNow: Bool { state.isGenerating || state.isGeneratingDailyPulse }

    private var resolvedTarget: Int {
        state.isGeneratingDailyPulse
            ? state.dailyPulseDuration
            : (state.pendingPlaylist?.targetDurationMinutes ?? state.dailyPulseDuration)
    }

    private var headerTitle: String {
        let singleProv = state.aiProvider.isEmpty ? "AI" : state.aiProvider.capitalized
        if isCuratingNow {
            if state.isGeneratingDailyPulse { return "Flow Synthesis" }
            return state.activeCurationIsDual ? "Dual Shootout Synthesis" : "\(singleProv) Curation & Synthesis"
        }
        return state.pendingPlaylist?.title ?? "AI Playlist Preview"
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            // Row 1: Identity + Done
            HStack(spacing: 8) {
                Image(systemName: "music.note.list")
                    .foregroundColor(state.currentTheme.actionTint)
                    .font(.title3)

                Text(headerTitle)
                    .font(.headline)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .help(headerTitle)

                Spacer(minLength: 12)

                Button("Done") {
                    onDismiss()
                }
                .keyboardShortcut(.cancelAction)
                .fixedSize(horizontal: true, vertical: false)
            }

            // Row 2: Metadata + Shootout/Bridge Controls
            HStack(spacing: 10) {
                metadataStrip

                Spacer(minLength: 8)

                if let pl = state.pendingPlaylist, !pl.isJourney {
                    StagedBridgesToggle(state: state)
                }

                if let p = state.pendingPlaylist,
                   (p.candidateB != nil || (p.alternativeModel != nil && !p.alternativeTracks.isEmpty)) {
                    Picker("", selection: $viewMode) {
                        Text("Single List").tag(0)
                        Text("Side-by-Side").tag(1)
                    }
                    .pickerStyle(.segmented)
                    .fixedSize()

                    if viewMode == 0 {
                        candidateSwitcher(playlist: p)
                    }
                }
            }
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 12)
        .artTintedSurface(
            artist: state.pendingPlaylist?.tracks.first?.artist,
            album: state.pendingPlaylist?.tracks.first?.album,
            ratingKey: state.pendingPlaylist?.tracks.first?.ratingKey,
            state: state,
            baseColor: state.currentTheme.canvasSurface
        )
    }

    @ViewBuilder
    private var metadataStrip: some View {
        HStack(spacing: 6) {
            if isCuratingNow {
                let modeText = state.isGeneratingDailyPulse ? state.dailyPulseCurationMode.displayName : state.curationMode.displayName
                let shootoutPrefix = state.activeCurationIsDual ? "Dual Shootout · " : ""
                Text("Synthesizing · \(shootoutPrefix)Target: \(state.formatDurationLabel(resolvedTarget)) (\(modeText))")
                    .font(.caption)
                    .foregroundColor(state.currentTheme.actionTint)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            } else if let p = state.pendingPlaylist {
                Text("\(p.trackCount) tracks · ~\(String(format: "%.0f", p.durationMinutes))m (Target: \(state.formatDurationLabel(resolvedTarget)))")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            } else {
                Text("No staged tracks ready for review")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }

            if let m = state.pendingPlaylist?.model, !m.isEmpty {
                Text("•")
                    .font(.caption2)
                    .foregroundColor(.secondary.opacity(0.6))
                Text(m)
                    .font(.cadenceSystem(size: 9.5, weight: .semibold))
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(state.currentTheme.actionTint.opacity(0.12))
                    .foregroundColor(state.currentTheme.actionTint)
                    .cornerRadius(4)
                    .help("Curator model: \(m)")
            }
        }
    }

    @ViewBuilder
    private func candidateSwitcher(playlist p: PendingPlaylistSummary) -> some View {
        let candA = p.candidateA
        let candB = p.candidateB ?? CandidatePayload(modelId: p.alternativeModel ?? "B", tracks: p.alternativeTracks)
        let aLabel = LLMProvider.label(candA.modelId, empty: "Gemini")
        let bLabel = LLMProvider.label(candB.modelId, empty: "ChatGPT")
        let isAActive = (p.activeSlot == "A")

        HStack(spacing: 0) {
            Button(action: {
                withAnimation(.easeInOut(duration: 0.2)) {
                    state.selectCandidateSlot("A")
                }
            }) {
                HStack(spacing: 4) {
                    if isAActive {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.cadenceSystem(size: 9))
                    }
                    Text("A: \(aLabel)")
                        .font(.cadenceSystem(size: 10, weight: isAActive ? .bold : .medium))
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(isAActive ? state.currentTheme.actionTint.opacity(0.2) : state.currentTheme.cardSurface)
                .foregroundColor(isAActive ? state.currentTheme.actionTint : .secondary)
            }
            .buttonStyle(.plain)
            .help("Inspect and target Candidate A (\(candA.modelId.isEmpty ? aLabel : candA.modelId))")

            Button(action: {
                withAnimation(.easeInOut(duration: 0.2)) {
                    state.selectCandidateSlot("B")
                }
            }) {
                HStack(spacing: 4) {
                    if !isAActive {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.cadenceSystem(size: 9))
                    }
                    Text("B: \(bLabel)")
                        .font(.cadenceSystem(size: 10, weight: !isAActive ? .bold : .medium))
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(!isAActive ? Color.purple.opacity(0.2) : state.currentTheme.cardSurface)
                .foregroundColor(!isAActive ? .purple : .secondary)
            }
            .buttonStyle(.plain)
            .help("Inspect and target Candidate B (\(candB.modelId.isEmpty ? bLabel : candB.modelId))")
        }
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.secondary.opacity(0.3), lineWidth: 1))
        .cornerRadius(6)
    }
}
