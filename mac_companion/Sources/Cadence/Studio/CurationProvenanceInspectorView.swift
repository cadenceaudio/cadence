import SwiftUI

public struct CurationProvenanceInspectorView: View {
    @Environment(\.dismiss) private var dismiss
    @ObservedObject var themeManager = ThemeManager.shared
    public let provenance: CurationProvenanceDTO
    public let playlistTitle: String
    public var onDismiss: (() -> Void)? = nil

    @State private var expandedModuleIds: Set<String> = []

    public init(provenance: CurationProvenanceDTO, playlistTitle: String, onDismiss: (() -> Void)? = nil) {
        self.provenance = provenance
        self.playlistTitle = playlistTitle
        self.onDismiss = onDismiss
        // Default expand active modules with sample items or rich outputs
        let activeIds = provenance.modules.filter { $0.status == "active" }.map { $0.moduleId }
        _expandedModuleIds = State(initialValue: Set(activeIds))
    }

    private var methodSummaryLabel: String? {
        if let mod = provenance.modules.first(where: { $0.moduleId == "curation_method" }) {
            let name = mod.displayName
            if let open = name.firstIndex(of: "("), let close = name.lastIndex(of: ")"), open < close {
                let inner = String(name[name.index(after: open)..<close]).trimmingCharacters(in: .whitespaces)
                if !inner.isEmpty { return inner }
            }
            if let met = mod.metrics.first(where: { $0.label.lowercased() == "method" }), !met.value.isEmpty {
                return met.value
            }
        }
        return nil
    }

    public var body: some View {
        VStack(spacing: 0) {
            // Header Bar
            HStack(spacing: 12) {
                Image(systemName: "chart.line.uptrend.xyaxis.circle.fill")
                    .font(.cadenceSystem(size: 24))
                    .foregroundColor(.accentColor)

                VStack(alignment: .leading, spacing: 2) {
                    Text("Curation Provenance & Data Audit")
                        .font(.headline)
                        .fontWeight(.bold)
                    Text(playlistTitle.isEmpty ? "Playlist Data Attribution" : playlistTitle)
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                }

                Spacer()

                Button("Done") {
                    if let onDismiss {
                        onDismiss()
                    } else {
                        dismiss()
                    }
                }
                .keyboardShortcut(.defaultAction)
                .controlSize(.regular)
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 16)
            .background(themeManager.activePalette.canvasSurface)

            Divider()

            // Overview Highlights Strip
            HStack(spacing: 16) {
                summaryPill(
                    icon: "square.stack.3d.up.fill",
                    title: "Active Modules",
                    value: provenance.modules.isEmpty ? "Legacy (Unaudited)" : "\(provenance.modules.filter { $0.status == "active" }.count) / \(provenance.modules.count)",
                    tint: .blue
                )
                if let method = methodSummaryLabel {
                    summaryPill(
                        icon: "slider.horizontal.3",
                        title: "Method",
                        value: method,
                        tint: .teal
                    )
                }
                summaryPill(
                    icon: "waveform.path.ecg",
                    title: "Sonic Engine",
                    value: provenance.sonicLabel,
                    tint: provenance.sonicStatus == "active" ? .green : .secondary
                )
                summaryPill(
                    icon: "speaker.wave.2.fill",
                    title: "Volume Matched",
                    value: provenance.volumeMatched ? "Δ ≤ \(provenance.maxLoudnessDeltaDb) dB" : "Not Measured",
                    tint: provenance.volumeMatched ? .purple : .secondary
                )
                if provenance.bridgesCount > 0 {
                    summaryPill(
                        icon: "point.filled.topleft.down.curvedto.point.bottomright.up",
                        title: "Sound-Alike Bridges",
                        value: "\(provenance.bridgesCount) tracks",
                        tint: .orange
                    )
                }
                summaryPill(
                    icon: "sparkles",
                    title: "LLM Usage & Cost",
                    value: provenance.llmUsageSummary,
                    tint: provenance.hasActiveLlm ? .cyan : .secondary
                )
                if let trigger = provenance.triggerLabel, !trigger.isEmpty {
                    summaryPill(
                        icon: "bolt.fill",
                        title: "Trigger",
                        value: trigger,
                        tint: .indigo
                    )
                }
                Spacer()
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 10)
            .background(themeManager.activePalette.cardSurface.opacity(0.4))

            Divider()

            // Modules Telemetry List
            ScrollView {
                VStack(spacing: 12) {
                    if provenance.modules.isEmpty {
                        // Fallback to legacy cards if modules array is empty
                        legacyOverviewCards
                    } else {
                        ForEach(provenance.modules) { module in
                            moduleAuditCard(module)
                        }
                    }
                }
                .padding(20)
            }
        }
        .frame(minWidth: 580, idealWidth: 660, minHeight: 450, idealHeight: 560)
    }

