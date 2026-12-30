import SwiftUI

/// Decluttered card view for a single Hevy routine in Fit.
struct HevyRoutineRowView: View {
    @ObservedObject var state: AppStateManager
    let routine: HevyRoutineItem
    let isFolderFilterAll: Bool
    @Binding var curatingRoutineId: String?
    @Binding var curationSuccessNotice: String?
    @Binding var deleteNoticeMessage: String?
    @Binding var showDeleteNotice: Bool
    let isSelectionMode: Bool
    let isSelected: Bool
    let onToggleSelection: () -> Void

    @State private var showDeleteConfirmation = false
    @State private var showGenrePopover = false

    private var isCuratingThis: Bool {
        state.curatingHevyRoutineIds.contains(routine.id) || (curatingRoutineId == routine.id)
    }

    private var titleHelpText: String {
        var parts = ["Open '\(routine.title)' on Hevy Web"]
        let createdTrim = routine.createdAt.trimmingCharacters(in: .whitespacesAndNewlines)
        if !createdTrim.isEmpty {
            parts.append("Created \(HevyRoutineDateFormatting.fullTooltip(createdTrim))")
        }
        if HevyRoutineDateFormatting.isDistinctEdit(createdRaw: routine.createdAt, updatedRaw: routine.updatedAt) {
            parts.append("Edited \(HevyRoutineDateFormatting.fullTooltip(routine.updatedAt))")
        }
        return parts.joined(separator: " • ")
    }

    private func routineSyncBadge() -> some View {
        let isChanged = (routine.syncStatus == "changed" || routine.hasUpdateDelta)
        let color: Color = isChanged ? .orange : ((routine.syncStatus == "synced") ? .green : .cyan)
        let icon: String = isChanged ? "arrow.triangle.2.circlepath" : ((routine.syncStatus == "synced") ? "checkmark.circle.fill" : "sparkles")
        let label: String = isChanged ? "Routine Changed" : ((routine.syncStatus == "synced") ? "Synced" : "New")
        return HStack(spacing: 3) {
            Image(systemName: icon)
                .font(.cadenceSystem(size: 7.5, weight: .bold))
            Text(label)
                .font(.cadenceSystem(size: 8, weight: .bold))
        }
        .padding(.horizontal, 4.5)
        .padding(.vertical, 1.5)
        .background(color.opacity(0.12))
        .foregroundColor(color)
        .cornerRadius(3.5)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .top, spacing: 8) {
                // Selection checkbox in bulk mode
                if isSelectionMode {
                    Toggle("", isOn: Binding(
                        get: { isSelected },
                        set: { _ in onToggleSelection() }
                    ))
                    .toggleStyle(.checkbox)
                    .labelsHidden()
                    .disabled(routine.existingPlaylistTitle.isEmpty)
                    .help(routine.existingPlaylistTitle.isEmpty ? "No playlist to delete" : "Select routine playlist for bulk deletion")
                    .frame(width: 24, height: 24)
                    .padding(.top, 1)
                }

                // Main Content
                VStack(alignment: .leading, spacing: 4) {
                    titleRow
                    HevyRoutineMetadataRow(state: state, routine: routine)
                    HevyRoutineExercisePreviewView(state: state, routine: routine)
                }

                Spacer(minLength: 4)

                // Trailing Action Button + ⋯ Menu (hidden during selection mode)
                if !isSelectionMode {
                    HStack(spacing: 6) {
                        routineActionButton
                        trailingOptionsMenu
                    }
                }
            }

            if isCuratingThis {
                RoutineCurationProgressStrip(state: state, targetMinutes: state.hevyPaddedMinutes(for: routine))
            }

