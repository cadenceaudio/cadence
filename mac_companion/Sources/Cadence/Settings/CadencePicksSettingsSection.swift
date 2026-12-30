import SwiftUI

/// Tracks-per-pick and playlists-kept settings for Picks (`PICKS_TRACK_COUNT`, `PICKS_KEEP`).
/// Reads/writes the generic allowlisted `--app-settings-set` patch (same keys the web UI's Picks card uses).
public struct CadencePicksSettingsSection: View {
    @ObservedObject var state: AppStateManager
    @State private var tracks: Int = 50
    @State private var keep: Int = 1
    @State private var autopublish: Bool = false
    @State private var refreshPushed: String = "off"
    @State private var publishMessage: String?

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 12) {
                Image(systemName: "music.note.list").foregroundColor(.indigo).font(.cadenceSystem(size: 14))
                VStack(alignment: .leading, spacing: 2) {
                    Text("Picks").font(.cadenceSystem(size: 12, weight: .semibold))
                    Text("How many tracks each pick holds, and how many sent Picks playlists stay on a server.")
                        .font(.caption2).foregroundColor(.cadenceSecondaryText)
                }
                Spacer()
            }
            HStack(spacing: 24) {
                picksStepper(label: "Tracks", value: $tracks, range: 25...100, step: 25) { set("PICKS_TRACK_COUNT", $0) }
                picksStepper(label: "Keep", value: $keep, range: 1...5, step: 1) { set("PICKS_KEEP", $0) }
            }
            autopublishRow
            refreshPushedRow
            if let publishMessage {
                Text(publishMessage).font(.caption2).foregroundColor(.cadenceSecondaryText)
            }
        }
        .onAppear(perform: load)
    }

    private var autopublishRow: some View {
        HStack(spacing: 10) {
            Toggle(isOn: $autopublish) { Text("Auto-publish daily").font(.caption) }
                .toggleStyle(.switch).controlSize(.small)
                .onChange(of: autopublish) { setBool("ENABLE_PICKS_AUTOPUBLISH", $0) }
                .help("Once a day after your morning schedule time, sends today's #1 rotating genre pick to your active server(s) and keeps the newest N per your Keep setting (default 1 replaces the previous pick). Off by default.")
            Spacer()
            Button("Publish today's pick") { publishToday() }.buttonStyle(.bordered).controlSize(.small)
        }
    }

    private var refreshPushedRow: some View {
        HStack(spacing: 10) {
            Text("Refresh pushed picks:").font(.caption)
            Picker("", selection: $refreshPushed) {
                Text("Off").tag("off")
                Text("Weekly").tag("weekly")
                Text("Daily").tag("daily")
            }
            .labelsHidden()
            .frame(width: 110)
            .onChange(of: refreshPushed) { setString("PICKS_REFRESH_PUSHED", $0) }
            .help("Updates any [Continuum] - Picks playlists already on your servers in place.")
            Spacer()
            Button("Refresh pushed now") { refreshPushedNow() }.buttonStyle(.bordered).controlSize(.small)
        }
    }

    private func picksStepper(label: String, value: Binding<Int>, range: ClosedRange<Int>, step: Int,
                              onChange: @escaping (Int) -> Void) -> some View {
        HStack(spacing: 8) {
            Text(label).font(.caption)
            Stepper(value: value, in: range, step: step) {
                Text("\(value.wrappedValue)").font(.cadenceSystem(size: 12, weight: .bold, design: .monospaced))
                    .frame(width: 28, alignment: .center)
            }
            .controlSize(.small)
            .onChange(of: value.wrappedValue) { onChange($0) }
        }
    }

    private func load() {
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--app-settings-get"])
            guard res.exitCode == 0, let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any],
                  let settings = root["settings"] as? [String: Any] else { return }
            DispatchQueue.main.async {
                self.tracks = settings.intValue(forKey: "PICKS_TRACK_COUNT", default: 50)
                self.keep = settings.intValue(forKey: "PICKS_KEEP", default: 1)
                self.autopublish = settings.boolValue(forKey: "ENABLE_PICKS_AUTOPUBLISH", default: false)
                self.refreshPushed = (settings["PICKS_REFRESH_PUSHED"] as? String) ?? "off"
            }
        }
    }

    private func set(_ key: String, _ value: Int) {
        guard let json = try? JSONSerialization.data(withJSONObject: [key: value]),
              let jsonStr = String(data: json, encoding: .utf8) else { return }
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--app-settings-set=\(jsonStr)"])
        }
    }

    private func setBool(_ key: String, _ value: Bool) {
        guard let json = try? JSONSerialization.data(withJSONObject: [key: value]),
              let jsonStr = String(data: json, encoding: .utf8) else { return }
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--app-settings-set=\(jsonStr)"])
        }
    }

    private func setString(_ key: String, _ value: String) {
        guard let json = try? JSONSerialization.data(withJSONObject: [key: value]),
              let jsonStr = String(data: json, encoding: .utf8) else { return }
        let path = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--app-settings-set=\(jsonStr)"])
        }
    }

    private func refreshPushedNow() {
        let started = BackgroundJobCenter.shared.run(id: "picks-refresh-pushed", title: "Picks: refreshing pushed playlists",
                                                     tab: 6, repoPath: state.repoPath,
                                                     arguments: ["cli_actions.py", "--picks-refresh-pushed"]) { [state] res in
            let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let ok = res.exitCode == 0 && root?["success"] as? Bool == true
            let count = root?["refreshed"] as? Int ?? 0
            let message = ok ? "Refreshed \(count) pushed playlist(s)" : ((root?["error"] as? String) ?? "Refresh failed")
            state.setStatus("Picks: \(message)", kind: ok ? .success : .error)
            self.publishMessage = message
        }
        if started { publishMessage = "Refreshing pushed picks…" }
    }

    private func publishToday() {
        let started = BackgroundJobCenter.shared.run(id: "picks-publish-today", title: "Picks: publishing today's pick",
                                                     tab: 6, repoPath: state.repoPath,
                                                     arguments: ["cli_actions.py", "--picks-publish-today"]) { [state] res in
            let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let ok = res.exitCode == 0 && root?["success"] as? Bool == true
            let genre = root?["genre"] as? String ?? ""
            let sentTo = (root?["sent_to"] as? [String])?.joined(separator: " and ") ?? ""
            let message = ok ? "Published \(genre) to \(sentTo)" : ((root?["error"] as? String) ?? "Publish failed")
            state.setStatus("Picks: \(message)", kind: ok ? .success : .error)
            self.publishMessage = message
        }
        if started { publishMessage = "Publishing…" }
    }
}
