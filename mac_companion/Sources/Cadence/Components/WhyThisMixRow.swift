import SwiftUI

/// "Why This Mix": the 3-4 reasons the Daily Pulse chose today's archetype, familiarity balance,
/// learned preferences and filter relaxations. Details opens the full provenance inspector.
struct WhyThisMixRow: View {
    let reasons: [String]
    let theme: AppTheme
    let onDetails: () -> Void

    /// The reasons live in the "daily_context" provenance module (one reason per line).
    static func reasons(from prov: CurationProvenanceDTO) -> [String] {
        guard let module = prov.modules.first(where: { $0.moduleId == "daily_context" }) else { return [] }
        return module.outputSummary
            .split(separator: "\n")
            .map { $0.trimmingCharacters(in: .whitespaces) }
            .filter { !$0.isEmpty }
            .prefix(4)
            .map { String($0) }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 5) {
            HStack(spacing: 5) {
                Image(systemName: "questionmark.bubble.fill")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(theme.actionTint)
                Text("WHY THIS MIX")
                    .font(.cadenceSystem(size: 9, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Spacer()
                Button("Details\u{2026}", action: onDetails)
                    .buttonStyle(.link)
                    .font(.cadenceSystem(size: 9.5, weight: .semibold))
                    .frame(minHeight: 24)
                    .help("Open the full provenance record for this mix")
            }
            ForEach(Array(reasons.enumerated()), id: \.offset) { _, reason in
                HStack(alignment: .firstTextBaseline, spacing: 6) {
                    Text("\u{2022}")
                        .foregroundColor(theme.actionTint)
                    Text(reason)
                        .font(.cadenceSystem(size: 10))
                        .foregroundColor(.primary)
                        .fixedSize(horizontal: false, vertical: true)
                        .help(reason)
                }
            }
        }
        .padding(10)
        .frame(maxWidth: .infinity, alignment: .topLeading)
        .background(RoundedRectangle(cornerRadius: 7).fill(theme.cardSurface))
        .overlay(RoundedRectangle(cornerRadius: 7).stroke(theme.cardBorder(isSelected: false), lineWidth: 1))
        .accessibilityElement(children: .combine)
    }
}
