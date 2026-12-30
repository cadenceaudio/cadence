import Foundation

/// Key-value metric highlight pill extracted from provider live telemetry.
public struct ProviderHighlightSampleDTO: Codable, Hashable, Sendable, Identifiable {
    public var id: String { label }
    public let label: String
    public let value: String

    public init(label: String, value: String) {
        self.label = label
        self.value = value
    }

    enum CodingKeys: String, CodingKey {
        case label
        case value
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.label = try container.decodeIfPresent(String.self, forKey: .label) ?? ""
        self.value = try container.decodeIfPresent(String.self, forKey: .value) ?? ""
    }
}

/// Structured summary of what data is being pulled and actively used from a provider.
public struct ProviderDataSummaryDTO: Codable, Hashable, Sendable, Identifiable {
    public var id: String { providerId }
    public let providerId: String
    public let displayName: String
    public let category: String
    public let status: String
    public let headline: String
    public let activeUsage: String
    public let sampleHighlights: [ProviderHighlightSampleDTO]
    public let freshness: String

    public init(
        providerId: String,
        displayName: String,
        category: String,
        status: String,
        headline: String,
        activeUsage: String,
        sampleHighlights: [ProviderHighlightSampleDTO] = [],
        freshness: String = ""
    ) {
        self.providerId = providerId
        self.displayName = displayName
        self.category = category
        self.status = status
        self.headline = headline
        self.activeUsage = activeUsage
        self.sampleHighlights = sampleHighlights
        self.freshness = freshness
    }

    enum CodingKeys: String, CodingKey {
        case providerId = "provider_id"
        case displayName = "display_name"
        case category
        case status
        case headline
        case activeUsage = "active_usage"
        case sampleHighlights = "sample_highlights"
        case freshness
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.providerId = try container.decodeIfPresent(String.self, forKey: .providerId) ?? ""
        self.displayName = try container.decodeIfPresent(String.self, forKey: .displayName) ?? ""
        self.category = try container.decodeIfPresent(String.self, forKey: .category) ?? "general"
        self.status = try container.decodeIfPresent(String.self, forKey: .status) ?? "disabled"
        self.headline = try container.decodeIfPresent(String.self, forKey: .headline) ?? ""
        self.activeUsage = try container.decodeIfPresent(String.self, forKey: .activeUsage) ?? ""
        self.sampleHighlights = try container.decodeIfPresent([ProviderHighlightSampleDTO].self, forKey: .sampleHighlights) ?? []
        self.freshness = try container.decodeIfPresent(String.self, forKey: .freshness) ?? ""
    }
}
