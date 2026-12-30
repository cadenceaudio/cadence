import SwiftUI

/// Compact, measured comparison of the three curation providers (your own usage, not benchmarks).
struct ProviderComparisonTable: View {
    @ObservedObject var state: AppStateManager
    let defaultProvider: String

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            Text("How Your Providers Compare:")
                .font(.cadenceSystem(size: 11, weight: .semibold))
            ScrollView(.horizontal, showsIndicators: false) {
                Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 6) {
                    GridRow {
                        ForEach(["Provider", "Selected Model", "Avg Cost / Call", "Avg Speed", "Shootout Wins"], id: \.self) { title in
                            Text(title)
                                .font(.caption2.weight(.semibold))
                                .foregroundColor(.cadenceSecondaryText)
                                .lineLimit(1)
                                .fixedSize()
                        }
                    }
                    Divider().gridCellUnsizedAxes(.horizontal)
                    ForEach(state.aiUsage.providerScorecards) { row in
                        GridRow {
                            HStack(spacing: 4) {
                                Text(row.label).fontWeight(row.provider == defaultProvider ? .bold : .regular)
                                if row.billingIssue {
                                    Text("Billing Issue (402)").font(.cadenceSystem(size: 8.5, weight: .bold)).foregroundColor(.red)
                                } else if row.provider == defaultProvider {
                                    Text("Default").font(.cadenceSystem(size: 8.5, weight: .bold)).foregroundColor(.green)
                                }
                            }
                            .lineLimit(1).fixedSize()
                            Text(row.defaultModel).font(.system(size: 11, design: .monospaced)).lineLimit(1).fixedSize()
                                .help(row.provider == "local" ? "Runs locally at $0 API cost." : (row.freeTier ? "Has a free tier in Google AI Studio." : "Pay-per-token API."))
                            cell(Self.cost(row.avgCostPerCallUsd), help: costHelp(row))
                            cell(Self.speed(row.avgLatencyMs), help: speedHelp(row))
                            cell(Self.wins(row), help: "Dual Shootouts where you pushed this provider's mix.")
                        }
                        .font(.system(size: 11))
                        .frame(minHeight: 24)
                    }
                }
            }
            Text("Measured from your own usage over the last 30 days. Dashes fill in as you use each provider; this is not a quality benchmark.")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func costHelp(_ row: ProviderScorecard) -> String {
        if row.modelSpecific {
            return "Estimated from \(row.requests30d) calls to \(row.defaultModel) in the last 30 days."
        }
        return "Provider average across all models in the last 30 days (no calls yet for \(row.defaultModel))."
    }

    private func speedHelp(_ row: ProviderScorecard) -> String {
        if row.modelSpecific {
            return "Average time across \(row.requests30d) calls to \(row.defaultModel)."
        }
        return "Average time across all \(row.label) requests in the last 30 days."
    }

    private func cell(_ text: String, help: String) -> some View {
        Text(text).lineLimit(1).fixedSize().foregroundColor(text == "—" ? .secondary : .primary).help(help)
    }

    static func cost(_ usd: Double?) -> String {
        guard let usd else { return "—" }
        return usd < 0.0001 ? "Free" : String(format: "%.2f¢", usd * 100)
    }

    static func speed(_ ms: Int?) -> String {
        guard let ms else { return "—" }
        return String(format: "%.1fs", Double(ms) / 1000.0)
    }

    static func wins(_ row: ProviderScorecard) -> String {
        guard let pct = row.shootoutWinRatePct, row.shootoutWins > 0 else { return "—" }
        return "\(row.shootoutWins) (\(String(format: "%.0f", pct))%)"
    }
}
