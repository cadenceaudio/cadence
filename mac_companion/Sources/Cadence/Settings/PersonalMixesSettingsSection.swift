import SwiftUI

/// Settings for Personal Mixes (`PERSONAL_MIX_TRACK_COUNT`, `PERSONAL_MIX_FRESH_ORDER`,
/// and opt-in per-mix auto-publish toggles across Plex, Navidrome, and Jellyfin).
public struct PersonalMixesSettingsSection: View {
    @ObservedObject var state: AppStateManager
    @State private var trackCount: Int = 35
    @State private var freshOrder: String = "added"
    @State private var refreshPushed: String = "off"
    @State private var autoRediscover: Bool = false
    @State private var autoDailyMix: Bool = false
    @State private var autoOnRepeat: Bool = false
    @State private var autoFreshArrivals: Bool = false
    @State private var autoBassBeats: Bool = false
    @State private var statusMessage: String?

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            headerRow
            Grid(alignment: .leading, horizontalSpacing: 14, verticalSpacing: 8) {
                GridRow {
                    Text("Tracks per mix:").font(.caption).gridColumnAlignment(.trailing)
                    Stepper(value: $trackCount, in: 25...100, step: 5) {
                        Text("\(trackCount)").font(.cadenceSystem(size: 12, weight: .bold, design: .monospaced))
                            .frame(width: 32, alignment: .center)
                    }
                    .controlSize(.small)
                    .onChange(of: trackCount) { setSetting("PERSONAL_MIX_TRACK_COUNT", $0) }
                }
                GridRow {
                    Text("Fresh Arrivals sort:").font(.caption)
                    Picker("", selection: $freshOrder) {
                        Text("Date Added").tag("added")
                        Text("Release Year").tag("released")
                    }
                    .labelsHidden()
                    .frame(width: 140)
                    .onChange(of: freshOrder) { setSetting("PERSONAL_MIX_FRESH_ORDER", $0) }
                }
                GridRow {
                    Text("Refresh pushed mixes:").font(.caption)
                    Picker("", selection: $refreshPushed) {
                        Text("Off").tag("off")
                        Text("Weekly").tag("weekly")
                        Text("Daily").tag("daily")
                    }
                    .labelsHidden()
                    .frame(width: 140)
                    .onChange(of: refreshPushed) { setSetting("PERSONAL_MIX_REFRESH_PUSHED", $0) }
                }
            }
            autoPublishGrid
            Text("Auto-published mixes follow the Refresh pushed cadence (Weekly by default; Daily Mix rotates weekly) after your morning schedule time.")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
            HStack {
                if let statusMessage {
                    Text(statusMessage).font(.caption2).foregroundColor(.cadenceSecondaryText)
                }
                Spacer()
                Button("Publish Enabled Now") { publishEnabledNow() }
                    .buttonStyle(.bordered).controlSize(.small)
            }
        }
        .onAppear(perform: load)
    }

    private var headerRow: some View {
        HStack(spacing: 12) {
            Image(systemName: "rectangle.stack.person.crop").foregroundColor(state.currentTheme.actionTint).font(.cadenceSystem(size: 14))
            VStack(alignment: .leading, spacing: 2) {
                Text("Personal Mixes").font(.cadenceSystem(size: 12, weight: .semibold))
                Text(state.activeMusicServers.isEmpty
                     ? "Enable a music server in Settings to publish listening-aware mixes."
                     : "Listening-aware mixes that update in place on \(state.enabledServersSummary).")
                    .font(.caption2).foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer()
        }
    }

    private var autoPublishGrid: some View {
        Grid(alignment: .leading, horizontalSpacing: 18, verticalSpacing: 6) {
            GridRow {
                Toggle("Auto Rediscover", isOn: $autoRediscover)
                    .toggleStyle(.switch).controlSize(.small).font(.caption)
                    .onChange(of: autoRediscover) { setSetting("PERSONAL_MIX_AUTO_REDISCOVER", $0) }
                Toggle("Auto Daily Mix", isOn: $autoDailyMix)
                    .toggleStyle(.switch).controlSize(.small).font(.caption)
                    .onChange(of: autoDailyMix) { setSetting("PERSONAL_MIX_AUTO_DAILY_MIX", $0) }
            }
            GridRow {
                Toggle("Auto On Repeat", isOn: $autoOnRepeat)
                    .toggleStyle(.switch).controlSize(.small).font(.caption)
                    .onChange(of: autoOnRepeat) { setSetting("PERSONAL_MIX_AUTO_ON_REPEAT", $0) }
                Toggle("Auto Fresh Arrivals", isOn: $autoFreshArrivals)
                    .toggleStyle(.switch).controlSize(.small).font(.caption)
                    .onChange(of: autoFreshArrivals) { setSetting("PERSONAL_MIX_AUTO_FRESH_ARRIVALS", $0) }
            }
            GridRow {
                Toggle("Auto Bass & Beats", isOn: $autoBassBeats)
                    .toggleStyle(.switch).controlSize(.small).font(.caption)
                    .onChange(of: autoBassBeats) { setSetting("PERSONAL_MIX_AUTO_BASS_BEATS", $0) }
                Spacer()
            }
        }
    }

    private func load() {
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--app-settings-get"])
            guard res.exitCode == 0,
                  let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any],
                  let s = root["settings"] as? [String: Any] else { return }
            DispatchQueue.main.async {
                self.trackCount = s.intValue(forKey: "PERSONAL_MIX_TRACK_COUNT", default: 35)
                self.freshOrder = (s["PERSONAL_MIX_FRESH_ORDER"] as? String) ?? "added"
                self.refreshPushed = (s["PERSONAL_MIX_REFRESH_PUSHED"] as? String) ?? "off"
                self.autoRediscover = s.boolValue(forKey: "PERSONAL_MIX_AUTO_REDISCOVER", default: false)
                self.autoDailyMix = s.boolValue(forKey: "PERSONAL_MIX_AUTO_DAILY_MIX", default: false)
                self.autoOnRepeat = s.boolValue(forKey: "PERSONAL_MIX_AUTO_ON_REPEAT", default: false)
                self.autoFreshArrivals = s.boolValue(forKey: "PERSONAL_MIX_AUTO_FRESH_ARRIVALS", default: false)
                self.autoBassBeats = s.boolValue(forKey: "PERSONAL_MIX_AUTO_BASS_BEATS", default: false)
            }
        }
    }

    private func setSetting(_ key: String, _ value: Any) {
        guard let data = try? JSONSerialization.data(withJSONObject: [key: value]),
              let jsonStr = String(data: data, encoding: .utf8) else { return }
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--app-settings-set=\(jsonStr)"])
        }
    }

    private func publishEnabledNow() {
        let started = BackgroundJobCenter.shared.run(
            id: "personal-mix-publish-enabled",
            title: "Personal Mixes: publishing enabled mixes",
            tab: 6,
            repoPath: state.repoPath,
            arguments: ["cli_actions.py", "--personal-mix-publish-enabled"]
        ) { [state] res in
            let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let ok = res.exitCode == 0 && root?["success"] as? Bool == true
            let published = (root?["published"] as? [String])?.joined(separator: ", ") ?? ""
            let msg = ok
                ? (published.isEmpty ? "No auto-publish mixes enabled" : "Published \(published)")
                : ((root?["error"] as? String) ?? "Publish failed")
            state.setStatus("Personal Mixes: \(msg)", kind: ok ? .success : .error)
            self.statusMessage = msg
        }
        if started { statusMessage = "Publishing…" }
    }
}
