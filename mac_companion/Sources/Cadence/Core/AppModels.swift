import SwiftUI
import AppKit

// MARK: - Safe JSON Extraction Extension
public extension Dictionary where Key == String, Value == Any {
    func intValue(forKey key: String, default defaultValue: Int = 0) -> Int {
        if let num = self[key] as? NSNumber { return num.intValue }
        if let str = self[key] as? String, let val = Int(str) { return val }
        return defaultValue
    }

    func doubleValue(forKey key: String, default defaultValue: Double = 0.0) -> Double {
        if let num = self[key] as? NSNumber { return num.doubleValue }
        if let str = self[key] as? String, let val = Double(str) { return val }
        return defaultValue
    }

    func stringValue(forKey key: String, default defaultValue: String = "") -> String {
        return (self[key] as? String) ?? defaultValue
    }

    func boolValue(forKey key: String, default defaultValue: Bool = false) -> Bool {
        if let b = self[key] as? Bool { return b }
        if let num = self[key] as? NSNumber { return num.boolValue }
        return defaultValue
    }
}

public func formatSubduedSummary(_ raw: String) -> String {
    var text = raw
        .replacingOccurrences(of: "🧭 Source Prompt:", with: "Source Prompt:")
        .replacingOccurrences(of: "🧭 Source:", with: "Source:")
        .replacingOccurrences(of: "🌤️ Weather:", with: "• Weather:")
        .replacingOccurrences(of: "🌤 Weather:", with: "• Weather:")
        .replacingOccurrences(of: "⚡ Health:", with: "• Health:")
        .replacingOccurrences(of: "⚡ Health Reason:", with: "• Health Reason:")
        .replacingOccurrences(of: "🤖 Curator:", with: "• Curator:")
        .replacingOccurrences(of: "📅 Generated:", with: "• Generated:")
        .replacingOccurrences(of: "🎯 Profile:", with: "• Profile:")
        .replacingOccurrences(of: "⚡ Curated", with: "• Curated")

    if text.contains("Source Prompt:") && !text.contains("\n\nSource Prompt:") {
        text = text.replacingOccurrences(of: "\nSource Prompt:", with: "\n\nSource Prompt:")
    }
    if text.contains("Source: Hevy Routine") && !text.contains("\n\nSource: Hevy Routine") {
        text = text.replacingOccurrences(of: "\nSource: Hevy Routine", with: "\n\nSource: Hevy Routine")
    }

    let bulletPrefixes = ["\n• Weather:", "\n• Health:", "\n• Curator:", "\n• Generated:"]
    for bp in bulletPrefixes {
        if text.contains(bp) && !text.contains("\n\(bp)") {
            text = text.replacingOccurrences(of: bp, with: "\n" + bp)
            break
        }
    }

    return text.trimmingCharacters(in: .whitespacesAndNewlines)
}

public enum CurationMode: String, CaseIterable, Identifiable {
    case balanced = "balanced"
    case favorites = "favorites"
    case discovery = "discovery"

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .balanced: return "Balanced"
        case .favorites: return "Crowd Pleasers"
        case .discovery: return "Deep Cuts"
        }
    }

    public var shortSubtitle: String {
        switch self {
        case .balanced: return "25% Fav · 35% Mid · 40% Gems/New"
        case .favorites: return "65% High-Rotation Favorites"
        case .discovery: return "70% Forgotten Gems & Unplayed"
        }
    }

    public var iconName: String {
        switch self {
        case .balanced: return "slider.horizontal.3"
        case .favorites: return "flame.fill"
        case .discovery: return "sparkles"
        }
    }
}

// MARK: - Central Theme Alias
public typealias AppTheme = ThemePalette


public struct LibraryStatsSummary: Equatable {
    public var totalTracks: Int = 0
    public var totalArtists: Int = 0
    public var totalAlbums: Int = 0
    public var sonicTracks: Int = 0
    public var sonicCoveragePct: Double = 0.0
    public var genreTracks: Int = 0
    public var trackGenreCoveragePct: Double = 0.0
    public var genreAlbums: Int = 0
    public var albumGenreCoveragePct: Double = 0.0
    public var moodTracks: Int = 0
    public var moodCoveragePct: Double = 0.0
    public var loudnessTracks: Int = 0
    public var loudnessCoveragePct: Double = 0.0
    public var bpmTracks: Int = 0
    public var bpmCoveragePct: Double = 0.0
    public var skippedTracks: Int = 0
    public var ratedTracks: Int = 0
    public var starredTracks: Int = 0
    public var totalHours: Double = 0.0

    public init() {}

