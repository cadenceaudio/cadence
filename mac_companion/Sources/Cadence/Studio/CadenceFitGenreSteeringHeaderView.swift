import SwiftUI

/// Header controls for Fit Genre Steering & Anti-Rut Variety Guard.
struct CadenceFitGenreSteeringHeaderView: View {
    @ObservedObject var state: AppStateManager
    var showToggles: Bool = true

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            genreChipsSection
            if showToggles {
                CadenceFitGenreTogglesView(state: state)
            }
        }
    }

    private var genreChipsSection: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack(spacing: 6) {
                Image(systemName: "music.note.list")
                    .font(.cadenceSystem(size: 10.5, weight: .semibold))
                    .foregroundColor(state.currentTheme.actionTint)
                Text("Genre Steering & Vibe Focus:")
                    .font(.cadenceSystem(size: 11, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)

                Spacer()

                if !state.fitSelectedGlobalGenres.isEmpty || !state.fitExcludedGlobalGenres.isEmpty {
                    Button("Reset Filters") {
                        withAnimation(.easeInOut(duration: 0.15)) {
                            state.resetFitGenreFilters()
                        }
                    }
                    .buttonStyle(.plain)
                    .font(.cadenceSystem(size: 10, weight: .medium))
                    .foregroundColor(state.currentTheme.actionTint)
                }
            }

            GenreChipsTwoRowLayout(
                genres: state.fitAvailableGlobalGenres.isEmpty ? CadenceFitGenreState.defaultGlobalGenres : state.fitAvailableGlobalGenres,
                selectedGenres: state.fitSelectedGlobalGenres,
                excludedGenres: state.fitExcludedGlobalGenres,
                theme: state.currentTheme,
                onSelect: { genre in
                    withAnimation(.easeInOut(duration: 0.12)) {
                        state.toggleFitGlobalGenre(genre)
                    }
                },
                onExclude: { genre in
                    withAnimation(.easeInOut(duration: 0.12)) {
                        state.toggleFitExcludeGlobalGenre(genre)
                    }
                }
            )
        }
    }
}

/// Secondary genre behavior checkboxes (Variety Guard & Remember Genre per Routine).
struct CadenceFitGenreTogglesView: View {
    @ObservedObject var state: AppStateManager

    var body: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 20) {
                varietyGuardToggle
                stickyGenreToggle
                Spacer(minLength: 0)
            }
            VStack(alignment: .leading, spacing: 8) {
                varietyGuardToggle
                stickyGenreToggle
            }
        }
        .padding(.top, 2)
    }

    private var varietyGuardToggle: some View {
        Toggle(isOn: Binding(
            get: { state.fitCooldownRecentGenres },
            set: { state.setFitCooldownRecentGenres($0) }
        )) {
            HStack(spacing: 5) {
                Image(systemName: "shield.checkerboard")
                    .font(.cadenceSystem(size: 10.5))
                    .foregroundColor(state.fitCooldownRecentGenres ? state.currentTheme.secondaryActionTint : .secondary)
                Text("Variety Guard (Cooldown Recent Genres)")
                    .font(.cadenceSystem(size: 11, weight: .medium))
                    .lineLimit(1)
            }
        }
        .toggleStyle(.checkbox)
        .fixedSize()
        .help("Variety Guard: Applies a soft -40% selection penalty to dominant genres & artists from your last 3 Fit mixes so you don't repeat the same styles.")
    }

    private var stickyGenreToggle: some View {
        Toggle(isOn: Binding(
            get: { state.fitStickyRoutineGenres },
            set: { state.setFitStickyRoutineGenres($0) }
        )) {
            HStack(spacing: 5) {
                Image(systemName: "pin.fill")
                    .font(.cadenceSystem(size: 10.5))
                    .foregroundColor(state.fitStickyRoutineGenres ? state.currentTheme.actionTint : .secondary)
                Text("Remember Genre per Routine")
                    .font(.cadenceSystem(size: 11, weight: .medium))
                    .lineLimit(1)
            }
        }
        .toggleStyle(.checkbox)
        .fixedSize()
        .help("Remember Genre per Routine: Saves your selected genre style tag per routine for automatic reuse on future one-click re-rolls and auto-sync updates.")
    }
}