            HevyRoutinePlaylistBar(
                state: state,
                routine: routine,
                isCuratingThis: isCuratingThis
            )
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 8)
        .background(RoundedRectangle(cornerRadius: 7).fill(state.currentTheme.cardSurface.opacity(0.6)))
        .overlay(RoundedRectangle(cornerRadius: 7).stroke(state.currentTheme.cardBorder(isSelected: isSelected && isSelectionMode), lineWidth: 1))
        .contentShape(Rectangle())
        .onTapGesture {
            if isSelectionMode && !routine.existingPlaylistTitle.isEmpty {
                onToggleSelection()
            }
        }
        .confirmationDialog(
            "Delete Routine Playlist?",
            isPresented: $showDeleteConfirmation,
            titleVisibility: .visible
        ) {
            Button("Delete Everywhere", role: .destructive) {
                state.deleteRoutinePlaylist(
                    routineId: routine.id,
                    routineTitle: routine.title,
                    playlistId: routine.existingPlaylistId,
                    playlistTitle: routine.existingPlaylistTitle
                ) { success, msg in
                    deleteNoticeMessage = msg
                    showDeleteNotice = true
                }
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            let serversSummary = state.configuredDestinationSummary.isEmpty ? state.enabledServersSummary : state.configuredDestinationSummary
            Text("Are you sure you want to delete '\(routine.existingPlaylistTitle)' from \(serversSummary)? This will permanently remove the playlist from your music servers and unlink it from this workout routine. This cannot be undone.")
        }
    }

    private var titleRow: some View {
        HStack(spacing: 6) {
            // Title button opening Hevy Web
            Button(action: {
                let dest = !routine.id.isEmpty ? "https://hevy.com/routine/\(routine.id)" : "https://hevy.com/routines"
                if let url = URL(string: dest) {
                    NSWorkspace.shared.open(url)
                }
            }) {
                HStack(spacing: 3) {
                    Text(routine.title)
                        .font(.cadenceSystem(size: 11.5, weight: .bold))
                        .foregroundColor(.primary)
                        .lineLimit(1)
                    Image(systemName: "arrow.up.right")
                        .font(.cadenceSystem(size: 7.5, weight: .semibold))
                        .foregroundColor(.cadenceSecondaryText)
                }
            }
            .buttonStyle(.plain)
            .help(titleHelpText)

            routineSyncBadge()

            if isFolderFilterAll && !routine.folderName.isEmpty && routine.folderName != "Unassigned" {
                HStack(spacing: 3) {
                    Image(systemName: "folder.fill")
                        .font(.cadenceSystem(size: 7))
                    Text(routine.folderName)
                        .font(.cadenceSystem(size: 8, weight: .medium))
                }
                .padding(.horizontal, 4)
                .padding(.vertical, 1.5)
                .background(Color.primary.opacity(0.05))
                .foregroundColor(.cadenceSecondaryText)
                .cornerRadius(3)
            }
        }
    }

    private func triggerCuration(isReroll: Bool, selectedGenre: String? = nil) {
        curatingRoutineId = routine.id
        state.curateHevyRoutine(routineId: routine.id, isReroll: isReroll, selectedGenre: selectedGenre) { success, msg in
            curatingRoutineId = nil
            if success {
                withAnimation { curationSuccessNotice = msg }
            } else {
                deleteNoticeMessage = msg
                showDeleteNotice = true
            }
        }
    }

    @ViewBuilder
    private var routineActionButton: some View {
        let isAnyCurating = !state.curatingHevyRoutineIds.isEmpty || curatingRoutineId != nil
        if isCuratingThis {
            HStack(spacing: 6) {
                ProgressView().controlSize(.mini)
                Text(routine.syncStatus == "synced" ? "Re-rolling (\(state.hevyPaddedMinutes(for: routine))m)..." : "Curating (\(state.hevyPaddedMinutes(for: routine))m)...")
                    .font(.cadenceSystem(size: 9.5, weight: .semibold))
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(RoundedRectangle(cornerRadius: 5).fill(state.currentTheme.badgeFill()))
            .overlay(RoundedRectangle(cornerRadius: 5).stroke(state.currentTheme.badgeBorder(), lineWidth: 1))
            .foregroundColor(state.currentTheme.badgeText())
            .fixedSize()
        } else {
            HStack(spacing: 1) {
                mainActionTrigger(isAnyCurating: isAnyCurating)

                Button(action: { showGenrePopover.toggle() }) {
                    Image(systemName: "chevron.down")
                        .font(.cadenceSystem(size: 7, weight: .bold))
                        .frame(width: 12, height: 16)
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .disabled(isAnyCurating)
                .help("Steer genres, pick from underplayed styles, or type custom vibe")
                .popover(isPresented: $showGenrePopover, arrowEdge: .bottom) {
                    HevyRoutineGenreSteerPopover(
                        state: state,
                        routine: routine,
                        isReroll: routine.syncStatus == "synced" || routine.syncStatus == "changed",
                        onCurate: { genre in
                            triggerCuration(
                                isReroll: routine.syncStatus == "synced" || routine.syncStatus == "changed",
                                selectedGenre: genre
                            )
                        },
                        onDismiss: { showGenrePopover = false }
                    )
                }
            }
        }
    }

    @ViewBuilder
    private func mainActionTrigger(isAnyCurating: Bool) -> some View {
        if routine.syncStatus == "changed" {
            Button(action: { triggerCuration(isReroll: true) }) {
                HStack(spacing: 4) {
                    Image(systemName: "arrow.triangle.2.circlepath")
                    Text("Update Mix (\(state.hevyPaddedMinutes(for: routine))m)")
                }
                .font(.cadenceSystem(size: 9.5, weight: .semibold))
            }
            .buttonStyle(.borderedProminent)
            .tint(state.currentTheme.actionTint)
            .disabled(isAnyCurating)
            .help("Routine was updated in Hevy since playlist was pushed. Curate updated mix to sync changes.")
        } else if routine.syncStatus == "synced" {
            Button(action: { triggerCuration(isReroll: true) }) {
                HStack(spacing: 4) {
                    Image(systemName: "arrow.clockwise")
                    Text("Re-roll (\(state.hevyPaddedMinutes(for: routine))m)")
                }
                .font(.cadenceSystem(size: 9.5, weight: .medium))
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(isAnyCurating)
            .help("Synced to music servers. Click to re-roll a fresh mix for this routine.")
        } else {
            Button(action: { triggerCuration(isReroll: false) }) {
                HStack(spacing: 4) {
                    Image(systemName: "sparkles")
                    Text("Curate Mix (\(state.hevyPaddedMinutes(for: routine))m)")
                }
                .font(.cadenceSystem(size: 9.5, weight: .medium))
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(isAnyCurating)
            .help("Curate an AI playlist specifically scaled to \(routine.title) (\(state.hevyPaddedMinutes(for: routine))m)")
        }
    }

    private var trailingOptionsMenu: some View {
        Menu {
            Button("Open in Hevy") {
                let dest = !routine.id.isEmpty ? "https://hevy.com/routine/\(routine.id)" : "https://hevy.com/routines"
                if let url = URL(string: dest) { NSWorkspace.shared.open(url) }
            }

            if !routine.existingPlaylistTitle.isEmpty {
                Button("Review Playlist") {
                    PlaylistInspectorWindowController.shared.show(
                        playlist: state.inspectorItem(forHevyRoutine: routine),
                        state: state
                    )
                }

                if let arch = state.archiveEntry(forHevyRoutine: routine) {
                    Button("Open in Archive") {
                        state.openInArchive(arch)
                    }
                }

                if !routine.plexWebUrl.isEmpty {
                    Button("Open in Plex") {
                        state.openInBrowser(routine.plexWebUrl)
                    }
                }

                if !routine.navidromeWebUrl.isEmpty {
                    Button("Open in Navidrome") {
                        state.openInBrowser(routine.navidromeWebUrl)
                    }
                }

                if !routine.jellyfinWebUrl.isEmpty {
                    Button("Open in Jellyfin") {
                        state.openInBrowser(routine.jellyfinWebUrl)
                    }
                }

                Divider()

                Button("Delete Playlist…", role: .destructive) {
                    showDeleteConfirmation = true
                }
            }
        } label: {
            Image(systemName: "ellipsis")
                .font(.cadenceSystem(size: 11, weight: .semibold))
                .frame(width: 22, height: 22)
                .foregroundColor(.cadenceSecondaryText)
                .background(Color.primary.opacity(0.04))
                .cornerRadius(4)
        }
        .menuStyle(.borderlessButton)
        .menuIndicator(.hidden)
        .fixedSize()
        .help("Actions for \(routine.title)")
    }
}
