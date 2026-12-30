import SwiftUI

public enum RoutineSortField: String, CaseIterable, Identifiable {
    case modified = "Modified"
    case lastTaken = "Last Taken"
    case alphabetical = "Alphabetical"

    public var id: String { rawValue }
}

public struct HevyWorkoutsStudioTab: View {
    @ObservedObject var state: AppStateManager
    @Environment(\.cadenceStudioSpacing) private var spacing
    @State private var isSyncingHevy: Bool = false
    @State private var syncStatusMessage: String = ""
    @AppStorage("cadence.fit.folderFilter") private var selectedFolderFilter: String = "all"
    @AppStorage("cadence.fit.syncFilter") private var selectedSyncFilter: String = "all"
    @State private var searchText: String = ""
    @AppStorage("cadence.fit.sortField") private var sortField: RoutineSortField = .modified
    @AppStorage("cadence.fit.sortAscending") private var sortAscending: Bool = false
    @State private var curatingRoutineId: String? = nil
    @State private var deleteNoticeMessage: String? = nil
    @State private var showDeleteNotice: Bool = false
    @State private var curationSuccessNotice: String? = nil
    @State private var isSelectionMode: Bool = false
    @State private var selectedRoutineIds: Set<String> = []
    @State private var isDeletingBulk: Bool = false
    @State private var bulkDeleteProgressText: String? = nil
    @FocusState private var isSearchFocused: Bool

    public init(state: AppStateManager) {
        self.state = state
    }

    private var unassignedCount: Int {
        state.hevyRoutines.filter { $0.folderId == nil }.count
    }

    private var changedCount: Int {
        state.hevyRoutines.filter { $0.syncStatus == "changed" }.count
    }

    private var syncedCount: Int {
        state.hevyRoutines.filter { $0.syncStatus == "synced" }.count
    }

    private var newCount: Int {
        state.hevyRoutines.filter { $0.syncStatus != "changed" && $0.syncStatus != "synced" }.count
    }

    private var currentFolderTitle: String {
        if selectedFolderFilter == "all" {
            return "All Routines (\(state.hevyRoutines.count))"
        } else if selectedFolderFilter == "unassigned" {
            return "Unassigned (\(unassignedCount))"
        } else if selectedFolderFilter.hasPrefix("tag:") {
            let tag = String(selectedFolderFilter.dropFirst(4))
            let cnt = state.hevyCategoryTags.first(where: { $0.id == selectedFolderFilter })?.routineCount ?? state.hevyRoutines.filter { $0.categoryTag == tag }.count
            return "Tag: [\(tag)] (\(cnt))"
        } else if let folder = state.hevyFolders.first(where: { $0.id == selectedFolderFilter }) {
            return "Folder: \(folder.title) (\(folder.routineCount))"
        }
        return "All Routines"
    }

    private var filteredRoutines: [HevyRoutineItem] {
        let q = searchText.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let filtered = state.hevyRoutines.filter { r in
            // Folder / Tag Filter
            if selectedFolderFilter != "all" {
                if selectedFolderFilter == "unassigned" {
                    if r.folderId != nil { return false }
                } else if selectedFolderFilter.hasPrefix("tag:") {
                    let targetTag = String(selectedFolderFilter.dropFirst(4)).lowercased()
                    if r.categoryTag.lowercased() != targetTag && !r.title.lowercased().contains("[\(targetTag)]") {
                        return false
                    }
                } else if let fid = r.folderId, "\(fid)" != selectedFolderFilter {
                    return false
                } else if r.folderId == nil {
                    return false
                }
            }

            // Sync Status Filter
            if selectedSyncFilter != "all" {
                if selectedSyncFilter == "changed" && r.syncStatus != "changed" {
                    return false
                } else if selectedSyncFilter == "synced" && r.syncStatus != "synced" {
                    return false
                } else if selectedSyncFilter == "new" && (r.syncStatus == "changed" || r.syncStatus == "synced") {
                    return false
                }
            }

            // Text Search Filter
            if !q.isEmpty {
                let matchTitle = r.title.lowercased().contains(q)
                let matchMuscle = r.muscleSummary.lowercased().contains(q)
                let matchFolder = r.folderName.lowercased().contains(q)
                let matchTag = r.categoryTag.lowercased().contains(q)
                let matchEx = r.exercises.contains { $0.lowercased().contains(q) }
                if !matchTitle && !matchMuscle && !matchFolder && !matchTag && !matchEx {
                    return false
                }
            }

            return true
        }

        return filtered.sorted { a, b in
            switch sortField {
            case .alphabetical:
                let comp = a.title.localizedCaseInsensitiveCompare(b.title)
                return sortAscending ? (comp == .orderedAscending) : (comp == .orderedDescending)
            case .lastTaken:
                let aDate = a.lastPerformedAt
                let bDate = b.lastPerformedAt
                if aDate.isEmpty && bDate.isEmpty {
                    return a.title.localizedCaseInsensitiveCompare(b.title) == .orderedAscending
                }
                if aDate.isEmpty { return sortAscending }
                if bDate.isEmpty { return !sortAscending }
                let comp = aDate.compare(bDate)
                return sortAscending ? (comp == .orderedAscending) : (comp == .orderedDescending)
            case .modified:
                let aDate = a.updatedAt.isEmpty ? a.createdAt : a.updatedAt
                let bDate = b.updatedAt.isEmpty ? b.createdAt : b.updatedAt
                if aDate.isEmpty && bDate.isEmpty {
                    return a.title.localizedCaseInsensitiveCompare(b.title) == .orderedAscending
                }
                if aDate.isEmpty { return sortAscending }
                if bDate.isEmpty { return !sortAscending }
                let comp = aDate.compare(bDate)
                return sortAscending ? (comp == .orderedAscending) : (comp == .orderedDescending)
            }
        }
    }

