import SwiftUI

/// Reusable card displaying live data samples pulled from a provider and its active usage in Cadence.
public struct ProviderDataHighlightCard: View {
    public let summary: ProviderDataSummaryDTO?
    public let accentColor: Color
    /// When true, the card renders its own divider + "Live Summary" label so it reads as a
    /// separate section below form controls. Pass false inside lists that already have dividers.
    public let showsSectionHeader: Bool

    private static let maxPills = 6

    public init(summary: ProviderDataSummaryDTO?, accentColor: Color = .accentColor, showsSectionHeader: Bool = true) {
        self.summary = summary
        self.accentColor = accentColor
        self.showsSectionHeader = showsSectionHeader
    }

    public var body: some View {
        if let s = summary, s.status != "disabled" && s.status != "unconfigured" {
            VStack(alignment: .leading, spacing: 8) {
                if showsSectionHeader {
                    Divider().opacity(0.4)
                    Text("Live Summary")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                }
                card(for: s)
            }
            .padding(.top, showsSectionHeader ? 16 : 0)
        }
    }

    private func card(for s: ProviderDataSummaryDTO) -> some View {
        let pills = visiblePills(for: s)
        return VStack(alignment: .leading, spacing: 10) {
            HStack(alignment: .center, spacing: 6) {
                Image(systemName: iconName(for: s.category))
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(Color.cadenceReadable(accentColor))

                Text(s.headline)
                    .font(.cadenceSystem(size: 11, weight: .semibold))
                    .foregroundColor(.primary)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .help(s.headline)

                if !s.activeUsage.isEmpty {
                    Image(systemName: "info.circle")
                        .font(.cadenceSystem(size: 10))
                        .foregroundColor(.cadenceSecondaryText)
                        .help("Active Continuum Usage: " + s.activeUsage)
                }

                Spacer(minLength: 4)

                if !s.freshness.isEmpty {
                    Text(s.freshness)
                        .font(.cadenceSystem(size: 9))
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                }
            }

            if !pills.isEmpty {
                FlowLayout(horizontalSpacing: 8, verticalSpacing: 8) {
                    ForEach(pills) { sample in
                        HStack(spacing: 4) {
                            Text(sample.label + ":")
                                .font(.cadenceSystem(size: 9.5))
                                .foregroundColor(.cadenceSecondaryText)
                                .lineLimit(1)
                            Text(sample.value)
                                .font(.cadenceSystem(size: 9.5, weight: .semibold))
                                .foregroundColor(.primary)
                                .lineLimit(1)
                                .truncationMode(.tail)
                        }
                        .help("\(sample.label): \(sample.value)")
                        .padding(.horizontal, 8)
                        .padding(.vertical, 4)
                        .background(
                            RoundedRectangle(cornerRadius: 5, style: .continuous)
                                .fill(Color.primary.opacity(0.05))
                        )
                        .overlay(
                            RoundedRectangle(cornerRadius: 5, style: .continuous)
                                .strokeBorder(Color.primary.opacity(0.08), lineWidth: 0.5)
                        )
                    }
                }
            }
        }
        .padding(12)
        .background(
            RoundedRectangle(cornerRadius: 6, style: .continuous)
                .fill(Color.cadenceInsetWell(darkAlpha: 0.12))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 6, style: .continuous)
                .strokeBorder(accentColor.opacity(0.18), lineWidth: 0.5)
        )
    }

    /// Up to `maxPills` samples whose lead value token is not already stated in the headline.
    private func visiblePills(for s: ProviderDataSummaryDTO) -> [ProviderHighlightSampleDTO] {
        let headline = s.headline.lowercased()
        let kept = s.sampleHighlights.filter { sample in
            let lead = sample.value
                .split(whereSeparator: { $0.isWhitespace })
                .first
                .map { String($0).trimmingCharacters(in: .punctuationCharacters).lowercased() } ?? ""
            let isMeaningful = lead.count >= 2 && (lead.contains(where: { $0.isNumber }) || lead.count >= 4)
            return !(isMeaningful && headline.contains(lead))
        }
        return Array(kept.prefix(Self.maxPills))
    }

    private func iconName(for category: String) -> String {
        switch category {
        case "music":
            return "opticaldisc"
        case "biometrics":
            return "waveform.path.ecg"
        case "fitness":
            return "dumbbell.fill"
        case "intelligence":
            return "sparkles"
        case "ai":
            return "brain"
        default:
            return "chart.bar.fill"
        }
    }
}
