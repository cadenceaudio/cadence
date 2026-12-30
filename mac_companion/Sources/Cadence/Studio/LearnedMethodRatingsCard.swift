import SwiftUI

/// Collapsible scoreboard showing cumulative Up / OK / Down counts and 30-day decayed
/// Morning / Afternoon / Evening rotation scores per Flow method, with destructive reset.
struct LearnedMethodRatingsCard: View {
    @ObservedObject var state: AppStateManager
    @Environment(\.cadenceStudioSpacing) private var spacing
    @State private var isExpanded: Bool = false
    @State private var showResetAlert: Bool = false

    private var summary: MixRatingsSummary { state.mixRatingsSummary }

    var body: some View {
        VStack(alignment: .leading, spacing: spacing.innerSpacing) {
            headerRow
            if isExpanded {
                Divider().opacity(0.45)
                if summary.methods.isEmpty {
                    Text("No method rotation history yet. Rate a Flow mix or let Daily Rotate run to see learned weights.")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                } else {
                    scoresGrid
                }
                footerRow
            }
        }
        .padding(spacing.cardPadding)
        .themeCard(theme: state.currentTheme)
        .alert("Reset Learned Method Ratings?", isPresented: $showResetAlert) {
            Button("Cancel", role: .cancel) {}
            Button("Reset Learned Ratings", role: .destructive) {
                state.resetLearnedMixRatings()
            }
        } message: {
            Text("This clears all explicit mix ratings (Up / OK / Down) and resets learned outcome weights back to neutral. Your generated playlist history entries will be kept.")
        }
    }

    private var headerRow: some View {
        HStack(spacing: 8) {
            Button(action: {
                withAnimation(.easeInOut(duration: 0.18)) { isExpanded.toggle() }
            }) {
                HStack(spacing: 6) {
                    Image(systemName: isExpanded ? "chevron.down" : "chevron.right")
                        .font(.cadenceSystem(size: 9, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)
                    Image(systemName: "chart.bar.fill")
                        .font(.cadenceSystem(size: 11, weight: .bold))
                        .foregroundColor(state.currentTheme.actionTint)
                    Text("LEARNED METHOD RATINGS")
                        .font(.cadenceSystem(size: 11, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            Text("\(summary.halfLifeDays)-day decay")
                .font(.cadenceSystem(size: 9.5, weight: .medium))
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(Capsule().fill(state.currentTheme.insetFill))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)

            Spacer()

            if summary.totalRated > 0 {
                HStack(spacing: 6) {
                    tallyChip(icon: "hand.thumbsup.fill", count: summary.totalUp, tint: .green)
                    tallyChip(text: "OK", count: summary.totalOk, tint: state.currentTheme.readableAccent)
                    tallyChip(icon: "hand.thumbsdown.fill", count: summary.totalDown, tint: .orange)
                }
            } else {
                Text(summary.hasLearnedData ? "Passive signals active" : "No ratings yet")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
            }
        }
    }

    private func tallyChip(icon: String? = nil, text: String? = nil, count: Int, tint: Color) -> some View {
        HStack(spacing: 3) {
            if let icon {
                Image(systemName: icon).font(.cadenceSystem(size: 9, weight: .semibold))
            } else if let text {
                Text(text).font(.cadenceSystem(size: 8.5, weight: .bold))
            }
            Text("\(count)")
                .font(.cadenceSystem(size: 10, weight: .bold, design: .monospaced))
        }
        .foregroundColor(count > 0 ? tint : .cadenceSecondaryText)
        .padding(.horizontal, 6)
        .padding(.vertical, 2)
        .background(Capsule().fill(count > 0 ? tint.opacity(0.12) : state.currentTheme.insetFill))
        .fixedSize(horizontal: true, vertical: false)
    }

    private var scoresGrid: some View {
        Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 8) {
            GridRow {
                Text("Method").font(.caption2.weight(.semibold)).foregroundColor(.cadenceSecondaryText)
                Text("Ratings (Up / OK / Down)").font(.caption2.weight(.semibold)).foregroundColor(.cadenceSecondaryText)
                Text("Morning").font(.caption2.weight(.semibold)).foregroundColor(.cadenceSecondaryText)
                    .gridColumnAlignment(.trailing)
                Text("Afternoon").font(.caption2.weight(.semibold)).foregroundColor(.cadenceSecondaryText)
                    .gridColumnAlignment(.trailing)
                Text("Evening").font(.caption2.weight(.semibold)).foregroundColor(.cadenceSecondaryText)
                    .gridColumnAlignment(.trailing)
            }
            Divider().opacity(0.35)
            ForEach(summary.methods) { m in
                GridRow {
                    Text(m.label)
                        .font(.callout.weight(.medium))
                        .lineLimit(1)
                    Text("\(m.up) / \(m.ok) / \(m.down)")
                        .font(.caption.monospacedDigit())
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                    scoreCell(m.morningScore)
                    scoreCell(m.afternoonScore)
                    scoreCell(m.eveningScore)
                }
            }
        }
    }

    private func scoreCell(_ val: Double) -> some View {
        let isNeutral = abs(val) < 0.01
        let text = isNeutral ? "—" : String(format: "%+.2f", val)
        let color: Color = isNeutral ? .cadenceSecondaryText : (val >= 0.15 ? .green : (val <= -0.15 ? .orange : .primary))
        return Text(text)
            .font(.caption.monospacedDigit().weight(isNeutral ? .regular : .semibold))
            .foregroundColor(color)
            .lineLimit(1)
            .fixedSize(horizontal: true, vertical: false)
    }

    private var footerRow: some View {
        HStack(spacing: 12) {
            Text("Ratings and play outcomes decay with a 30-day half-life and weight Daily Rotate per time of day.")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
            Spacer()
            Button("Reset Learned Ratings…", role: .destructive) {
                showResetAlert = true
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(!summary.hasLearnedData)
            .help("Reset all saved mix ratings and learned method outcome scores")
        }
    }
}