    private func summaryPill(icon: String, title: String, value: String, tint: Color) -> some View {
        HStack(spacing: 6) {
            Image(systemName: icon)
                .font(.cadenceSystem(size: 11))
                .foregroundColor(tint)
            VStack(alignment: .leading, spacing: 0) {
                Text(title)
                    .font(.cadenceSystem(size: 9.5))
                    .foregroundColor(.cadenceSecondaryText)
                Text(value)
                    .font(.cadenceSystem(size: 11, weight: .semibold))
                    .lineLimit(1)
            }
        }
    }

    private func statusWord(_ module: CurationModuleProvenanceDTO) -> String {
        switch module.status.lowercased() {
        case "active": return "Active"
        case "fallback": return "Backup Used"
        case "error": return "Failed"
        default: return "Not Used"
        }
    }

    private func statusTone(_ module: CurationModuleProvenanceDTO) -> StatusWordBadge.Tone {
        switch module.status.lowercased() {
        case "active": return .positive
        case "error": return .negative
        default: return .neutral
        }
    }

    /// Plain-language reason behind a module's status dot (green / yellow / red).
    private func statusExplanation(_ module: CurationModuleProvenanceDTO) -> String {
        let reason = module.outputSummary.isEmpty ? module.inputSummary : module.outputSummary
        switch module.status.lowercased() {
        case "active": return "Active: used in this mix. \(reason)"
        case "fallback": return "Fallback: the preferred source was unavailable or found nothing, so Continuum used a backup. \(reason)"
        case "error": return "Error: this step failed. \(reason)"
        default: return "Not used in this mix. \(reason)"
        }
    }

