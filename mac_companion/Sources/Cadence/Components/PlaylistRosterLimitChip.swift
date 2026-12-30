import SwiftUI

/// "N of M on server" status for the managed-playlist cap, editable in place.
/// Mirrors `plex_roster.is_daily_title`: the daily Continuous/rolling mix is neither counted nor recycled.
struct PlaylistRosterLimitChip: View {
    @ObservedObject var state: AppStateManager
    let titles: [String]

    @State private var limit: Int = Int(StorageManager.shared.getEnvValue(for: "MAX_AI_PLAYLISTS") ?? "8") ?? 8
    @State private var showEditor = false

    private var managedCount: Int {
        titles.filter { !Self.isDaily($0) }.count
    }

    private static func isDaily(_ title: String) -> Bool {
        let t = title.trimmingCharacters(in: .whitespaces)
        return t == "[Continuum]" || t == "[Cadence]" || t.hasPrefix("[Continuum] - Flow") || t.hasPrefix("[Cadence] - Continuous")
            || t.hasPrefix("[Continuum] - Daily") || t.hasPrefix("[Cadence] - Daily") || t.hasPrefix("[Cadence Daily]") || t.hasPrefix("[Pulse Daily]")
    }

    private var isOver: Bool { managedCount > limit }

    var body: some View {
        Button(action: { showEditor.toggle() }) {
            HStack(spacing: 4) {
                Image(systemName: isOver ? "exclamationmark.triangle.fill" : "list.number")
                Text("\(managedCount) of \(limit) on server")
            }
            .font(.cadenceSystem(size: 9.5, weight: .semibold))
            .lineLimit(1)
            .fixedSize()
            .foregroundColor(isOver ? .orange : .secondary)
        }
        .buttonStyle(.plain)
        .help("Server playlist limit: the oldest managed playlist is replaced when a new one is created beyond this. Click to change.")
        .popover(isPresented: $showEditor, arrowEdge: .bottom) { editor }
        .onAppear {
            limit = max(1, min(200, Int(StorageManager.shared.getEnvValue(for: "MAX_AI_PLAYLISTS") ?? "8") ?? 8))
        }
    }

    private var editor: some View {
        VStack(alignment: .leading, spacing: 8) {
            Stepper(value: Binding(get: { limit }, set: save), in: 1...200) {
                Text("Server Playlist Limit: \(limit)").lineLimit(1).fixedSize()
            }
            Text("Managed playlists kept on Plex ([Continuum Fit], [Pulse AI], [Pulse Hevy], …). Oldest is replaced when a new one is created. Continuous mixes are never counted or replaced.")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
                .frame(width: 280, alignment: .leading)
        }
        .padding(16)
    }

    private func save(_ value: Int) {
        limit = value
        StorageManager.shared.setEnvValue(key: "MAX_AI_PLAYLISTS", value: String(value))
    }
}
