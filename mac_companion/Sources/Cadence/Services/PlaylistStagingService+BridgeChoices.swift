import Foundation

extension PlaylistStagingService {
    /// "✓ Plex + AudioMuse: Title - Artist (0.4)" per option; lower score = smoother step.
    static func bridgeChoicesText(_ options: [[String: Any]]?) -> String? {
        guard let options = options, !options.isEmpty else { return nil }
        let names = ["plex": "Plex", "audiomuse": "AudioMuse", "plex+audiomuse": "Plex + AudioMuse"]
        let lines = options.map { o -> String in
            let who = names[o.stringValue(forKey: "provider")] ?? o.stringValue(forKey: "provider")
            let mark = o.boolValue(forKey: "chosen") ? "\u{2713}" : "\u{2022}"
            return "\(mark) \(who): \(o.stringValue(forKey: "title")) - \(o.stringValue(forKey: "artist")) (\(String(format: "%.1f", o.doubleValue(forKey: "score"))))"
        }
        return "Bridge options weighed (lower is smoother):\n" + lines.joined(separator: "\n")
    }
}
