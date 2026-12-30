import SwiftUI

/// Quick-steer suggestion popover displayed from the split `Re-roll ▾` / `Curate ▾` trigger.
struct HevyRoutineGenreSteerPopover: View {
    @ObservedObject var state: AppStateManager
    let routine: HevyRoutineItem
    let isReroll: Bool
    let onCurate: (String?) -> Void
    let onDismiss: () -> Void

    @State private var suggestions: FitRoutineSuggestions? = nil
    @State private var customTag: String = ""
    @State private var isLoading: Bool = true

    private var activePinnedTag: String? {
        guard state.fitStickyRoutineGenres else { return nil }
        if let live = state.fitRoutineGenre(for: routine.id), !live.isEmpty { return live }
        if let fetched = suggestions?.stickyGenre, !fetched.isEmpty { return fetched }
        return nil
    }

    private var allSteeringGenres: [String] {
        let base = !state.fitAvailableGlobalGenres.isEmpty
            ? state.fitAvailableGlobalGenres
            : (!(suggestions?.availableGlobalGenres ?? []).isEmpty
                ? (suggestions?.availableGlobalGenres ?? [])
                : CadenceFitGenreState.defaultGlobalGenres)
        let regular = base.filter { !($0.localizedCaseInsensitiveContains("surprise") || $0.localizedCaseInsensitiveContains("deep cut") || $0.hasPrefix("🎲")) }
        let special = base.filter { !regular.contains($0) }
        return regular.sorted { $0.localizedCaseInsensitiveCompare($1) == .orderedAscending } +
               special.sorted { $0.localizedCaseInsensitiveCompare($1) == .orderedAscending }
    }

    private var activeGlobalTags: [String] {
        state.fitSelectedGlobalGenres.isEmpty ? (suggestions?.selectedGlobalGenres ?? []) : state.fitSelectedGlobalGenres
    }

