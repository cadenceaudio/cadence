import Foundation

/// A VibePresetData item scored and annotated for Compact Mode Quick Vibes.
public struct RankedVibePreset: Identifiable, Hashable {
    public let preset: VibePresetData
    public let badge: String
    public let reasonTooltip: String
    public let fromHistory: Bool

    public var id: String { preset.id }
}

/// Ranks Quick Vibe presets from explicit generation usage and historical Flow/shootout logs.
public final class VibePresetHistoryStore: ObservableObject {
    public static let shared = VibePresetHistoryStore()

    private struct UsageRecord: Codable {
        var count: Int
        var lastUsedTs: Double
        var dayparts: [String: Int]
    }

    private static let usageDefaultsKey = "cadence_vibe_preset_usage_v1"

    @Published public private(set) var revision: Int = 0

    private let lock = NSLock()
    private var usageByPreset: [String: UsageRecord] = [:]
    private var seededCounts: [String: Int] = [:]
    private var seededDayparts: [String: [String: Int]] = [:]
    private var hasAttemptedSeed = false

    private init() {
        loadUsage()
    }

    public func recordUsage(presetId: String?, prompt: String = "", now: Date = Date()) {
        guard let resolvedId = resolvePresetId(presetId: presetId, prompt: prompt) else { return }
        let daypart = Self.daypartKey(for: now)
        let ts = now.timeIntervalSince1970

        lock.lock()
        var rec = usageByPreset[resolvedId] ?? UsageRecord(count: 0, lastUsedTs: 0, dayparts: [:])
        rec.count += 1
        rec.lastUsedTs = max(rec.lastUsedTs, ts)
        rec.dayparts[daypart, default: 0] += 1
        usageByPreset[resolvedId] = rec
        let snapshot = usageByPreset
        lock.unlock()

        if let data = try? JSONEncoder().encode(snapshot) {
            UserDefaults.standard.set(data, forKey: Self.usageDefaultsKey)
        }
        DispatchQueue.main.async { [weak self] in
            self?.revision += 1
        }
    }

    /// Re-seeds historical counts after switching between Standalone and Remote Client modes.
    public func reseed() {
        lock.lock()
        hasAttemptedSeed = false
        seededCounts = [:]
        seededDayparts = [:]
        lock.unlock()
        seedFromHistoryIfNeeded()
    }

    /// Reads historical Flow / shootout logs off the main actor once to inform cold-start ranking.
    public func seedFromHistoryIfNeeded() {
        lock.lock()
        let already = hasAttemptedSeed
        if !already { hasAttemptedSeed = true }
        lock.unlock()
        guard !already else { return }

        DispatchQueue.global(qos: .utility).async { [weak self] in
            guard let self = self else { return }
            let isRemote = CadenceHostRoleStore.shared.isClientMode
            let stateDir = FileManager.default.homeDirectoryForCurrentUser
                .appendingPathComponent("Library/Application Support/Cadence/state", isDirectory: true)

            var counts: [String: Int] = [:]
            var dayparts: [String: [String: Int]] = [:]

            let pulseRows: [[String: Any]]?
            if isRemote {
                let res = AppStateManager.runPythonSync(repoPath: RepoLocator.shared.repoPath, arguments: ["cli_actions.py", "--daily-pulse-history"])
                let obj = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]
                pulseRows = obj?["daily_pulse_history"] as? [[String: Any]]
            } else {
                let pulseURL = stateDir.appendingPathComponent("daily_pulse_history.json")
                pulseRows = (try? Data(contentsOf: pulseURL)).flatMap { try? JSONSerialization.jsonObject(with: $0) as? [[String: Any]] }
            }

            if let rows = pulseRows {
                for row in rows {
                    let arch = row["archetype"] as? String ?? ""
                    guard let pid = self.resolvePresetId(presetId: nil, prompt: arch) else { continue }
                    counts[pid, default: 0] += 1
                    let title = (row["title"] as? String ?? "").lowercased()
                    let ts = row["timestamp"] as? Double ?? 0
                    let dp: String
                    if title.contains("morning") { dp = "morning" }
                    else if title.contains("afternoon") { dp = "afternoon" }
                    else if title.contains("evening") { dp = "evening" }
                    else if ts > 0 { dp = Self.daypartKey(for: Date(timeIntervalSince1970: ts)) }
                    else { dp = "afternoon" }
                    dayparts[pid, default: [:]][dp, default: 0] += 1
                }
            }

            let shootoutRows: [[String: Any]]?
            if isRemote {
                let res = AppStateManager.runPythonSync(repoPath: RepoLocator.shared.repoPath, arguments: ["cli_actions.py", "--shootout-history"])
                let obj = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]
                shootoutRows = (obj?["entries"] as? [[String: Any]]) ?? (obj?["history"] as? [[String: Any]])
            } else {
                let shootoutURL = stateDir.appendingPathComponent("shootout_history.json")
                if let data = try? Data(contentsOf: shootoutURL),
                   let obj = try? JSONSerialization.jsonObject(with: data) {
                    shootoutRows = (obj as? [[String: Any]])
                        ?? ((obj as? [String: Any])?["entries"] as? [[String: Any]])
                } else {
                    shootoutRows = nil
                }
            }

