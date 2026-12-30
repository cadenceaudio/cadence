import SwiftUI

/// Selects the destination music server(s) for Fit (`CADENCE_FIT_PUSH_TARGETS`).
/// Loads/saves via `cli_actions.py --app-settings-get` / `--app-settings-set` so it stays in sync with the Web UI.
struct CadenceFitTargetPicker: View {
    @ObservedObject var state: AppStateManager
    var width: CGFloat = 250
    var showInlineLabel: Bool = false

    @State private var selection: String = "global"
    @State private var loaded: Bool = false

    static let explanation =
        "Choose where Fit workout playlists are pushed. Defaults to your global Publishing Destinations (Settings › Music Sources & Sync)."

    private var options: [(id: String, label: String)] {
        let active = state.activeMusicServers
        var opts: [(id: String, label: String)] = [
            ("global", "Use Global Targets (Default)")
        ]
        for sv in active {
            opts.append((sv.id, "\(sv.label) Only"))
        }
        if active.count > 1 {
            opts.append(("all", "All Enabled Servers"))
        }
        if !opts.contains(where: { $0.id == selection }) {
            let known = ["plex": "Plex", "navidrome": "Navidrome", "jellyfin": "Jellyfin"]
            if let name = known[selection] {
                opts.append((selection, "\(name) (Disabled)"))
            } else if selection == "all" {
                opts.append(("all", "All Enabled Servers"))
            }
        }
        return opts
    }

    var body: some View {
        Group {
            if showInlineLabel {
                HStack(spacing: 8) {
                    Text("Push Target:")
                        .font(.cadenceSystem(size: 11, weight: .medium))
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                    pickerControl
                }
            } else {
                pickerControl
            }
        }
        .onAppear(perform: loadSetting)
    }

    private var pickerControl: some View {
        Picker("", selection: $selection) {
            ForEach(options, id: \.id) { opt in
                Text(opt.label).tag(opt.id)
            }
        }
        .labelsHidden()
        .pickerStyle(.menu)
        .frame(width: width, alignment: .leading)
        .help(Self.explanation)
        .onChange(of: selection) { newValue in
            guard loaded else { return }
            saveSetting(newValue)
        }
    }

    private func loadSetting() {
        let path = state.repoPath
        guard !path.isEmpty else { return }
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--app-settings-get"])
            guard res.exitCode == 0,
                  let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any],
                  let settings = root["settings"] as? [String: Any] else {
                DispatchQueue.main.async { self.loaded = true }
                return
            }
            let raw = (settings["CADENCE_FIT_PUSH_TARGETS"] as? String ?? "global")
                .trimmingCharacters(in: .whitespacesAndNewlines)
                .lowercased()
            let val = raw.isEmpty ? "global" : raw
            DispatchQueue.main.async {
                self.loaded = false
                self.selection = val
                DispatchQueue.main.async { self.loaded = true }
            }
        }
    }

    private func saveSetting(_ value: String) {
        let path = state.repoPath
        guard !path.isEmpty,
              let data = try? JSONSerialization.data(withJSONObject: ["CADENCE_FIT_PUSH_TARGETS": value]),
              let jsonStr = String(data: data, encoding: .utf8) else { return }
        DispatchQueue.global(qos: .userInitiated).async {
            _ = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--app-settings-set=\(jsonStr)"])
        }
    }
}
