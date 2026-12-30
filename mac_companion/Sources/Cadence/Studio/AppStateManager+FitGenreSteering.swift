import Foundation
import SwiftUI

extension AppStateManager {
    public var fitSelectedGlobalGenres: [String] {
        fitGenreState.selectedGlobalGenres
    }

    public var fitExcludedGlobalGenres: [String] {
        fitGenreState.excludedGlobalGenres
    }

    public var fitCooldownRecentGenres: Bool {
        fitGenreState.cooldownRecentGenres
    }

    public var fitStickyRoutineGenres: Bool {
        fitGenreState.stickyRoutineGenres
    }

    public var fitAvailableGlobalGenres: [String] {
        fitGenreState.availableGlobalGenres
    }

    public func fitRoutineGenre(for routineId: String) -> String? {
        guard let tags = fitGenreState.routineGenreOverrides[routineId], let first = tags.first, !first.isEmpty else {
            return nil
        }
        return first
    }

    public func fetchFitGenreSettings() {
        let path = self.repoPath
        DispatchQueue.global(qos: .utility).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--get-fit-genre-settings"])
            guard res.exitCode == 0,
                  let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                  json.boolValue(forKey: "success") else {
                return
            }

            var nextState = CadenceFitGenreState()
            nextState.selectedGlobalGenres = (json["selected_global_genres"] as? [String]) ?? []
            nextState.excludedGlobalGenres = (json["excluded_global_genres"] as? [String]) ?? []
            nextState.cooldownRecentGenres = json.boolValue(forKey: "cooldown_recent_genres", default: true)
            nextState.stickyRoutineGenres = json.boolValue(forKey: "sticky_routine_genres", default: true)
            nextState.availableGlobalGenres = (json["available_global_genres"] as? [String]) ?? []
            nextState.cooldownRecentGenresList = (json["cooldown_recent_genres_list"] as? [String]) ?? []
            nextState.cooldownRecentArtistsList = (json["cooldown_recent_artists_list"] as? [String]) ?? []

            if let rawOverrides = json["routine_genre_overrides"] as? [String: Any] {
                var overrides: [String: [String]] = [:]
                for (rid, val) in rawOverrides {
                    if let arr = val as? [String] {
                        overrides[rid] = arr
                    } else if let str = val as? String, !str.isEmpty {
                        overrides[rid] = [str]
                    }
                }
                nextState.routineGenreOverrides = overrides
            }

            DispatchQueue.main.async {
                assignIfChanged(&self.fitGenreState, nextState)
            }
        }
    }

    public func toggleFitGlobalGenre(_ genre: String) {
        var current = fitGenreState.selectedGlobalGenres
        var excluded = fitGenreState.excludedGlobalGenres

        // If previously excluded, remove from excluded first
        excluded.removeAll { $0.caseInsensitiveCompare(genre) == .orderedSame }

        if let idx = current.firstIndex(where: { $0.caseInsensitiveCompare(genre) == .orderedSame }) {
            current.remove(at: idx)
        } else {
            current.append(genre)
        }

        fitGenreState.selectedGlobalGenres = current
        fitGenreState.excludedGlobalGenres = excluded
        persistFitGenreSettings()
    }

    public func toggleFitExcludeGlobalGenre(_ genre: String) {
        var current = fitGenreState.selectedGlobalGenres
        var excluded = fitGenreState.excludedGlobalGenres

        // If selected, remove from selected first
        current.removeAll { $0.caseInsensitiveCompare(genre) == .orderedSame }

        if let idx = excluded.firstIndex(where: { $0.caseInsensitiveCompare(genre) == .orderedSame }) {
            excluded.remove(at: idx)
        } else {
            excluded.append(genre)
        }

        fitGenreState.selectedGlobalGenres = current
        fitGenreState.excludedGlobalGenres = excluded
        persistFitGenreSettings()
    }

    public func resetFitGenreFilters() {
        fitGenreState.selectedGlobalGenres = []
        fitGenreState.excludedGlobalGenres = []
        persistFitGenreSettings()
    }

    public func setFitCooldownRecentGenres(_ enabled: Bool) {
        fitGenreState.cooldownRecentGenres = enabled
        persistFitGenreSettings()
    }

    public func setFitStickyRoutineGenres(_ enabled: Bool) {
        fitGenreState.stickyRoutineGenres = enabled
        persistFitGenreSettings()
    }

    public func setRoutineGenre(routineId: String, genre: String) {
        let clean = genre.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !clean.isEmpty else { return }
        fitGenreState.routineGenreOverrides[routineId] = [clean]

        let path = self.repoPath
        DispatchQueue.global(qos: .utility).async {
            _ = AppStateManager.runPythonSync(
                repoPath: path,
                arguments: ["cli_actions.py", "--set-fit-routine-genre", routineId, clean]
            )
        }
    }

    public func clearRoutineGenre(routineId: String) {
        fitGenreState.routineGenreOverrides.removeValue(forKey: routineId)

        let path = self.repoPath
        DispatchQueue.global(qos: .utility).async {
            _ = AppStateManager.runPythonSync(
                repoPath: path,
                arguments: ["cli_actions.py", "--clear-fit-routine-genre", routineId]
            )
        }
    }

    public func fetchFitRoutineSuggestions(routineId: String, completion: @escaping (FitRoutineSuggestions) -> Void) {
        let path = self.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: path,
                arguments: ["cli_actions.py", "--get-fit-routine-suggestions", routineId]
            )
            var result = FitRoutineSuggestions(routineId: routineId)
            if res.exitCode == 0,
               let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
               json.boolValue(forKey: "success") {
                result.routineTitle = json.stringValue(forKey: "routine_title", default: "")
                result.underplayedGenres = (json["underplayed_genres"] as? [String]) ?? []
                result.vibeSuggestions = (json["vibe_suggestions"] as? [String]) ?? []
                result.stickyGenre = json.stringValue(forKey: "sticky_genre", default: "")
                result.stickyEnabled = json.boolValue(forKey: "sticky_routine_genres", default: true)
                result.availableGlobalGenres = (json["available_global_genres"] as? [String]) ?? []
                result.selectedGlobalGenres = (json["selected_global_genres"] as? [String]) ?? []
                result.excludedGlobalGenres = (json["excluded_global_genres"] as? [String]) ?? []
            }
            DispatchQueue.main.async {
                if self.fitGenreState.availableGlobalGenres.isEmpty {
                    self.fitGenreState.availableGlobalGenres = result.availableGlobalGenres.isEmpty
                        ? CadenceFitGenreState.defaultGlobalGenres
                        : result.availableGlobalGenres
                    self.fitGenreState.selectedGlobalGenres = result.selectedGlobalGenres
                    self.fitGenreState.excludedGlobalGenres = result.excludedGlobalGenres
                    self.fitGenreState.stickyRoutineGenres = result.stickyEnabled
                }
                if !result.stickyGenre.isEmpty && self.fitGenreState.routineGenreOverrides[routineId] == nil {
                    self.fitGenreState.routineGenreOverrides[routineId] = [result.stickyGenre]
                }
                completion(result)
            }
        }
    }

    private func persistFitGenreSettings() {
        let path = self.repoPath
        let selectedStr = fitGenreState.selectedGlobalGenres.joined(separator: ",")
        let excludedStr = fitGenreState.excludedGlobalGenres.joined(separator: ",")
        let cooldownStr = fitGenreState.cooldownRecentGenres ? "true" : "false"
        let stickyStr = fitGenreState.stickyRoutineGenres ? "true" : "false"

        DispatchQueue.global(qos: .utility).async {
            _ = AppStateManager.runPythonSync(
                repoPath: path,
                arguments: [
                    "cli_actions.py",
                    "--set-fit-selected-genres", selectedStr,
                    "--set-fit-excluded-genres", excludedStr,
                    "--set-fit-cooldown-recent-genres", cooldownStr,
                    "--set-fit-sticky-routine-genres", stickyStr,
                ]
            )
        }
    }
}
