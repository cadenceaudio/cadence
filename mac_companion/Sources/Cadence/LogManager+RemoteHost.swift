import Foundation

extension LogManager {
    /// Fetches recent lines from the paired Remote Host's `cadence.log` via `--host-logs`.
    public func refreshHostLogs(repoPath: String = RepoLocator.shared.repoPath, lines: Int = 500) {
        guard CadenceHostRoleStore.shared.isClientMode else { return }
        DispatchQueue.global(qos: .utility).async { [weak self] in
            let res = AppStateManager.runPythonSync(
                repoPath: repoPath,
                arguments: ["cli_actions.py", "--host-logs", "--log-lines", "\(lines)"],
                timeout: 15.0
            )
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                  json["success"] as? Bool == true else { return }
            let rawLines = json["lines"] as? [String] ?? []
            let remotePath = json["log_path"] as? String ?? ""
            Task { @MainActor [weak self] in
                guard let self = self else { return }
                self.hostLogPath = remotePath
                self.hostEntries = rawLines.map { self.parseLine(Self.scrubSecrets($0), fallbackCategory: "HOST") }
            }
        }
    }
}
