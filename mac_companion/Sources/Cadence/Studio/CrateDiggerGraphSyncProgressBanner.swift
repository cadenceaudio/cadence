import SwiftUI

/// Live phase, item count, and per-provider status banner for Similar Graph Sync in Crate Digger.
struct CrateDiggerGraphSyncProgressBanner: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject var session: CrateDiggerSession

    var body: some View {
        if session.isHarvestingGraph {
            liveCard
                .padding(.horizontal, 16)
                .padding(.vertical, 8)
                .background(state.currentTheme.canvasSurface)
            Divider()
        } else if !session.graphSyncSummary.isEmpty {
            summaryBanner
                .padding(.horizontal, 16)
                .padding(.vertical, 6)
                .background(state.currentTheme.canvasSurface)
            Divider()
        }
    }

    private var liveCard: some View {
        let p = session.graphSyncProgress
        let pct = min(1.0, max(0.03, (p?.progressPct ?? 3.0) / 100.0))
        return VStack(alignment: .leading, spacing: 8) {
            headerRow(progress: p)
            progressBar(fraction: pct)
            if let providers = p?.providers, !providers.isEmpty {
                providerChips(providers)
            }
        }
        .padding(10)
        .background(state.currentTheme.chipSurface)
        .cornerRadius(8)
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
    }

    private func headerRow(progress p: BackgroundJobCenter.JobProgress?) -> some View {
        HStack(spacing: 8) {
            ProgressView().controlSize(.small)
            Text(phaseHeadline(p))
                .font(.cadenceSystem(size: 11.5, weight: .semibold))
                .lineLimit(1)
            if let item = p?.currentItem, !item.isEmpty {
                Text("· \(item)")
                    .font(.cadenceSystem(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .truncationMode(.tail)
            }
            Spacer()
            if let p {
                Text(statsLabel(p))
                    .font(.cadenceSystem(size: 10.5, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                Text("\(Int(p.progressPct.rounded()))%")
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .foregroundColor(state.currentTheme.readableAccent)
                    .lineLimit(1)
            }
            elapsedText
        }
    }

    private var elapsedText: some View {
        TimelineView(.periodic(from: .now, by: 1)) { ctx in
            let start = session.graphSyncStartedAt ?? ctx.date
            Text(BackgroundJobsStrip.elapsed(from: start, to: ctx.date))
                .font(.cadenceSystem(size: 10.5, weight: .medium))
                .foregroundColor(.cadenceSecondaryText)
                .monospacedDigit()
                .lineLimit(1)
        }
    }

    private func progressBar(fraction: Double) -> some View {
        GeometryReader { geo in
            ZStack(alignment: .leading) {
                Capsule().fill(Color.secondary.opacity(0.16))
                Capsule()
                    .fill(LinearGradient(colors: state.currentTheme.progressGradientColors, startPoint: .leading, endPoint: .trailing))
                    .frame(width: max(8, geo.size.width * CGFloat(fraction)))
                    .animation(.easeInOut(duration: 0.25), value: fraction)
            }
        }
        .frame(height: 5)
    }

    private func providerChips(_ providers: [BackgroundJobCenter.ProviderProgress]) -> some View {
        ScrollView(.horizontal, showsIndicators: false) {
            HStack(spacing: 6) {
                ForEach(providers) { prov in
                    providerChip(prov)
                }
            }
        }
    }

    private func providerChip(_ prov: BackgroundJobCenter.ProviderProgress) -> some View {
        let icon = prov.status == "done" ? "checkmark.circle.fill"
            : (prov.status == "running" ? "arrow.triangle.2.circlepath"
                : (prov.status == "error" ? "exclamationmark.triangle.fill" : "circle"))
        let color: Color = prov.status == "done" ? .green
            : (prov.status == "running" ? state.currentTheme.actionTint
                : (prov.status == "error" ? .orange : .cadenceSecondaryText))
        return HStack(spacing: 4) {
            Image(systemName: icon)
                .font(.cadenceSystem(size: 9.5))
                .foregroundColor(color)
            Text(chipLabel(prov))
                .font(.cadenceSystem(size: 10, weight: prov.status == "running" ? .semibold : .regular))
                .foregroundColor(prov.status == "pending" ? .cadenceSecondaryText : .primary.opacity(0.9))
                .lineLimit(1)
        }
        .padding(.horizontal, 7)
        .padding(.vertical, 3)
        .background(state.currentTheme.canvasSurface)
        .cornerRadius(5)
    }

    private var summaryBanner: some View {
        let isError = session.graphSyncSummary.lowercased().contains("failed")
        return HStack(spacing: 8) {
            Image(systemName: isError ? "exclamationmark.triangle.fill" : "checkmark.circle.fill")
                .font(.cadenceSystem(size: 12))
                .foregroundColor(isError ? .orange : .green)
            Text(session.graphSyncSummary)
                .font(.cadenceSystem(size: 11))
                .foregroundColor(.primary.opacity(0.9))
                .fixedSize(horizontal: false, vertical: true)
            Spacer()
            Button(action: { session.graphSyncSummary = "" }) {
                Image(systemName: "xmark")
                    .font(.cadenceSystem(size: 10, weight: .semibold))
                    .foregroundColor(.cadenceSecondaryText)
            }
            .buttonStyle(.plain)
            .help("Dismiss")
        }
        .padding(.horizontal, 10)
        .padding(.vertical, 6)
        .background(state.currentTheme.chipSurface)
        .cornerRadius(6)
    }

    private func phaseHeadline(_ p: BackgroundJobCenter.JobProgress?) -> String {
        guard let p else { return "Preparing similar graph sync…" }
        let base = p.phase.isEmpty ? "Syncing similar graph" : p.phase
        return p.total > 0 ? "\(base) (\(p.processed.formatted()) of \(p.total.formatted()))" : base
    }

    private func statsLabel(_ p: BackgroundJobCenter.JobProgress) -> String {
        var parts = ["\(p.edgesHarvested.formatted()) edges"]
        if p.albumsUpdated > 0 { parts.append("\(p.albumsUpdated.formatted()) albums") }
        return parts.joined(separator: " · ")
    }

    private func chipLabel(_ prov: BackgroundJobCenter.ProviderProgress) -> String {
        if prov.status == "running" && prov.total > 0 {
            return "\(prov.label) \(prov.processed)/\(prov.total)"
        }
        if prov.edges > 0 {
            return "\(prov.label) (\(prov.edges.formatted()))"
        }
        return prov.label
    }
}
