import Foundation

/// Dynamically locates the active Cadence repository and script directory
/// without relying on hardcoded user account paths.
public final class RepoLocator {
    public static let shared = RepoLocator()

    public let repoPath: String

    private init() {
        let fm = FileManager.default

        // Priority 1: Traverse up from application bundle (<repo>/mac_companion/build/Cadence.app)
        var cursor = Bundle.main.bundleURL
        for _ in 0..<5 {
            cursor.deleteLastPathComponent()
            let candidate = cursor.path
            if fm.fileExists(atPath: "\(candidate)/cli_actions.py") && fm.fileExists(atPath: "\(candidate)/src") {
                self.repoPath = candidate
                return
            }
        }

        // Priority 2: Check current working directory
        let cwd = fm.currentDirectoryPath
        if fm.fileExists(atPath: "\(cwd)/cli_actions.py") && fm.fileExists(atPath: "\(cwd)/src") {
            self.repoPath = cwd
            return
        }

        // Priority 3: Common developer search paths relative to $HOME
        let home = fm.homeDirectoryForCurrentUser.path
        let commonPaths = [
            "\(home)/antigravity/cadence",
            "\(home)/Developer/cadence",
            "\(home)/Projects/cadence",
            "\(home)/cadence",
            "\(home)/antigravity/plex_pulse",
            "\(home)/Developer/plex_pulse",
            "\(home)/Projects/plex_pulse",
            "\(home)/plex_pulse"
        ]
        for path in commonPaths {
            if fm.fileExists(atPath: "\(path)/cli_actions.py") {
                self.repoPath = path
                return
            }
        }

        // Priority 4: In bundled .app, locate Resources/scripts
        if let res = Bundle.main.resourceURL?.appendingPathComponent("scripts").path,
           fm.fileExists(atPath: res) {
            self.repoPath = res
            return
        }

        self.repoPath = cwd
    }
}
