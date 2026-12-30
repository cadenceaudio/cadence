import SwiftUI
import AppKit

/// Card for managing Daily & Manual Cadence Backup Bundles (.zip) in the shared folder.
public struct BackupSectionCardView: View {
    @ObservedObject var state: AppStateManager

    @State private var successMessage: String? = nil
    @State private var errorMessage: String? = nil
    @State private var isPerformingBackup: Bool = false
    @State private var isPerformingRestore: Bool = false
    @State private var showRestoreConfirmation: Bool = false
    @State private var pendingRestoreTarget: String? = nil
    @State private var pendingRestoreDisplayName: String = ""
    @State private var pendingRestoreIsLocalUpload: Bool = false

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            // Header
            HStack(spacing: 10) {
                ZStack {
                    RoundedRectangle(cornerRadius: 6)
                        .fill(Color.blue.opacity(0.16))
                        .frame(width: 28, height: 28)
                    Image(systemName: "externaldrive.badge.icloud")
                        .font(.cadenceSystem(size: 13, weight: .semibold))
                        .foregroundColor(.blue)
                }
                VStack(alignment: .leading, spacing: 2) {
                    Text("App Backup Bundles (.zip)")
                        .font(.cadenceSystem(size: 12.5, weight: .bold))
                        .foregroundColor(.primary)
                    Text(CadenceHostRoleStore.shared.isClientMode
                         ? "Host vault/history backups (.zip) run 24/7 on the Host; this Mac also saves a daily client UI snapshot."
                         : "Settings, encrypted vault, curation history & logs saved to the Backups folder.")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                }
                Spacer()
                statusBadge
            }

            if let msg = successMessage {
                HStack(spacing: 6) {
                    Image(systemName: "checkmark.circle.fill")
                        .foregroundColor(.green)
                    Text(msg)
                        .font(.caption)
                        .foregroundColor(.green)
                    Spacer()
                }
                .padding(8)
                .background(RoundedRectangle(cornerRadius: 6).fill(Color.green.opacity(0.1)))
            }

            if let err = errorMessage {
                HStack(spacing: 6) {
                    Image(systemName: "exclamationmark.triangle.fill")
                        .foregroundColor(.red)
                    Text(err)
                        .font(.caption)
                        .foregroundColor(.red)
                    Spacer()
                }
                .padding(8)
                .background(RoundedRectangle(cornerRadius: 6).fill(Color.red.opacity(0.1)))
            }

            Divider()

