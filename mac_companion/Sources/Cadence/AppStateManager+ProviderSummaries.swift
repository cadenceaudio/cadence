import Foundation

@MainActor
extension AppStateManager {
    /// Ingests and decodes the dynamic provider_data_summaries map from status IPC.
    public func parseProviderSummaries(from json: [String: Any]) {
        guard let summariesRaw = json["provider_data_summaries"] as? [String: Any] else {
            return
        }

        do {
            let data = try JSONSerialization.data(withJSONObject: summariesRaw)
            let decoded = try JSONDecoder().decode([String: ProviderDataSummaryDTO].self, from: data)
            if self.providerSummaries != decoded {
                self.providerSummaries = decoded
            }
        } catch {
            LogManager.shared.log("Error decoding provider_data_summaries: \(error)", level: .debug)
        }
    }

    /// Accessor for a specific provider's data summary.
    public func providerSummary(for id: String) -> ProviderDataSummaryDTO? {
        return providerSummaries[id]
    }

    /// Returns provider summaries filtered by category or active state.
    public func activeProviderSummaries(category: String? = nil) -> [ProviderDataSummaryDTO] {
        let all = providerSummaries.values.filter { $0.status == "connected" || $0.status == "configured" }
        if let cat = category {
            return all.filter { $0.category == cat }
        }
        return Array(all)
    }
}
