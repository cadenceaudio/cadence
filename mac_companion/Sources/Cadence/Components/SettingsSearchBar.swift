import SwiftUI

/// Magnifier button (⌘F) that opens a searchable list of settings and jumps to the chosen one.
struct SettingsSearchBar: View {
    @ObservedObject var state: AppStateManager
    @State private var showPopover = false
    @State private var query = ""
    @FocusState private var focused: Bool

    private var results: [SettingsEntry] {
        SettingsSearch.results(query, fitnessEnabled: state.isFitnessEnabled)
    }

    var body: some View {
        Button(action: { showPopover.toggle() }) {
            Image(systemName: "magnifyingglass")
                .font(.cadenceSystem(size: 11, weight: .medium))
                .foregroundColor(.secondary)
                .frame(minWidth: 28, minHeight: 24)
                .background(state.currentTheme.cardSurface)
                .themePill(theme: state.currentTheme)
                .overlay(
                    state.currentTheme.shape(for: .control)
                        .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                )
                .contentShape(state.currentTheme.shape(for: .control))
        }
        .buttonStyle(.plain)
        .keyboardShortcut("f", modifiers: .command)
        .help("Search Settings (⌘F)")
        .popover(isPresented: $showPopover, arrowEdge: .bottom) { panel }
    }

    private var panel: some View {
        VStack(alignment: .leading, spacing: 8) {
            TextField("Search settings…", text: $query)
                .textFieldStyle(NeutralRoundedTextFieldStyle())
                .focused($focused)
                .onSubmit { if let first = results.first { go(first) } }
            if query.isEmpty {
                Text("Try “ratings”, “conflict”, “padding”, “playlist limit” or “bridge”.")
                    .font(.caption2).foregroundColor(.cadenceSecondaryText)
            } else if results.isEmpty {
                Text("No matching settings.").font(.caption).foregroundColor(.cadenceSecondaryText)
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 2) {
                        ForEach(results) { entry in resultRow(entry) }
                    }
                }
                .frame(maxHeight: .infinity)
            }
        }
        .padding(12)
        // Fixed height: a popover sizes itself once, so a content-driven height clips the result list.
        .frame(width: 340, height: 320, alignment: .top)
        .onAppear { focused = true }
    }

    private func resultRow(_ entry: SettingsEntry) -> some View {
        Button(action: { go(entry) }) {
            VStack(alignment: .leading, spacing: 1) {
                Text(entry.title).font(.callout).lineLimit(1)
                Text(entry.location).font(.caption2).foregroundColor(.cadenceSecondaryText).lineLimit(1)
            }
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.vertical, 4).padding(.horizontal, 6)
            .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help("\(entry.title) — \(entry.location)")
    }

    private func go(_ entry: SettingsEntry) {
        showPopover = false
        query = ""
        if entry.section == .diagnostics || entry.title.localizedCaseInsensitiveContains("Shootout") {
            AppExperienceModeStore.shared.ensureAdvanced()
        }
        if let topic = entry.helpTopic {
            NotificationCenter.default.post(name: Notification.Name("CadenceSelectHelpTopic"), object: topic)
        } else if let section = entry.section {
            NotificationCenter.default.post(name: Notification.Name("CadenceSelectStudioSection"), object: section)
            if let subTab = entry.musicSubTab {
                NotificationCenter.default.post(name: Notification.Name("CadenceSelectMusicSubTab"), object: subTab)
            }
        } else {
            withAnimation { state.activeStudioTab = entry.tab }
        }
    }
}