    private var activeExcludedTags: [String] {
        state.fitExcludedGlobalGenres.isEmpty ? (suggestions?.excludedGlobalGenres ?? []) : state.fitExcludedGlobalGenres
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            headerRow

            if let pinned = activePinnedTag {
                pinnedTagBanner(pinned)
            }

            steeringTagsSection

            if isLoading {
                loadingRow
            } else {
                smartPillsSection
            }

            customTagInputSection
            Divider().opacity(0.4)
            footerActionRow
        }
        .padding(14)
        .frame(width: 368)
        .onAppear { loadSuggestions() }
    }

    private var headerRow: some View {
        HStack {
            Image(systemName: "wand.and.stars")
                .foregroundColor(state.currentTheme.actionTint)
                .font(.cadenceSystem(size: 11, weight: .bold))
            Text("Steer & Re-Roll Mix")
                .font(.cadenceSystem(size: 11.5, weight: .bold))
            Spacer()
            Button(action: onDismiss) {
                Image(systemName: "xmark.circle.fill")
                    .foregroundColor(.secondary)
                    .font(.cadenceSystem(size: 12))
            }
            .buttonStyle(.plain)
        }
    }

    private var loadingRow: some View {
        HStack(spacing: 6) {
            ProgressView().controlSize(.small)
            Text("Loading smart genre matches...")
                .font(.cadenceCaption)
                .foregroundColor(.cadenceSecondaryText)
        }
        .padding(.vertical, 4)
    }

    private func pinnedTagBanner(_ tag: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 5) {
                Image(systemName: "pin.fill")
                    .font(.cadenceSystem(size: 8.5))
                    .foregroundColor(state.currentTheme.actionTint)
                Text("Sticky Override:")
                    .font(.cadenceSystem(size: 9.5, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize()
                Text(tag)
                    .font(.cadenceSystem(size: 9.5, weight: .bold))
                    .foregroundColor(state.currentTheme.actionTint)
                    .lineLimit(1)
                Spacer()
                if !activeGlobalTags.isEmpty {
                    Button("Use Global") {
                        state.clearRoutineGenre(routineId: routine.id)
                        onCurate(nil)
                        onDismiss()
                    }
                    .buttonStyle(.plain)
                    .font(.cadenceSystem(size: 9, weight: .semibold))
                    .foregroundColor(state.currentTheme.actionTint)
                    .fixedSize()
                    .help("Clear sticky tag and re-roll using your \(activeGlobalTags.count) Genre Steering selection(s)")
                }
                Button("Clear") {
                    withAnimation { state.clearRoutineGenre(routineId: routine.id) }
                }
                .buttonStyle(.plain)
                .font(.cadenceSystem(size: 9, weight: .semibold))
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize()
                .help("Remove sticky override for this routine")
            }

            if !activeGlobalTags.isEmpty {
                Text("Replaces your \(activeGlobalTags.count) top Genre Steering filter(s) for this routine.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 6)
        .background(state.currentTheme.badgeFill())
        .cornerRadius(6)
    }

    private var steeringStatusLabel: String {
        if activePinnedTag != nil && !activeGlobalTags.isEmpty { return "Overridden (\(activeGlobalTags.count))" }
        if !activeGlobalTags.isEmpty { return "\(activeGlobalTags.count) Active" }
        return "None selected"
    }

    private var steeringStatusColor: Color {
        if activePinnedTag != nil && !activeGlobalTags.isEmpty { return .orange }
        if !activeGlobalTags.isEmpty { return Color.cadenceStatusGreen }
        return .cadenceSecondaryText
    }

    private var steeringTagsSection: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack(spacing: 6) {
                Text("GENRE STEERING & VIBE FOCUS")
                    .font(.cadenceSystem(size: 8.5, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize()
                Spacer()
                Text(steeringStatusLabel)
                    .font(.cadenceSystem(size: 8, weight: .semibold))
                    .foregroundColor(steeringStatusColor)
                    .padding(.horizontal, 5)
                    .padding(.vertical, 1.5)
                    .background(steeringStatusColor.opacity(0.12))
                    .cornerRadius(4)
                    .fixedSize()
            }

            FlowLayout(horizontalSpacing: 5, verticalSpacing: 5) {
                ForEach(allSteeringGenres, id: \.self) { genre in
                    GenreChipButton(
                        genre: genre,
                        isSelected: activeGlobalTags.contains { $0.caseInsensitiveCompare(genre) == .orderedSame },
                        isExcluded: activeExcludedTags.contains { $0.caseInsensitiveCompare(genre) == .orderedSame },
                        compact: true,
                        theme: state.currentTheme,
                        onSelect: {
                            withAnimation(.easeInOut(duration: 0.12)) {
                                state.toggleFitGlobalGenre(genre)
                            }
                        },
                        onExclude: {
                            withAnimation(.easeInOut(duration: 0.12)) {
                                state.toggleFitExcludeGlobalGenre(genre)
                            }
                        }
                    )
                }
            }
            .opacity(activePinnedTag != nil ? 0.68 : 1.0)
        }
    }

    private var smartPillsSection: some View {
        VStack(alignment: .leading, spacing: 8) {
            if let under = suggestions?.underplayedGenres, !under.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    Text("DISCOVER UNDER-PLAYED STYLES")
                        .font(.cadenceSystem(size: 8.5, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)
                    ForEach(under, id: \.self) { genre in
                        smartPillButton(title: genre, icon: "sparkles", tint: Color.cadenceStatusGreen)
                    }
                }
            }

            if let vibes = suggestions?.vibeSuggestions, !vibes.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    Text("ROUTINE VIBE PRESETS")
                        .font(.cadenceSystem(size: 8.5, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)
                    ForEach(vibes, id: \.self) { vibe in
                        smartPillButton(title: vibe, icon: "music.note", tint: state.currentTheme.actionTint)
                    }
                }
            }
        }
    }

    private func smartPillButton(title: String, icon: String, tint: Color) -> some View {
        let isPinned = activePinnedTag?.caseInsensitiveCompare(title) == .orderedSame
        return Button(action: {
            onCurate(title)
            onDismiss()
        }) {
            HStack(spacing: 6) {
                Image(systemName: isPinned ? "pin.fill" : icon)
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(isPinned ? state.currentTheme.actionTint : tint)
                Text(title)
                    .font(.cadenceSystem(size: 10, weight: isPinned ? .semibold : .medium))
                    .lineLimit(1)
                Spacer()
                Image(systemName: "arrow.right")
                    .font(.cadenceSystem(size: 8))
                    .foregroundColor(.secondary)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(isPinned ? state.currentTheme.badgeFill() : Color.primary.opacity(0.05))
            .cornerRadius(6)
        }
        .buttonStyle(.plain)
    }

    private var customTagInputSection: some View {
        VStack(alignment: .leading, spacing: 4) {
            Text("CUSTOM GENRE OR MOOD")
                .font(.cadenceSystem(size: 8.5, weight: .bold))
                .foregroundColor(.cadenceSecondaryText)

            HStack(spacing: 6) {
                TextField("e.g. Dark Cyberpunk 140bpm", text: $customTag)
                    .textFieldStyle(NeutralRoundedTextFieldStyle())
                    .font(.cadenceSystem(size: 10))
                    .onSubmit { submitCustomTag() }

                Button(action: submitCustomTag) {
                    Text("Roll")
                        .font(.cadenceSystem(size: 10, weight: .semibold))
                        .fixedSize()
                }
                .buttonStyle(.borderedProminent)
                .controlSize(.small)
                .tint(state.currentTheme.actionTint)
                .disabled(customTag.trimmingCharacters(in: .whitespaces).isEmpty)
            }
        }
    }

    private func submitCustomTag() {
        let clean = customTag.trimmingCharacters(in: .whitespaces)
        guard !clean.isEmpty else { return }
        onCurate(clean)
        onDismiss()
    }

    private var footerButtonLabel: String {
        let verb = isReroll ? "Re-Roll" : "Curate"
        if let pinned = activePinnedTag {
            return "\(verb) Sticky (\(pinned))"
        }
        if !activeGlobalTags.isEmpty {
            return "\(verb) Selected Genres (\(activeGlobalTags.count))"
        }
        return isReroll ? "Standard Re-Roll" : "Standard Curate"
    }

    private var footerActionRow: some View {
        HStack {
            Button(action: {
                onCurate(nil)
                onDismiss()
            }) {
                Text(footerButtonLabel)
                    .font(.cadenceSystem(size: 10, weight: .semibold))
                    .foregroundColor(state.currentTheme.actionTint)
                    .lineLimit(1)
            }
            .buttonStyle(.plain)
            .help("Run with the currently active style rule")

            Spacer()

            Text("\(state.hevyPaddedMinutes(for: routine))m mix")
                .font(.cadenceSystem(size: 9.5, weight: .medium))
                .foregroundColor(.secondary)
                .fixedSize()
        }
    }

    private func loadSuggestions() {
        state.fetchFitGenreSettings()
        state.fetchFitRoutineSuggestions(routineId: routine.id) { res in
            self.suggestions = res
            self.isLoading = false
        }
    }
}