    @ViewBuilder
    private func curationSuccessBanner(msg: String) -> some View {
        HStack(spacing: 10) {
            Image(systemName: "checkmark.circle.fill")
                .foregroundColor(.green)
                .font(.cadenceSystem(size: 13, weight: .bold))

            Text(msg)
                .font(.cadenceSystem(size: 11, weight: .medium))
                .foregroundColor(.primary)
                .lineLimit(2)

            Spacer()

            Button(action: {
                state.openLastCuratedRoutineInArchive()
            }) {
                HStack(spacing: 4) {
                    Image(systemName: "archivebox.fill")
                    Text("Open in Archive")
                    Image(systemName: "arrow.right")
                }
                .font(.cadenceSystem(size: 10, weight: .bold))
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(RoundedRectangle(cornerRadius: 5).fill(state.currentTheme.actionTint))
                .foregroundColor(state.currentTheme.actionTintForeground)
            }
            .buttonStyle(.plain)

            Button(action: {
                withAnimation {
                    curationSuccessNotice = nil
                }
            }) {
                Image(systemName: "xmark")
                    .font(.cadenceSystem(size: 10, weight: .semibold))
                    .foregroundColor(.cadenceSecondaryText)
                    .padding(4)
            }
            .buttonStyle(.plain)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 9)
        .background(RoundedRectangle(cornerRadius: 8).fill(Color.green.opacity(0.12)))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.green.opacity(0.3), lineWidth: 1))
        .transition(.move(edge: .top).combined(with: .opacity))
    }

    public var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: spacing.sectionGap) {
                // Inline Curation Success Banner with 1-Click Generation Archive Link
                if let msg = curationSuccessNotice {
                    curationSuccessBanner(msg: msg)
                }

                // Section 1: Workout Sync & Hevy Status Banner
                CadenceFitSettingsCard(
                    state: state,
                    isSyncingHevy: $isSyncingHevy,
                    syncStatusMessage: $syncStatusMessage
                )

                // Section 2: Synced Hevy Workout Routines Explorer
                hevyRoutinesTableCard
            }
            .padding(spacing.outerPadding)
        }
        .onAppear {
            state.fetchFitGenreSettings()
            if state.archivedPlaylists.isEmpty {
                state.fetchArchivedPlaylists()
            }
        }
        .alert("Playlist Status", isPresented: $showDeleteNotice) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(deleteNoticeMessage ?? "")
        }
        .onChange(of: selectedFolderFilter) { _ in
            selectedRoutineIds.removeAll()
        }
        .onChange(of: selectedSyncFilter) { _ in
            selectedRoutineIds.removeAll()
        }
        .onChange(of: searchText) { _ in
            selectedRoutineIds.removeAll()
        }
        .background(
            Group {
                Button("") {
                    isSearchFocused = true
                }
                .keyboardShortcut("f", modifiers: .command)

                Button("") {
                    if isSearchFocused {
                        searchText = ""
                        isSearchFocused = false
                    }
                }
                .keyboardShortcut(.cancelAction)
            }
            .opacity(0)
            .allowsHitTesting(false)
        )
    }

    // MARK: - Section 2: Synced Routines Table
    private var folderDropdownMenu: some View {
        Menu {
            Button(action: { selectedFolderFilter = "all" }) {
                HStack {
                    if selectedFolderFilter == "all" { Image(systemName: "checkmark") }
                    Text("All Routines (\(state.hevyRoutines.count))")
                }
            }

            if !state.hevyFolders.isEmpty {
                Divider()
                Text("HEVY FOLDERS").font(.cadenceCaption).foregroundColor(.cadenceSecondaryText)
                ForEach(state.hevyFolders.sorted { $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending }) { folder in
                    Button(action: { selectedFolderFilter = folder.id }) {
                        HStack {
                            if selectedFolderFilter == folder.id { Image(systemName: "checkmark") }
                            Text("\(folder.title) (\(folder.routineCount))")
                        }
                    }
                }
            }

            if !state.hevyCategoryTags.isEmpty {
                Divider()
                Text("CATEGORY TAGS").font(.cadenceCaption).foregroundColor(.cadenceSecondaryText)
                ForEach(state.hevyCategoryTags.sorted { $0.title.localizedCaseInsensitiveCompare($1.title) == .orderedAscending }) { tagItem in
                    Button(action: { selectedFolderFilter = tagItem.id }) {
                        HStack {
                            if selectedFolderFilter == tagItem.id { Image(systemName: "checkmark") }
                            Text("[\(tagItem.title)] (\(tagItem.routineCount))")
                        }
                    }
                }
            }

            if unassignedCount > 0 {
                Divider()
                Button(action: { selectedFolderFilter = "unassigned" }) {
                    HStack {
                        if selectedFolderFilter == "unassigned" { Image(systemName: "checkmark") }
                        Text("Unassigned (\(unassignedCount))")
                    }
                }
            }
        } label: {
            HStack(spacing: 5) {
                Image(systemName: selectedFolderFilter.hasPrefix("tag:") ? "tag" : "folder")
                    .foregroundColor(selectedFolderFilter != "all" ? state.currentTheme.actionTint : .secondary)
                Text(currentFolderTitle)
                    .font(.cadenceSystem(size: 11, weight: selectedFolderFilter != "all" ? .bold : .medium))
                    .foregroundColor(selectedFolderFilter != "all" ? state.currentTheme.actionTint : .primary)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 4.5)
            .background(state.currentTheme.cardSurface)
            .cornerRadius(6)
            .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
        .help("Filter by Hevy Routine Folder or Category Tag (e.g. Home DB, Gym Machine, Dumbbell)")
    }

    private var sortControlMenu: some View {
        HStack(spacing: 3) {
            Menu {
                ForEach(RoutineSortField.allCases) { field in
                    Button(action: {
                        withAnimation(.easeInOut(duration: 0.15)) {
                            sortField = field
                        }
                    }) {
                        HStack {
                            if sortField == field { Image(systemName: "checkmark") }
                            Text(field.rawValue)
                        }
                    }
                }
            } label: {
                HStack(spacing: 4) {
                    Image(systemName: "arrow.up.arrow.down")
                        .font(.cadenceSystem(size: 10))
                        .foregroundColor(sortField != .alphabetical ? state.currentTheme.actionTint : .secondary)
                    Text("Sort: \(sortField.rawValue)")
                        .font(.cadenceSystem(size: 11, weight: sortField != .alphabetical ? .bold : .medium))
                        .foregroundColor(sortField != .alphabetical ? state.currentTheme.actionTint : .primary)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4.5)
                .background(state.currentTheme.cardSurface)
                .cornerRadius(6)
                .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
            }
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .fixedSize()
            .help("Sort routines by Last Taken, Alphabetical, or Modified date")

            Button(action: {
                withAnimation(.easeInOut(duration: 0.15)) {
                    sortAscending.toggle()
                }
            }) {
                Image(systemName: sortAscending ? "arrow.up" : "arrow.down")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(sortAscending ? state.currentTheme.actionTint : .secondary)
                    .padding(5.5)
                    .background(state.currentTheme.cardSurface)
                    .cornerRadius(6)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
            }
            .buttonStyle(.plain)
            .help(sortAscending ? "Sorted Ascending (Click to reverse)" : "Sorted Descending (Click to reverse)")
        }
    }

    private func syncFilterPill(id: String, title: String, count: Int, tint: Color) -> some View {
        let isSelected = (selectedSyncFilter == id)
        return Button(action: {
            withAnimation(.easeInOut(duration: 0.14)) {
                selectedSyncFilter = id
            }
        }) {
            Text("\(title) (\(count))")
                .font(.cadenceSystem(size: 10, weight: isSelected ? .bold : .medium))
                .padding(.horizontal, 7)
                .padding(.vertical, 4)
                .background(isSelected ? tint.opacity(0.18) : Color.primary.opacity(0.05))
                .foregroundColor(isSelected ? tint : .secondary)
                .cornerRadius(5)
                .overlay(
                    RoundedRectangle(cornerRadius: 5)
                        .strokeBorder(isSelected ? tint.opacity(0.35) : Color.clear, lineWidth: 1)
                )
        }
        .buttonStyle(.plain)
    }

    private var syncStatusFilterBar: some View {
        HStack(spacing: 6) {
            syncFilterPill(id: "all", title: "All", count: state.hevyRoutines.count, tint: .secondary)
            if changedCount > 0 {
                syncFilterPill(id: "changed", title: "Changed", count: changedCount, tint: .orange)
            }
            syncFilterPill(id: "new", title: "New", count: newCount, tint: .cyan)
            if syncedCount > 0 {
                syncFilterPill(id: "synced", title: "Synced", count: syncedCount, tint: .green)
            }
        }
    }

    private var routineSearchField: some View {
        HStack(spacing: 6) {
            Image(systemName: "magnifyingglass")
                .font(.cadenceSystem(size: 11))
                .foregroundColor(isSearchFocused ? state.currentTheme.actionTint : .secondary)
            TextField("Search routine titles, exercises, notes...", text: $searchText)
                .textFieldStyle(.plain)
                .font(.cadenceSystem(size: 11))
                .focused($isSearchFocused)
            if !searchText.isEmpty {
                Button(action: {
                    searchText = ""
                }) {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundColor(.cadenceSecondaryText)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 4.5)
        .background(state.currentTheme.cardSurface)
        .cornerRadius(6)
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(isSearchFocused ? state.currentTheme.actionTint.opacity(0.7) : state.currentTheme.cardBorder(isSelected: false), lineWidth: isSearchFocused ? 1.5 : 1))
        .help("Search routine titles, exercises, and notes (⌘F)")
    }

    private var hevyRoutinesTableCard: some View {
        let routines = filteredRoutines
        return VStack(alignment: .leading, spacing: spacing.innerSpacing) {
            HStack {
                Image(systemName: "list.bullet.rectangle.fill")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(state.currentTheme.actionTint)
                Text("CONTINUUM FIT ROUTINES (\(routines.count))")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Spacer()
                Text("Organized by Hevy folders with living sync delta detection")
                    .font(.cadenceCaption2)
                    .foregroundColor(.cadenceSecondaryText)
                Button(action: {
                    if let url = URL(string: "https://hevy.com/routines") {
                        NSWorkspace.shared.open(url)
                    }
                }) {
                    HStack(spacing: 3) {
                        Text("Hevy Web")
                            .font(.cadenceSystem(size: 8.5, weight: .semibold))
                        Image(systemName: "arrow.up.right")
                            .font(.cadenceSystem(size: 7, weight: .bold))
                    }
                }
                .buttonStyle(.bordered)
                .controlSize(.mini)
                .help("Open Hevy routines dashboard in browser")
            }

            // Folder Filter Dropdown, Search Bar, and Sort Controls
            HStack(spacing: 8) {
                folderDropdownMenu
                routineSearchField
                sortControlMenu
            }

            // Sync Status Filter Pills + Bulk Selection Toolbar (merged row)
            FlowLayout(horizontalSpacing: 12, verticalSpacing: 6) {
                syncStatusFilterBar
                HevyRoutineBulkToolbar(
                    state: state,
                    isSelectionMode: $isSelectionMode,
                    selectedRoutineIds: $selectedRoutineIds,
                    allRoutines: state.hevyRoutines,
                    visibleRoutines: routines,
                    isDeletingBulk: $isDeletingBulk,
                    bulkDeleteProgressText: $bulkDeleteProgressText,
                    deleteNoticeMessage: $deleteNoticeMessage,
                    showDeleteNotice: $showDeleteNotice
                )
            }

            if routines.isEmpty {
                VStack(spacing: 6) {
                    Image(systemName: "dumbbell")
                        .font(.cadenceSystem(size: 20))
                        .foregroundColor(.secondary.opacity(0.4))
                    Text("No routines match the current folder or sync filter.")
                        .font(.cadenceSystem(size: 11))
                        .foregroundColor(.cadenceSecondaryText)
                    Button("Reset Filters") {
                        selectedFolderFilter = "all"
                        selectedSyncFilter = "all"
                        searchText = ""
                    }
                    .font(.cadenceSystem(size: 10))
                    .buttonStyle(.link)
                }
                .frame(maxWidth: .infinity)
                .padding(.vertical, 24)
            } else {
                VStack(spacing: 8) {
                    ForEach(routines) { routine in
                        HevyRoutineRowView(
                            state: state,
                            routine: routine,
                            isFolderFilterAll: selectedFolderFilter == "all",
                            curatingRoutineId: $curatingRoutineId,
                            curationSuccessNotice: $curationSuccessNotice,
                            deleteNoticeMessage: $deleteNoticeMessage,
                            showDeleteNotice: $showDeleteNotice,
                            isSelectionMode: isSelectionMode,
                            isSelected: selectedRoutineIds.contains(routine.id),
                            onToggleSelection: {
                                if selectedRoutineIds.contains(routine.id) {
                                    selectedRoutineIds.remove(routine.id)
                                } else {
                                    selectedRoutineIds.insert(routine.id)
                                }
                            }
                        )
                    }
                }
            }
        }
        .padding(spacing.cardPadding)
        .themeCard(theme: state.currentTheme)
    }
}
