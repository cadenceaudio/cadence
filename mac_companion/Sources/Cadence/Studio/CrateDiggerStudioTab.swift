import SwiftUI

public struct EssentialAlbumItem: Identifiable, Codable {
    public var id: String { "\(albumTitle)-\(releaseYear)" }
    public let albumTitle: String
    public let releaseYear: Int
    public let acclaimTier: String
    public let entryPointTracks: [String]

    enum CodingKeys: String, CodingKey {
        case albumTitle = "album_title"
        case releaseYear = "release_year"
        case acclaimTier = "acclaim_tier"
        case entryPointTracks = "entry_point_tracks"
    }
}

public struct ConnectedServiceItem: Identifiable, Codable {
    public let id: String
    public let name: String
    public let status: String
    public let detail: String
    public let icon: String
}

public struct UnownedArtistDiscovery: Identifiable, Codable {
    public var id: String { artistName }
    public let artistName: String
    public let lineageCategory: String
    public let connectedLibraryArtists: [String]
    public let sonicKinshipRationale: String
    public let essentialAlbums: [EssentialAlbumItem]
    public let contributingSources: [String]?
    public let styles: [String]?

    enum CodingKeys: String, CodingKey {
        case artistName = "artist_name"
        case lineageCategory = "lineage_category"
        case connectedLibraryArtists = "connected_library_artists"
        case sonicKinshipRationale = "sonic_kinship_rationale"
        case essentialAlbums = "essential_albums"
        case contributingSources = "contributing_sources"
        case styles
    }
}

public struct DormantArtistRevisit: Identifiable, Codable {
    public var id: String { artistName }
    public let artistName: String
    public let revisitRationale: String
    public let albumToPlay: String
    public let connectedLibraryArtists: [String]
    public let contributingSources: [String]?
    public let styles: [String]?

    enum CodingKeys: String, CodingKey {
        case artistName = "artist_name"
        case revisitRationale = "revisit_rationale"
        case albumToPlay = "album_to_play"
        case connectedLibraryArtists = "connected_library_artists"
        case contributingSources = "contributing_sources"
        case styles
    }
}

public struct WishlistItem: Identifiable, Codable {
    public var id: String { artistName }
    public let artistName: String
    public let lineageCategory: String?
    public let connectedLibraryArtists: [String]?
    public let sonicKinshipRationale: String?
    public let essentialAlbums: [EssentialAlbumItem]?
    public let savedAt: Int?
    public let inLibrary: Bool?
    public let libraryTrackCount: Int?

    enum CodingKeys: String, CodingKey {
        case artistName = "artist_name"
        case lineageCategory = "lineage_category"
        case connectedLibraryArtists = "connected_library_artists"
        case sonicKinshipRationale = "sonic_kinship_rationale"
        case essentialAlbums = "essential_albums"
        case savedAt = "saved_at"
        case inLibrary = "in_library"
        case libraryTrackCount = "library_track_count"
    }
}

public enum DiscoveryLens: String, CaseIterable, Identifiable {
    case all = "All"
    case unowned = "Beyond Library"
    case dormant = "Dust Off Library"
    case roots = "Roots"
    case peers = "Contemporaries"
    case scions = "Next-Wave"
    case wishlist = "Wish List"

    public var id: String { rawValue }
    public var icon: String {
        switch self {
        case .all: return "sparkles"
        case .unowned: return "globe.americas.fill"
        case .dormant: return "tray.full.fill"
        case .roots: return "clock.arrow.circlepath"
        case .peers: return "person.2.fill"
        case .scions: return "bolt.fill"
        case .wishlist: return "star.fill"
        }
    }
}

public struct CrateDiggerStudioTab: View {
    @ObservedObject var state: AppStateManager
    @Environment(\.cadenceStudioSpacing) var spacing

    private static let fallbackStyles = [
        "Alternative/Indie Rock", "Alternative Pop/Rock", "Club/Dance", "Contemporary Pop/Rock",
        "Indie Rock", "Pop", "Dance-Pop", "Alternative Dance", "Indie Electronic",
        "House", "Dance-Rock", "Electronica", "Adult Alternative Pop/Rock", "College Rock", "Trip-Hop"
    ]

