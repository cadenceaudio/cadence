import Foundation

/// Canonical registry of supported LLM models, provider affiliations, recommendations, and pricing.
/// Single source of truth for UI pickers, model selection menus, and cost estimation.
public struct AIModelOption: Identifiable, Hashable {
    public let id: String
    public let provider: String
    public let displayName: String
    public let tagLine: String
    public let costPerMix: String

    public var pickerLabel: String {
        "\(displayName) (\(tagLine) • \(costPerMix))"
    }

    public var shortLabel: String {
        "\(displayName) (\(tagLine))"
    }
}

public enum ModelRegistry {
    public static let geminiModels: [AIModelOption] = [
        AIModelOption(id: "gemini-3.5-flash-lite", provider: "gemini", displayName: "Gemini 3.5 Flash Lite", tagLine: "Caution • Fast — may return fewer tracks on long mixes", costPerMix: "~0.3¢/mix"),
        AIModelOption(id: "gemini-3.5-flash", provider: "gemini", displayName: "Gemini 3.5 Flash", tagLine: "Recommended • full-length mixes", costPerMix: "~0.7¢/mix"),
        AIModelOption(id: "gemini-3.8-flash", provider: "gemini", displayName: "Gemini 3.8 Flash", tagLine: "Latest Generation Flash", costPerMix: "~0.18¢/mix"),
        AIModelOption(id: "gemini-flash-latest", provider: "gemini", displayName: "Gemini Flash Latest", tagLine: "Dynamic Auto-Update", costPerMix: "~0.18¢/mix"),
        AIModelOption(id: "gemini-2.5-pro", provider: "gemini", displayName: "Gemini 2.5 Pro", tagLine: "Deep Studio Reasoning", costPerMix: "~1.8¢/mix")
    ]

    public static let openaiModels: [AIModelOption] = [
        AIModelOption(id: "gpt-5.4-mini", provider: "openai", displayName: "GPT-5.4 Mini", tagLine: "Recommended • fast (~6s) & budget-friendly", costPerMix: "~0.5¢/mix"),
        AIModelOption(id: "gpt-6.1-terra", provider: "openai", displayName: "GPT-6.1 Terra", tagLine: "Newest generation • follows movement order (~38s)", costPerMix: "~2.7¢/mix"),
        AIModelOption(id: "gpt-6.1-sol", provider: "openai", displayName: "GPT-6.1 Sol", tagLine: "Newest generation • smooth transitions (~37s)", costPerMix: "~2.8¢/mix"),
        AIModelOption(id: "gpt-5.4", provider: "openai", displayName: "GPT-5.4", tagLine: "Fast (~12s) • clusters picks in two sections", costPerMix: "~2.3¢/mix"),
        AIModelOption(id: "gpt-4o-mini", provider: "openai", displayName: "GPT-4o Mini", tagLine: "Caution • Cheapest — returns few tracks on long mixes", costPerMix: "~0.15¢/mix"),
        AIModelOption(id: "gpt-4o", provider: "openai", displayName: "GPT-4o", tagLine: "Caution • Returned too few tracks in tests", costPerMix: "~0.5¢/mix")
    ]

    public static let anthropicModels: [AIModelOption] = [
        AIModelOption(id: "claude-fable-5-2", provider: "anthropic", displayName: "Claude Fable 5.2", tagLine: "Recommended • fast (~11s) & exact movement order", costPerMix: "~0.9¢/mix"),
        AIModelOption(id: "claude-sonnet-5-5", provider: "anthropic", displayName: "Claude Sonnet 5.5", tagLine: "Strong all-rounder", costPerMix: "~1.1¢/mix"),
        AIModelOption(id: "claude-haiku-5-5", provider: "anthropic", displayName: "Claude Haiku 5.5", tagLine: "Budget & fast", costPerMix: "~0.4¢/mix"),
        AIModelOption(id: "claude-fable-5", provider: "anthropic", displayName: "Claude Fable 5", tagLine: "Exact movement order • ~29s", costPerMix: "~1.0¢/mix"),
        AIModelOption(id: "claude-fable-5-1", provider: "anthropic", displayName: "Claude Fable 5.1", tagLine: "Exact movement order • slower (~38s)", costPerMix: "~1.0¢/mix"),
        AIModelOption(id: "claude-opus-5-5", provider: "anthropic", displayName: "Claude Opus 5.5", tagLine: "Flagship • slowest", costPerMix: "~1.0¢/mix")
    ]

    public static func models(for provider: String) -> [AIModelOption] {
        switch provider.lowercased() {
        case "gemini": return geminiModels
        case "openai": return openaiModels
        case "anthropic": return anthropicModels
        default: return []
        }
    }

    public static func defaultModel(for provider: String) -> String {
        switch provider.lowercased() {
        case "gemini": return "gemini-3.5-flash"
        case "openai": return "gpt-5.4-mini"
        case "anthropic": return "claude-sonnet-5-5"
        default: return ""
        }
    }
}
