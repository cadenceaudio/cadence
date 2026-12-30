import AppKit
import SwiftUI

/// Settings card for configuring the optional Playlisty for Apple Music hand-off
/// and shared iCloud Playlists folder sync.
public struct PlaylistySyncSettingsCard: View {
    @ObservedObject var state: AppStateManager

    @State private var isInstalling = false
    @State private var installMessage: String? = nil
    @State private var showInstallNotice = false

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        SettingsBubbleCard(
            title: "Apple Music & Playlisty Handoff",
            subtitle: "Send curated playlists to Apple Music via Playlisty, signed Siri Shortcuts, or shared iCloud folder.",
            icon: "music.note.list",
            accentColor: .pink,
            actions: {
                HelpSheetButton(state: state, topic: .appleMusic)
            }
        ) {
            VStack(alignment: .leading, spacing: 12) {
                // Master Enable Row
                HStack {
                    Toggle("Enable Playlisty & Apple Music Handoff", isOn: Binding(
                        get: { state.enablePlaylisty },
                        set: { state.setEnablePlaylisty($0) }
                    ))
                    .toggleStyle(.switch)
                    .font(.cadenceSystem(size: 13, weight: .semibold))

                    Spacer()

                    Text(state.enablePlaylisty ? "Active" : "Inactive")
                        .font(.cadenceSystem(size: 10.5, weight: .semibold))
                        .foregroundColor(state.enablePlaylisty ? .green : .secondary)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2)
                        .background(
                            RoundedRectangle(cornerRadius: 5)
                                .fill(state.enablePlaylisty ? Color.green.opacity(0.12) : Color.secondary.opacity(0.12))
                        )
                }

                if state.enablePlaylisty {
                    Divider().opacity(0.5)

                    Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 12) {
                        // Default Handoff Action Row
                        GridRow {
                            Text("Default Handoff Action:")
                                .font(.cadenceSystem(size: 11, weight: .medium))
                                .frame(width: 145, alignment: .leading)

                            VStack(alignment: .leading, spacing: 3) {
                                Picker("", selection: Binding(
                                    get: { state.playlistyHandoffMode },
                                    set: { state.setPlaylistyHandoffMode($0) }
                                )) {
                                    Text("Open .plif in Playlisty (Interactive Preview)").tag("plif_preview")
                                    Text("Run Siri Shortcut in Background (Auto-Save)").tag("shortcut_background")
                                    Text("Save to iCloud Drive (Playlists/latest)").tag("icloud_inbox")
                                }
                                .pickerStyle(.menu)
                                .labelsHidden()

                                Text(handoffDescription)
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                            .gridColumnAlignment(.leading)
                        }

                        // Shortcut Name & Installer Row
                        GridRow {
                            Text("Siri Shortcut Setup:")
                                .font(.cadenceSystem(size: 11, weight: .medium))

                            VStack(alignment: .leading, spacing: 4) {
                                HStack(spacing: 8) {
                                    TextField("Cadence to Apple Music", text: Binding(
                                        get: { state.playlistyShortcutName },
                                        set: { state.setPlaylistyShortcutName($0) }
                                    ))
                                    .textFieldStyle(NeutralRoundedTextFieldStyle())
                                    .font(.cadenceSystem(size: 11))
                                    .frame(maxWidth: 200)

                                    Button(action: installShortcuts) {
                                        HStack(spacing: 4) {
                                            if isInstalling {
                                                ProgressView().controlSize(.mini)
                                                Text("Signing…")
                                            } else {
                                                Image(systemName: "square.and.arrow.down.on.square")
                                                Text("Install Signed Shortcuts…")
                                            }
                                        }
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                                    .disabled(isInstalling)
                                }

                                Text("Generates and Apple-signs 'Cadence to Apple Music' and 'Cadence iCloud Inbox Sync' into your iCloud Drive and opens them in Shortcuts.app.")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }

                        // Auto-Mirror Published Playlists Row
                        GridRow {
                            Text("Send / Save to All:")
                                .font(.cadenceSystem(size: 11, weight: .medium))

                            VStack(alignment: .leading, spacing: 4) {
                                HStack(spacing: 8) {
                                    Toggle("Auto-export Daily Continuous & published mixes to iCloud Drive", isOn: Binding(
                                        get: { state.autoExportICloudPlaylists },
                                        set: { state.setAutoExportICloudPlaylists($0) }
                                    ))
                                    .toggleStyle(.checkbox)
                                    .font(.cadenceSystem(size: 11))

                                    Button("Show iCloud Folder") {
                                        openLatestInFinder()
                                    }
                                    .controlSize(.small)
                                }

                                Text("Whenever an eligible mix is published to \(state.enabledServersSummary), Cadence mirrors `.plif` & `.m3u8` to iCloud Drive/Cadence/Playlists/latest/ for iPhone/iPad Playlisty or on-demand import.")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }

                        if state.autoExportICloudPlaylists {
                            ICloudPlaylistRetentionSection(state: state)
                        }
                    }
                }
            }
        }
        .alert("Signed Shortcuts Setup", isPresented: $showInstallNotice) {
            Button("OK", role: .cancel) {}
        } message: {
            Text(installMessage ?? "")
        }
    }

    private var handoffDescription: String {
        switch state.playlistyHandoffMode {
        case "shortcut_background":
            return "Invokes the '\(state.playlistyShortcutName)' Siri Shortcut via /usr/bin/shortcuts."
        case "icloud_inbox":
            return "Writes `.plif` & `.m3u8` files to iCloud Drive/Cadence/Playlists/latest/ (and inbox/) for iOS Playlisty or on-demand import."
        default:
            return "Recommended on Mac: opens the playlist's .plif directly in Playlisty for Apple Music with zero shortcuts or privacy popups."
        }
    }

    private func installShortcuts() {
        isInstalling = true
        state.installPlaylistyShortcuts { success, message in
            isInstalling = false
            installMessage = message
            showInstallNotice = true
        }
    }

    private func openLatestInFinder() {
        let path = RepoLocator.shared.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--status"])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let cloudDir = json.stringValue(forKey: "cloud_sync_dir")
            let fallback = (FileManager.default.homeDirectoryForCurrentUser.path as NSString)
                .appendingPathComponent("Library/Mobile Documents/com~apple~CloudDocs/Cadence/Playlists/latest")
            let target = (CadenceHostRoleStore.shared.isClientMode || cloudDir.isEmpty)
                ? fallback
                : (cloudDir as NSString).appendingPathComponent("Playlists/latest")

            try? FileManager.default.createDirectory(atPath: target, withIntermediateDirectories: true)
            DispatchQueue.main.async {
                NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: target)
            }
        }
    }
}
