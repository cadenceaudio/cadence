import SwiftUI

/// Master on/off switch for sonic bridges. The chosen bridge mode (Subtle, Balanced, ...) is kept
/// while the switch is off, so turning it back on restores the same behavior. Applies to every
/// playlist: manual, Flow and Fit.
struct SonicBridgesToggle: View {
    @State private var isOn = SonicBridgesToggle.stored()

    private static func stored() -> Bool {
        (StorageManager.shared.getEnvValue(for: "SONIC_BRIDGES_ENABLED") ?? "true").lowercased() != "false"
    }

    var body: some View {
        Toggle("Bridges", isOn: $isOn)
            .toggleStyle(.switch)
            .controlSize(.small)
            .lineLimit(1)
            .fixedSize()
            .help("Turn sonic bridges on or off for all playlists. Your chosen mode is kept while off.")
            .onAppear { isOn = Self.stored() }
            .onChange(of: isOn) { value in
                StorageManager.shared.setEnvValue(key: "SONIC_BRIDGES_ENABLED", value: value ? "true" : "false")
            }
    }
}
