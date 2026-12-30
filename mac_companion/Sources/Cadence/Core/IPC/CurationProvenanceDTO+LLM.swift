import Foundation

extension CurationProvenanceDTO {
    public var hasActiveLlm: Bool {
        if totalTokens > 0 { return true }
        return modules.contains { m in
            let cat = m.category.lowercased()
            let id = m.moduleId.lowercased()
            return (cat == "llm" || id == "llm_curator" || id == "ai_curator") && m.status.lowercased() == "active"
        }
    }

    public var activeLlmModel: String? {
        if let m = modules.first(where: {
            let cat = $0.category.lowercased()
            let id = $0.moduleId.lowercased()
            return (cat == "llm" || id == "llm_curator" || id == "ai_curator") && $0.status.lowercased() == "active"
        }) {
            if let modelMetric = m.metrics.first(where: { $0.label.lowercased() == "model" })?.value, !modelMetric.isEmpty {
                return modelMetric
            }
            if let openParen = m.displayName.firstIndex(of: "("),
               let closeParen = m.displayName.firstIndex(of: ")"),
               openParen < closeParen {
                let sub = String(m.displayName[m.displayName.index(after: openParen)..<closeParen]).trimmingCharacters(in: .whitespaces)
                if !sub.isEmpty { return sub }
            }
            return m.displayName
        }
        return nil
    }

    public var llmUsageSummary: String {
        if totalTokens > 0 {
            let tokStr = totalTokens >= 1000 ? String(format: "%.1fk tok", Double(totalTokens) / 1000.0) : "\(totalTokens) tok"
            if estimatedCostUsd > 0.0 {
                if estimatedCostUsd < 0.0001 {
                    return "\(tokStr) • <$0.0001"
                }
                return "\(tokStr) • $\(String(format: "%.4f", estimatedCostUsd))"
            }
            return "\(tokStr) • Free Tier"
        }

        if let model = activeLlmModel {
            if estimatedCostUsd > 0.0 {
                return "\(model) • $\(String(format: "%.4f", estimatedCostUsd))"
            }
            return "\(model) • Free Tier"
        }

        return "Local / Offline"
    }
}
