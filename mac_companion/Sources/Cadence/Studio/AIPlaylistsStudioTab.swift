import SwiftUI

public struct AIPlaylistsStudioTab: View {
    @ObservedObject var state: AppStateManager
    @Environment(\.cadenceStudioSpacing) private var spacing
    @State private var selectedPlaylistKey: String? = nil
    @State private var selectedArchiveId: String? = nil
    @State private var isRefreshing: Bool = false
    @State private var repushNoticeMessage: String? = nil
    @State private var showRepushNotice: Bool = false
    @State private var deleteNoticeMessage: String? = nil
    @State private var showDeleteNotice: Bool = false
    @State private var copiedPromptNoticeKey: String? = nil
    @State private var isSelectionMode: Bool = false
    @State private var selectedKeysForDeletion: Set<String> = []
    @State private var showBulkDeleteConfirm: Bool = false
    @State private var isDeletingBulk: Bool = false
    @State private var isArchiveSelectionMode: Bool = false
    @State private var selectedArchiveIdsForDeletion: Set<String> = []
    @State private var showBulkArchiveDeleteConfirm: Bool = false
    @State private var showSingleArchiveDeleteConfirm: Bool = false
    @State private var archiveToDelete: ArchivedPlaylistItem? = nil
    @State private var showClearAllArchiveConfirm: Bool = false
    @State private var isDeletingArchiveBulk: Bool = false
    @State private var sortField: PlaylistSortField = .date
    @State private var sortAscending: Bool = false
    @AppStorage("cadence.ai_playlists.active.split_width") private var activeSidebarSplitWidth: Double = 380.0
    @AppStorage("cadence.ai_playlists.archive.split_width") private var archiveSidebarSplitWidth: Double = 340.0
    @State private var repushArchiveTarget: ArchivedPlaylistItem? = nil
    @State private var repushCustomTitle: String = ""
    @State private var showRepushModal: Bool = false

    public init(state: AppStateManager) {
        self.state = state
    }

    private var activePlaylists: [ActiveAIPlaylistItem] {
        state.stagingService.activeAIPlaylists
    }

    private var sortedActivePlaylists: [ActiveAIPlaylistItem] {
        activePlaylists.sorted { a, b in
            switch sortField {
            case .date:
                if a.effectiveDateTimestamp != b.effectiveDateTimestamp {
                    return sortAscending
                        ? a.effectiveDateTimestamp < b.effectiveDateTimestamp
                        : a.effectiveDateTimestamp > b.effectiveDateTimestamp
                }
                return a.title.localizedCaseInsensitiveCompare(b.title) == .orderedAscending
            case .name:
                let comp = a.title.localizedCaseInsensitiveCompare(b.title)
                if comp != .orderedSame {
                    return sortAscending ? comp == .orderedAscending : comp == .orderedDescending
                }
                return a.effectiveDateTimestamp > b.effectiveDateTimestamp
            }
        }
    }

    private var sortedArchivedPlaylists: [ArchivedPlaylistItem] {
        state.archivedPlaylists.sorted { a, b in
            switch sortField {
            case .date:
                if a.pushedAt != b.pushedAt {
                    return sortAscending ? a.pushedAt < b.pushedAt : a.pushedAt > b.pushedAt
                }
                return a.title.localizedCaseInsensitiveCompare(b.title) == .orderedAscending
            case .name:
                let comp = a.title.localizedCaseInsensitiveCompare(b.title)
                if comp != .orderedSame {
                    return sortAscending ? comp == .orderedAscending : comp == .orderedDescending
                }
                return a.pushedAt > b.pushedAt
            }
        }
    }

    private var selectedPlaylist: ActiveAIPlaylistItem? {
        if let key = selectedPlaylistKey, let found = sortedActivePlaylists.first(where: { $0.ratingKey == key }) {
            return found
        }
        return sortedActivePlaylists.first
    }

    /// Selects the archive entry a history row asked for (one-shot; waits until the list has loaded).
    private func focusPendingArchive() {
        guard let id = state.pendingArchiveFocusId,
              let item = state.archivedPlaylists.first(where: { $0.archiveId == id }) else { return }
        selectedArchiveId = id
        state.stagingService.fetchPlaylistTracks(ratingKey: item.archiveId, title: item.title)
        state.pendingArchiveFocusId = nil
    }

    private var selectedArchive: ArchivedPlaylistItem? {
        if let aid = selectedArchiveId, let found = sortedArchivedPlaylists.first(where: { $0.archiveId == aid }) {
            return found
        }
        return sortedArchivedPlaylists.first
    }

