import SwiftUI

/// "Sonic Map" switch (CURATION_SONIC_MAP): build the AI's shortlist from sound-alike neighbourhoods using Plex sonic
/// analysis, AudioMuse-AI and Last.fm, instead of a tag-filtered sample. Falls back to tags when no sonic source exists.
struct SonicMapToggle: View {
    static let key = "CURATION_SONIC_MAP"
    static let explanation = "Sonic Map builds each playlist from groups of tracks that really sound alike, using Plex sonic analysis, AudioMuse-AI and Last.fm (whatever is set up; more sources means a better map). Turn it off to use tag-based sampling only."

    @State private var isOn = SonicMapToggle.stored()

    private static func stored() -> Bool {
        (StorageManager.shared.getEnvValue(for: key) ?? "true").lowercased() != "false"
    }

    var body: some View {
        Toggle("Sonic Map", isOn: $isOn)
            .toggleStyle(.switch)
            .controlSize(.small)
            .lineLimit(1)
            .fixedSize()
            .help(Self.explanation)
            .onAppear { isOn = Self.stored() }
            .onChange(of: isOn) { value in
                StorageManager.shared.setEnvValue(key: Self.key, value: value ? "true" : "false")
            }
    }
}