    @State var selectedLens: DiscoveryLens = .all
    @State var selectedFilterStyle: String = "All"
    @State var appendDiscoveries: Bool = false
    @State private var selectedStyleLens: String = "All"
    @State private var availableStyles: [String] = ["All"] + fallbackStyles
    // Results and running jobs live in CrateDiggerSession so they survive switching Studio tabs.
    @ObservedObject private var session = CrateDiggerSession.shared
    var unownedArtists: [UnownedArtistDiscovery] {
        get { session.unownedArtists } nonmutating set { session.unownedArtists = newValue }
    }
    var dormantArtists: [DormantArtistRevisit] { session.dormantArtists }
    private var connectedServices: [ConnectedServiceItem] { session.connectedServices }
    private var curationOverview: String { session.curationOverview }
    private var isDiscovering: Bool { session.isDiscovering }
    private var isHarvestingGraph: Bool { session.isHarvestingGraph }
    @State var wishlistItems: [WishlistItem] = []
    @State private var statusMessage: String = ""
    @State var copiedWishlist: Bool = false
    @State private var activeProvider: String = "gemini"
    @State private var activeGeminiModel: String = "gemini-3.5-flash"
    @State private var activeOpenaiModel: String = "gpt-4.1-mini"
    @State private var activeClaudeModel: String = "claude-sonnet-5-5"
    @State private var activeLocalModel: String = ""
    @State private var selectedDiscoveryCount: Int = 16

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        VStack(spacing: 0) {
            // Top Controls Bar
            HStack(spacing: 12) {
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 8) {
                        Text("Crate Digger & Catalog Horizon")
                            .font(.headline)
                            .fontWeight(.bold)
                        Text("Musicological Lineage & Re-Discovery")
                            .font(.cadenceSystem(size: 9.5, weight: .bold))
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(state.currentTheme.actionTint.opacity(0.12))
                            .foregroundColor(state.currentTheme.actionTint)
                            .themePill(theme: state.currentTheme)

                        // Active Catalog Source Indicator Badge
                        HStack(spacing: 4) {
                            Circle()
                                .fill(sourceColor)
                                .frame(width: 6, height: 6)
                            Text(sourceLabel)
                                .font(.cadenceSystem(size: 10, weight: .semibold))
                                .foregroundColor(.primary.opacity(0.9))
                        }
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2.5)
                        .background(sourceColor.opacity(0.12))
                        .themePill(theme: state.currentTheme)
                        .overlay(
                            state.currentTheme.shape(for: .control)
                                .stroke(sourceColor.opacity(0.25), lineWidth: 1)
                        )
                        .help("Active music catalog powering Crate Digger: \(sourceHelpText)")
                    }
                    Text("Discover unowned artists, essential acclaimed albums, and dust off overlooked library gems")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                }
                Spacer()

                // Fast Graph Ingestion Button & Info Popover
                CrateDiggerGraphSyncButton(
                    state: state,
                    isHarvestingGraph: isHarvestingGraph,
                    isDiscovering: isDiscovering,
                    progressPct: session.graphSyncProgress?.progressPct,
                    onSync: runHarvestGraph
                )
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 10)
            .background(state.currentTheme.canvasSurface)

            Divider()

            CrateDiggerGraphSyncProgressBanner(state: state, session: session)

            // Generation & Query Bar (Pre-Run Discovery Parameters)
            VStack(spacing: 8) {
                HStack(spacing: 10) {
                    HStack(spacing: 5) {
                        Image(systemName: "slider.horizontal.3")
                            .font(.cadenceSystem(size: 11))
                            .foregroundColor(.cadenceSecondaryText)
                        Text("Search & Discovery Parameters:")
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                            .foregroundColor(.cadenceSecondaryText)
                    }

                    // Style Cluster Menu (Search / Generation Bias)
                    Menu {
                        Button("All Preferred Styles") {
                            selectedStyleLens = "All"
                        }
                        Divider()
                        ForEach(availableStyles.filter { $0 != "All" }, id: \.self) { style in
                            Button(style) {
                                selectedStyleLens = style
                            }
                        }
                    } label: {
                        HStack(spacing: 5) {
                            Image(systemName: "music.quarternote.3")
                                .foregroundColor(state.currentTheme.actionTint)
                            Text(selectedStyleLens == "All" ? "Style: All Preferred" : "Style: \(selectedStyleLens)")
                                .font(.cadenceSystem(size: 11, weight: .medium))
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 4)
                        .background(state.currentTheme.chipSurface)
                        .cornerRadius(6)
                        .overlay(
                            RoundedRectangle(cornerRadius: 6)
                                .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                        )
                    }
                    .menuStyle(.borderlessButton)
                    .fixedSize()
                    .help("Biases LLM discovery toward this musical style when digging.")

                    // LLM Provider & Model Switcher Menu
                    Menu {
                        CatalogModelMenuItems(onSelect: selectModel)
                    } label: {
                        HStack(spacing: 5) {
                            Image(systemName: activeProvider == "gemini" ? "sparkles" : "cpu")
                                .foregroundColor(activeProvider == "openai" ? .purple : (activeProvider == "anthropic" ? .orange : state.currentTheme.actionTint))
                            Text(activeModelLabel)
                                .font(.cadenceSystem(size: 11, weight: .medium))
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 4)
                        .background(state.currentTheme.chipSurface)
                        .cornerRadius(6)
                        .overlay(
                            RoundedRectangle(cornerRadius: 6)
                                .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                        )
                    }
                    .menuStyle(.borderlessButton)
                    .fixedSize()
                    .help("Active LLM model: click to switch between Gemini and OpenAI models.")

                    // Result Count Menu
                    Menu {
                        Button("8 Discoveries (Quick)") { selectedDiscoveryCount = 8 }
                        Button("12 Discoveries (Balanced)") { selectedDiscoveryCount = 12 }
                        Button("16 Discoveries (Default)") { selectedDiscoveryCount = 16 }
                        Button("24 Discoveries (Deep Dig)") { selectedDiscoveryCount = 24 }
                        Button("32 Discoveries (Full Sweep)") { selectedDiscoveryCount = 32 }
                    } label: {
                        HStack(spacing: 5) {
                            Image(systemName: "number")
                                .foregroundColor(.cadenceSecondaryText)
                            Text("\(selectedDiscoveryCount) Discoveries")
                                .font(.cadenceSystem(size: 11, weight: .medium))
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 4)
                        .background(state.currentTheme.chipSurface)
                        .cornerRadius(6)
                        .overlay(
                            RoundedRectangle(cornerRadius: 6)
                                .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                        )
                    }
                    .menuStyle(.borderlessButton)
                    .menuIndicator(.hidden)
                    .fixedSize()
                    .help("Select volume of unowned artist discoveries to generate.")

                    appendDiscoveriesTogglePill

                    Spacer()

                    // Discover / Dig Crates CTA
                    Button(action: runDiscover) {
                        HStack(spacing: 6) {
                            if isDiscovering {
                                ProgressView()
                                    .controlSize(.small)
                            } else {
                                Image(systemName: "sparkles")
                            }
                            Text(isDiscovering ? "Digging..." : "Dig Crates (Discover)")
                                .font(.cadenceSystem(size: 12, weight: .semibold))
                                .lineLimit(1)
                        }
                        .padding(.horizontal, 14)
                        .padding(.vertical, 6)
                        .background(state.currentTheme.actionTint)
                        .foregroundColor(state.currentTheme.actionTintForeground)
                        .cornerRadius(6)
                    }
                    .buttonStyle(.plain)
                    .fixedSize()
                    .disabled(isDiscovering || isHarvestingGraph)
                }
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 8)
            .background(state.currentTheme.canvasSurface)

            Divider()

            // Connected Services Intelligence Strip
            if !connectedServices.isEmpty {
                HStack(spacing: 8) {
                    HStack(spacing: 4) {
                        Image(systemName: "cpu")
                            .font(.cadenceSystem(size: 9.5))
                            .foregroundColor(state.currentTheme.actionTint)
                        Text("Active Intelligence:")
                            .font(.cadenceSystem(size: 10, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                    }

                    ScrollView(.horizontal, showsIndicators: false) {
                        HStack(spacing: 6) {
                            ForEach(connectedServices) { s in
                                HStack(spacing: 4) {
                                    Circle()
                                        .fill(Color.green)
                                        .frame(width: 5, height: 5)
                                    Image(systemName: s.icon)
                                        .font(.cadenceSystem(size: 8.5))
                                    Text(s.name)
                                        .font(.cadenceSystem(size: 9.5, weight: .semibold))
                                }
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2.5)
                                .background(state.currentTheme.chipSurface)
                                .foregroundColor(.primary)
                                .cornerRadius(4)
                                .overlay(
                                    RoundedRectangle(cornerRadius: 4)
                                        .stroke(Color.secondary.opacity(0.15), lineWidth: 0.5)
                                )
                                .help(s.detail)
                            }
                        }
                    }
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 5)
                .background(state.currentTheme.chipSurface)

                Divider()
            }

            // In-Memory Result Filter Pills (Post-Generation Slicing)
            HStack(spacing: 8) {
                HStack(spacing: 4) {
                    Image(systemName: "line.3.horizontal.decrease.circle")
                        .font(.cadenceSystem(size: 10))
                        .foregroundColor(.cadenceSecondaryText)
                    Text("Filter View:")
                        .font(.cadenceSystem(size: 11, weight: .semibold))
                        .foregroundColor(.cadenceSecondaryText)
                }

                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 6) {
                        ForEach(DiscoveryLens.allCases) { lens in
                            let isSelected = (selectedLens == lens)
                            let count = countForLens(lens)
                            Button(action: {
                                withAnimation(.easeInOut(duration: 0.15)) {
                                    selectedLens = lens
                                }
                            }) {
                                HStack(spacing: 5) {
                                    Image(systemName: lens.icon)
                                        .font(.cadenceSystem(size: 10))
                                    Text(lens.rawValue)
                                        .font(.cadenceSystem(size: 11, weight: isSelected ? .bold : .medium))
                                    if count > 0 {
                                        Text("\(count)")
                                            .font(.cadenceSystem(size: 9.5, weight: .bold))
                                            .padding(.horizontal, 5)
                                            .padding(.vertical, 1)
                                            .background(isSelected ? state.currentTheme.actionTint.opacity(0.25) : Color.secondary.opacity(0.15))
                                            .cornerRadius(4)
                                    }
                                }
                                .padding(.horizontal, 9)
                                .padding(.vertical, 4.5)
                                .background(isSelected ? state.currentTheme.actionTint.opacity(0.18) : state.currentTheme.chipSurface)
                                .foregroundColor(isSelected ? state.currentTheme.readableAccent : .cadenceSecondaryText)
                                .cornerRadius(6)
                                .overlay(
                                    RoundedRectangle(cornerRadius: 6)
                                        .stroke(isSelected ? state.currentTheme.actionTint.opacity(0.4) : state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                                )
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }

                filterStyleMenu

                Spacer()
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 6)
            .background(state.currentTheme.canvasSurface)

            Divider()

            // Main Content Area
            if isDiscovering {
                VStack(spacing: 16) {
                    Spacer()
                    ProgressView()
                        .controlSize(.large)
                    Text("Analyzing \(sourceCatalogDescription) and mining similar graph...")
                        .font(.headline)
                        .foregroundColor(.primary)
                    Text("Crate Digger is consulting \(activeModelLabel) for landmark acclaimed albums and musicological lineage...")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                    Spacer()
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity)
            } else if selectedLens == .wishlist {
                wishlistView
            } else if unownedArtists.isEmpty && dormantArtists.isEmpty {
                emptyStateView
            } else {
                discoveryFeedView
            }
        }
        .onAppear {
            syncActiveModelSettings()
            loadTasteProfileStyles()
            loadWishlist()
            loadLastDiscoveries()
        }
    }

    // MARK: - Empty State
    private var emptyStateView: some View {
        VStack(spacing: 16) {
            Spacer()
            Image(systemName: "opticaldisc.fill")
                .font(.cadenceSystem(size: 48))
                .foregroundColor(sourceColor.opacity(0.8))
            VStack(spacing: 4) {
                Text("Ready to Dig into Musical Lineage")
                    .font(.title3)
                    .fontWeight(.bold)
                Text("Crate Digger leverages your \(sourceEmptyDescription) and 35k similar artist graph\nto unearth unowned artists with benchmark albums and dust off forgotten library gems.")
                    .font(.callout)
                    .foregroundColor(.cadenceSecondaryText)
                    .multilineTextAlignment(.center)
                    .frame(maxWidth: 580)
            }

            Button(action: runDiscover) {
                HStack(spacing: 6) {
                    Image(systemName: "sparkles")
                    Text("Start Discovery Session")
                        .fontWeight(.semibold)
                }
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .background(state.currentTheme.actionTint)
                .foregroundColor(state.currentTheme.actionTintForeground)
                .cornerRadius(8)
            }
            .buttonStyle(.plain)

            Spacer()
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
    }

    // MARK: - Discovery Feed
    private var discoveryFeedView: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                // Curation Overview Header
                if !curationOverview.isEmpty && selectedLens != .wishlist {
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(spacing: 6) {
                            Image(systemName: "quote.bubble.fill")
                                .foregroundColor(state.currentTheme.readableAccent)
                            Text("Musicological Narrative")
                                .font(.cadenceSystem(size: 11, weight: .bold))
                                .foregroundColor(state.currentTheme.readableAccent)
                        }
                        Text(curationOverview)
                            .font(.cadenceSystem(size: 12.5))
                            .foregroundColor(.primary)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(12)
                    .background(state.currentTheme.cardSurface)
                    .cornerRadius(8)
                    .overlay(
                        RoundedRectangle(cornerRadius: 8)
                            .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                    )
                    .textSelection(.enabled)
                }

                // Unowned Artists Section (Primary Goal)
                if shouldShowUnowned {
                    let filteredUnowned = getFilteredUnowned()
                    if !filteredUnowned.isEmpty {
                        VStack(alignment: .leading, spacing: 10) {
                            HStack {
                                Label("Beyond My Library (Unowned)", systemImage: "globe.americas.fill")
                                    .font(.headline)
                                    .fontWeight(.bold)
                                Text("\(filteredUnowned.count) discoveries")
                                    .font(.caption)
                                    .foregroundColor(.cadenceSecondaryText)
                            }

                            LazyVGrid(columns: [GridItem(.adaptive(minimum: 420), spacing: 14)], spacing: 14) {
                                ForEach(filteredUnowned) { artist in
                                    unownedArtistCard(artist)
                                }
                            }
                        }
                    }
                }

                // Dormant Library Section (Secondary Goal)
                if shouldShowDormant {
                    let filteredDormant = getFilteredDormant()
                    if !filteredDormant.isEmpty {
                        VStack(alignment: .leading, spacing: 10) {
                            HStack {
                                Label("Dust Off Your Collection (In Library • 0–4 Plays)", systemImage: "tray.full.fill")
                                    .font(.headline)
                                    .fontWeight(.bold)
                                Text("\(filteredDormant.count) dormant gems")
                                    .font(.caption)
                                    .foregroundColor(.cadenceSecondaryText)
                            }

                            LazyVGrid(columns: [GridItem(.adaptive(minimum: 420), spacing: 14)], spacing: 14) {
                                ForEach(filteredDormant) { artist in
                                    dormantArtistCard(artist)
                                }
                            }
                        }
                    }
                }
            }
            .padding(spacing.outerPadding)
            .textSelection(.enabled)
        }
    }

    // MARK: - Unowned Artist Card
    private func unownedArtistCard(_ artist: UnownedArtistDiscovery) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            // Top Row: Name, Category Badge & Wishlist Button
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 8) {
                        Text(artist.artistName)
                            .font(.title3)
                            .fontWeight(.bold)

                        HStack(spacing: 4) {
                            Image(systemName: artist.categoryIcon)
                                .font(.cadenceSystem(size: 9))
                            Text(artist.categoryBadgeTitle)
                                .font(.cadenceSystem(size: 10, weight: .bold))
                        }
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(artist.categoryBadgeColor.opacity(0.18))
                        .foregroundColor(artist.categoryTextColor)
                        .cornerRadius(4)
                        .textSelection(.disabled)
                    }

                    if !artist.connectedLibraryArtists.isEmpty {
                        Text("Connected via your favorites: \(artist.connectedLibraryArtists.joined(separator: ", "))")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                            .lineLimit(1)
                    }
                }
                Spacer()

                // Bookmark / Wish List Button
                let isBookmarked = wishlistItems.contains(where: { $0.artistName.lowercased() == artist.artistName.lowercased() })
                Button(action: {
                    toggleBookmark(artist)
                }) {
                    Image(systemName: isBookmarked ? "star.fill" : "star")
                        .foregroundColor(isBookmarked ? .yellow : .secondary)
                        .font(.cadenceSystem(size: 14))
                }
                .buttonStyle(.plain)
                .textSelection(.disabled)
                .help(isBookmarked ? "Remove from Wish List" : "Add to Wish List")
            }

            // Kinship / Sound description
            if !artist.sonicKinshipRationale.isEmpty {
                Text(artist.sonicKinshipRationale)
                    .font(.cadenceSystem(size: 11.5))
                    .foregroundColor(.primary)
                    .lineLimit(3)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Divider()

            // Essential Acclaimed Albums (Clean, uniform 1-album benchmark)
            if !artist.essentialAlbums.isEmpty {
                VStack(alignment: .leading, spacing: 4) {
                    Text("ESSENTIAL ACCLAIMED ALBUM(S)")
                        .font(.cadenceSystem(size: 9.5, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)

                    ForEach(artist.essentialAlbums.prefix(1)) { album in
                        VStack(alignment: .leading, spacing: 2) {
                            HStack(spacing: 6) {
                                Image(systemName: "opticaldisc")
                                    .font(.cadenceSystem(size: 11))
                                    .foregroundColor(state.currentTheme.readableAccent)
                                (Text(album.albumTitle).font(.cadenceSystem(size: 12, weight: .bold))
                                + Text(" (\(String(album.releaseYear)))").font(.cadenceSystem(size: 11)).foregroundColor(.cadenceSecondaryText))
                                .lineLimit(1)
                            }
                            if !album.acclaimTier.isEmpty {
                                Text(album.acclaimTier)
                                    .font(.cadenceSystem(size: 10.5))
                                    .foregroundColor(state.currentTheme.readableAccent)
                                    .lineLimit(1)
                            }
                            if !album.entryPointTracks.isEmpty {
                                Text("Audition: \(album.entryPointTracks.joined(separator: ", "))")
                                    .font(.cadenceSystem(size: 10))
                                    .foregroundColor(.cadenceSecondaryText)
                                    .lineLimit(1)
                            }
                        }
                    }
                }
            }

            Spacer(minLength: 6)

            Divider()

            // Bottom Actions: External Links & Service Attribution Badges
            VStack(alignment: .leading, spacing: 6) {
                styleBadgesRow(artist.styles)
                if let srcs = artist.contributingSources, !srcs.isEmpty {
                    HStack(spacing: 5) {
                        Text("Signals:")
                            .font(.cadenceSystem(size: 9, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                        ForEach(srcs, id: \.self) { src in
                            Text(src)
                                .font(.cadenceSystem(size: 8.5, weight: .semibold))
                                .padding(.horizontal, 4)
                                .padding(.vertical, 1.5)
                                .background(state.currentTheme.chipSurface)
                                .foregroundColor(.cadenceSecondaryText)
                                .cornerRadius(3)
                        }
                    }
                }

                FlowLayout(horizontalSpacing: 6, verticalSpacing: 6) {
                    let encArt = artist.artistName.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? ""

                    if isNavidromeActive && state.enableNavidrome && !state.navidromeUrl.isEmpty {
                        let navBase = state.navidromeUrl.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
                        externalLinkButton("Navidrome", icon: "music.note.house.fill", url: navidromeArtistUrl(baseUrl: navBase, artistName: artist.artistName))
                    }

                    externalLinkButton("Bandcamp", icon: "waveform", url: "https://bandcamp.com/search?q=\(encArt)")
                    externalLinkButton("RateYourMusic", icon: "star.leadinghalf.filled", url: "https://rateyourmusic.com/search?searchterm=\(encArt)")
                    externalLinkButton("Discogs", icon: "circle.grid.cross", url: "https://www.discogs.com/search/?q=\(encArt)&type=artist")

                    if !isNavidromeActive && state.enableNavidrome && !state.navidromeUrl.isEmpty {
                        let navBase = state.navidromeUrl.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
                        externalLinkButton("Navidrome", icon: "music.note.house", url: navidromeArtistUrl(baseUrl: navBase, artistName: artist.artistName))
                    }

                    Button(action: {
                        dismissArtistAction(artist.artistName)
                    }) {
                        HStack(spacing: 3) {
                            Image(systemName: "xmark")
                                .font(.cadenceSystem(size: 8))
                            Text("Dismiss")
                                .font(.cadenceSystem(size: 10))
                                .lineLimit(1)
                                .fixedSize(horizontal: true, vertical: false)
                        }
                        .padding(.horizontal, 6)
                        .padding(.vertical, 3)
                        .background(state.currentTheme.chipSurface)
                        .foregroundColor(.cadenceSecondaryText)
                        .cornerRadius(4)
                    }
                    .buttonStyle(.plain)
                    .help("Dismiss: never recommend this artist again")
                }
            }
            .textSelection(.disabled)
        }
        .padding(14)
        .frame(maxWidth: .infinity, minHeight: state.textScale.scaledDimension(285, incrementPerStep: 20), alignment: .topLeading)
        .themeCard(theme: state.currentTheme)
        .textSelection(.enabled)
    }

    // MARK: - Dormant Library Card
    private func dormantArtistCard(_ artist: DormantArtistRevisit) -> some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .top) {
                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 8) {
                        Text(artist.artistName)
                            .font(.title3)
                            .fontWeight(.bold)

                        HStack(spacing: 4) {
                            Image(systemName: "tray.full.fill")
                                .font(.cadenceSystem(size: 9))
                            Text("In Your Library")
                                .font(.cadenceSystem(size: 10, weight: .bold))
                        }
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2)
                        .background(Color.cadenceStatusGreen.opacity(0.18))
                        .foregroundColor(.cadenceStatusGreen)
                        .cornerRadius(4)
                    }

                    if !artist.connectedLibraryArtists.isEmpty {
                        Text("Shares DNA with your rotation: \(artist.connectedLibraryArtists.joined(separator: ", "))")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                            .lineLimit(1)
                    }
                }
                Spacer()
            }

            Text(artist.revisitRationale)
                .font(.cadenceSystem(size: 11.5))
                .foregroundColor(.primary)
                .lineLimit(3)
                .fixedSize(horizontal: false, vertical: true)

            Divider()

            HStack(spacing: 6) {
                Image(systemName: "opticaldisc.fill")
                    .foregroundColor(.cadenceStatusGreen)
                    .font(.cadenceSystem(size: 11))
                Text("Album to Dust Off:")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Text(artist.albumToPlay)
                    .font(.cadenceSystem(size: 11.5, weight: .semibold))
                    .foregroundColor(.primary)
                    .lineLimit(1)
            }

            Spacer(minLength: 6)

            Divider()

            VStack(alignment: .leading, spacing: 6) {
                styleBadgesRow(artist.styles)
                if let srcs = artist.contributingSources, !srcs.isEmpty {
                    HStack(spacing: 5) {
                        Text("Signals:")
                            .font(.cadenceSystem(size: 9, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                        ForEach(srcs, id: \.self) { src in
                            Text(src)
                                .font(.cadenceSystem(size: 8.5, weight: .semibold))
                                .padding(.horizontal, 4)
                                .padding(.vertical, 1.5)
                                .background(state.currentTheme.chipSurface)
                                .foregroundColor(.cadenceSecondaryText)
                                .cornerRadius(3)
                        }
                    }
                }

                FlowLayout(horizontalSpacing: 6, verticalSpacing: 6) {
                    curateMixButton(for: artist)
                    if isNavidromeActive && state.enableNavidrome && !state.navidromeUrl.isEmpty {
                        navidromeArtistButton(artist.artistName, icon: "music.note.house.fill")
                    }

                    if state.enablePlex {
                        Button(action: { openPlexArtistPage(artist.artistName) }) {
                            HStack(spacing: 3) {
                                Image(systemName: "server.rack").font(.cadenceSystem(size: 9))
                                Text("Plex").font(.cadenceSystem(size: 10)).lineLimit(1).fixedSize(horizontal: true, vertical: false)
                            }
                            .padding(.horizontal, 6).padding(.vertical, 3)
                            .background(state.currentTheme.chipSurface).cornerRadius(4)
                        }
                        .buttonStyle(.plain)
                        .help("Open \(artist.artistName) in Plex")
                    }

                    if !isNavidromeActive && state.enableNavidrome && !state.navidromeUrl.isEmpty {
                        navidromeArtistButton(artist.artistName, icon: "music.note.house")
                    }
                }
            }
            .textSelection(.disabled)
        }
        .padding(14)
        .frame(maxWidth: .infinity, minHeight: state.textScale.scaledDimension(285, incrementPerStep: 20), alignment: .topLeading)
        .themeCard(theme: state.currentTheme)
        .textSelection(.enabled)
    }

    // MARK: - Wish List View
    func navidromeArtistUrl(baseUrl: String, artistName: String) -> String {
        let cleanBase = baseUrl.trimmingCharacters(in: CharacterSet(charactersIn: "/"))
        let lowerName = artistName.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let encName = lowerName.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? lowerName
        return "\(cleanBase)/app/#/artist?displayedFilters=%7B%7D&filter=%7B%22role%22%3A%22albumartist%22%2C%22name%22%3A%22\(encName)%22%7D&order=ASC&page=1&perPage=50&sort=name"
    }

    func externalLinkButton(_ title: String, icon: String, url: String) -> some View {
        Button(action: {
            if let u = URL(string: url) {
                NSWorkspace.shared.open(u)
            }
        }) {
            HStack(spacing: 3) {
                Image(systemName: icon)
                    .font(.cadenceSystem(size: 9))
                Text(title)
                    .font(.cadenceSystem(size: 10))
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }
            .padding(.horizontal, 6)
            .padding(.vertical, 3)
            .background(state.currentTheme.chipSurface)
            .cornerRadius(4)
        }
        .buttonStyle(.plain)
    }

    // MARK: - Backend IPC Actions
    private func loadTasteProfileStyles() {
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--taste-profile"])
            if res.exitCode == 0, let data = res.output.data(using: .utf8) {
                if let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                   let prof = root["taste_profile"] as? [String: Any],
                   let clusters = prof["top_style_clusters"] as? [String],
                   !clusters.isEmpty {
                    DispatchQueue.main.async {
                        self.availableStyles = ["All"] + clusters
                    }
                }
            }
        }
    }

    func loadWishlist() {
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--wishlist"])
            if res.exitCode == 0, let data = res.output.data(using: .utf8) {
                if let root = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                   let rawItems = root["wishlist"] as? [[String: Any]] {
                    if let jsonData = try? JSONSerialization.data(withJSONObject: rawItems),
                       let items = try? JSONDecoder().decode([WishlistItem].self, from: jsonData) {
                        DispatchQueue.main.async {
                            self.wishlistItems = items
                        }
                    }
                }
            }
        }
    }

    private func runHarvestGraph() {
        session.runHarvestGraph(state: state)
    }

    private var activeModelLabel: String {
        if activeProvider == "openai" {
            let short = activeOpenaiModel.replacingOccurrences(of: "gpt-", with: "GPT-")
            return "OpenAI: \(short)"
        } else if activeProvider == "anthropic" {
            return "Claude: \(activeClaudeModel.replacingOccurrences(of: "claude-", with: ""))"
        } else if activeProvider == "local" {
            return "Local: \(activeLocalModel)"
        } else {
            let short = activeGeminiModel
                .replacingOccurrences(of: "gemini-", with: "")
                .replacingOccurrences(of: "-flash-lite", with: " Flash Lite")
                .replacingOccurrences(of: "-flash", with: " Flash")
            return "Gemini: \(short)"
        }
    }

    private var isNavidromeActive: Bool {
        state.librarySource.lowercased() == "navidrome" || (!state.enablePlex && state.enableNavidrome)
    }

    private var sourceColor: Color {
        if isNavidromeActive {
            return .blue
        } else {
            return state.currentTheme.actionTint
        }
    }

    private var sourceLabel: String {
        if isNavidromeActive {
            let trkCount = state.navidromeStats.totalTracks > 0 ? state.navidromeStats.totalTracks : 47131
            return "Navidrome (\(trkCount.formatted()) tracks)"
        } else {
            let trkCount = state.libraryStats.totalTracks > 0 ? state.libraryStats.totalTracks : 47517
            return "Plex Catalog (\(trkCount.formatted()) tracks)"
        }
    }

    private var sourceHelpText: String {
        if isNavidromeActive {
            return "Navidrome (Subsonic) self-hosted music library with 1,700+ star ratings and play history"
        } else {
            return "Plex Media Server catalog with high-dimensional Sonic Analysis"
        }
    }

    private var sourceCatalogDescription: String {
        if isNavidromeActive {
            let artCount = state.navidromeStats.totalFolders > 0 ? state.navidromeStats.totalFolders : 3702
            return "\(artCount.formatted()) Navidrome library artists"
        } else {
            let artCount = state.libraryStats.totalArtists > 0 ? state.libraryStats.totalArtists : 1331
            return "\(artCount.formatted()) Plex library artists"
        }
    }

    private var sourceEmptyDescription: String {
        if isNavidromeActive {
            let trkCount = state.navidromeStats.totalTracks > 0 ? state.navidromeStats.totalTracks : 47131
            return "your \(trkCount.formatted()) Navidrome track catalog, 1.7k star ratings"
        } else {
            let trkCount = state.libraryStats.totalTracks > 0 ? state.libraryStats.totalTracks : 47517
            return "your \(trkCount.formatted()) track library, ratings"
        }
    }

    private func selectModel(_ provider: String, _ model: String) {
        activeProvider = provider
        switch provider {
        case "openai": activeOpenaiModel = model
        case "anthropic": activeClaudeModel = model
        case "local": activeLocalModel = model
        default: activeGeminiModel = model
        }
        let modelKey = ["openai": "OPENAI_MODEL", "anthropic": "ANTHROPIC_MODEL", "local": "LOCAL_LLM_MODEL"][provider] ?? "AI_MODEL"
        StorageManager.shared.setEnvValue(key: "AI_PROVIDER", value: provider)
        StorageManager.shared.setEnvValue(key: modelKey, value: model)
        state.aiProvider = provider
    }

    private func syncActiveModelSettings() {
        if let prov = StorageManager.shared.getEnvValue(for: "AI_PROVIDER"), !prov.isEmpty {
            activeProvider = prov
        } else if !state.aiProvider.isEmpty {
            activeProvider = state.aiProvider
        }
        if let gm = StorageManager.shared.getEnvValue(for: "AI_MODEL"), !gm.isEmpty {
            activeGeminiModel = gm
        }
        if let om = StorageManager.shared.getEnvValue(for: "OPENAI_MODEL"), !om.isEmpty {
            activeOpenaiModel = om
        }
        if let cm = StorageManager.shared.getEnvValue(for: "ANTHROPIC_MODEL"), !cm.isEmpty { activeClaudeModel = cm }
        if let lm = StorageManager.shared.getEnvValue(for: "LOCAL_LLM_MODEL"), !lm.isEmpty { activeLocalModel = lm }
    }

    private func loadLastDiscoveries() {
        session.loadLastDiscoveries(repoPath: state.repoPath)
    }

    private func runDiscover() {
        var args = [
            "cli_actions.py",
            "--discover-artists",
            "--provider", activeProvider,
            "--model", ["openai": activeOpenaiModel, "anthropic": activeClaudeModel, "local": activeLocalModel][activeProvider] ?? activeGeminiModel,
            "--unowned-count", String(selectedDiscoveryCount),
            "--dormant-count", String(max(4, selectedDiscoveryCount / 3))
        ]
        if selectedStyleLens != "All" {
            args.append(contentsOf: ["--style-lens", selectedStyleLens])
        }
        let shouldAppend = appendDiscoveries && (!unownedArtists.isEmpty || !dormantArtists.isEmpty)
        if shouldAppend {
            args.append("--append-discoveries")
        } else {
            selectedFilterStyle = "All"
        }

        session.runDiscover(state: state, arguments: args, styleLens: selectedStyleLens)
    }
}