/// Two-row wrapping layout for genre chips supporting Left-Click (Pin/Select) and Right/Option-Click (Exclude/Mute).
struct GenreChipsTwoRowLayout: View {
    let genres: [String]
    let selectedGenres: [String]
    let excludedGenres: [String]
    var theme: ThemePalette = ThemeManager.shared.activePalette
    let onSelect: (String) -> Void
    let onExclude: (String) -> Void

    private var sortedGenres: [String] {
        let regular = genres.filter { !($0.localizedCaseInsensitiveContains("surprise") || $0.localizedCaseInsensitiveContains("deep cut") || $0.hasPrefix("🎲")) }
        let special = genres.filter { !regular.contains($0) }
        return regular.sorted { $0.localizedCaseInsensitiveCompare($1) == .orderedAscending } +
               special.sorted { $0.localizedCaseInsensitiveCompare($1) == .orderedAscending }
    }

    private var rows: ([String], [String]) {
        let sorted = sortedGenres
        let mid = (sorted.count + 1) / 2
        return (Array(sorted.prefix(mid)), Array(sorted.suffix(from: mid)))
    }

    var body: some View {
        let (row1, row2) = rows
        VStack(alignment: .leading, spacing: 6) {
            FlowLayout(horizontalSpacing: 6, verticalSpacing: 6) {
                ForEach(row1, id: \.self) { genre in
                    chipButton(for: genre)
                }
            }
            if !row2.isEmpty {
                FlowLayout(horizontalSpacing: 6, verticalSpacing: 6) {
                    ForEach(row2, id: \.self) { genre in
                        chipButton(for: genre)
                    }
                }
            }
        }
        .padding(.vertical, 2)
    }

    @ViewBuilder
    private func chipButton(for genre: String) -> some View {
        GenreChipButton(
            genre: genre,
            isSelected: selectedGenres.contains { $0.caseInsensitiveCompare(genre) == .orderedSame },
            isExcluded: excludedGenres.contains { $0.caseInsensitiveCompare(genre) == .orderedSame },
            theme: theme,
            onSelect: { onSelect(genre) },
            onExclude: { onExclude(genre) }
        )
    }
}

struct GenreChipButton: View {
    let genre: String
    let isSelected: Bool
    let isExcluded: Bool
    var compact: Bool = false
    var theme: ThemePalette = ThemeManager.shared.activePalette
    let onSelect: () -> Void
    let onExclude: () -> Void

    private var chipColor: Color {
        if isExcluded {
            return .red
        } else if isSelected {
            return theme.badgeText()
        } else {
            return .cadenceSecondaryText
        }
    }

    private var chipBackground: Color {
        if isExcluded {
            return Color.red.opacity(0.14)
        } else if isSelected {
            return theme.badgeFill()
        } else {
            return Color.primary.opacity(0.05)
        }
    }

    var body: some View {
        Button(action: {
            if NSEvent.modifierFlags.contains(.option) {
                onExclude()
            } else {
                onSelect()
            }
        }) {
            HStack(spacing: 4) {
                if isExcluded {
                    Image(systemName: "nosign")
                        .font(.cadenceSystem(size: 8, weight: .bold))
                } else if isSelected {
                    Image(systemName: "checkmark")
                        .font(.cadenceSystem(size: 8, weight: .bold))
                }

                Text(genre)
                    .font(.cadenceSystem(size: compact ? 9 : 10, weight: isSelected || isExcluded ? .semibold : .regular))
                    .lineLimit(1)
                    .strikethrough(isExcluded, color: .red)
            }
            .padding(.horizontal, compact ? 6.5 : 8)
            .frame(minHeight: compact ? 20 : 24)
            .background(chipBackground)
            .foregroundColor(chipColor)
            .overlay(
                RoundedRectangle(cornerRadius: 12)
                    .stroke(isExcluded ? Color.red.opacity(0.4) : (isSelected ? theme.badgeBorder() : Color.clear), lineWidth: 1)
            )
            .cornerRadius(12)
        }
        .buttonStyle(.plain)
        .contextMenu {
            Button(isSelected ? "Unselect Genre" : "Select / Focus Genre") {
                onSelect()
            }
            Button(isExcluded ? "Un-mute Genre" : "Mute / Exclude Genre (Option-Click)") {
                onExclude()
            }
        }
        .help("Click to select • Option-click (or right-click) to mute/exclude '\(genre)'")
    }
}