    public static func fromDict(_ st: [String: Any]) -> LibraryStatsSummary {
        var stats = LibraryStatsSummary()
        stats.totalTracks = st.intValue(forKey: "total_tracks")
        stats.totalArtists = st.intValue(forKey: "total_artists")
        stats.totalAlbums = st.intValue(forKey: "total_albums")
        stats.sonicTracks = st.intValue(forKey: "sonic_tracks")
        stats.sonicCoveragePct = st.doubleValue(forKey: "sonic_coverage_pct")
        stats.genreTracks = st.intValue(forKey: "genre_tracks")
        stats.trackGenreCoveragePct = st.doubleValue(forKey: "genre_coverage_pct")
        stats.genreAlbums = st.intValue(forKey: "genre_albums")
        stats.albumGenreCoveragePct = st.doubleValue(forKey: "album_genre_coverage_pct")
        stats.moodTracks = st.intValue(forKey: "mood_tracks")
        stats.moodCoveragePct = st.doubleValue(forKey: "mood_coverage_pct")
        stats.loudnessTracks = st.intValue(forKey: "loudness_tracks")
        stats.loudnessCoveragePct = st.doubleValue(forKey: "loudness_coverage_pct")
        stats.bpmTracks = st.intValue(forKey: "bpm_tracks")
        stats.bpmCoveragePct = st.doubleValue(forKey: "bpm_coverage_pct")
        stats.skippedTracks = st.intValue(forKey: "skipped_tracks")
        stats.ratedTracks = st.intValue(forKey: "rated_tracks")
        stats.starredTracks = st.intValue(forKey: "starred_tracks")
        stats.totalHours = st.doubleValue(forKey: "total_hours")
        return stats
    }
}

public struct NavidromeStatsSummary: Equatable {
    public var connected: Bool = false
    public var totalTracks: Int = 0
    public var totalFolders: Int = 0
    public var starredTracks: Int = 0
    public var ratedTracks: Int = 0
    public var serverVersion: String = ""
    public var openSubsonic: Bool = false
    public var lastScan: String = ""
    public var isScanning: Bool = false
    public var latencyMs: Int = 0
    /// True when Python returned its last good value because the live query overran its budget.
    public var stale: Bool = false

    public init() {}
}

public struct RatingsSyncStatusSummary: Equatable {
    public var syncEnabled: Bool = true
    public var status: String = "in_sync"
    public var lastSyncTimestamp: String = ""
    public var lastSyncSummary: String = "Ready to sync"
    public var plexRatedCount: Int = 0
    public var navidromeRatedCount: Int = 0
    public var navidromeStarredCount: Int = 0

    public init() {}
}

public struct PendingTrackItem: Identifiable, Hashable {
    public var id: String { "\(ratingKey)_\(title)" }
    public let ratingKey: Int
    public let title: String
    public let artist: String
    public let album: String
    public let durationMs: Int
    public let phase: String
    public let reason: String
    public let isSonicBridge: Bool
    public var userRating: Double
    public var isSharedPick: Bool
    public var sonicProvider: String? = nil
    public var sonicAnchorTitle: String? = nil
    public var loudnessLufs: Double? = nil
    public var loudnessDeltaDb: Double? = nil
    public var bpm: Double? = nil
    public var camelotKey: String? = nil
    /// Plex/Navidrome candidates weighed for this bridge (Bridge Method "Plex + Navidrome"), one per line.
    public var bridgeChoices: String? = nil

    public var formattedRating: String? {
        guard userRating > 0 else { return nil }
        return String(format: "%.1f", userRating / 2.0)
    }

    public init(
        ratingKey: Int,
        title: String,
        artist: String,
        album: String,
        durationMs: Int,
        phase: String,
        reason: String,
        isSonicBridge: Bool,
        userRating: Double = 0.0,
        isSharedPick: Bool = false,
        sonicProvider: String? = nil,
        sonicAnchorTitle: String? = nil,
        loudnessLufs: Double? = nil, loudnessDeltaDb: Double? = nil,
        bpm: Double? = nil, camelotKey: String? = nil, bridgeChoices: String? = nil
    ) {
        self.bridgeChoices = bridgeChoices
        self.ratingKey = ratingKey
        self.title = title
        self.artist = artist
        self.album = album
        self.durationMs = durationMs
        self.phase = phase
        self.reason = reason
        self.isSonicBridge = isSonicBridge
        self.userRating = userRating
        self.isSharedPick = isSharedPick
        self.sonicProvider = sonicProvider
        self.sonicAnchorTitle = sonicAnchorTitle
        self.loudnessLufs = loudnessLufs
        self.loudnessDeltaDb = loudnessDeltaDb
        self.bpm = bpm; self.camelotKey = camelotKey
    }
}

public struct InteractiveStarRatingView: View {
    public let rating: Double
    public var maxStars: Int = 5
    public var onRate: (Double) -> Void

    @State private var hoverStar: Int? = nil

    private var currentFiveStar: Double {
        rating > 0 ? (rating / 2.0) : 0.0
    }

