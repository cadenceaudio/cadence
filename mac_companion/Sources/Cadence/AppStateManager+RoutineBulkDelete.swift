import Foundation

extension AppStateManager {
    /// Bulk delete routine playlists sequentially on a background queue.
    /// Refetches routines and active playlists once at the end.
    public func deleteRoutinePlaylists(
        _ routines: [HevyRoutineItem],
        progress: ((Int, Int) -> Void)? = nil,
        completion: @escaping (_ succeeded: Int, _ failed: [String]) -> Void
    ) {
        guard !routines.isEmpty else {
            DispatchQueue.main.async {
                completion(0, [])
            }
            return
        }

        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var succeeded = 0
            var failed: [String] = []

            for (index, routine) in routines.enumerated() {
                DispatchQueue.main.async {
                    progress?(index + 1, routines.count)
                }

                var args = ["cli_actions.py", "--delete-routine-playlist", routine.id]
                if !routine.title.isEmpty {
                    args += ["--routine-title", routine.title]
                }
                if !routine.existingPlaylistId.isEmpty {
                    args += ["--playlist-id", routine.existingPlaylistId]
                }
                if !routine.existingPlaylistTitle.isEmpty {
                    args += ["--playlist-title", routine.existingPlaylistTitle]
                }

                let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
                let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
                let success = json.boolValue(forKey: "success")
                if success {
                    succeeded += 1
                } else {
                    failed.append(routine.title.isEmpty ? routine.id : routine.title)
                }
            }

            DispatchQueue.main.async {
                self.telemetryService.fetchHevyRoutines()
                self.stagingService.fetchActivePlaylists()
                completion(succeeded, failed)
            }
        }
    }
}
