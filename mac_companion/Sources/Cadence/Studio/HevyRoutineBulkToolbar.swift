import SwiftUI

/// Toolbar for batch selecting and deleting routine playlists in Fit.
struct HevyRoutineBulkToolbar: View {
    @ObservedObject var state: AppStateManager
    @Binding var isSelectionMode: Bool
    @Binding var selectedRoutineIds: Set<String>
    let allRoutines: [HevyRoutineItem]
    let visibleRoutines: [HevyRoutineItem]
    @Binding var isDeletingBulk: Bool
    @Binding var bulkDeleteProgressText: String?
    @Binding var deleteNoticeMessage: String?
    @Binding var showDeleteNotice: Bool

    @State private var showBulkDeleteConfirm = false

    private var routinesWithPlaylists: [HevyRoutineItem] {
        allRoutines.filter { !$0.existingPlaylistTitle.isEmpty }
    }

    private var visibleWithPlaylists: [HevyRoutineItem] {
        visibleRoutines.filter { !$0.existingPlaylistTitle.isEmpty }
    }

    private var selectedRoutines: [HevyRoutineItem] {
        allRoutines.filter { selectedRoutineIds.contains($0.id) && !$0.existingPlaylistTitle.isEmpty }
    }

    private var deleteConfirmMessage: String {
        let titles = selectedRoutines.map { $0.existingPlaylistTitle.isEmpty ? $0.title : $0.existingPlaylistTitle }
        let displayTitles: String
        if titles.count <= 5 {
            displayTitles = titles.map { "• \($0)" }.joined(separator: "\n")
        } else {
            let firstFive = titles.prefix(5).map { "• \($0)" }.joined(separator: "\n")
            displayTitles = "\(firstFive)\n• ...and \(titles.count - 5) more"
        }
        let servers = state.configuredDestinationSummary.isEmpty ? "all configured music servers" : state.configuredDestinationSummary
        return "Are you sure you want to delete \(titles.count) playlist(s) across \(servers)? This action cannot be undone.\n\n\(displayTitles)"
    }

    var body: some View {
        HStack(spacing: 8) {
            // Select / Done Toggle
            Button(action: {
                withAnimation(.easeInOut(duration: 0.2)) {
                    isSelectionMode.toggle()
                    if !isSelectionMode {
                        selectedRoutineIds.removeAll()
                    }
                }
            }) {
                HStack(spacing: 4) {
                    Image(systemName: isSelectionMode ? "checkmark.circle.fill" : "checklist")
                    Text(isSelectionMode ? "Done" : "Select")
                }
                .font(.cadenceSystem(size: 10, weight: .semibold))
            }
            .buttonStyle(.bordered)
            .tint(isSelectionMode ? state.currentTheme.actionTint : .secondary)
            .controlSize(.small)
            .disabled(isDeletingBulk)

            if isSelectionMode {
                Menu {
                    Button("Select All With Playlists (\(routinesWithPlaylists.count))") {
                        selectedRoutineIds = Set(routinesWithPlaylists.map(\.id))
                    }
                    Button("Select Visible (\(visibleWithPlaylists.count))") {
                        selectedRoutineIds.formUnion(visibleWithPlaylists.map(\.id))
                    }
                    Divider()
                    Button("Clear Selection") {
                        selectedRoutineIds.removeAll()
                    }
                } label: {
                    HStack(spacing: 4) {
                        Image(systemName: "line.3.horizontal.decrease.circle")
                        Text("Filter")
                    }
                    .font(.cadenceSystem(size: 10, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(Color.primary.opacity(0.06))
                    .cornerRadius(4)
                }
                .menuStyle(.borderlessButton)
                .fixedSize()
                .disabled(isDeletingBulk)

                if !selectedRoutines.isEmpty {
                    Text("\(selectedRoutines.count) selected")
                        .font(.cadenceSystem(size: 9.5, weight: .semibold))
                        .foregroundColor(state.currentTheme.actionTint)
                        .lineLimit(1)
                        .fixedSize()
                }

                Spacer(minLength: 4)

                if isDeletingBulk {
                    HStack(spacing: 5) {
                        ProgressView()
                            .controlSize(.mini)
                        Text(bulkDeleteProgressText ?? "Deleting...")
                            .font(.cadenceSystem(size: 10, weight: .medium))
                            .foregroundColor(.cadenceSecondaryText)
                    }
                } else if !selectedRoutines.isEmpty {
                    Button(role: .destructive, action: {
                        showBulkDeleteConfirm = true
                    }) {
                        HStack(spacing: 4) {
                            Image(systemName: "trash")
                            Text("Delete \(selectedRoutines.count) Playlists…")
                        }
                        .font(.cadenceSystem(size: 10, weight: .semibold))
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(.red)
                    .controlSize(.mini)
                }
            } else {
                Spacer()
            }
        }
        .padding(.vertical, 2)
        .confirmationDialog(
            "Delete \(selectedRoutines.count) Routine Playlists?",
            isPresented: $showBulkDeleteConfirm,
            titleVisibility: .visible
        ) {
            Button("Delete Everywhere", role: .destructive) {
                performBulkDelete()
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text(deleteConfirmMessage)
        }
    }

    private func performBulkDelete() {
        let targets = selectedRoutines
        guard !targets.isEmpty else { return }

        isDeletingBulk = true
        bulkDeleteProgressText = "Deleting 1 of \(targets.count)..."

        state.deleteRoutinePlaylists(targets, progress: { current, total in
            bulkDeleteProgressText = "Deleting \(current) of \(total)..."
        }) { succeeded, failed in
            isDeletingBulk = false
            bulkDeleteProgressText = nil
            selectedRoutineIds.removeAll()

            if failed.isEmpty {
                deleteNoticeMessage = "Deleted \(succeeded) routine playlist\(succeeded == 1 ? "" : "s")."
            } else {
                deleteNoticeMessage = "Deleted \(succeeded) playlist\(succeeded == 1 ? "" : "s"). Failed to delete: \(failed.joined(separator: ", "))"
            }
            showDeleteNotice = true
        }
    }
}
