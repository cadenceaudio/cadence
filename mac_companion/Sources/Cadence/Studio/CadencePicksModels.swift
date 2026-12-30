import Foundation

/// One track inside a Cadence Pick. Mirrors `genre_picks.build_picks()`'s `tracks` entries.
public struct CadencePickTrack: Identifiable, Codable {
    public var id: Int { ratingKey }
    public let ratingKey: Int
    public let title: String?
    public let artist: String?
    public let album: String?
    public let durationMs: Int?
    public let userRating: Double?

    enum CodingKeys: String, CodingKey {
        case ratingKey = "rating_key"
        case durationMs = "duration_ms"
        case userRating = "user_rating"
        case title, artist, album
    }
}

/// One genre pick: `genre_picks.build_picks()`'s `picks` entries.
public struct CadencePick: Identifiable, Codable {
    public var id: String { genre }
    public let genre: String
    public let parent: String?
    public let reason: String
    public let trackCount: Int
    public let artistCount: Int
    public let tracks: [CadencePickTrack]

    enum CodingKeys: String, CodingKey {
        case genre, parent, reason, tracks
        case trackCount = "track_count"
        case artistCount = "artist_count"
    }
}

/// `genre_picks.build_picks()`'s `context` object: what shaped today's picks.
public struct CadencePicksContext: Codable {
    public let season: String?
    public let condition: String?
    public let readiness: String?
    public let daypart: String?
}

/// One row of `genre_picks.build_picks()`'s `all_genres` list.
public struct CadenceAllGenreEntry: Identifiable, Codable {
    public var id: String { genre }
    public let genre: String
    public let tracks: Int
    public let eligible: Bool
}

/// Full `--genre-picks` response.
public struct CadencePicksResponse: Codable {
    public let success: Bool
    public let context: CadencePicksContext?
    public let picks: [CadencePick]
    public let allGenres: [CadenceAllGenreEntry]?
    public let note: String?
    public let pinned: [String]?
    public let hidden: [String]?
    public let nextContinuousGenre: String?

    enum CodingKeys: String, CodingKey {
        case success, context, picks, note, pinned, hidden
        case allGenres = "all_genres"
        case nextContinuousGenre = "next_continuous_genre"
    }
}

/// One server's existing Picks playlist, from `--picks-status`.
public struct CadencePicksServerEntry: Identifiable, Codable {
    public var id: String { "\(title)-\(genre)" }
    public let title: String
    public let genre: String
    public let pushedAt: Int?

    enum CodingKeys: String, CodingKey {
        case title, genre
        case pushedAt = "pushed_at"
    }
}
