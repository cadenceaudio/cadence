import AppKit
import SwiftUI

/// Unified export and Apple Music / Playlisty hand-off button.
/// When Playlisty integration is disabled, renders a standard "Export .m3u" button.
/// When Playlisty integration is enabled, renders a unified menu button with Playlisty hand-off
/// and multi-format export options.
public struct PlaylistExportMenuButton: View {
    @ObservedObject var state: AppStateManager
    let controlSize: ControlSize
    let isDisabled: Bool
    let defaultTitle: String
    let archiveId: String? // nil for staged playlist
    let onExportNotice: (String) -> Void
    let onDismissAfterSend: (() -> Void)?

    @State private var isSending = false
    @State private var failure: AppleMusicSendResult? = nil
    @State private var showFailure = false

    public init(
        state: AppStateManager,
        controlSize: ControlSize = .regular,
        isDisabled: Bool = false,
        defaultTitle: String,
        archiveId: String? = nil,
        onExportNotice: @escaping (String) -> Void,
        onDismissAfterSend: (() -> Void)? = nil
    ) {
        self.state = state
        self.controlSize = controlSize
        self.isDisabled = isDisabled
        self.defaultTitle = defaultTitle
        self.archiveId = archiveId
        self.onExportNotice = onExportNotice
        self.onDismissAfterSend = onDismissAfterSend
    }

    public var body: some View {
        if !state.enablePlaylisty {
            standardM3UButton
        } else {
            playlistyMenuButton
        }
    }

    // MARK: - Standard Export .m3u Button (when Playlisty is disabled)

    private var standardM3UButton: some View {
        Button(action: performExportM3U) {
            HStack(spacing: 5) {
                Image(systemName: "arrow.down.doc")
                Text("Export .m3u")
            }
        }
        .buttonStyle(.bordered)
        .controlSize(controlSize)
        .fixedSize(horizontal: true, vertical: false)
        .disabled(isDisabled)
        .help("Export an Extended M3U8 track list (⌘E)")
    }

    // MARK: - Playlisty Split / Menu Button (when Playlisty is enabled)

    private var playlistyMenuButton: some View {
        Menu {
            Button(action: performPrimarySend) {
                Label("Send to Playlisty", systemImage: "music.note.list")
            }
            Divider()
            Button(action: performSaveToICloud) {
                Label("Save to iCloud Playlists Inbox", systemImage: "arrow.triangle.2.circlepath.icloud")
            }
            Button(action: performExportPlif) {
                Label("Export .plif File (Playlisty)…", systemImage: "doc.badge.arrow.up")
            }
            Button(action: performExportM3U) {
                Label("Export .m3u8 File (Standard)…", systemImage: "arrow.down.doc")
            }
        } label: {
            HStack(spacing: 5) {
                if isSending {
                    ProgressView().controlSize(.mini)
                    Text("Sending...")
                } else {
                    Image(systemName: "music.note.list")
                    Text("Send to Playlisty")
                }
            }
        }
        .buttonStyle(.bordered)
        .controlSize(controlSize)
        .fixedSize(horizontal: true, vertical: false)
        .disabled(isDisabled || isSending)
        .help("Send playlist to Apple Music via Playlisty, save to shared iCloud folder, or export files")
        .alert(
            failure?.needsSetup == true ? "Set Up Apple Music Hand-Off" : "Send to Playlisty Failed",
            isPresented: $showFailure
        ) {
            if failure?.needsSetup == true {
                Button("Open Settings") {
                    NotificationCenter.default.post(name: Notification.Name("CadenceSelectStudioSection"), object: StudioSection.sources)
                }
                Button("Open Shortcuts") {
                    if let url = URL(string: "shortcuts://") { NSWorkspace.shared.open(url) }
                }
            }
            Button("OK", role: .cancel) {}
        } message: {
            Text(failure?.message ?? "")
        }
    }

    // MARK: - Actions

    private func performPrimarySend() {
        isSending = true
        let handler: (AppleMusicSendResult) -> Void = { result in
            isSending = false
            if result.success {
                onExportNotice(result.message)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.9) {
                    onDismissAfterSend?()
                }
            } else {
                failure = result
                showFailure = true
            }
        }

        if let aid = archiveId {
            state.sendArchivedToAppleMusic(archiveId: aid, completion: handler)
        } else {
            state.sendStagedToAppleMusic(completion: handler)
        }
    }

    private func performSaveToICloud() {
        let handler: (Bool, String) -> Void = { success, msg in
            onExportNotice(msg)
            if success && archiveId == nil {
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.9) {
                    onDismissAfterSend?()
                }
            }
        }

        if let aid = archiveId {
            state.exportArchivedToICloudInbox(archiveId: aid, completion: handler)
        } else {
            state.exportStagedToICloudInbox(archiveAndClear: true, completion: handler)
        }
    }

    private func performExportM3U() {
        AppStateManager.promptSaveM3U(defaultTitle: defaultTitle) { url in
            guard let targetUrl = url else { return }
            if let aid = archiveId {
                state.exportArchivedM3U(archiveId: aid, outputPath: targetUrl.path) { success, err in
                    onExportNotice(success ? "✓ Exported \(targetUrl.lastPathComponent)" : err)
                }
            } else {
                state.exportStagedM3U(outputPath: targetUrl.path, archiveAndClear: true) { success, err in
                    if success {
                        onExportNotice("✓ Exported .m3u & Archived!")
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.9) {
                            onDismissAfterSend?()
                        }
                    } else {
                        onExportNotice(err.isEmpty ? "Failed to export .m3u." : err)
                    }
                }
            }
        }
    }

    private func performExportPlif() {
        AppStateManager.promptSavePlif(defaultTitle: defaultTitle) { url in
            guard let targetUrl = url else { return }
            if let aid = archiveId {
                state.exportArchivedM3U(archiveId: aid, outputPath: targetUrl.path, format: "plif") { success, err in
                    onExportNotice(success ? "✓ Exported \(targetUrl.lastPathComponent)" : (err.isEmpty ? "Failed to export .plif." : err))
                }
            } else {
                state.exportStagedM3U(outputPath: targetUrl.path, format: "plif", archiveAndClear: true) { success, err in
                    if success {
                        onExportNotice("✓ Exported \(targetUrl.lastPathComponent)")
                        DispatchQueue.main.asyncAfter(deadline: .now() + 0.9) {
                            onDismissAfterSend?()
                        }
                    } else {
                        onExportNotice(err.isEmpty ? "Failed to export .plif." : err)
                    }
                }
            }
        }
    }
}
