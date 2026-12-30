import SwiftUI

public struct SonicJourneyStudioCard: View {
    @ObservedObject var state: AppStateManager
    @Environment(\.cadenceStudioSpacing) private var spacing

    @State private var journeyTab: Int = 0 // 0: Song Path Journey, 1: Sonic Depth Explorer

    // Song Path Journey States
    @State private var startQuery: String = ""
    @State private var selectedStartTrack: LibraryTrackItemDTO? = nil
    @State private var startSearchResults: [LibraryTrackItemDTO] = []
    @State private var isSearchingStart: Bool = false

    @State private var destinationMode: Int = 0 // 0: End Song, 1: Target Mood
    @State private var endQuery: String = ""
    @State private var selectedEndTrack: LibraryTrackItemDTO? = nil
    @State private var endSearchResults: [LibraryTrackItemDTO] = []
    @State private var isSearchingEnd: Bool = false
    @State private var selectedMood: String = "danceable"

    @State private var transitionStyle: String = "direct_blend"
    @State private var pathSteps: Int = 8
    @State private var ancestryDive: Double = 0.3

    // Sonic Depth States
    @State private var seedQuery: String = ""
    @State private var selectedSeedTrack: LibraryTrackItemDTO? = nil
    @State private var seedSearchResults: [LibraryTrackItemDTO] = []
    @State private var isSearchingSeed: Bool = false

    @State private var depthMode: String = "close_match"
    @State private var depthLimit: Int = 15
    @State private var radialSpread: Double = 0.5

