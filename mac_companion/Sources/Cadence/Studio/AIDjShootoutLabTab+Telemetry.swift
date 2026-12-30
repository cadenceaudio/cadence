import SwiftUI

extension AIDjShootoutLabTab {
    /// One win-rate card per provider that is in use: enabled with a key, or that has already won a shootout.
    var providerWinCards: some View {
        let t = state.shootoutTelemetry
        let auth = state.authCoordinator
        let rows: [(name: String, wins: Int, pct: Double, icon: String, tint: Color, inUse: Bool)] = [
            ("Gemini", t.geminiWins, t.geminiWinRatePct, "sparkles", state.currentTheme.actionTint, auth.geminiConfigured && auth.enableGemini),
            ("ChatGPT", t.chatgptWins, t.chatgptWinRatePct, "brain.head.profile", .purple, auth.openaiConfigured && auth.enableOpenai),
            ("Claude", t.claudeWins, t.claudeWinRatePct, "brain", .orange, auth.anthropic.configured && auth.anthropic.enabled),
            ("Local LLM", t.localWins, t.localWinRatePct, "desktopcomputer", .indigo, auth.localLlm.configured && auth.localLlm.enabled),
        ]
        return ForEach(rows.filter { $0.inUse || $0.wins > 0 }, id: \.name) { row in
            kpiCard(
                title: "\(row.name) Wins",
                value: "\(row.wins)",
                subtitle: "\(String(format: "%.1f", row.pct))% win rate",
                icon: row.icon,
                tint: row.tint
            )
        }
    }
}