    public init(rating: Double, maxStars: Int = 5, onRate: @escaping (Double) -> Void) {
        self.rating = rating
        self.maxStars = maxStars
        self.onRate = onRate
    }

    public var body: some View {
        HStack(spacing: 2) {
            ForEach(1...maxStars, id: \.self) { star in
                let isFilled: Bool = {
                    if let h = hoverStar {
                        return star <= h
                    }
                    return Double(star) <= currentFiveStar.rounded(.up) && currentFiveStar > 0
                }()

                Button(action: {
                    if Int(currentFiveStar.rounded()) == star {
                        onRate(0.0)
                    } else {
                        onRate(Double(star) * 2.0)
                    }
                }) {
                    Image(systemName: isFilled ? "star.fill" : "star")
                        .font(.system(size: 8.5))
                        .foregroundColor(isFilled ? Color.orange : Color.secondary.opacity(0.35))
                }
                .buttonStyle(.plain)
                .help("Rate track \(star) star\(star > 1 ? "s" : "")")
                .onHover { inside in
                    if inside {
                        hoverStar = star
                    } else if hoverStar == star {
                        hoverStar = nil
                    }
                }
            }
        }
    }
}

public struct CandidatePayload: Equatable {
    public var modelId: String = ""
    public var provider: String = ""
    public var playlistTitle: String = ""
    public var rationale: String = ""
    public var trackCount: Int = 0
    public var durationMinutes: Double = 0.0
    public var tracks: [PendingTrackItem] = []

    public init(
        modelId: String = "",
        provider: String = "",
        playlistTitle: String = "",
        rationale: String = "",
        trackCount: Int = 0,
        durationMinutes: Double = 0.0,
        tracks: [PendingTrackItem] = []
    ) {
        self.modelId = modelId
        self.provider = provider
        self.playlistTitle = playlistTitle
        self.rationale = rationale
        self.trackCount = trackCount > 0 ? trackCount : tracks.count
        self.durationMinutes = durationMinutes
        self.tracks = tracks
    }
}

public struct PendingPlaylistSummary: Equatable {
    public var title: String = ""
    public var routineTitle: String? = nil
    public var replacePlaylistId: String? = nil
    public var rationale: String = ""
    public var prompt: String = ""
    public var targetDurationMinutes: Int = 45
    public var durationMinutes: Double = 0.0
    public var trackCount: Int = 0
    public var model: String = ""
    public var tracks: [PendingTrackItem] = []
    public var alternativeTitle: String? = nil
    public var alternativeModel: String? = nil
    public var alternativeRationale: String? = nil
    public var alternativeTrackCount: Int = 0
    public var alternativeDurationMinutes: Double = 0.0
    public var alternativeTracks: [PendingTrackItem] = []
    public var comparisonSummary: String? = nil
    public var routineDeltaSummary: String? = nil
    public var activeSlot: String = "A"
    public var candidateA: CandidatePayload = CandidatePayload()
    public var candidateB: CandidatePayload? = nil
    public var curationProvenance: CurationProvenanceDTO? = nil
    public var origin: String = "manual_dj" // manual_dj, sonic_depth, song_path, ...

    public init(
        title: String = "",
        routineTitle: String? = nil,
        replacePlaylistId: String? = nil,
        rationale: String = "",
        prompt: String = "",
        targetDurationMinutes: Int = 45,
        durationMinutes: Double = 0.0,
        trackCount: Int = 0,
        model: String = "",
        tracks: [PendingTrackItem] = [],
        alternativeTitle: String? = nil,
        alternativeModel: String? = nil,
        alternativeRationale: String? = nil,
        alternativeTrackCount: Int = 0,
        alternativeDurationMinutes: Double = 0.0,
        alternativeTracks: [PendingTrackItem] = [],
        comparisonSummary: String? = nil,
        routineDeltaSummary: String? = nil,
        activeSlot: String = "A",
        candidateA: CandidatePayload? = nil,
        candidateB: CandidatePayload? = nil,
        curationProvenance: CurationProvenanceDTO? = nil
    ) {
        self.title = title
        self.routineTitle = routineTitle
        self.replacePlaylistId = replacePlaylistId
        self.rationale = rationale
        self.prompt = prompt
        self.targetDurationMinutes = targetDurationMinutes
        self.durationMinutes = durationMinutes
        self.trackCount = trackCount
        self.model = model
        self.tracks = tracks
        self.alternativeTitle = alternativeTitle
        self.alternativeModel = alternativeModel
        self.alternativeRationale = alternativeRationale
        self.alternativeTrackCount = alternativeTrackCount
        self.alternativeDurationMinutes = alternativeDurationMinutes
        self.alternativeTracks = alternativeTracks
        self.comparisonSummary = comparisonSummary
        self.routineDeltaSummary = routineDeltaSummary
        self.activeSlot = activeSlot
        self.curationProvenance = curationProvenance
        if let candA = candidateA {
            self.candidateA = candA
        } else {
            self.candidateA = CandidatePayload(
                modelId: model,
                provider: "gemini",
                playlistTitle: title,
                rationale: rationale,
                trackCount: trackCount,
                durationMinutes: durationMinutes,
                tracks: tracks
            )
        }
        if let candB = candidateB {
            self.candidateB = candB
        } else if let altM = alternativeModel, !altM.isEmpty || !alternativeTracks.isEmpty {
            self.candidateB = CandidatePayload(
                modelId: altM,
                provider: "chatgpt",
                playlistTitle: alternativeTitle ?? title,
                rationale: alternativeRationale ?? "",
                trackCount: alternativeTrackCount,
                durationMinutes: alternativeDurationMinutes,
                tracks: alternativeTracks
            )
        } else {
            self.candidateB = nil
        }
    }
}

