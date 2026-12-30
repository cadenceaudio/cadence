import Foundation

/// Shared in-memory cache + launch pre-warmer for Picks and Personal Mixes.
/// Eliminates cold spinners when switching Studio tabs or toggling between Genre Picks and Personal Mixes.
public final class PicksCacheStore: ObservableObject {
    public static let shared = PicksCacheStore()

    // MARK: - Genre Picks
    @Published public var context: CadencePicksContext?
    @Published public var picks: [CadencePick] = []
    @Published public var allGenres: [CadenceAllGenreEntry] = []
    @Published public var pinned: Set<String> = []
    @Published public var hidden: Set<String> = []
    @Published public var nextContinuousGenre: String?
    @Published public var selectedGenre: String?
    @Published public var picksNote: String?
    @Published public var picksServerStatus: [String: [CadencePicksServerEntry]] = [:]
    @Published public var isLoadingPicks: Bool = false
    @Published public var autoPublishDaily: Bool = false
    @Published public var refreshPushedPicksMode: String = "off"
    @Published public var picksSettingsLoaded: Bool = false

    // MARK: - Personal Mixes
    @Published public var mixes: [PersonalMixItem] = []
    @Published public var selectedMixId: String?
    @Published public var mixNote: String?
    @Published public var mixServerStatus: [String: [PersonalMixServerEntry]] = [:]
    @Published public var autoFlags: [String: Bool] = [:]
    @Published public var refreshPushedMixesMode: String = "off"
    @Published public var mixSettingsLoaded: Bool = false
    @Published public var historySources: [String] = []
    @Published public var isLoadingMixes: Bool = false
    @Published public var dailyMixOffset: Int = 0

    public private(set) var picksLoadedAt: Date?
    public private(set) var mixesLoadedAt: Date?
    private var hasPrewarmed = false
    private let cacheTTL: TimeInterval = 30 * 60

    private init() {}

    private func isFresh(_ loadedAt: Date?) -> Bool {
        guard let loadedAt else { return false }
        let cal = Calendar.current
        return cal.isDateInToday(loadedAt) && Date().timeIntervalSince(loadedAt) < cacheTTL
    }

    public func prewarmIfNeeded(repoPath: String) {
        guard !hasPrewarmed, !repoPath.isEmpty else { return }
        hasPrewarmed = true
        loadAutoSettings(repoPath: repoPath, qos: .utility)
        loadPicks(repoPath: repoPath, force: false, refresh: false, qos: .utility)
        loadMixes(repoPath: repoPath, force: false, qos: .utility)
    }

    public func loadPicks(repoPath: String, force: Bool = false, refresh: Bool = false, qos: DispatchQoS.QoSClass = .userInitiated) {
        guard !repoPath.isEmpty else { return }
        if !force && !refresh && !picks.isEmpty && isFresh(picksLoadedAt) {
            if picksServerStatus.isEmpty { loadPicksStatus(repoPath: repoPath) }
            if !picksSettingsLoaded { loadAutoSettings(repoPath: repoPath) }
            return
        }
        if isLoadingPicks && !refresh { return }
        isLoadingPicks = true
        var args = ["cli_actions.py", "--genre-picks"]
        if refresh { args.append("--picks-refresh") }
        DispatchQueue.global(qos: qos).async {
            let res = AppStateManager.runPythonSync(repoPath: repoPath, arguments: args)
            DispatchQueue.main.async {
                self.isLoadingPicks = false
                guard res.exitCode == 0,
                      let decoded = try? JSONDecoder().decode(CadencePicksResponse.self, from: res.data),
                      decoded.success else { return }
                self.picks = decoded.picks
                self.context = decoded.context
                self.allGenres = decoded.allGenres ?? []
                self.pinned = Set(decoded.pinned ?? [])
                self.hidden = Set(decoded.hidden ?? [])
                self.nextContinuousGenre = decoded.nextContinuousGenre
                self.picksNote = decoded.note
                self.picksLoadedAt = Date()
                if self.selectedGenre == nil || !self.picks.contains(where: { $0.genre == self.selectedGenre }) {
                    self.selectedGenre = self.picks.first?.genre
                }
            }
        }
        loadPicksStatus(repoPath: repoPath, qos: qos)
        if !picksSettingsLoaded { loadAutoSettings(repoPath: repoPath, qos: qos) }
    }

