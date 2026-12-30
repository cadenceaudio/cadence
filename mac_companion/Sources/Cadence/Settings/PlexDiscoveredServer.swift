import Foundation

/// One entry of `--discover-servers`. Reads the keys Python actually emits (`uri`, `access_token`),
/// tolerating older spellings, and falls back to the first connection URI.
struct PlexDiscoveredServer {
    let name: String
    let uri: String
    let token: String?

    init(_ json: [String: Any]) {
        name = (json["name"] as? String).flatMap { $0.isEmpty ? nil : $0 } ?? "Plex Server"
        let connections = (json["connections"] as? [[String: Any]]) ?? []
        uri = (json["uri"] as? String ?? json["chosen_uri"] as? String ?? connections.compactMap { $0["uri"] as? String }.first ?? "")
            .trimmingCharacters(in: .whitespaces)
        let tok = json["access_token"] as? String ?? json["accessToken"] as? String
        token = (tok?.isEmpty ?? true) ? nil : tok
    }
}
