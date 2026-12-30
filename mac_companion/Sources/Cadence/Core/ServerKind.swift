import SwiftUI

/// The media servers Cadence can manage. Any number may be configured, but at most
/// `maxActive` may be enabled at once, and one of those is the "main" server
/// (`librarySource`): it owns the curation library and the default push target.
public enum ServerKind: String, CaseIterable, Identifiable {
    case plex, navidrome, jellyfin

    public var id: String { rawValue }

    /// Playlist management across more than two servers is not a real-world workflow.
    public static let maxActive = 2

    public var displayName: String {
        switch self {
        case .plex: return "Plex"
        case .navidrome: return "Navidrome"
        case .jellyfin: return "Jellyfin"
        }
    }

    public var icon: String {
        switch self {
        case .plex: return "play.square.fill"
        case .navidrome: return "opticaldisc.fill"
        case .jellyfin: return "tv.fill"
        }
    }

    public var brandColor: Color {
        switch self {
        case .plex: return Color(red: 0.88, green: 0.55, blue: 0.18)
        case .navidrome: return Color(red: 0.22, green: 0.68, blue: 0.88)
        case .jellyfin: return Color(red: 0.65, green: 0.40, blue: 0.88)
        }
    }

    /// Matches a display or raw name such as "Plex", "navidrome" or "Jellyfin Media Server".
    public static func match(_ name: String) -> ServerKind? {
        allCases.first { name.localizedCaseInsensitiveContains($0.rawValue) }
    }

    public var enableKey: String { "ENABLE_\(rawValue.uppercased())" }

    /// True when `id` may be switched on given the servers already enabled in `enabled`.
    public static func canEnable(_ id: String, among enabled: Set<String>) -> Bool {
        guard ServerKind(rawValue: id) != nil else { return true }
        if enabled.contains(id) { return true }
        return enabled.filter { ServerKind(rawValue: $0) != nil }.count < maxActive
    }

    /// The main server for a draft: the requested one if enabled, otherwise the first enabled (fixed order).
    public static func resolvedMain(requested: String, enabled: Set<String>) -> String {
        let on = allCases.filter { enabled.contains($0.rawValue) }
        if on.contains(where: { $0.rawValue == requested }) { return requested }
        return on.first?.rawValue ?? "plex"
    }
}

/// Jellyfin facts reported by `cli_actions.py --status`, plus the clamped enabled-server list
/// (main first, at most `ServerKind.maxActive`).
public struct JellyfinStatus: Equatable {
    public var enabled = false
    public var configured = false
    public var url = ""
    public var user = ""
    public var pushEnabled = false
    public var enabledServers: [String] = []

    public init() {}

    public init(json: [String: Any]) {
        enabled = json["enable_jellyfin"] as? Bool ?? false
        configured = json["jellyfin_configured"] as? Bool ?? false
        url = json["jellyfin_url"] as? String ?? ""
        user = json["jellyfin_user"] as? String ?? ""
        pushEnabled = json["push_to_jellyfin"] as? Bool ?? false
        enabledServers = json["enabled_servers"] as? [String] ?? []
    }
}

/// Small "MAIN" tag shown next to the main server.
struct MainServerBadge: View {
    var body: some View {
        Text("MAIN")
            .font(.cadenceSystem(size: 9, weight: .bold))
            .lineLimit(1)
            .fixedSize()
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(Color.accentColor.opacity(0.15))
            .foregroundColor(.accentColor)
            .cornerRadius(4)
            .help("Main server: drives the curation library and is the default push target.")
    }
}