    public func loadPicksStatus(repoPath: String, qos: DispatchQoS.QoSClass = .userInitiated) {
        guard !repoPath.isEmpty else { return }
        DispatchQueue.global(qos: qos).async {
            let res = AppStateManager.runPythonSync(repoPath: repoPath, arguments: ["cli_actions.py", "--picks-status"])
            DispatchQueue.main.async {
                guard res.exitCode == 0,
                      let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any],
                      root["success"] as? Bool == true,
                      let serversRaw = root["servers"] as? [String: [[String: Any]]] else { return }
                var next: [String: [CadencePicksServerEntry]] = [:]
                for (server, rows) in serversRaw {
                    guard let rowData = try? JSONSerialization.data(withJSONObject: rows) else { continue }
                    next[server] = (try? JSONDecoder().decode([CadencePicksServerEntry].self, from: rowData)) ?? []
                }
                self.picksServerStatus = next
            }
        }
    }

    public func loadAutoSettings(repoPath: String, qos: DispatchQoS.QoSClass = .userInitiated) {
        guard !repoPath.isEmpty else { return }
        DispatchQueue.global(qos: qos).async {
            let res = AppStateManager.runPythonSync(repoPath: repoPath, arguments: ["cli_actions.py", "--app-settings-get"])
            guard res.exitCode == 0,
                  let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any],
                  let settings = root["settings"] as? [String: Any] else { return }
            DispatchQueue.main.async {
                self.autoPublishDaily = settings.boolValue(forKey: "ENABLE_PICKS_AUTOPUBLISH", default: false)
                self.refreshPushedPicksMode = (settings["PICKS_REFRESH_PUSHED"] as? String) ?? "off"
                self.picksSettingsLoaded = true
                self.refreshPushedMixesMode = (settings["PERSONAL_MIX_REFRESH_PUSHED"] as? String) ?? self.refreshPushedMixesMode
            }
        }
    }

    public func loadMixes(repoPath: String, force: Bool = false, qos: DispatchQoS.QoSClass = .userInitiated) {
        guard !repoPath.isEmpty else { return }
        if !force && !mixes.isEmpty && isFresh(mixesLoadedAt) {
            if mixServerStatus.isEmpty { loadMixStatus(repoPath: repoPath, qos: qos) }
            return
        }
        if isLoadingMixes && !force { return }
        isLoadingMixes = true
        let offset = dailyMixOffset
        DispatchQueue.global(qos: qos).async {
            let res = AppStateManager.runPythonSync(
                repoPath: repoPath,
                arguments: ["cli_actions.py", "--personal-mixes", "--personal-mix-offset=\(offset)"]
            )
            DispatchQueue.main.async {
                self.isLoadingMixes = false
                guard res.exitCode == 0,
                      let decoded = try? JSONDecoder().decode(PersonalMixesResponse.self, from: res.data),
                      decoded.success else { return }
                self.mixes = decoded.mixes
                self.mixNote = decoded.note
                self.historySources = decoded.historySources ?? []
                self.mixesLoadedAt = Date()
                if let s = decoded.settings {
                    self.autoFlags = [
                        "rediscover": s.autoRediscover,
                        "daily_mix": s.autoDailyMix,
                        "on_repeat": s.autoOnRepeat,
                        "fresh_arrivals": s.autoFreshArrivals,
                        "bass_beats": s.autoBassBeats ?? false,
                    ]
                    self.refreshPushedMixesMode = s.refreshPushed ?? "off"
                    self.mixSettingsLoaded = true
                }
                if self.selectedMixId == nil || !self.mixes.contains(where: { $0.id == self.selectedMixId }) {
                    self.selectedMixId = self.mixes.first?.id
                }
            }
        }
        loadMixStatus(repoPath: repoPath, qos: qos)
    }

    public func loadMixStatus(repoPath: String, qos: DispatchQoS.QoSClass = .userInitiated) {
        guard !repoPath.isEmpty else { return }
        DispatchQueue.global(qos: qos).async {
            let res = AppStateManager.runPythonSync(repoPath: repoPath, arguments: ["cli_actions.py", "--personal-mix-status"])
            DispatchQueue.main.async {
                guard res.exitCode == 0,
                      let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any],
                      root["success"] as? Bool == true,
                      let raw = root["servers"] as? [String: [[String: Any]]] else { return }
                var next: [String: [PersonalMixServerEntry]] = [:]
                for (sv, rows) in raw {
                    guard let rowData = try? JSONSerialization.data(withJSONObject: rows) else { continue }
                    next[sv] = (try? JSONDecoder().decode([PersonalMixServerEntry].self, from: rowData)) ?? []
                }
                self.mixServerStatus = next
            }
        }
    }
}