public struct VibePresetData: Identifiable, Hashable {
    public let id: String
    public let name: String
    public let category: String
    public let icon: String
    public let pacing: String
    public let context: String

    public init(id: String, name: String, category: String, icon: String, pacing: String, context: String) {
        self.id = id
        self.name = name
        self.category = category
        self.icon = icon
        self.pacing = pacing
        self.context = context
    }

    public static let allPresets: [VibePresetData] = [
        // Athletic
        VibePresetData(id: "cadence_tempo", name: "Cadence Tempo", category: "Athletic", icon: "figure.run", pacing: "160-175 SPM groove, synthwave, drum & bass", context: "Cardio/running routine, peak physical readiness"),
        VibePresetData(id: "heavy_iron", name: "Heavy Iron", category: "Athletic", icon: "dumbbell.fill", pacing: "Aggressive rock, industrial, heavy bass", context: "Strength routine scheduled, high recovery"),
        VibePresetData(id: "kinetic_ignition", name: "Kinetic Ignition", category: "Athletic", icon: "bolt.fill", pacing: "Driving electronic, indie rock, crisp rhythm", context: "Sunny morning, high HRV, pending workout"),
        VibePresetData(id: "steady_stride", name: "Steady Stride", category: "Athletic", icon: "figure.walk", pacing: "Forward rhythmic drive, crisp groove, steady pulse", context: "High-readiness afternoons, active momentum, moderate training"),
        // Atmospheric
        VibePresetData(id: "analog_warmth", name: "Analog Warmth", category: "Atmospheric", icon: "waveform", pacing: "Vinyl crackle, warm mid-bass, acoustic guitars, indie folk", context: "Crisp autumn/winter mornings, cozy vibe"),
        VibePresetData(id: "golden_hour", name: "Golden Hour", category: "Atmospheric", icon: "sun.max.fill", pacing: "Sun-drenched indie, warm synthwave, nostalgic groove", context: "Late afternoon, sunny skies, Friday energy"),
        VibePresetData(id: "late_night_chill", name: "Late Night Chill", category: "Atmospheric", icon: "moon.stars.fill", pacing: "Downtempo, trip hop, lo-fi beats, gentle sub-bass", context: "Evening curation, winding down, post-sunset"),
        VibePresetData(id: "neon_drift", name: "Neon Drift", category: "Atmospheric", icon: "sparkles.rectangle.stack", pacing: "Sleek, nocturnal, moody evening groove across synth, R&B, trip-hop", context: "Post-sunset evenings, stylish nocturnal atmosphere"),
        // Cognitive
        VibePresetData(id: "ambient_horizon", name: "Ambient Horizon", category: "Cognitive", icon: "sparkles", pacing: "Drone, neoclassical, ambient textures, wide stereo field", context: "Early dawn, low cognitive load reading or rest"),
        VibePresetData(id: "daylight_groove", name: "Daylight Groove", category: "Cognitive", icon: "sun.haze.fill", pacing: "Crisp, buoyant mid-tempo groove across funk, R&B, indie, electronic", context: "Active afternoons, creative momentum, upbeat focus"),
        VibePresetData(id: "deep_synthesis", name: "Deep Synthesis", category: "Cognitive", icon: "waveform.path.ecg", pacing: "Hypnotic IDM, ambient electronic, continuous modular synth", context: "Coding, writing, immersive deep focus flow"),
        VibePresetData(id: "flow_state_focus", name: "Flow-State Focus", category: "Cognitive", icon: "brain.head.profile", pacing: "Progressive electronic, post-rock, minimal vocal intrusion", context: "Overcast weather, elevated HRV, deep productivity"),
        // Restorative
        VibePresetData(id: "dream_drift", name: "Dream Drift", category: "Restorative", icon: "cloud.moon.fill", pacing: "Warm, wistful evening decompression across dream-pop, soul, soft rock", context: "Evening wind-down, reflective decompression"),
        VibePresetData(id: "low_tide_recovery", name: "Low-Tide Recovery", category: "Restorative", icon: "leaf.fill", pacing: "Gentle acoustic, soothing downtempo, soft resonance", context: "Low HRV, elevated RHR, short sleep (<6h)"),
        VibePresetData(id: "morning_momentum", name: "Morning Momentum", category: "Restorative", icon: "sunrise.fill", pacing: "Uplifting melodies, gentle rising drive, optimistic tone", context: "Clear skies, fresh starts, energizing optimism"),
        VibePresetData(id: "quiet_sanctuary", name: "Quiet Sanctuary", category: "Restorative", icon: "building.columns.fill", pacing: "Soulful folk, orchestral textures, comforting acoustic", context: "Reflective mornings, quiet weekends, serene calm")
    ]
}

