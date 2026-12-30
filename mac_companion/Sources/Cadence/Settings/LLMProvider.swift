import Foundation

/// Display names and model-id mapping for the three curation providers.
enum LLMProvider {
    /// Human label for a provider name or model id. `empty` is used for a blank id,
    /// `unknown` for an id that matches no provider (defaults to the id itself).
    static func label(_ idOrModel: String, empty: String = "", unknown: String? = nil) -> String {
        let m = idOrModel.lowercased()
        if m.isEmpty { return empty }
        if m.contains("claude") || m == "anthropic" { return "Claude" }
        if m.contains("gemini") { return "Gemini" }
        let localHints = ["local llm", "gemma", "medgemma", "qwen", "llama", "mistral", "deepseek", "phi-", "mlx", "-qat", "gguf", "gpt-oss"]
        if m == "local" || m.contains("/") || localHints.contains(where: { m.contains($0) }) { return "Local LLM" }
        if m.contains("gpt") || m == "openai" || m.hasPrefix("o1") || m.hasPrefix("o3") { return "ChatGPT" }
        return unknown ?? idOrModel
    }

    /// "Gemini & Claude": the two providers a Dual Shootout will query. Mirrors `shootout_pair`
    /// in src/dj/providers.py (default first, then the chosen partner or the next enabled provider).
    static func shootoutLabel(defaultTag: String, partnerTag: String, enabledNames: [String]) -> String {
        let order = ["gemini", "openai", "anthropic", "local"]
        let tagFor = ["Gemini": "gemini", "OpenAI": "openai", "Claude": "anthropic", "Local LLM": "local"]
        let enabled = enabledNames.compactMap { tagFor[$0] }
        let first = order.contains(defaultTag) ? defaultTag : "gemini"
        var ordered: [String] = []
        for tag in [first] + order where enabled.contains(tag) && !ordered.contains(tag) { ordered.append(tag) }
        guard ordered.count >= 2 else { return "your providers" }
        let partner = (ordered.contains(partnerTag) && partnerTag != ordered[0]) ? partnerTag : ordered[1]
        return "\(label(ordered[0])) & \(label(partner))"
    }

    /// Picker options for the default engine and the shootout partner.
    static let all: [(tag: String, name: String)] = [("gemini", "Gemini"), ("openai", "ChatGPT"), ("anthropic", "Claude"), ("local", "Local LLM")]
}
