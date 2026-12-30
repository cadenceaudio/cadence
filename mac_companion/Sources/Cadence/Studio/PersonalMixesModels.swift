import Foundation

public struct PersonalMixItem: Identifiable, Codable {
    public let id: String
    public let title: String
    public let label: String
    public let ready: Bool
    public let trackCount: Int
    public let subtitle: String
    public let description: String
    public let badges: [String]
    public let tracks: [CadencePickTrack]

    enum CodingKeys: String, CodingKey {
        case id, title, label, ready, subtitle, description, badges, tracks
        case trackCount = "track_count"
    }
}

public struct PersonalMixSettingsPayload: Codable {
    public let trackCount: Int
    public let freshOrder: String
    public let refreshPushed: String?
    public let autoRediscover: Bool
    public let autoDailyMix: Bool
    public let autoOnRepeat: Bool
    public let autoFreshArrivals: Bool
    public let autoBassBeats: Bool?

    enum CodingKeys: String, CodingKey {
        case trackCount = "track_count"
        case freshOrder = "fresh_order"
        case refreshPushed = "refresh_pushed"
        case autoRediscover = "auto_rediscover"
        case autoDailyMix = "auto_daily_mix"
        case autoOnRepeat = "auto_on_repeat"
        case autoFreshArrivals = "auto_fresh_arrivals"
        case autoBassBeats = "auto_bass_beats"
    }
}

public struct PersonalMixesResponse: Codable {
    public let success: Bool
    public let mixes: [PersonalMixItem]
    public let historySources: [String]?
    public let settings: PersonalMixSettingsPayload?
    public let note: String?

    enum CodingKeys: String, CodingKey {
        case success, mixes, settings, note
        case historySources = "history_sources"
    }
}

public struct PersonalMixServerEntry: Identifiable, Codable {
    public var id: String { "\(mixId)-\(title)" }
    public let mixId: String
    public let title: String
    public let pushedAt: Int?

    enum CodingKeys: String, CodingKey {
        case mixId = "mix_id"
        case title
        case pushedAt = "pushed_at"
    }
}

public struct PersonalMixRemoveTarget: Identifiable {
    public let id: String
    public let mixId: String
    public let mixTitle: String
    public let serverIds: [String]
    public let serverLabel: String
}