public struct ShootoutSessionItem: Identifiable, Hashable {
    public var id: String { timestamp }
    public let timestamp: String
    public let prompt: String
    public let routineTitle: String?
    public let decision: String // "A", "B", or "BOTH"
    public let winnerModel: String
    public let candidateAModel: String
    public let candidateBModel: String
    public let sharedPicksCount: Int
    public let trackCount: Int
    public let comparisonSummary: String?
    public let destinations: [String]

    public init(
        timestamp: String,
        prompt: String,
        routineTitle: String? = nil,
        decision: String = "A",
        winnerModel: String = "gemini",
        candidateAModel: String = "gemini",
        candidateBModel: String = "chatgpt",
        sharedPicksCount: Int = 0,
        trackCount: Int = 0,
        comparisonSummary: String? = nil,
        destinations: [String] = ["Plex"]
    ) {
        self.timestamp = timestamp
        self.prompt = prompt
        self.routineTitle = routineTitle
        self.decision = decision
        self.winnerModel = winnerModel
        self.candidateAModel = candidateAModel
        self.candidateBModel = candidateBModel
        self.sharedPicksCount = sharedPicksCount
        self.trackCount = trackCount
        self.comparisonSummary = comparisonSummary
        self.destinations = destinations.isEmpty ? ["Plex"] : destinations
    }
}

public struct PushConfirmationNotice: Identifiable, Equatable {
    public let id: UUID
    public let title: String
    public let destinationSummary: String
    public let destinations: [String]
    public let trackCount: Int
    public let webUrl: String?
    public let navidromeUrl: String?
    public let timestamp: Date

    public init(
        title: String,
        destinationSummary: String,
        destinations: [String],
        trackCount: Int,
        webUrl: String? = nil,
        navidromeUrl: String? = nil,
        timestamp: Date = Date()
    ) {
        self.id = UUID()
        self.title = title
        self.destinationSummary = destinationSummary
        self.destinations = destinations.isEmpty ? ["Plex"] : destinations
        self.trackCount = trackCount
        self.webUrl = webUrl
        self.navidromeUrl = navidromeUrl
        self.timestamp = timestamp
    }
}

public struct ShootoutTelemetrySummary: Equatable {
    public var totalShootouts: Int = 0
    public var geminiWins: Int = 0
    public var geminiWinRatePct: Double = 0.0
    public var chatgptWins: Int = 0
    public var chatgptWinRatePct: Double = 0.0
    public var claudeWins: Int = 0
    public var claudeWinRatePct: Double = 0.0
    public var localWins: Int = 0
    public var localWinRatePct: Double = 0.0
    public var bothPushed: Int = 0
    public var bothPushedPct: Double = 0.0
    public var averageSharedPicks: Double = 0.0
    public var totalTracksCurated: Int = 0
    public var recentShootouts: [ShootoutSessionItem] = []

    public init(
        totalShootouts: Int = 0, geminiWins: Int = 0, geminiWinRatePct: Double = 0.0,
        chatgptWins: Int = 0, chatgptWinRatePct: Double = 0.0, claudeWins: Int = 0, claudeWinRatePct: Double = 0.0,
        localWins: Int = 0, localWinRatePct: Double = 0.0, bothPushed: Int = 0, bothPushedPct: Double = 0.0,
        averageSharedPicks: Double = 0.0, totalTracksCurated: Int = 0, recentShootouts: [ShootoutSessionItem] = []
    ) {
        self.totalShootouts = totalShootouts; self.geminiWins = geminiWins; self.geminiWinRatePct = geminiWinRatePct
        self.chatgptWins = chatgptWins; self.chatgptWinRatePct = chatgptWinRatePct
        self.claudeWins = claudeWins; self.claudeWinRatePct = claudeWinRatePct
        self.localWins = localWins; self.localWinRatePct = localWinRatePct
        self.bothPushed = bothPushed; self.bothPushedPct = bothPushedPct
        self.averageSharedPicks = averageSharedPicks; self.totalTracksCurated = totalTracksCurated; self.recentShootouts = recentShootouts
    }
}