    private let moodOptions = [
        ("danceable", "Danceable", "figure.dance"),
        ("relaxed", "Relaxed", "leaf.fill"),
        ("happy", "Happy", "sun.max.fill"),
        ("party", "Party", "sparkles"),
        ("aggressive", "Aggressive", "flame.fill"),
    ]

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 14) {
            // Header
            HStack(spacing: 8) {
                Image(systemName: "point.topleft.down.to.point.bottomright.curvepath")
                    .font(.cadenceSystem(size: 13, weight: .bold))
                    .foregroundColor(state.currentTheme.actionTint)
                Text("SONIC PATH & DEPTH EXPLORER")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Spacer()

                Picker("", selection: $journeyTab) {
                    Text("Song Path Journey").tag(0)
                    Text("Sonic Depth Explorer").tag(1)
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .fixedSize()
            }

            if journeyTab == 0 {
                songPathJourneySection
            } else {
                sonicDepthExplorerSection
            }
        }
        .padding(spacing.cardPadding)
        .themeCard(theme: state.currentTheme)
    }

    // MARK: - Mode A: Song Path Journey
    private var songPathJourneySection: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Create a harmonic step-by-step transition between two songs or transition smoothly into a target mood.")
                .font(.cadenceSystem(size: 11.5))
                .foregroundColor(.cadenceSecondaryText)

            // Step 1: Start Track Picker
            VStack(alignment: .leading, spacing: 4) {
                Text("START TRACK")
                    .font(.cadenceSystem(size: 9.5, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)

                if let start = selectedStartTrack {
                    HStack(spacing: 8) {
                        Image(systemName: "play.circle.fill")
                            .foregroundColor(state.currentTheme.actionTint)
                        VStack(alignment: .leading, spacing: 1) {
                            Text(start.title)
                                .font(.cadenceSystem(size: 12, weight: .semibold))
                            Text(start.artist)
                                .font(.cadenceSystem(size: 10.5))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Spacer()
                        Button("Change") {
                            selectedStartTrack = nil
                            startQuery = ""
                        }
                        .buttonStyle(.plain)
                        .font(.cadenceSystem(size: 11))
                        .foregroundColor(state.currentTheme.actionTint)
                    }
                    .padding(8)
                    .background(state.currentTheme.shape(for: .nested).fill(state.currentTheme.insetFill))
                    .overlay(state.currentTheme.shape(for: .nested).stroke(state.currentTheme.hairline, lineWidth: 1))
                } else {
                    HStack {
                        Image(systemName: "magnifyingglass")
                            .foregroundColor(.cadenceSecondaryText)
                        TextField("Search start track (e.g. 'Franc Moody', 'Electric Feel')...", text: $startQuery)
                            .textFieldStyle(.plain)
                            .font(.cadenceSystem(size: 12))
                            .onChange(of: startQuery) { newQuery in
                                performSearch(query: newQuery, isStart: true)
                            }
                    }
                    .padding(8)
                    .background(state.currentTheme.shape(for: .nested).fill(state.currentTheme.insetFill))
                    .overlay(state.currentTheme.shape(for: .nested).stroke(state.currentTheme.hairline, lineWidth: 1))

                    if !startSearchResults.isEmpty {
                        searchDropdown(results: startSearchResults) { picked in
                            selectedStartTrack = picked
                            startSearchResults = []
                            startQuery = ""
                        }
                    }
                }
            }

            // Step 2: Destination Picker (End Track vs Target Mood)
            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Text("DESTINATION")
                        .font(.cadenceSystem(size: 9.5, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)
                    Spacer()
                    Picker("", selection: $destinationMode) {
                        Text("Destination Song").tag(0)
                        Text("Target Mood").tag(1)
                    }
                    .pickerStyle(.segmented)
                    .labelsHidden()
                    .fixedSize()
                }

                if destinationMode == 0 {
                    if let end = selectedEndTrack {
                        HStack(spacing: 8) {
                            Image(systemName: "flag.checkered.circle.fill")
                                .foregroundColor(state.currentTheme.actionTint)
                            VStack(alignment: .leading, spacing: 1) {
                                Text(end.title)
                                    .font(.cadenceSystem(size: 12, weight: .semibold))
                                Text(end.artist)
                                    .font(.cadenceSystem(size: 10.5))
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                            Spacer()
                            Button("Change") {
                                selectedEndTrack = nil
                                endQuery = ""
                            }
                            .buttonStyle(.plain)
                            .font(.cadenceSystem(size: 11))
                            .foregroundColor(state.currentTheme.actionTint)
                        }
                        .padding(8)
                        .background(state.currentTheme.shape(for: .nested).fill(state.currentTheme.insetFill))
                        .overlay(state.currentTheme.shape(for: .nested).stroke(state.currentTheme.hairline, lineWidth: 1))
                    } else {
                        HStack {
                            Image(systemName: "magnifyingglass")
                                .foregroundColor(.cadenceSecondaryText)
                            TextField("Search destination track...", text: $endQuery)
                                .textFieldStyle(.plain)
                                .font(.cadenceSystem(size: 12))
                                .onChange(of: endQuery) { newQuery in
                                    performSearch(query: newQuery, isStart: false)
                                }
                        }
                        .padding(8)
                        .background(state.currentTheme.shape(for: .nested).fill(state.currentTheme.insetFill))
                        .overlay(state.currentTheme.shape(for: .nested).stroke(state.currentTheme.hairline, lineWidth: 1))

                        if !endSearchResults.isEmpty {
                            searchDropdown(results: endSearchResults) { picked in
                                selectedEndTrack = picked
                                endSearchResults = []
                                endQuery = ""
                            }
                        }
                    }
                } else {
                    HStack(spacing: 6) {
                        ForEach(moodOptions, id: \.0) { mId, mLabel, mIcon in
                            Button(action: { selectedMood = mId }) {
                                HStack(spacing: 4) {
                                    Image(systemName: mIcon)
                                    Text(mLabel)
                                }
                                .font(.cadenceSystem(size: 10.5, weight: selectedMood == mId ? .bold : .medium))
                                .padding(.horizontal, 9)
                                .padding(.vertical, 5)
                                .background(selectedMood == mId ? state.currentTheme.actionTint.opacity(0.2) : Color.primary.opacity(0.05))
                                .foregroundColor(selectedMood == mId ? state.currentTheme.actionTint : .secondary)
                                .cornerRadius(6)
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
            }

            Divider()

            // Controls Row
            HStack(spacing: 16) {
                // Style Picker
                VStack(alignment: .leading, spacing: 3) {
                    Text("Transition Style")
                        .font(.cadenceSystem(size: 10, weight: .semibold))
                        .foregroundColor(.cadenceSecondaryText)
                    Picker("", selection: $transitionStyle) {
                        Text("Direct Blend").tag("direct_blend")
                        Text("Genre Crossover").tag("genre_crossover")
                        if destinationMode == 0 && selectedEndTrack != nil {
                            Text("Shared Roots Detour").tag("shared_roots")
                        }
                    }
                    .pickerStyle(.menu)
                    .frame(width: 170)
                }

                // Steps Slider
                VStack(alignment: .leading, spacing: 3) {
                    Text("Length: \(pathSteps) tracks")
                        .font(.cadenceSystem(size: 10, weight: .semibold))
                        .foregroundColor(.cadenceSecondaryText)
                    Slider(value: Binding(
                        get: { Double(pathSteps) },
                        set: { pathSteps = max(4, min(20, Int(round($0)))) }
                    ), in: 4...20)
                    .tint(state.currentTheme.actionTint)
                    .frame(width: 130)
                }

                if transitionStyle == "shared_roots" && destinationMode == 0 {
                    VStack(alignment: .leading, spacing: 3) {
                        Text("Roots Depth: \(Int(ancestryDive * 100))%")
                            .font(.cadenceSystem(size: 10, weight: .semibold))
                            .foregroundColor(.cadenceSecondaryText)
                        Slider(value: Binding(
                            get: { ancestryDive },
                            set: { ancestryDive = round($0 * 20) / 20 }
                        ), in: 0.05...0.90)
                            .tint(state.currentTheme.secondaryActionTint)
                            .frame(width: 120)
                    }
                }

                Spacer()

                // Generate Button
                Button(action: {
                    guard let start = selectedStartTrack else { return }
                    state.generateSongPath(
                        startKey: start.ratingKey,
                        endKey: destinationMode == 0 ? selectedEndTrack?.ratingKey : nil,
                        targetMood: destinationMode == 1 ? selectedMood : nil,
                        journeyStyle: transitionStyle,
                        steps: pathSteps,
                        ancestryDive: ancestryDive
                    ) {
                        PlaylistPreviewWindowController.shared.show(state: state)
                    }
                }) {
                    HStack(spacing: 6) {
                        Image(systemName: "sparkles")
                        Text(state.isGenerating ? "Crafting Path..." : "Generate Song Path")
                    }
                    .padding(.horizontal, 12)
                }
                .buttonStyle(.borderedProminent)
                .tint(state.currentTheme.actionTint)
                .controlSize(.regular)
                .disabled(state.isGenerating || selectedStartTrack == nil || (destinationMode == 0 && selectedEndTrack == nil))
            }
        }
    }

    // MARK: - Mode B: Sonic Depth Explorer
    private var sonicDepthExplorerSection: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Select an anchor song to explore its sonic universe, moving inward toward foundational roots or outward into deep cuts.")
                .font(.cadenceSystem(size: 11.5))
                .foregroundColor(.cadenceSecondaryText)

            // Seed Track Picker
            VStack(alignment: .leading, spacing: 4) {
                Text("SEED TRACK")
                    .font(.cadenceSystem(size: 9.5, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)

                if let seed = selectedSeedTrack {
                    HStack(spacing: 8) {
                        Image(systemName: "waveform.circle.fill")
                            .foregroundColor(state.currentTheme.actionTint)
                        VStack(alignment: .leading, spacing: 1) {
                            Text(seed.title)
                                .font(.cadenceSystem(size: 12, weight: .semibold))
                            Text(seed.artist)
                                .font(.cadenceSystem(size: 10.5))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Spacer()
                        Button("Change") {
                            selectedSeedTrack = nil
                            seedQuery = ""
                        }
                        .buttonStyle(.plain)
                        .font(.cadenceSystem(size: 11))
                        .foregroundColor(state.currentTheme.actionTint)
                    }
                    .padding(8)
                    .background(state.currentTheme.shape(for: .nested).fill(state.currentTheme.insetFill))
                    .overlay(state.currentTheme.shape(for: .nested).stroke(state.currentTheme.hairline, lineWidth: 1))
                } else {
                    HStack {
                        Image(systemName: "magnifyingglass")
                            .foregroundColor(.cadenceSecondaryText)
                        TextField("Search anchor song in library...", text: $seedQuery)
                            .textFieldStyle(.plain)
                            .font(.cadenceSystem(size: 12))
                            .onChange(of: seedQuery) { newQuery in
                                performSearch(query: newQuery, isStart: false, isSeed: true)
                            }
                    }
                    .padding(8)
                    .background(state.currentTheme.shape(for: .nested).fill(state.currentTheme.insetFill))
                    .overlay(state.currentTheme.shape(for: .nested).stroke(state.currentTheme.hairline, lineWidth: 1))

                    if !seedSearchResults.isEmpty {
                        searchDropdown(results: seedSearchResults) { picked in
                            selectedSeedTrack = picked
                            seedSearchResults = []
                            seedQuery = ""
                        }
                    }
                }
            }

            Divider()

            // Controls Row
            HStack(spacing: 16) {
                // Depth Mode Picker
                VStack(alignment: .leading, spacing: 3) {
                    Text("Exploration Depth")
                        .font(.cadenceSystem(size: 10, weight: .semibold))
                        .foregroundColor(.cadenceSecondaryText)
                    Picker("", selection: $depthMode) {
                        Text("Classic Roots & Anthems").tag("classic_roots")
                        Text("Close Sonic Match").tag("close_match")
                        Text("Deep Cuts & Hidden Gems").tag("deep_cuts")
                    }
                    .pickerStyle(.menu)
                    .frame(width: 200)
                }

                // Track Limit
                VStack(alignment: .leading, spacing: 3) {
                    Text("Tracks: \(depthLimit)")
                        .font(.cadenceSystem(size: 10, weight: .semibold))
                        .foregroundColor(.cadenceSecondaryText)
                    Slider(value: Binding(
                        get: { Double(depthLimit) },
                        set: { depthLimit = max(5, min(30, Int(round($0)))) }
                    ), in: 5...30)
                    .tint(state.currentTheme.actionTint)
                    .frame(width: 120)
                }

                // Spread Slider
                VStack(alignment: .leading, spacing: 3) {
                    Text("Spread: \(Int(radialSpread * 100))%")
                        .font(.cadenceSystem(size: 10, weight: .semibold))
                        .foregroundColor(.cadenceSecondaryText)
                    Slider(value: Binding(
                        get: { radialSpread },
                        set: { radialSpread = round($0 * 20) / 20 }
                    ), in: 0.1...1.0)
                        .tint(state.currentTheme.secondaryActionTint)
                        .frame(width: 110)
                }

                Spacer()

                // Generate Button
                Button(action: {
                    guard let seed = selectedSeedTrack else { return }
                    state.generateSonicDepth(
                        seedKey: seed.ratingKey,
                        depthMode: depthMode,
                        limit: depthLimit,
                        spread: radialSpread
                    ) {
                        PlaylistPreviewWindowController.shared.show(state: state)
                    }
                }) {
                    HStack(spacing: 6) {
                        Image(systemName: "waveform")
                        Text(state.isGenerating ? "Exploring..." : "Explore Sonic Depth")
                    }
                    .padding(.horizontal, 12)
                }
                .buttonStyle(.borderedProminent)
                .tint(state.currentTheme.actionTint)
                .controlSize(.regular)
                .disabled(state.isGenerating || selectedSeedTrack == nil)
            }
        }
    }

    // MARK: - Dropdown Helper
    private func searchDropdown(results: [LibraryTrackItemDTO], onSelect: @escaping (LibraryTrackItemDTO) -> Void) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            ForEach(results.prefix(5)) { item in
                Button(action: { onSelect(item) }) {
                    HStack {
                        VStack(alignment: .leading, spacing: 1) {
                            Text(item.title)
                                .font(.cadenceSystem(size: 11.5, weight: .medium))
                                .foregroundColor(.primary)
                            Text(item.artist + (item.album.isEmpty ? "" : " • \(item.album)"))
                                .font(.cadenceSystem(size: 10))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Spacer()
                    }
                    .padding(.horizontal, 8)
                    .padding(.vertical, 4)
                    .background(Color.primary.opacity(0.04))
                    .cornerRadius(4)
                }
                .buttonStyle(.plain)
            }
        }
        .padding(4)
        .background(state.currentTheme.shape(for: .nested).fill(state.currentTheme.insetFill))
        .overlay(state.currentTheme.shape(for: .nested).stroke(state.currentTheme.hairline, lineWidth: 1))
    }

    private func performSearch(query: String, isStart: Bool, isSeed: Bool = false) {
        let trimmed = query.trimmingCharacters(in: .whitespaces)
        guard trimmed.count >= 2 else {
            if isSeed { seedSearchResults = [] }
            else if isStart { startSearchResults = [] }
            else { endSearchResults = [] }
            return
        }
        state.searchLibraryTracks(query: trimmed) { tracks in
            if isSeed {
                seedSearchResults = tracks
            } else if isStart {
                startSearchResults = tracks
            } else {
                endSearchResults = tracks
            }
        }
    }
}