    public var body: some View {
        VStack(spacing: 0) {
            // Top Toolbar
            HStack(spacing: 12) {
                Image(systemName: "music.note.list")
                    .font(.cadenceSystem(size: 12, weight: .bold))
                    .foregroundColor(state.currentTheme.actionTint)

                Text("AI PLAYLISTS")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)

                // Mode Selector: Staged Queue vs Active on Server vs Generation Archive
                Picker("", selection: $state.playlistsStudioSegment) {
                    HStack(spacing: 4) {
                        Text("Staged Queue (\(state.pendingPlaylist != nil ? 1 : 0))")
                        if state.pendingPlaylist != nil {
                            Circle()
                                .fill(Color.green)
                                .frame(width: 6, height: 6)
                        }
                    }
                    .tag(0)

                    Text("Active on Server (\(activePlaylists.count))").tag(1)
                    Text("Generation Archive (\(state.archivedPlaylists.count))").tag(2)
                }
                .pickerStyle(.segmented)
                .frame(width: 480)

                Spacer()

                Button(action: {
                    isRefreshing = true
                    state.stagingService.fetchActivePlaylists()
                    state.fetchArchivedPlaylists()
                    DispatchQueue.main.asyncAfter(deadline: .now() + 1.0) {
                        isRefreshing = false
                    }
                }) {
                    HStack(spacing: 4) {
                        Image(systemName: "arrow.clockwise")
                        Text(isRefreshing ? "Refreshing..." : "Refresh")
                    }
                    .font(.cadenceSystem(size: 10))
                }
                .buttonStyle(.plain)
                .disabled(isRefreshing)
            }
            .padding(.horizontal, 20)
            .padding(.top, 14)
            .padding(.bottom, 12)

            Divider()

            if state.isGenerating || state.isGeneratingDailyPulse {
                CurationSynthesisBannerView(state: state) {
                    PlaylistPreviewWindowController.shared.show(state: state)
                }
                .padding(.horizontal, 20)
                .padding(.top, 12)
                .transition(.opacity.combined(with: .move(edge: .top)))
            }

            switch state.playlistsStudioSegment {
            case 0:
                stagedQueueBrowser
            case 1:
                activePlaylistsBrowser
            default:
                archivedPlaylistsBrowser
            }
        }
        .alert("Re-push Status", isPresented: $showRepushNotice) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(repushNoticeMessage ?? "")
        }
        .alert("Deletion Status", isPresented: $showDeleteNotice) {
            Button("OK", role: .cancel) { }
        } message: {
            Text(deleteNoticeMessage ?? "")
        }
        .alert("Bulk Delete Playlists?", isPresented: $showBulkDeleteConfirm) {
            Button("Cancel", role: .cancel) { }
            Button("Delete \(selectedKeysForDeletion.count) Everywhere", role: .destructive) {
                performBulkDeletion()
            }
        } message: {
            Text("Are you sure you want to delete \(selectedKeysForDeletion.count) selected playlist(s) across all active music servers (\(state.enabledServersSummary))? This action cannot be undone.")
        }
        .alert("Delete Selected Archives?", isPresented: $showBulkArchiveDeleteConfirm) {
            Button("Cancel", role: .cancel) { }
            Button("Delete \(selectedArchiveIdsForDeletion.count) Archived Mixes", role: .destructive) {
                performBulkArchiveDeletion()
            }
        } message: {
            Text("Are you sure you want to permanently delete \(selectedArchiveIdsForDeletion.count) selected playlist(s) from the generation archive? This will not remove playlists already active on your server.")
        }
        .alert("Delete Archived Playlist?", isPresented: $showSingleArchiveDeleteConfirm) {
            Button("Cancel", role: .cancel) { }
            Button("Delete", role: .destructive) {
                if let item = archiveToDelete {
                    performSingleArchiveDeletion(item)
                }
            }
        } message: {
            Text("Permanently delete '\(archiveToDelete?.title ?? "this playlist")' from the generation archive?")
        }
        .alert("Clear Entire Archive?", isPresented: $showClearAllArchiveConfirm) {
            Button("Cancel", role: .cancel) { }
            Button("Clear All (\(state.archivedPlaylists.count))", role: .destructive) {
                performClearAllArchive()
            }
        } message: {
            Text("Are you sure you want to clear all \(state.archivedPlaylists.count) archived generation records? Playlists already active on your music server will not be deleted.")
        }
        .sheet(isPresented: $showRepushModal) {
            if let target = repushArchiveTarget {
                VStack(alignment: .leading, spacing: 14) {
                    HStack {
                        Image(systemName: "arrow.up.circle.fill")
                            .font(.cadenceSystem(size: 16))
                            .foregroundColor(state.currentTheme.actionTint)
                        Text("Re-push Playlist to Server")
                            .font(.headline)
                        Spacer()
                    }

                    Text("Customize the playlist title before publishing back to your active media servers.")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)

                    VStack(alignment: .leading, spacing: 6) {
                        Text("Playlist Title")
                            .font(.caption.weight(.semibold))
                        TextField("Title", text: $repushCustomTitle)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                    }

                    HStack(spacing: 6) {
                        Image(systemName: "music.note.list")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                        Text("\(target.trackCount) tracks • \(target.durationMs / 60000)m • Curated on \(formatPushedAt(target.pushedAt))")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                    }

                    Divider()

                    HStack {
                        Button("Cancel") {
                            showRepushModal = false
                        }
                        .keyboardShortcut(.cancelAction)

                        Spacer()

                        Button(action: {
                            let titleOverride = repushCustomTitle.trimmingCharacters(in: .whitespacesAndNewlines)
                            showRepushModal = false
                            state.repushArchivedPlaylist(archiveId: target.archiveId, titleOverride: titleOverride) { success, msg in
                                repushNoticeMessage = msg
                                showRepushNotice = true
                            }
                        }) {
                            HStack(spacing: 4) {
                                Image(systemName: "arrow.up.circle.fill")
                                Text("Push to Server")
                            }
                        }
                        .buttonStyle(.borderedProminent)
                        .tint(state.currentTheme.actionTint)
                        .keyboardShortcut(.defaultAction)
                    }
                }
                .padding(20)
                .frame(width: 440)
            }
        }
        .onAppear {
            state.stagingService.fetchActivePlaylists()
            state.fetchArchivedPlaylists()
            if let first = activePlaylists.first {
                selectedPlaylistKey = first.ratingKey
                state.stagingService.fetchPlaylistTracks(ratingKey: first.ratingKey, title: first.title)
            }
            if let firstArch = state.archivedPlaylists.first {
                selectedArchiveId = firstArch.archiveId
                state.stagingService.fetchPlaylistTracks(ratingKey: firstArch.archiveId, title: firstArch.title)
            }
            focusPendingArchive()
        }
        .onChange(of: state.pendingArchiveFocusId) { _ in focusPendingArchive() }
        .onChange(of: state.archivedPlaylists) { _ in focusPendingArchive() }
        .onChange(of: activePlaylists) { newPlaylists in
            if let key = selectedPlaylistKey {
                if !newPlaylists.contains(where: { $0.ratingKey == key }) {
                    if let first = newPlaylists.first {
                        selectedPlaylistKey = first.ratingKey
                        state.stagingService.fetchPlaylistTracks(ratingKey: first.ratingKey, title: first.title)
                    } else {
                        selectedPlaylistKey = nil
                    }
                }
            } else if let first = newPlaylists.first {
                selectedPlaylistKey = first.ratingKey
                state.stagingService.fetchPlaylistTracks(ratingKey: first.ratingKey, title: first.title)
            }
        }
        .onChange(of: state.archivedPlaylists) { newArchives in
            if let aid = selectedArchiveId {
                if !newArchives.contains(where: { $0.archiveId == aid }) {
                    if let first = newArchives.first {
                        selectedArchiveId = first.archiveId
                        state.stagingService.fetchPlaylistTracks(ratingKey: first.archiveId, title: first.title)
                    } else {
                        selectedArchiveId = nil
                    }
                }
            } else if let first = newArchives.first {
                selectedArchiveId = first.archiveId
                state.stagingService.fetchPlaylistTracks(ratingKey: first.archiveId, title: first.title)
            }
        }
    }

    // MARK: - Staged Suggestions Queue Browser
    private var stagedQueueBrowser: some View {
        Group {
            if let pending = state.pendingPlaylist {
                ScrollView {
                    VStack(alignment: .leading, spacing: 14) {
                        stagedDetailHeader(pending)
                        Divider()
                        stagedTracksList(pending)
                        StagedQueueSection(state: state)
                    }
                    .padding(spacing.outerPadding)
                    .frame(maxWidth: .infinity, alignment: .topLeading)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
                .background(state.currentTheme.canvasSurface)
            } else {
                VStack(spacing: 0) {
                    StagedQueueEmptyView(state: state)
                    StagedQueueSection(state: state)
                }
            }
        }
    }

    private func stagedDetailHeader(_ pending: PendingPlaylistSummary) -> some View {
        let durMin = Int(pending.durationMinutes)
        let hasDual = pending.alternativeModel != nil && !pending.alternativeTracks.isEmpty
        let activeModel = LLMProvider.label(pending.model)
        let pushLabel = state.pushButtonLabel(candidateModel: hasDual ? activeModel : nil)

        return VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 4) {
                    HStack(spacing: 6) {
                        Circle()
                            .fill(Color.green)
                            .frame(width: 8, height: 8)

                        Text("STAGED SUGGESTION AWAITING REVIEW")
                            .font(.cadenceSystem(size: 9.5, weight: .bold))
                            .foregroundColor(.green)

                        if !pending.model.isEmpty {
                            Text(pending.model)
                                .font(.cadenceSystem(size: 8.5, weight: .bold))
                                .padding(.horizontal, 5)
                                .padding(.vertical, 1.5)
                                .background(state.currentTheme.badgeFill(isSecondary: true))
                                .foregroundColor(state.currentTheme.badgeText(isSecondary: true))
                                .cornerRadius(3.5)
                        }
                    }

                    Text(pending.title)
                        .font(.title2.bold())

                    HStack(spacing: 6) {
                        Text("\(pending.tracks.count) tracks · ~\(durMin)m duration (Target: \(pending.targetDurationMinutes)m)")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                    }
                }

                Spacer()

                HStack(spacing: 8) {
                    // Floating Editor / Shootout Review
                    Button(action: {
                        PlaylistPreviewWindowController.shared.show(state: state)
                    }) {
                        HStack(spacing: 4) {
                            Image(systemName: "slider.horizontal.3")
                            Text(hasDual ? "Review & Compare" : "Open Full Editor")
                        }
                        .font(.cadenceSystem(size: 11, weight: .medium))
                    }
                    .buttonStyle(.bordered)
                    .tint(state.currentTheme.buttonBorderTint)
                    .controlSize(.small)

                    // Re-roll
                    Button(action: {
                        state.regeneratePendingPlaylist()
                    }) {
                        HStack(spacing: 4) {
                            if state.isGenerating {
                                ProgressView().controlSize(.mini)
                            } else {
                                Image(systemName: "arrow.triangle.2.circlepath")
                            }
                            Text("Re-roll")
                        }
                        .font(.cadenceSystem(size: 11, weight: .medium))
                    }
                    .buttonStyle(.bordered)
                    .tint(state.currentTheme.buttonBorderTint)
                    .controlSize(.small)
                    .disabled(state.isGenerating)

                    // Primary Push Button
                    Button(action: {
                        state.pushPendingPlaylist()
                    }) {
                        HStack(spacing: 4) {
                            if state.isPushing {
                                ProgressView().controlSize(.mini)
                                Text("Pushing...")
                            } else {
                                Image(systemName: "arrow.up.circle.fill")
                                Text(pushLabel)
                            }
                        }
                        .font(.cadenceSystem(size: 11, weight: .bold))
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(state.currentTheme.actionTint)
                    .controlSize(.small)
                    .disabled(state.isPushing)

                    // Dual Shootout Push Both
                    if hasDual {
                        Button(action: {
                            state.pushBothPlaylists()
                        }) {
                            Text("Push Both")
                                .font(.cadenceSystem(size: 11, weight: .semibold))
                        }
                        .buttonStyle(.bordered)
                        .tint(state.currentTheme.buttonBorderTint)
                        .controlSize(.small)
                        .disabled(state.isPushing)
                    }

                    // Discard
                    DestructiveActionButton(
                        title: "",
                        iconName: "trash",
                        confirmationTitle: "Discard Staged Suggestion?",
                        confirmationMessage: "Are you sure you want to discard this staged draft? It has not been pushed to your servers yet.",
                        confirmButtonTitle: "Discard Draft",
                        style: .iconOnly,
                        size: .small,
                        action: {
                            withAnimation {
                                state.clearPendingPlaylist()
                            }
                        }
                    )
                    .help("Discard staged playlist draft")
                }
            }

            // Rationale and Prompt Card
            if !pending.rationale.isEmpty || !pending.prompt.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text("AI DJ RATIONALE & SOURCE PROMPT")
                            .font(.cadenceSystem(size: 9.5, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                        Spacer()
                        if !pending.prompt.isEmpty {
                            Button(action: {
                                copyToClipboard(text: pending.prompt, key: "staged_prompt")
                            }) {
                                HStack(spacing: 3.5) {
                                    Image(systemName: copiedPromptNoticeKey == "staged_prompt" ? "checkmark" : "doc.on.doc")
                                    Text(copiedPromptNoticeKey == "staged_prompt" ? "Copied Prompt!" : "Copy Prompt")
                                }
                                .font(.cadenceSystem(size: 9.5, weight: .medium))
                                .foregroundColor(copiedPromptNoticeKey == "staged_prompt" ? .green : state.currentTheme.actionTint)
                            }
                            .buttonStyle(.plain)
                            .help("Copy source prompt to clipboard")
                        }
                    }

                    if !pending.rationale.isEmpty {
                        Text(pending.rationale)
                            .font(.cadenceSystem(size: 11))
                            .foregroundColor(.primary.opacity(0.9))
                            .textSelection(.enabled)
                    }

                    if !pending.prompt.isEmpty {
                        Text("Source Prompt: \"\(pending.prompt)\"")
                            .font(.cadenceSystem(size: 10.5))
                            .italic()
                            .foregroundColor(.cadenceSecondaryText)
                            .textSelection(.enabled)
                    }
                }
                .padding(12)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface))
            }
        }
    }

    private func stagedTracksList(_ pending: PendingPlaylistSummary) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("STAGED TRACKLIST (\(pending.tracks.count))")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Spacer()
            }

            VStack(spacing: 6) {
                ForEach(0..<pending.tracks.count, id: \.self) { idx in
                    let track = pending.tracks[idx]
                    trackRowView(track: track, index: idx)
                }
            }
        }
    }

    // MARK: - Sort Controls
    private var sortControlMenu: some View {
        HStack(spacing: 3) {
            Menu {
                ForEach(PlaylistSortField.allCases) { field in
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
                        .foregroundColor(state.currentTheme.actionTint)
                    Text("Sort: \(sortField.rawValue)")
                        .font(.cadenceSystem(size: 11, weight: .bold))
                        .foregroundColor(state.currentTheme.actionTint)
                }
                .padding(.horizontal, 7)
                .padding(.vertical, 4.5)
                .background(state.currentTheme.cardSurface)
                .cornerRadius(6)
                .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
            }
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .fixedSize()
            .help("Sort playlists by Date or Name")

            Button(action: {
                withAnimation(.easeInOut(duration: 0.15)) {
                    sortAscending.toggle()
                }
            }) {
                Image(systemName: sortAscending ? "arrow.up" : "arrow.down")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(state.currentTheme.actionTint)
                    .padding(5.5)
                    .background(state.currentTheme.cardSurface)
                    .cornerRadius(6)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
            }
            .buttonStyle(.plain)
            .help(sortAscending ? "Sorted Ascending (Click to reverse)" : "Sorted Descending (Click to reverse)")
        }
    }

    // MARK: - Active Playlists Browser
    private var activePlaylistsBrowser: some View {
        Group {
            if activePlaylists.isEmpty {
                ActivePlaylistsEmptyStateView(
                    error: state.playlistsLoadError,
                    onRetry: { state.fetchActivePlaylists() }
                )
            } else {
                HStack(spacing: 0) {
                    // Left Pane: Playlists List with Bulk Select Header
                    VStack(spacing: 0) {
                        // Bulk Selection Toolbar
                        HStack(spacing: 8) {
                            Button(action: {
                                withAnimation(.easeInOut(duration: 0.2)) {
                                    isSelectionMode.toggle()
                                    if !isSelectionMode {
                                        selectedKeysForDeletion.removeAll()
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
                            .controlSize(.mini)

                            if isSelectionMode {
                                Menu {
                                    Button("Select All (\(activePlaylists.count))") {
                                        selectedKeysForDeletion = Set(activePlaylists.map { $0.ratingKey })
                                    }
                                    Button("Select [Continuum Fit]") {
                                        let hevyKeys = activePlaylists.filter { $0.title.hasPrefix("[Continuum Fit]") || $0.title.hasPrefix("[Pulse Hevy]") }.map { $0.ratingKey }
                                        selectedKeysForDeletion.formUnion(hevyKeys)
                                    }
                                    Button("Select [Continuum AI]") {
                                        let aiKeys = activePlaylists.filter { $0.title.hasPrefix("[Continuum AI]") || $0.title.hasPrefix("[Pulse AI]") }.map { $0.ratingKey }
                                        selectedKeysForDeletion.formUnion(aiKeys)
                                    }
                                    Button("Select [Cadence] / Daily") {
                                        let dailyKeys = activePlaylists.filter { $0.title.hasPrefix("[Cadence]") || $0.title.hasPrefix("[Pulse Daily]") }.map { $0.ratingKey }
                                        selectedKeysForDeletion.formUnion(dailyKeys)
                                    }
                                    Divider()
                                    Button("Clear Selection") {
                                        selectedKeysForDeletion.removeAll()
                                    }
                                } label: {
                                    Text("Filter ▾")
                                        .font(.cadenceSystem(size: 10, weight: .medium))
                                        .foregroundColor(.cadenceSecondaryText)
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(Color.primary.opacity(0.06))
                                        .cornerRadius(4)
                                }
                                .menuStyle(.borderlessButton)
                                .menuIndicator(.hidden)
                                .fixedSize()

                                if !selectedKeysForDeletion.isEmpty {
                                    Text("\(selectedKeysForDeletion.count) selected")
                                        .font(.cadenceSystem(size: 9.5, weight: .semibold))
                                        .foregroundColor(state.currentTheme.actionTint)
                                        .lineLimit(1)
                                        .fixedSize()
                                }
                            } else {
                                PlaylistRosterLimitChip(state: state, titles: activePlaylists.map(\.title))
                            }

                            Spacer(minLength: 4)

                            sortControlMenu
                        }
                        .padding(.horizontal, 10)
                        .padding(.vertical, 7)
                        .background(state.currentTheme.cardSurface.opacity(0.6))

                        Divider()

                        ScrollView {
                            VStack(spacing: 6) {
                                ForEach(sortedActivePlaylists) { pl in
                                    let isSelected = (selectedPlaylist?.ratingKey == pl.ratingKey)
                                    let isChecked = selectedKeysForDeletion.contains(pl.ratingKey)

                                    HStack(spacing: 6) {
                                        if isSelectionMode {
                                            Button(action: {
                                                toggleKeySelection(pl.ratingKey)
                                            }) {
                                                Image(systemName: isChecked ? "checkmark.square.fill" : "square")
                                                    .font(.cadenceSystem(size: 13))
                                                    .foregroundColor(isChecked ? state.currentTheme.actionTint : .secondary)
                                            }
                                            .buttonStyle(.plain)
                                            .padding(.leading, 2)
                                        }

                                        Button(action: {
                                            if isSelectionMode {
                                                toggleKeySelection(pl.ratingKey)
                                            } else {
                                                selectedPlaylistKey = pl.ratingKey
                                                state.stagingService.fetchPlaylistTracks(ratingKey: pl.ratingKey, title: pl.title)
                                            }
                                        }) {
                                            playlistRow(pl, isSelected: isSelected)
                                        }
                                        .buttonStyle(.plain)
                                    }
                                }
                            }
                            .padding(12)
                        }

                        // Sticky Bulk Action Footer
                        if isSelectionMode && !selectedKeysForDeletion.isEmpty {
                            Divider()
                            HStack {
                                Button(action: {
                                    showBulkDeleteConfirm = true
                                }) {
                                    HStack(spacing: 5) {
                                        if isDeletingBulk {
                                            ProgressView().controlSize(.mini)
                                            Text("Deleting...")
                                        } else {
                                            Image(systemName: "trash.fill")
                                            Text("Delete Selected (\(selectedKeysForDeletion.count))")
                                        }
                                    }
                                    .font(.cadenceSystem(size: 11, weight: .semibold))
                                }
                                .buttonStyle(.borderedProminent)
                                .tint(.red)
                                .controlSize(.small)
                                .disabled(isDeletingBulk)

                                Spacer()

                                Button("Deselect All") {
                                    selectedKeysForDeletion.removeAll()
                                }
                                .font(.cadenceSystem(size: 10))
                                .buttonStyle(.plain)
                                .foregroundColor(.cadenceSecondaryText)
                            }
                            .padding(.horizontal, 12)
                            .padding(.vertical, 8)
                            .background(state.currentTheme.cardSurface)
                        }
                    }
                    .frame(width: max(state.textScale.scaledDimension(280, incrementPerStep: 14), min(activeSidebarSplitWidth, 650)))
                    .background(state.currentTheme.cardSurface.opacity(0.3))

                    // Persistent Custom Drag Divider Handle (Ghost Bar decoupled architecture)
                    SmoothSplitDivider(committedWidth: $activeSidebarSplitWidth, minWidth: state.textScale.scaledDimension(280, incrementPerStep: 14), maxWidth: 650, defaultWidth: 380)

                    // Right Pane: Detail View
                    ScrollView {
                        VStack(alignment: .leading, spacing: 14) {
                            if let pl = selectedPlaylist {
                                playlistDetailHeader(pl)
                                Divider()
                                playlistTracksList(key: pl.ratingKey, trackCount: pl.trackCount)
                            } else {
                                emptySelectionDetail(message: "Select a playlist from the list on the left to inspect its tracklist.")
                            }
                        }
                        .padding(spacing.cardPadding)
                        .frame(maxWidth: .infinity, alignment: .topLeading)
                    }
                    .frame(minWidth: 400, maxWidth: .infinity, maxHeight: .infinity)
                    .background(state.currentTheme.canvasSurface)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
    }

    // MARK: - Generation Archive Browser
    private var archivedPlaylistsBrowser: some View {
        Group {
            if state.archivedPlaylists.isEmpty {
                VStack(spacing: 8) {
                    Spacer()
                    Image(systemName: "archivebox")
                        .font(.cadenceSystem(size: 32))
                        .foregroundColor(.secondary.opacity(0.3))
                    Text("No generation archives found.")
                        .font(.headline)
                        .foregroundColor(.cadenceSecondaryText)
                    Text("Continuum automatically maintains a rolling archive of your last 50 generated playlists here so you can re-push them anytime.")
                        .font(.caption)
                        .foregroundColor(.secondary.opacity(0.8))
                    Spacer()
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else {
                HStack(spacing: 0) {
                    // Left Pane: Archived List
                    VStack(spacing: 0) {
                        HStack(spacing: 8) {
                            Button(isArchiveSelectionMode ? "Done" : "Select") {
                                withAnimation(.easeInOut(duration: 0.15)) {
                                    isArchiveSelectionMode.toggle()
                                    if !isArchiveSelectionMode {
                                        selectedArchiveIdsForDeletion.removeAll()
                                    }
                                }
                            }
                            .font(.cadenceSystem(size: 10, weight: .semibold))
                            .buttonStyle(.bordered)
                            .controlSize(.mini)

                            if isArchiveSelectionMode {
                                Menu {
                                    Button("Select All (\(state.archivedPlaylists.count))") {
                                        selectedArchiveIdsForDeletion = Set(state.archivedPlaylists.map { $0.archiveId })
                                    }
                                    Button("Select [Cadence] / Daily") {
                                        let ids = state.archivedPlaylists.filter {
                                            $0.title.hasPrefix("[Continuum] - Flow")
                                            || $0.title.hasPrefix("[Continuum] - Daily")
                                            || $0.title == "[Cadence]"
                                            || $0.title.hasPrefix("[Pulse Daily]")
                                        }.map { $0.archiveId }
                                        selectedArchiveIdsForDeletion.formUnion(ids)
                                    }
                                    Button("Select [Continuum AI]") {
                                        let ids = state.archivedPlaylists.filter { $0.title.hasPrefix("[Continuum AI]") || $0.title.hasPrefix("[Pulse AI]") }.map { $0.archiveId }
                                        selectedArchiveIdsForDeletion.formUnion(ids)
                                    }
                                    Button("Select [Continuum Fit]") {
                                        let ids = state.archivedPlaylists.filter { $0.title.hasPrefix("[Continuum Fit]") || $0.title.hasPrefix("[Pulse Hevy]") }.map { $0.archiveId }
                                        selectedArchiveIdsForDeletion.formUnion(ids)
                                    }
                                    Divider()
                                    Button("Deselect All") {
                                        selectedArchiveIdsForDeletion.removeAll()
                                    }
                                    Divider()
                                    Button("Clear Entire Archive...", role: .destructive) {
                                        showClearAllArchiveConfirm = true
                                    }
                                } label: {
                                    Text("Filter ▾")
                                        .font(.cadenceSystem(size: 10, weight: .medium))
                                        .foregroundColor(.cadenceSecondaryText)
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 2)
                                        .background(Color.primary.opacity(0.06))
                                        .cornerRadius(4)
                                }
                                .menuStyle(.borderlessButton)
                                .menuIndicator(.hidden)
                                .fixedSize()

                                if !selectedArchiveIdsForDeletion.isEmpty {
                                    Text("\(selectedArchiveIdsForDeletion.count) selected")
                                        .font(.cadenceSystem(size: 9.5, weight: .semibold))
                                        .foregroundColor(state.currentTheme.actionTint)
                                        .lineLimit(1)
                                        .fixedSize()
                                }
                            } else {
                                Text("\(state.archivedPlaylists.count) archived")
                                    .font(.cadenceSystem(size: 9.5))
                                    .foregroundColor(.cadenceSecondaryText)
                            }

                            Spacer(minLength: 4)

                            sortControlMenu
                        }
                        .padding(.horizontal, 10)
                        .padding(.vertical, 7)
                        .background(state.currentTheme.cardSurface.opacity(0.6))

                        Divider()

                        ScrollView {
                            VStack(spacing: 6) {
                                ForEach(sortedArchivedPlaylists) { arch in
                                    let isSelected = (selectedArchive?.archiveId == arch.archiveId)
                                    let isChecked = selectedArchiveIdsForDeletion.contains(arch.archiveId)

                                    HStack(spacing: 6) {
                                        if isArchiveSelectionMode {
                                            Button(action: {
                                                toggleArchiveIdSelection(arch.archiveId)
                                            }) {
                                                Image(systemName: isChecked ? "checkmark.square.fill" : "square")
                                                    .font(.cadenceSystem(size: 13))
                                                    .foregroundColor(isChecked ? state.currentTheme.actionTint : .secondary)
                                            }
                                            .buttonStyle(.plain)
                                            .padding(.leading, 2)
                                        }

                                        Button(action: {
                                            if isArchiveSelectionMode {
                                                toggleArchiveIdSelection(arch.archiveId)
                                            } else {
                                                selectedArchiveId = arch.archiveId
                                                state.stagingService.fetchPlaylistTracks(ratingKey: arch.archiveId, title: arch.title)
                                            }
                                        }) {
                                            archivedPlaylistRow(arch, isSelected: isSelected)
                                        }
                                        .buttonStyle(.plain)
                                    }
                                }
                            }
                            .padding(12)
                        }

                        // Sticky Bulk Action Footer for Archive
                        if isArchiveSelectionMode && !selectedArchiveIdsForDeletion.isEmpty {
                            Divider()
                            HStack {
                                Button(action: {
                                    showBulkArchiveDeleteConfirm = true
                                }) {
                                    HStack(spacing: 5) {
                                        if isDeletingArchiveBulk {
                                            ProgressView().controlSize(.mini)
                                            Text("Deleting...")
                                        } else {
                                            Image(systemName: "trash.fill")
                                            Text("Delete Selected (\(selectedArchiveIdsForDeletion.count))")
                                        }
                                    }
                                    .font(.cadenceSystem(size: 11, weight: .semibold))
                                }
                                .buttonStyle(.borderedProminent)
                                .tint(.red)
                                .controlSize(.small)
                                .disabled(isDeletingArchiveBulk)

                                Spacer()

                                Button("Deselect All") {
                                    selectedArchiveIdsForDeletion.removeAll()
                                }
                                .font(.cadenceSystem(size: 10))
                                .buttonStyle(.plain)
                                .foregroundColor(.cadenceSecondaryText)
                            }
                            .padding(.horizontal, 12)
                            .padding(.vertical, 8)
                            .background(state.currentTheme.cardSurface)
                        }
                    }
                    .frame(width: max(state.textScale.scaledDimension(280, incrementPerStep: 14), min(archiveSidebarSplitWidth, 650)))
                    .background(state.currentTheme.cardSurface.opacity(0.3))

                    // Persistent Custom Drag Divider Handle (Ghost Bar decoupled architecture)
                    SmoothSplitDivider(committedWidth: $archiveSidebarSplitWidth, minWidth: state.textScale.scaledDimension(280, incrementPerStep: 14), maxWidth: 650, defaultWidth: 340)

                    // Right Pane: Archived Detail & Re-push
                    ScrollView {
                        VStack(alignment: .leading, spacing: 14) {
                            if let arch = selectedArchive {
                                archivedDetailHeader(arch)
                                Divider()
                                playlistTracksList(key: arch.archiveId, trackCount: arch.trackCount)
                            } else {
                                emptySelectionDetail(message: "Select an archived playlist from the list on the left.")
                            }
                        }
                        .padding(spacing.cardPadding)
                        .frame(maxWidth: .infinity, alignment: .topLeading)
                    }
                    .frame(minWidth: 400, maxWidth: .infinity, maxHeight: .infinity)
                    .background(state.currentTheme.canvasSurface)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            }
        }
    }


    private func playlistDetailHeader(_ pl: ActiveAIPlaylistItem) -> some View {
        let durMin = pl.durationMs / 60000
        return VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top) {
                Text(pl.title)
                    .font(.title3.bold())
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .help(pl.title)

                Spacer()

                // Server Presence & Web Open Pills
                if !pl.webUrl.isEmpty {
                    ServerPresencePill(server: pl.destinations.contains("plex") ? "plex" : "web", webUrl: pl.webUrl, isInteractive: true)
                }

                if let navUrlStr = pl.navidromeWebUrl, !navUrlStr.isEmpty, navUrlStr != pl.webUrl {
                    ServerPresencePill(server: "navidrome", webUrl: navUrlStr, isInteractive: true)
                }

                if let jfUrlStr = pl.jellyfinWebUrl, !jfUrlStr.isEmpty, jfUrlStr != pl.webUrl {
                    ServerPresencePill(server: "jellyfin", webUrl: jfUrlStr, isInteractive: true)
                }

                let serversList = pl.destinations.map { $0.capitalized }.joined(separator: " and ")
                let serversStr = serversList.isEmpty ? "your configured music servers" : serversList
                DestructiveActionButton(
                    title: "",
                    iconName: "trash",
                    confirmationTitle: "Delete Playlist?",
                    confirmationMessage: "Are you sure you want to delete '\(pl.title)' from \(serversStr)? This cannot be undone.",
                    confirmButtonTitle: "Delete Everywhere",
                    style: .iconOnly,
                    size: .small,
                    action: {
                        let toDeleteKey = pl.ratingKey
                        let toDeleteTitle = pl.title
                        let remaining = activePlaylists.filter { $0.ratingKey != toDeleteKey }
                        if let next = remaining.first {
                            selectedPlaylistKey = next.ratingKey
                            state.stagingService.fetchPlaylistTracks(ratingKey: next.ratingKey, title: next.title)
                        } else {
                            selectedPlaylistKey = nil
                        }
                        state.deletePlaylist(ratingKey: toDeleteKey, title: toDeleteTitle) { success, msg in
                            deleteNoticeMessage = msg
                            showDeleteNotice = true
                        }
                    }
                )
                .help("Delete playlist across active servers")
            }

            HStack(spacing: 6) {
                Text("\(pl.trackCount) tracks · ~\(durMin)m duration")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .layoutPriority(1)
                let genTs = pl.updatedAt > 0 ? pl.updatedAt : pl.addedAt
                if genTs > 0 {
                    Text("· Last generated \(HevyRoutineDateFormatting.shortLabel(epoch: genTs, includeTime: true))").font(.caption).foregroundColor(.cadenceSecondaryText).lineLimit(1).help("Last generated: \(HevyRoutineDateFormatting.fullTooltip(epoch: genTs))")
                }

                if !pl.destinations.isEmpty {
                    Text("•")
                        .font(.caption)
                        .foregroundColor(.secondary.opacity(0.4))
                    ForEach(pl.destinations, id: \.self) { dest in
                        serverDestinationBadge(destination: dest)
                    }
                }

                if let prov = pl.curationProvenance {
                    Text("•")
                        .font(.caption)
                        .foregroundColor(.secondary.opacity(0.4))
                    Button(action: {
                        CurationProvenanceWindowController.shared.show(provenance: prov, playlistTitle: pl.title)
                    }) {
                        HStack(spacing: 3) {
                            Image(systemName: "chart.line.uptrend.xyaxis.circle.fill")
                            Text("Provenance Audit ↗")
                                .lineLimit(1)
                                .fixedSize()
                        }
                        .font(.cadenceSystem(size: 9.5, weight: .bold))
                        .padding(.horizontal, 5)
                        .padding(.vertical, 2)
                        .background(state.currentTheme.badgeFill())
                        .foregroundColor(state.currentTheme.badgeText())
                        .cornerRadius(4)
                    }
                    .buttonStyle(.plain)
                    .help("Inspect source data attribution, loudness steps, biometrics, and skipped tracks")
                }

                Spacer(minLength: 8)
                ActivePlaylistRatingControl(state: state, playlist: pl)
            }

            if !pl.summary.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text("AI DJ RATIONALE & SOURCE PROMPT")
                            .font(.cadenceSystem(size: 9.5, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                        Spacer()
                        Button(action: {
                            let promptToCopy = extractSourcePrompt(from: pl.summary)
                            copyToClipboard(text: promptToCopy, key: pl.ratingKey)
                        }) {
                            HStack(spacing: 3.5) {
                                Image(systemName: copiedPromptNoticeKey == pl.ratingKey ? "checkmark" : "doc.on.doc")
                                Text(copiedPromptNoticeKey == pl.ratingKey ? "Copied Prompt!" : "Copy Prompt")
                            }
                            .font(.cadenceSystem(size: 9.5, weight: .medium))
                            .foregroundColor(copiedPromptNoticeKey == pl.ratingKey ? .green : state.currentTheme.actionTint)
                        }
                        .buttonStyle(.plain)
                        .help("Copy source prompt to clipboard")
                    }

                    Text(pl.summary)
                        .font(.cadenceSystem(size: 11))
                        .foregroundColor(.primary.opacity(0.9))
                        .textSelection(.enabled)
                }
                .padding(10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface))
            }
        }
    }

    private func archivedDetailHeader(_ arch: ArchivedPlaylistItem) -> some View {
        let durMin = arch.durationMs / 60000
        let dateStr = formatPushedAt(arch.pushedAt)

        return VStack(alignment: .leading, spacing: 8) {
            HStack(alignment: .top) {
                HStack(spacing: 6) {
                    Text(arch.displayTitle)
                        .font(.title3.bold())
                        .lineLimit(1)
                        .truncationMode(.tail)
                        .help(arch.displayTitle)

                    if !arch.model.isEmpty {
                        Text(arch.model)
                            .font(.cadenceSystem(size: 8.5, weight: .bold))
                            .lineLimit(1)
                            .truncationMode(.tail)
                            .padding(.horizontal, 4.5)
                            .padding(.vertical, 1.5)
                            .background(state.currentTheme.badgeFill(isSecondary: true))
                            .foregroundColor(state.currentTheme.badgeText(isSecondary: true))
                            .cornerRadius(3.5)
                            .help(arch.model)
                    }
                }

                Spacer()

                ArchivedDetailToolbarView(
                    arch: arch,
                    state: state,
                    onDelete: {
                        archiveToDelete = arch
                        showSingleArchiveDeleteConfirm = true
                    },
                    onRepush: {
                        repushArchiveTarget = arch
                        repushCustomTitle = arch.title
                        showRepushModal = true
                    },
                    repushNoticeMessage: $repushNoticeMessage,
                    showRepushNotice: $showRepushNotice
                )
            }

            HStack(spacing: 6) {
                Text("\(arch.trackCount) tracks · ~\(durMin)m duration · Archived \(dateStr)")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .help("\(arch.trackCount) tracks · ~\(durMin)m duration · Archived \(dateStr)")

                if let prov = arch.curationProvenance {
                    Text("•")
                        .font(.caption)
                        .foregroundColor(.secondary.opacity(0.4))
                    Button(action: {
                        CurationProvenanceWindowController.shared.show(provenance: prov, playlistTitle: arch.title)
                    }) {
                        HStack(spacing: 3) {
                            Image(systemName: "chart.line.uptrend.xyaxis.circle.fill")
                            Text("Provenance Audit ↗")
                                .lineLimit(1)
                                .fixedSize()
                        }
                        .font(.cadenceSystem(size: 9.5, weight: .bold))
                        .padding(.horizontal, 5)
                        .padding(.vertical, 2)
                        .background(state.currentTheme.badgeFill())
                        .foregroundColor(state.currentTheme.badgeText())
                        .cornerRadius(4)
                    }
                    .buttonStyle(.plain)
                    .help("Inspect source data attribution, loudness steps, biometrics, and skipped tracks")
                }

                Spacer(minLength: 8)
                ArchiveMixRatingControl(state: state, arch: arch)
            }

            if !arch.summary.isEmpty {
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text("AI DJ RATIONALE & SOURCE PROMPT")
                            .font(.cadenceSystem(size: 9.5, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                        Spacer()
                        Button(action: {
                            let promptToCopy = extractSourcePrompt(from: arch.summary)
                            copyToClipboard(text: promptToCopy, key: arch.archiveId)
                        }) {
                            HStack(spacing: 3.5) {
                                Image(systemName: copiedPromptNoticeKey == arch.archiveId ? "checkmark" : "doc.on.doc")
                                Text(copiedPromptNoticeKey == arch.archiveId ? "Copied Prompt!" : "Copy Prompt")
                            }
                            .font(.cadenceSystem(size: 9.5, weight: .medium))
                            .foregroundColor(copiedPromptNoticeKey == arch.archiveId ? .green : state.currentTheme.actionTint)
                        }
                        .buttonStyle(.plain)
                        .help("Copy source prompt to clipboard")
                    }

                    Text(arch.summary)
                        .font(.cadenceSystem(size: 11))
                        .foregroundColor(.primary.opacity(0.9))
                        .textSelection(.enabled)
                }
                .padding(10)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface))
            }
        }
    }

    private func extractSourcePrompt(from summary: String) -> String {
        if let range = summary.range(of: "Source Prompt: \"") {
            let sub = summary[range.upperBound...]
            if let end = sub.range(of: "\"") {
                return String(sub[..<end.lowerBound])
            }
            return String(sub)
        }
        if let range = summary.range(of: "Source Prompt: ") {
            let sub = summary[range.upperBound...]
            return String(sub.components(separatedBy: "\n").first ?? "").trimmingCharacters(in: CharacterSet(charactersIn: "\""))
        }
        return summary
    }

    private func copyToClipboard(text: String, key: String) {
        let pasteboard = NSPasteboard.general
        pasteboard.clearContents()
        pasteboard.setString(text, forType: .string)
        withAnimation(.easeInOut(duration: 0.2)) {
            copiedPromptNoticeKey = key
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 1.5) {
            if copiedPromptNoticeKey == key {
                withAnimation(.easeInOut(duration: 0.2)) {
                    copiedPromptNoticeKey = nil
                }
            }
        }
    }

    private func playlistTracksList(key: String, trackCount: Int) -> some View {
        let tracks = state.stagingService.playlistTracksCache[key] ?? []
        return VStack(alignment: .leading, spacing: 8) {
            HStack {
                Text("GENERATION TRACKLIST (\(tracks.count > 0 ? tracks.count : trackCount))")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Spacer()
                if state.stagingService.loadingPlaylistTracks.contains(key) {
                    ProgressView().controlSize(.mini)
                }
            }

            if tracks.isEmpty {
                if state.stagingService.loadingPlaylistTracks.contains(key) {
                    Text("Loading generation metadata...")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                        .padding(.vertical, 12)
                } else {
                    Text("No track details available for this playlist.")
                        .font(.caption)
                        .foregroundColor(.secondary.opacity(0.8))
                        .padding(.vertical, 12)
                }
            } else {
                VStack(spacing: 6) {
                    ForEach(Array(tracks.enumerated()), id: \.element.id) { idx, track in
                        trackRowView(track: track, index: idx)
                    }
                }
            }
        }
    }

    private func trackRowView(track: PendingTrackItem, index: Int) -> some View {
        let durS = track.durationMs / 1000
        return HStack(spacing: 8) {
            Text("\(index + 1)")
                .font(.cadenceSystem(size: 10.5, weight: .bold))
                .foregroundColor(.cadenceSecondaryText)
                .frame(width: 18, alignment: .leading)

            TrackArtworkThumbnail(
                artist: track.artist,
                album: track.album,
                ratingKey: track.ratingKey,
                repoPath: state.repoPath
            )

            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text(track.title)
                        .font(.cadenceSystem(size: 11.5, weight: .semibold))
                        .lineLimit(1)

                    if track.isSonicBridge {
                        Text("SONIC BRIDGE")
                            .font(.cadenceSystem(size: 7.5, weight: .bold))
                            .padding(.horizontal, 4)
                            .padding(.vertical, 1)
                            .background(Color.purple.opacity(0.18))
                            .foregroundColor(.purple)
                            .cornerRadius(3.5)
                    }
                    TrackTempoBadge(bpm: track.bpm, camelotKey: track.camelotKey)

                    if track.userRating > 0 {
                        HStack(spacing: 2) {
                            Image(systemName: "star.fill")
                                .font(.cadenceSystem(size: 7))
                                .foregroundColor(.yellow)
                            Text(String(format: "%.1f", track.userRating / 2.0))
                                .font(.cadenceSystem(size: 8, weight: .semibold))
                        }
                    }
                }

                Text("\(track.artist) • \(track.album)")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)

                if !track.reason.isEmpty {
                    Text("\"\(track.reason)\"")
                        .font(.cadenceSystem(size: 8.5))
                        .italic()
                        .foregroundColor(.secondary.opacity(0.85))
                        .lineLimit(2)
                }
            }

            Spacer()

            Text(String(format: "%d:%02d", durS / 60, durS % 60))
                .font(.caption2.monospacedDigit())
                .foregroundColor(.cadenceSecondaryText)
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(RoundedRectangle(cornerRadius: 5).fill(state.currentTheme.cardSurface.opacity(0.5)))
    }

    private func emptySelectionDetail(message: String) -> some View {
        VStack(spacing: 12) {
            Spacer()
            Image(systemName: "music.note.list")
                .font(.cadenceSystem(size: 32))
                .foregroundColor(.secondary.opacity(0.3))
            Text("No Playlist Selected")
                .font(.headline)
                .foregroundColor(.cadenceSecondaryText)
            Text(message)
                .font(.caption)
                .foregroundColor(.secondary.opacity(0.8))
            Spacer()
        }
        .frame(maxWidth: .infinity, minHeight: 320)
        .padding(.top, 40)
    }

    func formatPushedAt(_ raw: String) -> String {
        ClockFormat.displayISO(raw)
    }

    private func toggleKeySelection(_ key: String) {
        if selectedKeysForDeletion.contains(key) {
            selectedKeysForDeletion.remove(key)
        } else {
            selectedKeysForDeletion.insert(key)
        }
    }

    private func performBulkDeletion() {
        guard !selectedKeysForDeletion.isEmpty else { return }
        isDeletingBulk = true

        let itemsToDelete: [[String: String]] = activePlaylists
            .filter { selectedKeysForDeletion.contains($0.ratingKey) }
            .map { ["rating_key": $0.ratingKey, "title": $0.title] }

        state.deletePlaylistsBulk(items: itemsToDelete) { success, msg in
            isDeletingBulk = false
            deleteNoticeMessage = msg
            showDeleteNotice = true
            selectedKeysForDeletion.removeAll()
            isSelectionMode = false
        }
    }

    private func toggleArchiveIdSelection(_ archiveId: String) {
        if selectedArchiveIdsForDeletion.contains(archiveId) {
            selectedArchiveIdsForDeletion.remove(archiveId)
        } else {
            selectedArchiveIdsForDeletion.insert(archiveId)
        }
    }

    private func performBulkArchiveDeletion() {
        let ids = Array(selectedArchiveIdsForDeletion)
        guard !ids.isEmpty else { return }
        isDeletingArchiveBulk = true
        state.deleteArchivedPlaylists(archiveIds: ids) { success, msg in
            isDeletingArchiveBulk = false
            deleteNoticeMessage = msg
            showDeleteNotice = true
            selectedArchiveIdsForDeletion.removeAll()
            isArchiveSelectionMode = false
            if let currentSelected = selectedArchiveId, ids.contains(currentSelected) {
                selectedArchiveId = state.archivedPlaylists.first?.archiveId
            }
        }
    }

    private func performSingleArchiveDeletion(_ item: ArchivedPlaylistItem) {
        state.deleteArchivedPlaylists(archiveIds: [item.archiveId]) { success, msg in
            deleteNoticeMessage = msg
            showDeleteNotice = true
            if selectedArchiveId == item.archiveId {
                selectedArchiveId = state.archivedPlaylists.first(where: { $0.archiveId != item.archiveId })?.archiveId
            }
        }
    }

    private func performClearAllArchive() {
        isDeletingArchiveBulk = true
        state.clearAllArchivedPlaylists { success, msg in
            isDeletingArchiveBulk = false
            deleteNoticeMessage = msg
            showDeleteNotice = true
            selectedArchiveIdsForDeletion.removeAll()
            isArchiveSelectionMode = false
            selectedArchiveId = nil
        }
    }
}

