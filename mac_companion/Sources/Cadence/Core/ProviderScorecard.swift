import Foundation

/// Measured per-provider comparison (cost, speed, shootout wins) from the Python usage payload.
public struct ProviderScorecard: Identifiable, Equatable {
    public var id: String { provider }
    public let provider: String
    public let label: String
    public let defaultModel: String
    public let freeTier: Bool
    public let requests30d: Int
    public let avgCostPerCallUsd: Double?
    public let avgLatencyMs: Int?
    public let shootoutWins: Int
    public let shootoutWinRatePct: Double?
    public let modelSpecific: Bool
    public let billingIssue: Bool

    static func parse(_ raw: Any?) -> [ProviderScorecard] {
        guard let rows = raw as? [[String: Any]] else { return [] }
        return rows.map { r in
            ProviderScorecard(
                provider: r.stringValue(forKey: "provider"),
                label: r.stringValue(forKey: "label"),
                defaultModel: r.stringValue(forKey: "default_model"),
                freeTier: r.boolValue(forKey: "free_tier"),
                requests30d: r.intValue(forKey: "requests_30d"),
                avgCostPerCallUsd: r["avg_cost_per_call_usd"] as? Double,
                avgLatencyMs: r["avg_latency_ms"] as? Int,
                shootoutWins: r.intValue(forKey: "shootout_wins"),
                shootoutWinRatePct: r["shootout_win_rate_pct"] as? Double,
                modelSpecific: r.boolValue(forKey: "model_specific"),
                billingIssue: r.boolValue(forKey: "billing_issue")
            )
        }
    }
}
