import Foundation

public struct NowPlayingResponse: Codable {
    public let success: Bool
    public let active: [NowPlayingTrack]
    public let recent: [NowPlayingTrack]
}

public struct NowPlayingTrack: Identifiable, Codable, Equatable {
    public var id: String { "\(source)-\(ratingKey)-\(playerLabel ?? "")" }
    public let ratingKey: Int
    public let title: String
    public let artist: String
    public let album: String?
    public var userRating: Double?
    public var ratingStars: Int?
    public let source: String
    public let playerLabel: String?
    public var state: String?
    public var controllable: Bool?
    public let controlBackend: String?
    public let controlTarget: String?
    public var volume: Int?
    public var durationMs: Int?
    public var viewOffsetMs: Int?

    enum CodingKeys: String, CodingKey {
        case title, artist, album, source, state, controllable, volume
        case ratingKey = "rating_key"
        case userRating = "user_rating"
        case ratingStars = "rating_stars"
        case playerLabel = "player_label"
        case controlBackend = "control_backend"
        case controlTarget = "control_target"
        case durationMs = "duration_ms"
        case viewOffsetMs = "view_offset_ms"
    }

    public var canControl: Bool {
        controllable == true && !(controlBackend ?? "").isEmpty && !(controlTarget ?? "").isEmpty
    }

    public var hasTrackPosition: Bool {
        (durationMs ?? 0) > 0 && source != "navidrome"
    }

    public var playerKey: String {
        "\(source)|\(controlTarget ?? "")|\(playerLabel ?? "")"
    }

    public var effectiveStars: Int {
        if let s = ratingStars { return max(0, min(5, s)) }
        if let ur = userRating, ur > 0 { return max(1, min(5, Int((ur / 2.0).rounded()))) }
        return 0
    }
}