public enum PlaylistSortField: String, CaseIterable, Identifiable {
    case date = "Date"
    case name = "Name"

    public var id: String { rawValue }
}

public struct ActiveAIPlaylistItem: Identifiable, Hashable {
    public var id: String { ratingKey }
    public let ratingKey: String
    public let title: String
    public let trackCount: Int
    public let durationMs: Int
    public let summary: String
    public let webUrl: String
    public var destinations: [String] = []
    public var navidromeId: String? = nil
    public var navidromeWebUrl: String? = nil
    public var jellyfinId: String? = nil
    public var jellyfinWebUrl: String? = nil
    public var updatedAt: Double = 0.0
    public var addedAt: Double = 0.0
    public var curationProvenance: CurationProvenanceDTO? = nil
    public var kind: String = ""   // registry kind: continuous / daily / managed ("" = unclassified)
    public var userRating: String? = nil
    public var archiveId: String? = nil
    public var pulseEntryId: String? = nil

    public var effectiveDateTimestamp: Double {
        if updatedAt > 0 { return updatedAt }
        if addedAt > 0 { return addedAt }
        if let num = Double(ratingKey) { return num }
        return 0.0
    }

    public init(
        ratingKey: String,
        title: String,
        trackCount: Int,
        durationMs: Int,
        summary: String,
        webUrl: String,
        destinations: [String] = [],
        navidromeId: String? = nil,
        navidromeWebUrl: String? = nil,
        updatedAt: Double = 0.0,
        addedAt: Double = 0.0,
        curationProvenance: CurationProvenanceDTO? = nil,
        kind: String = ""
    ) {
        self.ratingKey = ratingKey
        self.title = title
        self.trackCount = trackCount
        self.durationMs = durationMs
        self.summary = summary
        self.webUrl = webUrl
        self.destinations = destinations
        self.kind = kind
        self.navidromeId = navidromeId
        self.navidromeWebUrl = navidromeWebUrl
        self.updatedAt = updatedAt
        self.addedAt = addedAt
        self.curationProvenance = curationProvenance
    }
}

public struct HevyFolderItem: Identifiable, Hashable {
    public let id: String
    public let rawId: Int?
    public let title: String
    public let routineCount: Int

    public init(id: String? = nil, rawId: Int?, title: String, routineCount: Int) {
        self.rawId = rawId
        self.id = id ?? (rawId.map { "\($0)" } ?? "unassigned")
        self.title = title
        self.routineCount = routineCount
    }
}

public struct HevyRoutineItem: Identifiable, Hashable {
    public let id: String
    public let title: String
    public var folderId: Int? = nil
    public var folderName: String = "Unassigned"
    public var categoryTag: String = ""
    public let durationMinutes: Int
    public var paddedDurationMinutes: Int = 45
    public var paddingPct: Int = 20
    public let discipline: String
    public let difficulty: Double
    public let muscleSummary: String
    public var exercises: [String] = []
    public var exerciseDetails: [HevyExerciseDetail] = []
    public var syncStatus: String = "new"
    public var syncLabel: String = "New"
    public var updatedAt: String = ""
    public var createdAt: String = ""
    public var lastPerformedAt: String = ""
    public var timesCompleted: Int = 0
    public var existingPlaylistTitle: String = ""
    public var existingPlaylistId: String = ""
    public var existingPlaylistWebUrl: String = ""
    public var destinations: [String] = []
    public var plexWebUrl: String = ""
    public var navidromeWebUrl: String = ""
    public var jellyfinWebUrl: String = ""
    public var recommendedVibeKey: String? = nil
    public var recommendedVibeName: String? = nil
    public var recommendedVibeReason: String? = nil
    public var hasUpdateDelta: Bool = false; public var deltaReason: String? = nil; public var playlistPushedAt: Int = 0