            // Settings & Actions Grid
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                // Auto-Backup Row
                GridRow {
                    Text("Daily Auto-Backup:")
                        .font(.cadenceSystem(size: 11, weight: .medium))
                        .foregroundColor(.primary)
                        .frame(minWidth: 130, alignment: .leading)
                    VStack(alignment: .leading, spacing: 3) {
                        Toggle("Save rolling 7-day backups to shared drive", isOn: Binding(
                            get: { state.backupEnabled },
                            set: { newVal in
                                state.setAutoBackup(enabled: newVal)
                            }
                        ))
                        .toggleStyle(.checkbox)
                        .labelsHidden()

                        Text("Creates a daily archive (cadence_backup_YYYY-MM-DD.zip) once per day on morning ignition or wake.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .gridColumnAlignment(.leading)
                }

                // Backup Folder Row
                GridRow {
                    Text("Backups Folder:")
                        .font(.cadenceSystem(size: 11, weight: .medium))
                        .foregroundColor(.primary)
                    VStack(alignment: .leading, spacing: 3) {
                        HStack(spacing: 8) {
                            Text(displayBackupDir)
                                .font(.cadenceSystem(size: 10.5, design: .monospaced))
                                .foregroundColor(.cadenceSecondaryText)
                                .lineLimit(1)
                                .truncationMode(.middle)
                                .help(state.backupDirectory)

                            Button(CadenceHostRoleStore.shared.isClientMode ? "Show Local Folder" : "Show in Finder") {
                                openBackupDirectoryInFinder()
                            }
                            .controlSize(.small)
                            .frame(minHeight: 24)
                            .disabled(!CadenceHostRoleStore.shared.isClientMode && state.backupDirectory.isEmpty)
                            .help(CadenceHostRoleStore.shared.isClientMode
                                  ? "Opens this Mac's local Backups folder (where client profile snapshots are saved)."
                                  : "Reveal the Backups folder in Finder.")
                        }

                        Text("Located inside your iCloud Drive / Cadence directory.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                    }
                    .gridColumnAlignment(.leading)
                }

                // Latest Snapshot Row
                GridRow {
                    Text("Latest Backup:")
                        .font(.cadenceSystem(size: 11, weight: .medium))
                        .foregroundColor(.primary)
                    VStack(alignment: .leading, spacing: 3) {
                        if state.lastBackupFile.isEmpty {
                            Text("No backups created yet.")
                                .font(.caption)
                                .foregroundColor(.cadenceSecondaryText)
                        } else {
                            HStack(spacing: 8) {
                                Text(state.lastBackupFile)
                                    .font(.cadenceSystem(size: 11, weight: .semibold, design: .monospaced))
                                    .foregroundColor(.primary)
                                    .lineLimit(1)

                                Text("(\(String(format: "%.1f", state.lastBackupSizeKb)) KB)")
                                    .font(.caption)
                                    .foregroundColor(.cadenceSecondaryText)

                                if !state.lastBackupAt.isEmpty {
                                    Text("• \(formatIsoDate(state.lastBackupAt))")
                                        .font(.caption)
                                        .foregroundColor(.cadenceSecondaryText)
                                }
                            }
                        }

                        Text("Includes encrypted vault, app settings, curation history, and logs.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                    }
                    .gridColumnAlignment(.leading)
                }
            }

            Divider()

            // Action Buttons
            HStack(spacing: 12) {
                Button(action: handleBackupNow) {
                    HStack(spacing: 6) {
                        if state.isBackupBusy && isPerformingBackup {
                            ProgressView().controlSize(.small)
                        } else {
                            Image(systemName: "arrow.down.doc.fill")
                        }
                        Text("Backup Now")
                    }
                    .frame(minHeight: 24)
                }
                .buttonStyle(.borderedProminent)
                .tint(state.currentTheme.actionTint)
                .disabled(state.isBackupBusy)

                Menu {
                    Button(action: handleRestoreLatest) {
                        Label(
                            state.lastBackupFile.isEmpty ? "Restore Latest Backup" : "Restore Latest (\(state.lastBackupFile))",
                            systemImage: "arrow.counterclockwise"
                        )
                    }
                    .disabled(state.lastBackupFile.isEmpty)

                    Button(action: handleChooseBackupFile) {
                        Label("Choose Backup File…", systemImage: "doc.badge.arrow.up")
                    }
                } label: {
                    HStack(spacing: 6) {
                        if state.isBackupBusy && isPerformingRestore {
                            ProgressView().controlSize(.small)
                        } else {
                            Image(systemName: "arrow.counterclockwise")
                        }
                        Text("Restore…")
                    }
                    .frame(minHeight: 24)
                }
                .buttonStyle(.bordered)
                .disabled(state.isBackupBusy)

                if state.backupCount > 0 {
                    Text("\(state.backupCount) backup(s) preserved in shared storage")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                }

                Spacer()
            }
        }
        .padding(12)
        .background(state.currentTheme.cardSurface)
        .cornerRadius(8)
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
        .onAppear {
            state.refreshBackupStatus()
        }
        .confirmationDialog(
            "Restore App from Backup?",
            isPresented: $showRestoreConfirmation,
            titleVisibility: .visible
        ) {
            Button("Restore and Reload", role: .destructive) {
                if let target = pendingRestoreTarget {
                    executeRestore(target: target)
                }
            }
            Button("Cancel", role: .cancel) {
                pendingRestoreTarget = nil
                pendingRestoreDisplayName = ""
            }
        } message: {
            Text("Restoring from \"\(pendingRestoreDisplayName.isEmpty ? "backup" : pendingRestoreDisplayName)\" will replace current settings, encrypted vault credentials, and playlist archives. This action cannot be undone.")
        }
    }

    private var statusBadge: some View {
        let isReady = !state.backupDirectory.isEmpty
        let tint: Color = isReady ? .green : .secondary
        let text = isReady ? (state.backupCount > 0 ? "\(state.backupCount) Available" : "Ready") : "Unavailable"
        return HStack(spacing: 5) {
            Circle().fill(tint).frame(width: 7, height: 7)
            Text(text).font(.caption).foregroundColor(tint).lineLimit(1).fixedSize()
        }
        .padding(.horizontal, 8)
        .frame(minHeight: 24)
        .background(Capsule().fill(tint.opacity(0.14)))
    }

    private var displayBackupDir: String {
        if state.backupDirectory.isEmpty {
            return "Resolving..."
        }
        let home = NSHomeDirectory()
        if state.backupDirectory.hasPrefix(home) {
            return "~" + state.backupDirectory.dropFirst(home.count)
        }
        return state.backupDirectory
    }

    private func openBackupDirectoryInFinder() {
        if CadenceHostRoleStore.shared.isClientMode {
            let localDir = StorageManager.shared.iCloudURL.appendingPathComponent("Backups", isDirectory: true)
            try? FileManager.default.createDirectory(at: localDir, withIntermediateDirectories: true)
            NSWorkspace.shared.open(localDir)
            return
        }
        guard !state.backupDirectory.isEmpty else { return }
        let url = URL(fileURLWithPath: state.backupDirectory)
        NSWorkspace.shared.open(url)
    }

    private func handleBackupNow() {
        successMessage = nil
        errorMessage = nil
        isPerformingBackup = true
        state.createBackupNow { ok, msg in
            isPerformingBackup = false
            if ok {
                successMessage = msg
            } else {
                errorMessage = msg
            }
        }
    }

    private func handleRestoreLatest() {
        guard !state.lastBackupFile.isEmpty else { return }
        pendingRestoreTarget = state.lastBackupFile
        pendingRestoreDisplayName = state.lastBackupFile
        pendingRestoreIsLocalUpload = false
        showRestoreConfirmation = true
    }

    private func handleChooseBackupFile() {
        let panel = NSOpenPanel()
        panel.title = "Select Continuum Backup Bundle"
        panel.prompt = "Select Backup"
        panel.allowedContentTypes = [.zip]
        panel.allowsMultipleSelection = false
        panel.canChooseDirectories = false
        panel.canChooseFiles = true
        if !CadenceHostRoleStore.shared.isClientMode && !state.backupDirectory.isEmpty {
            panel.directoryURL = URL(fileURLWithPath: state.backupDirectory)
        }
        if panel.runModal() == .OK, let url = panel.url {
            pendingRestoreTarget = url.path
            pendingRestoreDisplayName = url.lastPathComponent
            pendingRestoreIsLocalUpload = CadenceHostRoleStore.shared.isClientMode
            showRestoreConfirmation = true
        }
    }

    private func executeRestore(target: String) {
        successMessage = nil
        errorMessage = nil
        isPerformingRestore = true
        state.restoreBackup(from: target, isLocalUpload: pendingRestoreIsLocalUpload) { ok, msg in
            isPerformingRestore = false
            if ok {
                successMessage = msg
            } else {
                errorMessage = msg
            }
        }
    }

    private func formatIsoDate(_ isoStr: String) -> String {
        let clean = isoStr.replacingOccurrences(of: "\\.[0-9]+", with: "", options: .regularExpression)
        let fmt = ISO8601DateFormatter()
        if let d = fmt.date(from: clean) {
            let outFmt = DateFormatter()
            outFmt.dateStyle = .short
            outFmt.timeStyle = .short
            return outFmt.string(from: d)
        }
        return isoStr
    }
}
