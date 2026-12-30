import Foundation

// MARK: - Capabilities Envelope & Music Providers DTO

public struct MusicProviderCapabilityDTO: Codable, Hashable, Sendable {
    public let id: String
    public let displayName: String
    public let configured: Bool
    public let healthy: Bool
    public let canSyncLibrary: Bool
    public let canCreatePlaylists: Bool
    public let canDeletePlaylists: Bool
    public let canSyncRatings: Bool
    public let hasSonicAnalysis: Bool
    public let icon: String
    public let colorHex: String
    public let webUrl: String?

    enum CodingKeys: String, CodingKey {
        case id
        case displayName = "display_name"
        case configured
        case healthy
        case canSyncLibrary = "can_sync_library"
        case canCreatePlaylists = "can_create_playlists"
        case canDeletePlaylists = "can_delete_playlists"
        case canSyncRatings = "can_sync_ratings"
        case hasSonicAnalysis = "has_sonic_analysis"
        case icon
        case colorHex = "color_hex"
        case webUrl = "web_url"
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.id = try container.decodeIfPresent(String.self, forKey: .id) ?? ""
        self.displayName = try container.decodeIfPresent(String.self, forKey: .displayName) ?? ""
        self.configured = try container.decodeIfPresent(Bool.self, forKey: .configured) ?? false
        self.healthy = try container.decodeIfPresent(Bool.self, forKey: .healthy) ?? false
        self.canSyncLibrary = try container.decodeIfPresent(Bool.self, forKey: .canSyncLibrary) ?? true
        self.canCreatePlaylists = try container.decodeIfPresent(Bool.self, forKey: .canCreatePlaylists) ?? true
        self.canDeletePlaylists = try container.decodeIfPresent(Bool.self, forKey: .canDeletePlaylists) ?? true
        self.canSyncRatings = try container.decodeIfPresent(Bool.self, forKey: .canSyncRatings) ?? true
        self.hasSonicAnalysis = try container.decodeIfPresent(Bool.self, forKey: .hasSonicAnalysis) ?? false
        self.icon = try container.decodeIfPresent(String.self, forKey: .icon) ?? "music.note"
        self.colorHex = try container.decodeIfPresent(String.self, forKey: .colorHex) ?? "#E5A00D"
        self.webUrl = try container.decodeIfPresent(String.self, forKey: .webUrl)
    }
}

public struct CapabilitiesEnvelopeDTO: Codable, Hashable, Sendable {
    public let providers: [String: MusicProviderCapabilityDTO]
    public let configuredProviderIds: [String]
    public let activeProviderIds: [String]
    public let totalRegistered: Int
    public let totalConfigured: Int
    public let totalActive: Int
    public let hasPrimaryLibrary: Bool

    enum CodingKeys: String, CodingKey {
        case providers
        case configuredProviderIds = "configured_provider_ids"
        case activeProviderIds = "active_provider_ids"
        case totalRegistered = "total_registered"
        case totalConfigured = "total_configured"
        case totalActive = "total_active"
        case hasPrimaryLibrary = "has_primary_library"
        case music
    }

