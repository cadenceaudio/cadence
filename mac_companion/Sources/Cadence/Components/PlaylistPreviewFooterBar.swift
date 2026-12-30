import SwiftUI

public struct PlaylistPreviewFooterBar: View {
    @ObservedObject var state: AppStateManager
    var onDismiss: () -> Void

    @State private var pushedNoticeText: String? = nil
    @State private var pushErrorText: String? = nil

    public init(state: AppStateManager, onDismiss: @escaping () -> Void) {
        self.state = state
        self.onDismiss = onDismiss
    }

    private var activeDestSummary: String {
        var d: [String] = []
        if state.pushToPlex { d.append("Plex") }
        if state.pushToNavidrome { d.append("Navidrome") }
        if state.jellyfin.pushEnabled { d.append("Jellyfin") }
        if d.isEmpty { d.append(state.mainServer.displayName) }
        return d.joined(separator: " & ")
    }

    private func performSinglePush() {
        pushErrorText = nil
        state.pushPendingPlaylist { success, errMsg in
            if success {
                withAnimation(.easeInOut(duration: 0.2)) {
                    self.pushedNoticeText = "✓ Pushed to \(activeDestSummary)!"
                    self.pushErrorText = nil
                }
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.9) {
                    onDismiss()
                }
            } else {
                withAnimation(.easeInOut(duration: 0.2)) {
                    self.pushErrorText = errMsg.isEmpty ? "Failed to push to \(activeDestSummary)." : errMsg
                }
            }
        }
    }

    private func performBothPush(aLabel: String, bLabel: String) {
        pushErrorText = nil
        state.pushBothPlaylists { success, errMsg in
            if success {
                withAnimation(.easeInOut(duration: 0.2)) {
                    self.pushedNoticeText = "✓ Pushed Both to \(activeDestSummary)!"
                    self.pushErrorText = nil
                }
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.9) {
                    onDismiss()
                }
            } else {
                withAnimation(.easeInOut(duration: 0.2)) {
                    self.pushErrorText = errMsg.isEmpty ? "Failed to push both playlists to \(activeDestSummary)." : errMsg
                }
            }
        }
    }

    public var body: some View {
        HStack(spacing: 10) {
            let isCuratingNow = state.isGenerating || state.isGeneratingDailyPulse
            if !isCuratingNow {
                DestructiveActionButton(
                    title: "Discard",
                    icon: "trash",
                    confirmationTitle: "Discard Staged Playlist?",
                    confirmationMessage: "This will discard the currently staged playlist draft.",
                    confirmButtonTitle: "Discard",
                    style: .bordered,
                    controlSize: .regular,
                    action: {
                        state.clearPendingPlaylist()
                        onDismiss()
                    }
                )
                .keyboardShortcut(.delete, modifiers: .command)
                .fixedSize(horizontal: true, vertical: false)
                .help("Discard this staged playlist and close (⌘⌫)")
            }

            if let err = pushErrorText {
                HStack(spacing: 6) {
                    Image(systemName: "exclamationmark.circle.fill")
                        .foregroundColor(.red)
                    Text(err)
                        .font(.cadenceSystem(size: 11, weight: .medium))
                        .foregroundColor(.red)
                        .lineLimit(1)
                    Button("Retry") {
                        performSinglePush()
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    Button(action: { pushErrorText = nil }) {
                        Image(systemName: "xmark")
                            .font(.cadenceSystem(size: 9))
                    }
                    .buttonStyle(.plain)
                    .foregroundColor(.secondary)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 5)
                .background(Color.red.opacity(0.12))
                .cornerRadius(6)
            }

            Spacer(minLength: 12)

            if isCuratingNow {
                Button(action: {
                    onDismiss()
                }) {
                    HStack(spacing: 5) {
                        Image(systemName: "pip.exit")
                        Text("Hide Window (Continue in Background)")
                            .lineLimit(1)
                    }
                }
                .buttonStyle(.bordered)
                .controlSize(.regular)
                .help("Close this preview window. Continuum will continue curating in the background and notify you when ready.")
            } else {
                Button(action: {
                    state.regeneratePendingPlaylist()
                }) {
                    HStack(spacing: 5) {
                        if state.isGenerating {
                            ProgressView().controlSize(.mini)
                            Text("Curating...")
                                .lineLimit(1)
                        } else {
                            Image(systemName: "arrow.triangle.2.circlepath")
                            Text("Re-roll")
                                .lineLimit(1)
                        }
                    }
                }
                .buttonStyle(.bordered)
                .controlSize(.regular)
                .keyboardShortcut("r", modifiers: .command)
                .fixedSize(horizontal: true, vertical: false)
                .disabled(state.isGenerating)
                .help("Regenerate mix with fresh track selections (⌘R)")

                PlaylistExportMenuButton(
                    state: state,
                    controlSize: .regular,
                    isDisabled: state.isPushing || state.pendingPlaylist == nil || state.isGenerating,
                    defaultTitle: state.pendingPlaylist?.title ?? "Continuum Mix",
                    onExportNotice: { notice in
                        withAnimation(.easeInOut(duration: 0.2)) {
                            self.pushedNoticeText = notice
                            self.pushErrorText = nil
                        }
                    },
                    onDismissAfterSend: onDismiss
                )
            }

            if let p = state.pendingPlaylist, (p.candidateB != nil || (p.alternativeModel != nil && !p.alternativeTracks.isEmpty)) {
                let candA = p.candidateA
                let candB = p.candidateB ?? CandidatePayload(modelId: p.alternativeModel ?? "B", tracks: p.alternativeTracks)
                let aLabel = LLMProvider.label(candA.modelId, unknown: "A")
                let bLabel = LLMProvider.label(candB.modelId, unknown: "B")

                Button(action: {
                    performBothPush(aLabel: aLabel, bLabel: bLabel)
                }) {
                    HStack(spacing: 5) {
                        Image(systemName: "square.2.layers.3d.top.filled")
                        Text(state.isPushing ? "Pushing Both..." : "Push Both")
                            .lineLimit(1)
                    }
                }
                .buttonStyle(.bordered)
                .controlSize(.regular)
                .keyboardShortcut("b", modifiers: .command)
                .fixedSize(horizontal: true, vertical: false)
                .disabled(state.isPushing || state.pendingPlaylist == nil || state.isGenerating || pushedNoticeText != nil)
                .help("Push both \(aLabel) and \(bLabel) playlists to \(activeDestSummary) with distinct suffixes (⌘B)")
            }

            let isReplacing = (state.pendingPlaylist?.replacePlaylistId != nil)
            let pushIcon = isReplacing ? "arrow.triangle.2.circlepath.circle.fill" : "arrow.up.circle.fill"
            let hasDual = (state.pendingPlaylist?.candidateB != nil || (state.pendingPlaylist?.alternativeModel != nil && !(state.pendingPlaylist?.alternativeTracks.isEmpty ?? true)))
            let activeSlot = state.pendingPlaylist?.activeSlot ?? "A"
            let activeModelName: String = {
                guard let p = state.pendingPlaylist else { return "A" }
                let raw = (p.activeSlot == "B" && p.candidateB != nil) ? p.candidateB!.modelId : (p.candidateA.modelId.isEmpty ? p.model : p.candidateA.modelId)
                return LLMProvider.label(raw, empty: "AI DJ")
            }()
            let slotLabel = (activeSlot == "B") ? "Candidate B" : "Candidate A"

            let pushLabel: String = {
                if isReplacing {
                    return hasDual ? "Update with \(activeModelName)" : "Update on \(activeDestSummary)"
                } else {
                    return hasDual ? "Push \(activeModelName)" : "Push to \(activeDestSummary)"
                }
            }()

            if let notice = pushedNoticeText {
                HStack(spacing: 6) {
                    Image(systemName: "checkmark.circle.fill")
                        .foregroundColor(.green)
                    Text(notice)
                        .font(.cadenceSystem(size: 11, weight: .bold))
                        .foregroundColor(.green)
                }
                .padding(.horizontal, 10)
                .padding(.vertical, 5)
                .background(Color.green.opacity(0.16))
                .cornerRadius(6)
                .transition(.scale.combined(with: .opacity))
            } else {
                Button(action: {
                    performSinglePush()
                }) {
                    HStack(spacing: 6) {
                        Image(systemName: pushIcon)
                        Text(state.isPushing ? "Pushing..." : pushLabel)
                            .lineLimit(1)
                    }
                    .padding(.horizontal, 8)
                }
                .buttonStyle(.borderedProminent)
                .tint(isReplacing ? .orange : state.currentTheme.actionTint)
                .controlSize(.regular)
                .keyboardShortcut(.defaultAction)
                .fixedSize(horizontal: true, vertical: false)
                .disabled(state.isPushing || state.pendingPlaylist == nil || state.isGenerating)
                .help(hasDual
                      ? "Push \(slotLabel) (\(activeModelName)) to \(activeDestSummary) (Return or ⌘↩)"
                      : (isReplacing ? "Replaces the previous playlist on \(activeDestSummary) cleanly (Return or ⌘↩)" : "Push playlist to \(activeDestSummary) (Return or ⌘↩)"))
            }
        }
        .padding(.horizontal, 20)
        .padding(.vertical, 12)
        .background(state.currentTheme.canvasSurface)
    }
}