    public init(
        id: String,
        title: String,
        folderId: Int? = nil,
        folderName: String = "Unassigned",
        categoryTag: String = "",
        durationMinutes: Int,
        paddedDurationMinutes: Int? = nil,
        paddingPct: Int? = nil,
        discipline: String,
        difficulty: Double,
        muscleSummary: String,
        exercises: [String] = [],
        exerciseDetails: [HevyExerciseDetail] = [],
        syncStatus: String = "new",
        syncLabel: String = "New",
        updatedAt: String = "",
        createdAt: String = "",
        lastPerformedAt: String = "",
        timesCompleted: Int = 0,
        existingPlaylistTitle: String = "",
        existingPlaylistId: String = "",
        existingPlaylistWebUrl: String = "",
        destinations: [String] = [],
        plexWebUrl: String = "",
        navidromeWebUrl: String = "",
        jellyfinWebUrl: String = "",
        recommendedVibeKey: String? = nil,
        recommendedVibeName: String? = nil,
        recommendedVibeReason: String? = nil,
        hasUpdateDelta: Bool = false,
        deltaReason: String? = nil, playlistPushedAt: Int = 0
    ) {
        self.id = id
        self.title = title
        self.folderId = folderId
        self.folderName = folderName
        self.categoryTag = categoryTag
        self.durationMinutes = durationMinutes
        self.paddedDurationMinutes = paddedDurationMinutes ?? durationMinutes
        self.paddingPct = paddingPct ?? 25
        self.discipline = discipline
        self.difficulty = difficulty
        self.muscleSummary = muscleSummary
        self.exercises = exercises
        self.exerciseDetails = exerciseDetails
        self.syncStatus = syncStatus
        self.syncLabel = syncLabel
        self.updatedAt = updatedAt
        self.createdAt = createdAt
        self.lastPerformedAt = lastPerformedAt
        self.timesCompleted = timesCompleted
        self.existingPlaylistTitle = existingPlaylistTitle
        self.existingPlaylistId = existingPlaylistId
        self.existingPlaylistWebUrl = existingPlaylistWebUrl
        self.destinations = destinations
        self.plexWebUrl = plexWebUrl
        self.navidromeWebUrl = navidromeWebUrl
        self.jellyfinWebUrl = jellyfinWebUrl
        self.recommendedVibeKey = recommendedVibeKey
        self.recommendedVibeName = recommendedVibeName
        self.recommendedVibeReason = recommendedVibeReason
        self.hasUpdateDelta = hasUpdateDelta
        self.deltaReason = deltaReason; self.playlistPushedAt = playlistPushedAt
    }
}

public struct PlexHomeUserItem: Identifiable, Hashable {
    public let id: String // uuid
    public let title: String
    public let admin: Bool
    public let protected: Bool
    public let thumb: String

    public init(id: String, title: String, admin: Bool, protected: Bool, thumb: String) {
        self.id = id
        self.title = title
        self.admin = admin
        self.protected = protected
        self.thumb = thumb
    }
}

public struct AIModelUsageItem: Identifiable, Hashable {
    public var id: String { model }
    public let model: String
    public let provider: String
    public let requests: Int
    public let totalTokens: Int
    public let estimatedCostUsd: Double
    public let lastStatus: String

    public init(
        model: String,
        provider: String,
        requests: Int,
        totalTokens: Int,
        estimatedCostUsd: Double,
        lastStatus: String
    ) {
        self.model = model
        self.provider = provider
        self.requests = requests
        self.totalTokens = totalTokens
        self.estimatedCostUsd = estimatedCostUsd
        self.lastStatus = lastStatus
    }
}

public struct AIUsageSummary: Equatable {
    public var todayRequests: Int = 0
    public var todayLocalRequests: Int = 0
    public var todayLocalTokens: Int = 0
    public var todayTokens: Int = 0
    public var todayCostUsd: Double = 0.0
    public var today429Hits: Int = 0
    public var days30Requests: Int = 0
    public var days30LocalRequests: Int = 0
    public var days30LocalTokens: Int = 0
    public var days30Tokens: Int = 0
    public var localActiveModel: String = ""
    public var days30CostUsd: Double = 0.0
    public var days30429Hits: Int = 0
    public var dailyLimit: Int = 100
    public var limitReached: Bool = false
    public var models: [AIModelUsageItem] = []
    public var openaiLimitRequests: Int = 0
    public var openaiRemainingRequests: Int = 0
    public var openaiLimitTokens: Int = 0
    public var openaiRemainingTokens: Int = 0
    public var geminiReferenceRpd: Int = 500
    public var geminiLast429Model: String = ""
    public var providerScorecards: [ProviderScorecard] = []

    public init() {}