    public init(from decoder: Decoder) throws {
        let root = try decoder.container(keyedBy: CodingKeys.self)
        let container: KeyedDecodingContainer<CodingKeys>
        if root.contains(.music), let inner = try? root.nestedContainer(keyedBy: CodingKeys.self, forKey: .music) {
            container = inner
        } else {
            container = root
        }

        self.providers = try container.decodeIfPresent([String: MusicProviderCapabilityDTO].self, forKey: .providers) ?? [:]
        self.configuredProviderIds = try container.decodeIfPresent([String].self, forKey: .configuredProviderIds) ?? []
        self.activeProviderIds = try container.decodeIfPresent([String].self, forKey: .activeProviderIds) ?? []
        self.totalRegistered = try container.decodeIfPresent(Int.self, forKey: .totalRegistered) ?? 0
        self.totalConfigured = try container.decodeIfPresent(Int.self, forKey: .totalConfigured) ?? 0
        self.totalActive = try container.decodeIfPresent(Int.self, forKey: .totalActive) ?? 0
        self.hasPrimaryLibrary = try container.decodeIfPresent(Bool.self, forKey: .hasPrimaryLibrary) ?? false
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(providers, forKey: .providers)
        try container.encode(configuredProviderIds, forKey: .configuredProviderIds)
        try container.encode(activeProviderIds, forKey: .activeProviderIds)
        try container.encode(totalRegistered, forKey: .totalRegistered)
        try container.encode(totalConfigured, forKey: .totalConfigured)
        try container.encode(totalActive, forKey: .totalActive)
        try container.encode(hasPrimaryLibrary, forKey: .hasPrimaryLibrary)
    }

    public func isConfigured(_ providerId: String) -> Bool {
        configuredProviderIds.contains(providerId)
    }

    public func isActive(_ providerId: String) -> Bool {
        activeProviderIds.contains(providerId)
    }
}

// MARK: - Sync Progress & AudioMuse Status DTOs

public struct SyncProgressDTO: Codable, Hashable, Sendable {
    public let active: Bool
    public let source: String?
    public let processedTracks: Int?
    public let totalTracks: Int?
    public let progressPct: Double?
    public let currentBatch: Int?
    public let totalBatches: Int?
    public let updatedAt: Int?

    enum CodingKeys: String, CodingKey {
        case active
        case source
        case processedTracks = "processed_tracks"
        case totalTracks = "total_tracks"
        case progressPct = "progress_pct"
        case currentBatch = "current_batch"
        case totalBatches = "total_batches"
        case updatedAt = "updated_at"
    }
}

public struct AudioMuseStatusDTO: Codable, Hashable, Sendable {
    public let status: String
    public let isScanning: Bool?
    public let progressPct: Double?
    public let processedItems: Int?
    public let totalItems: Int?
    public let taskName: String?
    public let summary: String?

    enum CodingKeys: String, CodingKey {
        case status
        case isScanning = "is_scanning"
        case progressPct = "progress_pct"
        case processedItems = "processed_items"
        case totalItems = "total_items"
        case taskName = "task_name"
        case summary
    }
}

public struct AudioMuseSummaryDTO: Codable, Hashable, Sendable {
    public let clapIndexed: Int?
    public let distinctArtists: Int?
    public let distinctAlbums: Int?
    public let totalSongs: Int?
    public let tempoProfile: AudioMuseTempoProfileDTO?

    public struct AudioMuseTempoProfileDTO: Codable, Hashable, Sendable {
        public let avgTempo: Double?
        enum CodingKeys: String, CodingKey {
            case avgTempo = "avg_tempo"
        }
    }

    enum CodingKeys: String, CodingKey {
        case clapIndexed = "clap_indexed"
        case distinctArtists = "distinct_artists"
        case distinctAlbums = "distinct_albums"
        case totalSongs = "total_songs"
        case tempoProfile = "tempo_profile"
    }
}

public struct LibraryTrackItemDTO: Codable, Identifiable, Hashable, Sendable {
    public var id: Int { ratingKey }
    public let ratingKey: Int
    public let title: String
    public let artist: String
    public let album: String
    public let durationMs: Int?

    enum CodingKeys: String, CodingKey {
        case ratingKey = "rating_key"
        case title
        case artist
        case album
        case durationMs = "duration_ms"
    }

    public init(ratingKey: Int, title: String, artist: String, album: String = "", durationMs: Int? = nil) {
        self.ratingKey = ratingKey
        self.title = title
        self.artist = artist
        self.album = album
        self.durationMs = durationMs
    }
}

public struct LibraryTrackSearchResponseDTO: Codable, Sendable {
    public let success: Bool
    public let tracks: [LibraryTrackItemDTO]
}