            if let rows = shootoutRows {
                for row in rows {
                    let candidate = (row["preset"] as? String)
                        ?? (row["archetype"] as? String)
                        ?? (row["prompt"] as? String)
                        ?? ""
                    guard let pid = self.resolvePresetId(presetId: row["preset"] as? String, prompt: candidate) else { continue }
                    counts[pid, default: 0] += 1
                    if let ts = row["timestamp"] as? Double, ts > 0 {
                        let dp = Self.daypartKey(for: Date(timeIntervalSince1970: ts))
                        dayparts[pid, default: [:]][dp, default: 0] += 1
                    }
                }
            }

            self.lock.lock()
            self.seededCounts = counts
            self.seededDayparts = dayparts
            self.lock.unlock()

            DispatchQueue.main.async { [weak self] in
                self?.revision += 1
            }
        }
    }

    public func recommendedPresets(
        limit: Int = 4,
        now: Date = Date(),
        readinessSummary: String = ""
    ) -> (presets: [RankedVibePreset], hasHistory: Bool) {
        let daypart = Self.daypartKey(for: now)
        let nowTs = now.timeIntervalSince1970
        let readinessLower = readinessSummary.lowercased()

        lock.lock()
        let usage = usageByPreset
        let seeded = seededCounts
        let sDayparts = seededDayparts
        lock.unlock()

        let hasHistory = !usage.isEmpty || !seeded.isEmpty

        let scored: [(preset: VibePresetData, score: Double, badge: String, reason: String, fromHist: Bool)] = VibePresetData.allPresets.enumerated().map { idx, preset in
            var score = Double(VibePresetData.allPresets.count - idx) * 0.01
            let rec = usage[preset.id]
            let seededCount = seeded[preset.id, default: 0]
            let manualCount = rec?.count ?? 0

            if let rec = rec {
                score += Double(rec.count) * 3.0
                let age = nowTs - rec.lastUsedTs
                if age >= 0 && age <= 7 * 86_400 { score += 2.5 }
                else if age > 7 * 86_400 && age <= 30 * 86_400 { score += 1.2 }
                if rec.dayparts[daypart, default: 0] > 0 { score += 1.5 }
            }
            if seededCount > 0 {
                score += min(Double(seededCount), 6.0) * 0.6
                if sDayparts[preset.id]?[daypart, default: 0] ?? 0 > 0 { score += 0.5 }
            }

            let contextBonus = Self.contextualBoost(for: preset.id, daypart: daypart, readinessLower: readinessLower)
            score += contextBonus.score

            let badge: String
            let reason: String
            if manualCount > 1 {
                badge = "Used \(manualCount)×"
                reason = "Generated \(manualCount) times"
            } else if manualCount == 1 {
                badge = "Recent"
                reason = "Recently generated"
            } else if seededCount > 0 {
                badge = "Frequent"
                reason = "Appears \(seededCount)× in Flow history"
            } else if let contextLabel = contextBonus.label {
                badge = contextLabel
                reason = "Suggested for \(contextLabel.lowercased())"
            } else {
                badge = preset.category
                reason = preset.context
            }

            return (preset, score, badge, reason, manualCount > 0 || seededCount > 0)
        }
        .sorted { $0.score > $1.score }

        var chosen: [RankedVibePreset] = []
        var catCounts: [String: Int] = [:]
        for item in scored {
            if chosen.count >= limit { break }
            if catCounts[item.preset.category, default: 0] >= 2 { continue }
            catCounts[item.preset.category, default: 0] += 1
            chosen.append(RankedVibePreset(preset: item.preset, badge: item.badge, reasonTooltip: item.reason, fromHistory: item.fromHist))
        }
        if chosen.count < limit {
            let chosenIds = Set(chosen.map(\.id))
            for item in scored where !chosenIds.contains(item.preset.id) {
                if chosen.count >= limit { break }
                chosen.append(RankedVibePreset(preset: item.preset, badge: item.badge, reasonTooltip: item.reason, fromHistory: item.fromHist))
            }
        }
        return (chosen, hasHistory)
    }

    private func loadUsage() {
        guard let data = UserDefaults.standard.data(forKey: Self.usageDefaultsKey),
              let decoded = try? JSONDecoder().decode([String: UsageRecord].self, from: data) else {
            return
        }
        lock.lock()
        usageByPreset = decoded
        lock.unlock()
    }

    private func resolvePresetId(presetId: String?, prompt: String) -> String? {
        if let pid = presetId?.trimmingCharacters(in: .whitespacesAndNewlines).lowercased(),
           VibePresetData.allPresets.contains(where: { $0.id == pid }) {
            return pid
        }
        let normPrompt = Self.normalized(prompt)
        guard !normPrompt.isEmpty else { return nil }
        for preset in VibePresetData.allPresets {
            if normPrompt == Self.normalized(preset.id) || normPrompt.contains(Self.normalized(preset.name)) {
                return preset.id
            }
        }
        return nil
    }

    private static func normalized(_ text: String) -> String {
        text.lowercased().filter { $0.isLetter || $0.isNumber }
    }

    private static func daypartKey(for date: Date) -> String {
        let hour = Calendar.current.component(.hour, from: date)
        switch hour {
        case 5..<12: return "morning"
        case 12..<17: return "afternoon"
        default: return "evening"
        }
    }

    private static func contextualBoost(for presetId: String, daypart: String, readinessLower: String) -> (score: Double, label: String?) {
        var score = 0.0
        var label: String? = nil

        if readinessLower.contains("recovery") || readinessLower.contains("low") {
            if presetId == "low_tide_recovery" || presetId == "quiet_sanctuary" {
                score += 1.4
                label = "Recovery"
            }
        } else if readinessLower.contains("peak") || readinessLower.contains("high") {
            if presetId == "kinetic_ignition" || presetId == "cadence_tempo" || presetId == "steady_stride" {
                score += 1.4
                label = "High Energy"
            }
        }

        switch daypart {
        case "morning":
            if ["morning_momentum", "kinetic_ignition", "analog_warmth"].contains(presetId) {
                score += 0.9
                if label == nil { label = "Morning" }
            }
        case "afternoon":
            if ["flow_state_focus", "daylight_groove", "golden_hour", "deep_synthesis"].contains(presetId) {
                score += 0.9
                if label == nil { label = "Afternoon" }
            }
        default:
            if ["neon_drift", "late_night_chill", "dream_drift", "analog_warmth", "ambient_horizon"].contains(presetId) {
                score += 0.9
                if label == nil { label = "Evening" }
            }
        }
        return (score, label)
    }
}
