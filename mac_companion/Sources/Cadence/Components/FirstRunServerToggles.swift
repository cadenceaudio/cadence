import SwiftUI

/// Media server toggles for the first-run sheet. At most two servers can be on; the third toggle is disabled.
struct FirstRunServerToggles: View {
    @ObservedObject var state: AppStateManager
    @Binding var plex: Bool
    @Binding var navidrome: Bool
    @Binding var jellyfin: Bool

    private var enabledIds: Set<String> { Self.ids(plex: plex, navidrome: navidrome, jellyfin: jellyfin) }

    static func ids(plex: Bool, navidrome: Bool, jellyfin: Bool) -> Set<String> {
        var ids = Set<String>()
        if plex { ids.insert("plex") }
        if navidrome { ids.insert("navidrome") }
        if jellyfin { ids.insert("jellyfin") }
        return ids
    }

    /// Writes the chosen servers (and a valid main server) so the toggles actually take effect.
    static func persist(plex: Bool, navidrome: Bool, jellyfin: Bool) {
        let storage = StorageManager.shared
        let main = ServerKind.resolvedMain(requested: storage.getEnvValue(for: "LIBRARY_SOURCE") ?? "plex",
                                           enabled: ids(plex: plex, navidrome: navidrome, jellyfin: jellyfin))
        storage.setEnvValue(key: "ENABLE_PLEX", value: plex ? "true" : "false")
        storage.setEnvValue(key: "ENABLE_NAVIDROME", value: navidrome ? "true" : "false")
        storage.setEnvValue(key: "ENABLE_JELLYFIN", value: jellyfin ? "true" : "false")
        storage.setEnvValue(key: "LIBRARY_SOURCE", value: main)
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 12) {
                toggle("Plex", id: "plex", isOn: $plex)
                toggle("Navidrome", id: "navidrome", isOn: $navidrome)
                toggle("Jellyfin", id: "jellyfin", isOn: $jellyfin)
            }
            Text("Enable up to two servers. Add server URLs and keys later in Smart Setup.")
                .font(.system(size: 10))
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
        }
        .padding(10)
        .background(state.currentTheme.cardSurface.opacity(0.6))
        .cornerRadius(8)
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
    }

    private func toggle(_ title: String, id: String, isOn: Binding<Bool>) -> some View {
        let allowed = ServerKind.canEnable(id, among: enabledIds)
        return Toggle(title, isOn: isOn)
            .font(.system(size: 11, weight: .medium))
            .lineLimit(1)
            .disabled(!allowed)
            .help(allowed ? "" : "At most two servers can be enabled. Turn another server off first.")
    }
}
