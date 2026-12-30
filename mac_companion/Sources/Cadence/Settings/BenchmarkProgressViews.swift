import SwiftUI

/// Compact header pill shown in Continuum Studio's toolbar while a single or batch benchmark is running.
public struct BenchmarkStatusHeaderPill: View {
    public let theme: AppTheme
    @ObservedObject private var catalog = ModelCatalogService.shared

    public init(theme: AppTheme) {
        self.theme = theme
    }

    public var body: some View {
        if let active = catalog.benchmarkingModel {
            let cur = max(1, catalog.batchIndex)
            let tot = max(1, catalog.batchTotal)
            let fill = theme.isMonochrome ? Color.primary.opacity(0.12) : theme.actionTint.opacity(0.16)
            let stroke = theme.isMonochrome ? Color.primary.opacity(0.30) : theme.actionTint.opacity(0.45)
            HStack(spacing: 4) {
                Image(systemName: "timer")
                    .font(.cadenceSystem(size: 10, weight: .semibold))
                Text("Bench \(cur)/\(tot) (\(catalog.benchmarkElapsedSeconds)s)")
                    .font(.cadenceSystem(size: 10.5, weight: .semibold))
                    .monospacedDigit()
            }
            .foregroundColor(theme.isMonochrome ? .primary : theme.actionTint)
            .padding(.horizontal, 8)
            .padding(.vertical, 3.5)
            .background(Capsule().fill(fill))
            .overlay(Capsule().stroke(stroke, lineWidth: 1))
            .lineLimit(1)
            .fixedSize(horizontal: true, vertical: false)
            .help("Benchmarking \(active) (\(cur) of \(tot))")
        }
    }
}

/// Equilibrium-style bordered benchmark progress card with Stop action, linear bar, stage, and detail line.
public struct BenchmarkProgressCard: View {
    public let provider: String
    public let activeModel: String
    public let detailMessage: String?
    public let theme: AppTheme
    @ObservedObject private var catalog = ModelCatalogService.shared

    public init(provider: String, activeModel: String, detailMessage: String?, theme: AppTheme) {
        self.provider = provider
        self.activeModel = activeModel
        self.detailMessage = detailMessage
        self.theme = theme
    }

    private var providerTitle: String {
        ["gemini": "Gemini", "openai": "ChatGPT", "anthropic": "Claude", "local": "Local"][provider] ?? provider.capitalized
    }

    private var stageLabel: String {
        let title = catalog.benchmarkStageTitle.trimmingCharacters(in: .whitespacesAndNewlines)
        if catalog.benchmarkStageIndex == 2 && title == "LLM Curation" && !activeModel.isEmpty {
            return "Querying \(activeModel)"
        }
        return title.isEmpty ? "Running" : title
    }

    public var body: some View {
        let cur = max(1, catalog.batchIndex)
        let tot = max(1, catalog.batchTotal)
        let tint = theme.isMonochrome ? Color.primary : theme.actionTint

        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 6) {
                ProgressView()
                    .controlSize(.mini)
                Text("Benchmarking \(providerTitle) • Model \(cur) of \(tot)")
                    .font(.caption.weight(.semibold))
                    .foregroundColor(.primary)
                    .lineLimit(1)
                Text("(\(catalog.batchCompleted) passed, \(catalog.batchFailed) failed)")
                    .font(.caption2)
                    .foregroundColor(.secondary)
                    .lineLimit(1)
                Spacer(minLength: 8)
                Button("Stop") { catalog.cancelBatchBenchmark() }
                    .controlSize(.mini)
                    .buttonStyle(.bordered)
            }

            HStack(spacing: 8) {
                ProgressView(value: catalog.benchmarkProgressPct, total: 1.0)
                    .progressViewStyle(.linear)
                    .tint(tint)
                Text("\(catalog.benchmarkElapsedSeconds)s")
                    .font(.caption2.monospacedDigit())
                    .foregroundColor(.secondary)
                    .fixedSize()
            }

            Text("Stage \(max(1, catalog.benchmarkStageIndex))/4 • \(stageLabel)")
                .font(.caption.weight(.semibold))
                .foregroundColor(.primary)
                .lineLimit(1)

            if let detail = detailMessage?.trimmingCharacters(in: .whitespacesAndNewlines), !detail.isEmpty {
                Text(detail)
                    .font(.caption2)
                    .foregroundColor(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(10)
        .background(
            theme.shape(for: .card)
                .fill(theme.insetFill)
        )
        .overlay(
            theme.shape(for: .card)
                .stroke(theme.cardBorder(isSelected: false), lineWidth: 1)
        )
    }
}
