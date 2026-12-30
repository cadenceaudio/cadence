import SwiftUI

/// Small word badge for informational status (e.g. "Bridges Added" / "No Bridges").
/// Neutral by default: amber/yellow is reserved for real warnings, so "nothing to report" never uses it.
struct StatusWordBadge: View {
    enum Tone { case positive, neutral, negative }

    let text: String
    var tone: Tone = .neutral
    let tooltip: String

    private var tint: Color {
        switch tone {
        case .positive: return .green
        case .negative: return .red
        case .neutral: return .secondary
        }
    }

    var body: some View {
        Text(text.uppercased())
            .font(.cadenceSystem(size: 8.5, weight: .bold))
            .foregroundColor(tint)
            .lineLimit(1)
            .fixedSize()
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(Capsule().fill(tint.opacity(0.14)))
            .help(tooltip)
            .accessibilityLabel("\(text). \(tooltip)")
    }
}