    public static func fromDict(_ d: [String: Any]) -> AIUsageSummary {
        var s = AIUsageSummary()
        s.todayRequests = d.intValue(forKey: "today_requests")
        s.todayLocalRequests = d.intValue(forKey: "today_local_requests")
        s.todayLocalTokens = d.intValue(forKey: "today_local_tokens")
        s.todayTokens = d.intValue(forKey: "today_tokens")
        s.todayCostUsd = d.doubleValue(forKey: "today_cost_usd")
        s.today429Hits = d.intValue(forKey: "today_429_hits")
        s.days30Requests = d.intValue(forKey: "days30_requests")
        s.days30LocalRequests = d.intValue(forKey: "days30_local_requests")
        s.days30LocalTokens = d.intValue(forKey: "days30_local_tokens")
        s.days30Tokens = d.intValue(forKey: "days30_tokens")
        s.days30CostUsd = d.doubleValue(forKey: "days30_cost_usd")
        s.days30429Hits = d.intValue(forKey: "days30_429_hits")
        s.dailyLimit = d.intValue(forKey: "daily_limit", default: 100)
        s.limitReached = d.boolValue(forKey: "limit_reached")
        s.providerScorecards = ProviderScorecard.parse(d["provider_scorecard"])
        if let mArr = d["models"] as? [[String: Any]] {
            s.models = mArr.map { m in
                AIModelUsageItem(
                    model: m.stringValue(forKey: "model"),
                    provider: m.stringValue(forKey: "provider", default: "gemini"),
                    requests: m.intValue(forKey: "requests"),
                    totalTokens: m.intValue(forKey: "total_tokens"),
                    estimatedCostUsd: m.doubleValue(forKey: "estimated_cost_usd"),
                    lastStatus: m.stringValue(forKey: "last_status", default: "ok")
                )
            }
        }
        if let rl = d["live_rate_limits"] as? [String: Any] {
            if let oai = rl["openai"] as? [String: Any] {
                s.openaiLimitRequests = oai.intValue(forKey: "limit_requests")
                s.openaiRemainingRequests = oai.intValue(forKey: "remaining_requests")
                s.openaiLimitTokens = oai.intValue(forKey: "limit_tokens")
                s.openaiRemainingTokens = oai.intValue(forKey: "remaining_tokens")
            }
            if let gem = rl["gemini"] as? [String: Any] {
                s.geminiReferenceRpd = gem.intValue(forKey: "reference_rpd_limit", default: 500)
                s.geminiLast429Model = gem.stringValue(forKey: "last_429_model")
            }
            if let loc = rl["local"] as? [String: Any] {
                s.localActiveModel = loc.stringValue(forKey: "active_model")
            }
        }
        return s
    }
}

public struct DailyPulseHistoryEntry: Identifiable, Hashable {
    public let id: String
    public let title: String
    public let archetype: String
    public let trackCount: Int
    public let durationMs: Int
    public let destinations: [String]
    public let weatherSummary: String
    public let readinessSummary: String
    public let workoutSummary: String
    public let playlistId: String
    public let summary: String
    public let timestamp: String
    public let pulseMethod: String
    public let pulseMethodConfigured: String
    public let daypart: String
    public var userRating: String?

    public init(
        id: String,
        title: String,
        archetype: String,
        trackCount: Int,
        durationMs: Int,
        destinations: [String] = ["Plex"],
        weatherSummary: String = "",
        readinessSummary: String = "",
        workoutSummary: String = "",
        playlistId: String = "",
        summary: String = "",
        timestamp: String = "",
        pulseMethod: String = "", pulseMethodConfigured: String = "", daypart: String = "", userRating: String? = nil
    ) {
        self.id = id
        self.title = title
        self.archetype = archetype
        self.trackCount = trackCount
        self.durationMs = durationMs
        self.destinations = destinations
        self.weatherSummary = weatherSummary
        self.readinessSummary = readinessSummary
        self.workoutSummary = workoutSummary
        self.playlistId = playlistId
        self.summary = summary
        self.timestamp = timestamp
        self.pulseMethod = pulseMethod; self.pulseMethodConfigured = pulseMethodConfigured; self.daypart = daypart; self.userRating = userRating
    }
}

public struct ArchivedPlaylistItem: Identifiable, Hashable {
    public let id: String // archive_id
    public let archiveId: String
    public let playlistId: String
    public let title: String
    /// Title with the cycle stage appended for Continuous mixes (display only; `title` is the lookup key).
    public let displayTitle: String
    public let model: String
    public let summary: String
    public let pushedAt: String
    public let trackCount: Int
    public let durationMs: Int
    public var curationProvenance: CurationProvenanceDTO? = nil
    public let destinations: [String]
    public let pushedToServer: Bool
    public var userRating: String? = nil
    public let pulseEntryId: String?

    public var isM3UOnly: Bool {
        !pushedToServer || destinations.contains("m3u") || archiveId.hasPrefix("m3u_")
    }

    public init(
        archiveId: String,
        playlistId: String,
        title: String,
        displayTitle: String? = nil,
        model: String,
        summary: String,
        pushedAt: String,
        trackCount: Int,
        durationMs: Int,
        curationProvenance: CurationProvenanceDTO? = nil,
        destinations: [String] = [],
        pushedToServer: Bool = true,
        userRating: String? = nil,
        pulseEntryId: String? = nil
    ) {
        self.id = archiveId
        self.archiveId = archiveId
        self.playlistId = playlistId
        self.title = title
        self.displayTitle = (displayTitle?.isEmpty == false) ? displayTitle! : title
        self.model = model
        self.summary = summary
        self.pushedAt = pushedAt
        self.trackCount = trackCount
        self.durationMs = durationMs
        self.curationProvenance = curationProvenance
        self.destinations = destinations
        self.pushedToServer = pushedToServer
        self.userRating = userRating
        self.pulseEntryId = pulseEntryId
    }
}
