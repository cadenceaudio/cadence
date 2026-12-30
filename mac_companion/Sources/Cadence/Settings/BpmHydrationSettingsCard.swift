import SwiftUI

/// Settings card for Multi-Source BPM & Camelot Key Hydration (`AudioMuse -> Navidrome Tags -> Deezer`).
struct BpmHydrationSettingsCard: View {
    @ObservedObject var state: AppStateManager

    @State private var enableDeezerFallback: Bool = true
    @State private var isLoadingStatus: Bool = false
    @State private var isHydrating: Bool = false
    @State private var statusMessage: String = ""
    @State private var totalTracks: Int = 0
    @State private var bpmTracks: Int = 0
    @State private var bpmCoveragePct: Double = 0
    @State private var camelotTracks: Int = 0
    @State private var bySource: [String: Int] = [:]
    @State private var deezerHealthStatus: String = "ok"
    @State private var deezerErrorKind: String = ""

    var body: some View {
        SettingsBubbleCard(
            title: "BPM & Harmonic Key Index",
            subtitle: "Precedence: AudioMuse-AI → Navidrome Tags → Deezer API",
            icon: "metronome.fill",
            accentColor: .teal
        ) {
            VStack(alignment: .leading, spacing: 10) {
                coverageHeaderRow
                if totalTracks > 0 {
                    sourcePillsRow
                }
                if !statusMessage.isEmpty {
                    Text(statusMessage)
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Divider().opacity(0.3)
                deezerFallbackRow
            }
        }
        .onAppear {
            enableDeezerFallback = (StorageManager.shared.getEnvValue(for: "ENABLE_DEEZER_BPM") ?? "true").lowercased() != "false"
            fetchBpmStatus()
        }
    }

    private var coverageHeaderRow: some View {
        HStack(spacing: 8) {
            VStack(alignment: .leading, spacing: 2) {
                Text(totalTracks > 0
                     ? "\(bpmTracks.formatted()) / \(totalTracks.formatted()) tracks with BPM (\(String(format: "%.1f%%", bpmCoveragePct))) • Camelot Keys: \(camelotTracks.formatted())"
                     : "No library tracks indexed yet.")
                    .font(.cadenceSystem(size: 11, weight: .semibold))
                Text("AudioMuse-AI and Navidrome tags hydrate automatically after each library sync.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 8)
            Button(action: triggerHydration) {
                HStack(spacing: 4) {
                    if isHydrating || isLoadingStatus {
                        ProgressView().controlSize(.mini)
                    } else {
                        Image(systemName: "arrow.triangle.2.circlepath")
                    }
                    Text(isHydrating ? "Syncing..." : "Sync BPM & Key")
                        .lineLimit(1)
                        .fixedSize()
                }
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(isHydrating)
        }
    }

    private var sourcePillsRow: some View {
        let amCount = (bySource["audiomuse"] ?? 0) + (bySource["audiomuse+navidrome"] ?? 0)
        let navCount = (bySource["navidrome_tag"] ?? 0) + (bySource["audiomuse+navidrome"] ?? 0)
        let dzCount = bySource["deezer"] ?? 0
        return HStack(spacing: 8) {
            sourcePill("AudioMuse", count: amCount, tint: .purple)
            sourcePill("Navidrome Tags", count: navCount, tint: .blue)
            sourcePill("Deezer Fallback", count: dzCount, tint: .teal)
        }
    }

    private func sourcePill(_ title: String, count: Int, tint: Color) -> some View {
        HStack(spacing: 4) {
            Text(title)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .fixedSize()
            Text(count.formatted())
                .font(.cadenceSystem(size: 10, weight: .bold, design: .monospaced))
                .foregroundColor(tint)
                .lineLimit(1)
                .fixedSize()
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 3)
        .background(tint.opacity(0.10))
        .cornerRadius(5)
    }

    private var deezerFallbackRow: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack {
                Toggle("Deezer Public BPM Fallback", isOn: $enableDeezerFallback)
                    .toggleStyle(.switch)
                    .onChange(of: enableDeezerFallback) { val in
                        StorageManager.shared.setEnvValue(key: "ENABLE_DEEZER_BPM", value: val ? "true" : "false")
                    }
                Spacer()
                deezerStatusBadge
            }
            Text("When enabled, shortlisted tracks still missing local BPM are looked up lazily on api.deezer.com (no key required) and cached locally. Circuit breaker pauses automatically on errors.")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    @ViewBuilder
    private var deezerStatusBadge: some View {
        let isTripped = deezerHealthStatus == "tripped"
        let isRemoved = deezerHealthStatus == "removed"
        let label = !enableDeezerFallback ? "Off" : (isRemoved ? "Module Removed" : (isTripped ? "Paused (\(deezerErrorKind))" : "Standby"))
        let color: Color = !enableDeezerFallback || isRemoved ? .secondary : (isTripped ? .orange : .green)
        Text(label)
            .font(.cadenceSystem(size: 9.5, weight: .semibold))
            .lineLimit(1)
            .fixedSize()
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(color.opacity(0.14))
            .foregroundColor(color)
            .cornerRadius(4)
    }

    private func fetchBpmStatus() {
        isLoadingStatus = true
        let repoPath = state.repoPath
        DispatchQueue.global(qos: .utility).async {
            let res = AppStateManager.runPythonSync(repoPath: repoPath, arguments: ["cli_actions.py", "--bpm-status"])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                isLoadingStatus = false
                applyPayload(json)
            }
        }
    }

    private func triggerHydration() {
        isHydrating = true
        statusMessage = "Syncing BPM & Camelot keys from AudioMuse-AI and Navidrome..."
        let repoPath = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: repoPath, arguments: ["cli_actions.py", "--hydrate-bpm"])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                isHydrating = false
                applyPayload(json)
                if json.boolValue(forKey: "success") {
                    let amUpdated = ((json["audiomuse"] as? [String: Any])?["updated"] as? Int) ?? 0
                    let navFilled = json.intValue(forKey: "navidrome_cross_filled")
                    statusMessage = "Synced \(amUpdated.formatted()) AudioMuse records, cross-filled \(navFilled.formatted()) Navidrome tags."
                    state.refreshStatus()
                } else {
                    statusMessage = (json["error"] as? String) ?? "BPM sync could not complete."
                }
            }
        }
    }

    private func applyPayload(_ json: [String: Any]) {
        guard json.boolValue(forKey: "success") else { return }
        totalTracks = json.intValue(forKey: "total_tracks")
        bpmTracks = json.intValue(forKey: "bpm_tracks")
        bpmCoveragePct = json.doubleValue(forKey: "bpm_coverage_pct")
        camelotTracks = json.intValue(forKey: "camelot_tracks")
        if let rawSrc = json["by_source"] as? [String: Any] {
            var parsed: [String: Int] = [:]
            for (k, v) in rawSrc { parsed[k] = (v as? Int) ?? 0 }
            bySource = parsed
        }
        if let dh = json["deezer_health"] as? [String: Any] {
            deezerHealthStatus = (dh["status"] as? String) ?? "ok"
            deezerErrorKind = (dh["last_error_kind"] as? String) ?? ""
        }
    }
}
