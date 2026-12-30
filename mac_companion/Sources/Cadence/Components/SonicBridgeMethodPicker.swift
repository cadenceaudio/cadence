import SwiftUI

/// "Bridge Method" choice: which backend picks the bridge track for a gap.
/// Independent per context: SONIC_BRIDGE_METHOD (AI DJ / manual), DAILY_PULSE_BRIDGE_METHOD and
/// CADENCE_FIT_BRIDGE_METHOD. An unset context key shows (and inherits) the AI DJ value.
/// Always shown; options whose server is switched off say so instead of disappearing.
struct SonicBridgeMethodPicker: View {
    static let explanation = "Automatic tries AudioMuse, then Plex Sonic, then whatever Navidrome, Last.fm or ListenBrainz can offer. Plex Sonic Analysis uses only Plex's sonically similar tracks. AudioMuse Song Path asks AudioMuse for a short route (1 to 2 tracks) between the two songs around the gap and falls back to Automatic if none fits. Plex + AudioMuse (Compare) asks both for similar tracks, scores every suggestion against the songs on either side of the gap and keeps the smoothest; a track both suggest wins ties, and the options considered appear in the playlist review. If the chosen source finds nothing, a local library bridge is used. Navidrome has no acoustic similarity of its own: AudioMuse is what analyses a Navidrome library. Applies only to this kind of playlist."

    private static func flag(_ key: String, _ fallback: String) -> Bool {
        (StorageManager.shared.getEnvValue(for: key) ?? fallback).lowercased() == "true"
    }
    static var plexOn: Bool { flag("ENABLE_PLEX", "true") }
    static var audioMuseOn: Bool { flag("AUDIOMUSE_ENABLED", "false") }
    static let validMethods: Set<String> = ["similar", "plex_sonic", "both", "audiomuse_path"]

    static let globalKey = "SONIC_BRIDGE_METHOD"
    let key: String
    var width: CGFloat
    @State private var method: String

    init(key: String = SonicBridgeMethodPicker.globalKey, width: CGFloat = 210) {
        self.key = key
        self.width = width
        _method = State(initialValue: Self.stored(key))
    }

    private static func stored(_ key: String) -> String {
        let storage = StorageManager.shared
        let value = storage.getEnvValue(for: key) ?? storage.getEnvValue(for: globalKey) ?? "similar"
        return validMethods.contains(value) ? value : "similar"
    }

    var body: some View {
        Picker("", selection: $method) {
            Text("Automatic (Default)").tag("similar")
            Text("Plex Sonic Analysis" + (Self.plexOn ? "" : " (Plex Off)")).tag("plex_sonic")
            Text("AudioMuse Song Path" + (Self.audioMuseOn ? "" : " (AudioMuse Off)")).tag("audiomuse_path")
            Text("Plex + AudioMuse (Compare)" + (Self.plexOn && Self.audioMuseOn ? "" : " (Needs Both)")).tag("both")
        }
        .labelsHidden()
        .pickerStyle(.menu)
        .frame(width: width, alignment: .leading)
        .help(Self.explanation)
        .onAppear { method = Self.stored(key) }
        .onChange(of: method) { value in
            StorageManager.shared.setEnvValue(key: key, value: value)
        }
    }
}
