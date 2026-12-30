import Foundation

/// Host-side background LLM query snapshot (synced from `state/llm_activity.json` or `/api/companion/progress/llm`).
public struct HostLLMActivity: Equatable, Decodable {
    public let active: Bool
    public let kind: String
    public let label: String
    public let provider: String
    public let model: String
    public let stageIndex: Int
    public let stageTotal: Int
    public let stageTitle: String
    public let progressPct: Double
    public let message: String
    public let startedAt: Int
    public let updatedAt: Int

    enum CodingKeys: String, CodingKey {
        case active, kind, label, provider, model, message
        case stageIndex = "stage_index"
        case stageTotal = "stage_total"
        case stageTitle = "stage_title"
        case progressPct = "progress_pct"
        case startedAt = "started_at"
        case updatedAt = "updated_at"
    }

    public var targetTab: Int {
        switch kind {
        case "discovery": return 3
        case "benchmark": return 5
        default: return 0
        }
    }

    public var startedDate: Date {
        Date(timeIntervalSince1970: TimeInterval(max(1, startedAt)))
    }

    public func pillTitle(elapsed: String) -> String {
        let base = label.isEmpty ? "AI Query" : label
        let who = !model.isEmpty ? model : provider
        let head = who.isEmpty ? base : "\(base) (\(who))"
        var step = ""
        if stageTotal > 0 && stageIndex > 0 {
            step = "Step \(stageIndex)/\(stageTotal)"
            if !stageTitle.isEmpty { step += " · \(stageTitle)" }
        } else if !stageTitle.isEmpty {
            step = stageTitle
        }
        return step.isEmpty ? "\(head) · \(elapsed)" : "\(head) — \(step) · \(elapsed)"
    }

    public var tooltipText: String {
        var lines: [String] = []
        let who = !model.isEmpty ? model : provider
        lines.append(who.isEmpty ? label : "\(label) · \(who)")
        if stageTotal > 0 && stageIndex > 0 {
            lines.append("Step \(stageIndex)/\(stageTotal): \(stageTitle) (\(Int(progressPct.rounded()))%)")
        }
        if !message.isEmpty { lines.append(message) }
        lines.append("Click to open tab.")
        return lines.joined(separator: "\n")
    }
}

extension BackgroundJobCenter {
    /// Updates host LLM activity from `--status` and manages the 1.5s live poll timer while active.
    public func updateHostActivity(from rawDict: [String: Any]?) {
        guard let rawDict = rawDict,
              let data = try? JSONSerialization.data(withJSONObject: rawDict),
              let decoded = try? JSONDecoder().decode(HostLLMActivity.self, from: data),
              decoded.active else {
            DispatchQueue.main.async {
                self.activeHostActivity = nil
                self.stopHostActivityTimer()
            }
            return
        }
        DispatchQueue.main.async {
            self.activeHostActivity = decoded
            self.startHostActivityTimer()
        }
    }

    private func startHostActivityTimer() {
        guard hostActivityTimer == nil else { return }
        let timer = DispatchSource.makeTimerSource(queue: hostActivityQueue)
        timer.schedule(deadline: .now() + 1.5, repeating: 1.5)
        timer.setEventHandler { [weak self] in self?.pollHostActivityTick() }
        timer.resume()
        hostActivityTimer = timer
    }

    private func stopHostActivityTimer() {
        hostActivityTimer?.cancel()
        hostActivityTimer = nil
    }

    private func pollHostActivityTick() {
        let isRemote = CadenceHostRoleStore.shared.isClientMode
        let baseDir = StorageManager.shared.appSupportDir
        let rawData: Data?
        if isRemote {
            rawData = RemoteTransportClient.shared.fetchRemoteProgress(kind: "llm")
        } else {
            let url = baseDir.appendingPathComponent("state/llm_activity.json")
            rawData = try? Data(contentsOf: url)
        }
        let decoded = rawData.flatMap { try? JSONDecoder().decode(HostLLMActivity.self, from: $0) }
        let active = (decoded?.active == true) ? decoded : nil
        DispatchQueue.main.async {
            self.activeHostActivity = active
            if active == nil {
                self.stopHostActivityTimer()
            }
        }
    }
}