    private func moduleAuditCard(_ module: CurationModuleProvenanceDTO) -> some View {
        let isExpanded = expandedModuleIds.contains(module.moduleId)
        let statusTint: Color = {
            switch module.status.lowercased() {
            case "active": return .green
            case "fallback": return .secondary
            case "error": return .red
            default: return .secondary
            }
        }()

        return VStack(alignment: .leading, spacing: 0) {
            // Card Header
            Button(action: {
                withAnimation(.easeInOut(duration: 0.15)) {
                    if isExpanded {
                        expandedModuleIds.remove(module.moduleId)
                    } else {
                        expandedModuleIds.insert(module.moduleId)
                    }
                }
            }) {
                HStack(spacing: 8) {
                    StatusWordBadge(text: statusWord(module), tone: statusTone(module), tooltip: statusExplanation(module))

                    Text(module.displayName)
                        .font(.cadenceSystem(size: 12, weight: .bold))
                        .foregroundColor(.primary)

                    Text(module.category.uppercased())
                        .font(.cadenceSystem(size: 9, weight: .bold))
                        .padding(.horizontal, 5)
                        .padding(.vertical, 1.5)
                        .background(Color.secondary.opacity(0.12))
                        .foregroundColor(.cadenceSecondaryText)
                        .cornerRadius(3)

                    Spacer()

                    if let ms = module.latencyMs {
                        Text("\(ms) ms")
                            .font(.cadenceSystem(size: 10, design: .monospaced))
                            .foregroundColor(.cadenceSecondaryText)
                    }

                    Image(systemName: isExpanded ? "chevron.up" : "chevron.down")
                        .font(.cadenceSystem(size: 10))
                        .foregroundColor(.cadenceSecondaryText)
                }
                .padding(.horizontal, 12)
                .padding(.vertical, 10)
                .background(themeManager.activePalette.cardSurface)
            }
            .buttonStyle(.plain)

            Divider()

            // Card Body (Always visible summary + expandable details)
            VStack(alignment: .leading, spacing: 8) {
                if !module.outputSummary.isEmpty {
                    HStack(alignment: .top, spacing: 6) {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(statusTint)
                            .padding(.top, 2)
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Data Applied:")
                                .font(.cadenceSystem(size: 10, weight: .semibold))
                                .foregroundColor(.cadenceSecondaryText)
                            Text(module.outputSummary)
                                .font(.cadenceSystem(size: 11))
                                .foregroundColor(.primary)
                        }
                    }
                }

                if !module.dataReturned.isEmpty {
                    HStack(alignment: .top, spacing: 6) {
                        Image(systemName: "arrow.down.doc.fill")
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(.cyan)
                            .padding(.top, 2)
                        VStack(alignment: .leading, spacing: 2) {
                            Text("Data Returned:")
                                .font(.cadenceSystem(size: 10, weight: .semibold))
                                .foregroundColor(.cyan)
                            Text(module.dataReturned)
                                .font(.cadenceSystem(size: 11, weight: .medium))
                                .foregroundColor(.primary)
                        }
                    }
                }

                if isExpanded {
                    if !module.inputSummary.isEmpty {
                        HStack(alignment: .top, spacing: 6) {
                            Image(systemName: "arrow.right.circle")
                                .font(.cadenceSystem(size: 10))
                                .foregroundColor(.cadenceSecondaryText)
                                .padding(.top, 2)
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Input Sent:")
                                    .font(.cadenceSystem(size: 10, weight: .semibold))
                                    .foregroundColor(.cadenceSecondaryText)
                                Text(module.inputSummary)
                                    .font(.cadenceSystem(size: 10.5, design: .monospaced))
                                    .foregroundColor(.cadenceSecondaryText)
                                    .lineLimit(nil)
                                    .fixedSize(horizontal: false, vertical: true)
                                    .textSelection(.enabled)
                            }
                        }
                        .padding(.top, 2)
                    }

                    if !module.metrics.isEmpty {
                        Divider()
                            .padding(.vertical, 2)
                        HStack(spacing: 16) {
                            ForEach(module.metrics, id: \.label) { metric in
                                VStack(alignment: .leading, spacing: 1) {
                                    Text(metric.label)
                                        .font(.cadenceSystem(size: 9.5))
                                        .foregroundColor(.cadenceSecondaryText)
                                    Text(metric.value)
                                        .font(.cadenceSystem(size: 11, weight: .semibold))
                                }
                            }
                        }
                    }

                    if !module.sampleItems.isEmpty {
                        Divider()
                            .padding(.vertical, 2)
                        VStack(alignment: .leading, spacing: 3) {
                            Text("Sample Contributed Tracks:")
                                .font(.cadenceSystem(size: 9.5, weight: .semibold))
                                .foregroundColor(.cadenceSecondaryText)
                            ForEach(module.sampleItems, id: \.self) { item in
                                HStack(spacing: 4) {
                                    Text("•")
                                        .foregroundColor(.cadenceSecondaryText)
                                    Text(item)
                                        .font(.cadenceSystem(size: 10.5))
                                        .foregroundColor(.primary)
                                }
                            }
                        }
                    }
                }
            }
            .padding(12)
            .background(themeManager.activePalette.cardSurface.opacity(0.3))
        }
        .cornerRadius(8)
        .overlay(
            RoundedRectangle(cornerRadius: 8)
                .stroke(Color.secondary.opacity(0.18), lineWidth: 1)
        )
    }

    private var legacyOverviewCards: some View {
        VStack(spacing: 10) {
            HStack(spacing: 8) {
                Image(systemName: "clock.arrow.circlepath")
                    .foregroundColor(.cadenceSecondaryText)
                Text("Legacy Generation Archive (Detailed telemetry unavailable for playlists created prior to v1.1)")
                    .font(.cadenceSystem(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
            }
            .padding(10)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(Color.secondary.opacity(0.08))
            .cornerRadius(6)

            legacyCard(
                title: "Sonic & Acoustic Bridge Engine",
                summary: provenance.sonicSummary,
                details: "Engine: \(provenance.sonicLabel) • Bridges: \(provenance.bridgesCount)"
            )
            legacyCard(
                title: "Mastering & Loudness Leveling",
                summary: provenance.volumeSummary,
                details: "Max loudness delta step: \(provenance.maxLoudnessDeltaDb) dB"
            )
            legacyCard(
                title: "Library Safeguards & Cooldown",
                summary: provenance.skipSummary,
                details: "\(provenance.benchedSkipsCount) tracks currently benched"
            )
        }
    }

    private func legacyCard(title: String, summary: String, details: String) -> some View {
        VStack(alignment: .leading, spacing: 4) {
            Text(title)
                .font(.cadenceSystem(size: 12, weight: .bold))
            Text(summary)
                .font(.cadenceSystem(size: 11))
                .foregroundColor(.primary)
            Text(details)
                .font(.cadenceSystem(size: 10))
                .foregroundColor(.cadenceSecondaryText)
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(themeManager.activePalette.cardSurface.opacity(0.3))
        .cornerRadius(8)
        .overlay(
            RoundedRectangle(cornerRadius: 8)
                .stroke(Color.secondary.opacity(0.18), lineWidth: 1)
        )
    }
}
