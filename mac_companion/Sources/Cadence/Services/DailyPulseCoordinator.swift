import SwiftUI
import Foundation
import Network
import AppKit

public final class DailyPulseCoordinator: ObservableObject {
    @Published public var isGeneratingDailyPulse: Bool = false
    @Published public var dailyPulseEnabled: Bool = true
    @Published public var dailyPulseDuration: Int = 60
    @Published public var dailyPulseTime: String = "07:00"
    @Published public var dailyPulseModel: String = "default"
    @Published public var dailyPulseCurationMode: CurationMode = {
        if let envVal = StorageManager.shared.getEnvValue(for: "DAILY_PULSE_CURATION_MODE"),
           let mode = CurationMode(rawValue: envVal.lowercased()) {
            return mode
        }
        if let saved = UserDefaults.standard.string(forKey: "CadenceDailyPulseCurationMode"),
           let mode = CurationMode(rawValue: saved) {
            return mode
        }
        return .balanced
    }()
    @Published public var dailyPulseCompletedToday: Bool = false
    @Published public var dailyPulsePendingOfflinePush: Bool = false
    @Published public var dailyPulseHistory: [DailyPulseHistoryEntry] = []
    @Published public var mixRatingsSummary: MixRatingsSummary = .init()

    public let repoPath: String
    private var dailyPulseTimer: Timer? = nil
    private var networkMonitor: NWPathMonitor? = nil
    private var wasNetworkSatisfied: Bool = true

    private let stateLock = NSLock()
    private var isAutoChecking: Bool = false
    private var lastAutoCheckTrigger: Date = .distantPast
    /// When the busy flags (isAutoChecking / isGeneratingDailyPulse) were last raised; drives the stuck-flag watchdog.
    private var busySince: Date?
    /// A wedged worker must not block every future scheduled shift: after this long the flags are force-cleared.
    private static let busyWatchdogSeconds: TimeInterval = 30 * 60
    private var coalescingWorkItem: DispatchWorkItem?

    public var onStatusUpdate: ((String) -> Void)?
    public var onPulseGenerated: ((_ showPreview: Bool) -> Void)?
    public var onNeedRefreshStatus: (() -> Void)?
    public var onPushCompleted: ((_ title: String, _ destinations: [String], _ trackCount: Int, _ webUrl: String?) -> Void)?
    public var getLibrarySource: (() -> String)?
    public var getHasDualLLMCapability: (() -> Bool)?
    public var getShouldUseDualShootout: (() -> Bool)?
    public var getActiveAIProvider: (() -> String)?

    public init(repoPath: String = RepoLocator.shared.repoPath) {
        self.repoPath = repoPath
    }

    deinit {
        dailyPulseTimer?.invalidate()
        networkMonitor?.cancel()
    }

    public func startSchedulerAndMonitors() {
        // 1. Background 60-second schedule & catch-up timer
        dailyPulseTimer?.invalidate()
        dailyPulseTimer = Timer.scheduledTimer(withTimeInterval: 60.0, repeats: true) { [weak self] _ in
            self?.scheduleCoalescedAutoCheck(forceRetry: false, reason: "timer_60s")
            self?.checkAutoHevySync()
        }

        // 2. Wake-from-sleep observer
        NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.didWakeNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            self?.scheduleCoalescedAutoCheck(forceRetry: true, reason: "wake_notification")
            self?.checkAutoHevySync()
        }

        // 3. Network path monitor
        let monitor = NWPathMonitor()
        monitor.pathUpdateHandler = { [weak self] path in
            guard let self = self else { return }
            let isSatisfied = (path.status == .satisfied)
            if isSatisfied && !self.wasNetworkSatisfied {
                self.scheduleCoalescedAutoCheck(forceRetry: true, reason: "network_satisfied")
            }
            self.wasNetworkSatisfied = isSatisfied
        }
        monitor.start(queue: DispatchQueue.global(qos: .utility))
        self.networkMonitor = monitor

        // 4. Initial check shortly after launch
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.5) { [weak self] in
            self?.scheduleCoalescedAutoCheck(forceRetry: true, reason: "app_launch")
            self?.checkAutoHevySync()
        }
    }

    /// Coalesces rapid trigger bursts (e.g., wake + network + timer within milliseconds) into a single execution
    public func scheduleCoalescedAutoCheck(forceRetry: Bool = false, reason: String = "unspecified") {
        guard dailyPulseEnabled else { return }
        // In Client Mode (or Host Mode while the 24/7 host daemon is running), the Host owns periodic ticks.
        if CadenceHostRoleStore.shared.isClientMode { return }
        if CadenceHostRoleStore.shared.isHostMode && WebRemoteService.shared.isRunning { return }

        stateLock.lock()
        coalescingWorkItem?.cancel()
        let delay: TimeInterval = (reason == "wake_notification") ? 6.0 : (forceRetry ? 0.2 : 2.0)
        let workItem = DispatchWorkItem { [weak self] in
            self?.checkAutoDailyPulse(forceRetry: forceRetry)
        }
        coalescingWorkItem = workItem
        stateLock.unlock()

        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: workItem)
    }

    public func generateDailyPulse(stageOnly: Bool = false) {
        stateLock.lock()
        if isGeneratingDailyPulse || isAutoChecking {
            stateLock.unlock()
            return
        }
        isGeneratingDailyPulse = true
        busySince = Date()
        stateLock.unlock()

        self.isGeneratingDailyPulse = true
        let mode = self.dailyPulseCurationMode
        // Flow is single-model unless the user opts in (Flow settings), regardless of
        // the global "dual by default" toggle.
        let hasDual = (getHasDualLLMCapability?() ?? false) && UserDefaults.standard.bool(forKey: "CadenceDailyDualShootout")
        onStatusUpdate?("Curating today's Flow (\(mode.displayName) • \(dailyPulseDuration)m)...")

        let path = self.repoPath
        let duration = self.dailyPulseDuration
        let provider = getActiveAIProvider?() ?? "gemini"
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            defer {
                self.stateLock.lock()
                self.isGeneratingDailyPulse = false
                self.busySince = nil
                self.stateLock.unlock()
                DispatchQueue.main.async {
                    self.isGeneratingDailyPulse = false
                }
            }

            var args = [
                "cli_actions.py",
                "--daily-pulse",
                "--duration", "\(duration)",
                "--mode", mode.rawValue
            ]
            if hasDual {
                args.append("--dual-compare")
            } else {
                args.append(contentsOf: ["--provider", provider])
            }
            if stageOnly {
                args.append("--stage-only")
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]

            DispatchQueue.main.async {
                if json["success"] as? Bool == true {
                    let title = json["title"] as? String ?? "[Continuum] - Flow"
                    let count = json["track_count"] as? Int ?? 0
                    if let _ = json["comparison_summary"] as? String {
                        self.onStatusUpdate?("Staged \(title) with Dual A/B Shootout & Gemini analysis!")
                    } else {
                        self.onStatusUpdate?("Staged \(title) (\(count) tracks) ready for review")
                        if !stageOnly { self.promptSkipNextShift() }
                    }
                    self.onPulseGenerated?(true)
                } else {
                    let err = json["error"] as? String ?? (res.exitCode != 0 ? "Internal CLI Fault" : "Failed to curate Flow")
                    self.onStatusUpdate?(err)
                }
            }
        }
    }

    public func checkAutoDailyPulse(forceRetry: Bool = false) {
        guard dailyPulseEnabled else { return }
        if CadenceHostRoleStore.shared.isClientMode { return }
        if CadenceHostRoleStore.shared.isHostMode && WebRemoteService.shared.isRunning { return }

        let now = Date()
        stateLock.lock()
        if isGeneratingDailyPulse || isAutoChecking {
            let busyFor = busySince.map { now.timeIntervalSince($0) } ?? 0
            if busyFor > Self.busyWatchdogSeconds {
                let msg = "[Pulse] Busy flag stuck for \(Int(busyFor))s; clearing so scheduled shifts can run"
                DispatchQueue.main.async { LogManager.shared.log(msg, level: .warning, category: "PULSE") }
                isAutoChecking = false
                busySince = nil
            } else {
                if busyFor > 300 {
                    let msg = "[Pulse] Scheduled check skipped: previous run still busy (\(Int(busyFor))s)"
                    DispatchQueue.main.async { LogManager.shared.log(msg, level: .info, category: "PULSE") }
                }
                stateLock.unlock()
                return
            }
        }
        if !forceRetry && now.timeIntervalSince(lastAutoCheckTrigger) < 15.0 {
            stateLock.unlock()
            return
        }
        isAutoChecking = true
        lastAutoCheckTrigger = now
        busySince = now
        stateLock.unlock()

        let path = self.repoPath
        DispatchQueue.global(qos: .utility).async { [weak self] in
            guard let self = self else { return }
            defer {
                self.stateLock.lock()
                self.isAutoChecking = false
                self.busySince = nil
                self.stateLock.unlock()
            }

            var args = ["cli_actions.py", "--daily-pulse-check"]
            if forceRetry {
                args.append("--force-retry")
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any] else { return }
            let action = json.stringValue(forKey: "action", default: "none")

            if action == "generated_and_pushed" || action == "pushed_pending" || action == "pushed_pending_staged" || action == "queued_offline_push" {
                let title = json.stringValue(forKey: "title", default: "[Continuum] - Flow")
                DispatchQueue.main.async {
                    if action == "queued_offline_push" {
                        self.dailyPulsePendingOfflinePush = true
                        self.onStatusUpdate?("Auto-curated \(title) — waiting for network to push")
                        NotificationService.shared.notifyDailyPulseShift(title: title, detail: "Staged offline and waiting for network to push.")
                    } else {
                        self.dailyPulseCompletedToday = true
                        self.dailyPulsePendingOfflinePush = false
                        let rawDests = (json["destinations"] as? [String]) ?? []
                        let dests = rawDests.isEmpty ? ["Plex"] : rawDests
                        let dest = dests.joined(separator: " & ")
                        self.onStatusUpdate?("Auto-pushed \(title) to \(dest)!")

                        let trackCount = json.intValue(forKey: "track_count", default: 0)
                        let webUrl = json.stringValue(forKey: "web_url")
                        self.onPushCompleted?(title, dests, trackCount, webUrl.isEmpty ? nil : webUrl)
                    }
                    self.onPulseGenerated?(false)
                }
            } else if let st = json["status"] as? [String: Any] {
                let done = st.boolValue(forKey: "completed_today")
                let pendingOff = st.boolValue(forKey: "pending_offline_push")
                DispatchQueue.main.async {
                    assignIfChanged(&self.dailyPulseCompletedToday, done)
                    assignIfChanged(&self.dailyPulsePendingOfflinePush, pendingOff)
                }
            }
        }
    }

    public func setDailyPulseModel(_ model: String) {
        let clean = model.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !clean.isEmpty,
              clean != dailyPulseModel || StorageManager.shared.getEnvValue(for: "DAILY_PULSE_MODEL") != clean else {
            return
        }
        self.dailyPulseModel = clean
        StorageManager.shared.setEnvValue(key: "DAILY_PULSE_MODEL", value: clean)
        onStatusUpdate?("Flow auto-curator set to \(clean)")
    }

    public func setDailyPulseCurationMode(_ mode: CurationMode) {
        self.dailyPulseCurationMode = mode
        UserDefaults.standard.set(mode.rawValue, forKey: "CadenceDailyPulseCurationMode")
        StorageManager.shared.setEnvValue(key: "DAILY_PULSE_CURATION_MODE", value: mode.rawValue)
        onStatusUpdate?("Flow curation mode set to \(mode.displayName) (\(mode.shortSubtitle))")
    }

    public func setDailyPulseEnabled(_ enabled: Bool) {
        self.dailyPulseEnabled = enabled
        StorageManager.shared.setEnvValue(key: "ENABLE_DAILY_PULSE", value: enabled ? "true" : "false")
        if enabled {
            onStatusUpdate?("Flow auto-curate enabled (\(formatScheduleTimeDisplay(dailyPulseTime)))")
            checkAutoDailyPulse(forceRetry: true)
        } else {
            onStatusUpdate?("Flow auto-curate paused")
        }
    }

    public func setDailyPulseDuration(_ minutes: Int) {
        let clamped = max(15, min(480, (minutes / 15) * 15))
        self.dailyPulseDuration = clamped
        StorageManager.shared.setEnvValue(key: "DAILY_PULSE_DURATION", value: "\(clamped)")
        onStatusUpdate?("Flow target duration set to \(formatDurationLabel(clamped))")
    }

    public func setDailyPulseTime(_ timeStr: String) {
        self.dailyPulseTime = timeStr
        StorageManager.shared.setEnvValue(key: "DAILY_PULSE_TIME", value: timeStr)
        onStatusUpdate?("Flow scheduled for \(formatScheduleTimeDisplay(timeStr))")
        if dailyPulseEnabled {
            checkAutoDailyPulse(forceRetry: true)
        }
    }

    public func formatDurationLabel(_ minutes: Int) -> String {
        if minutes < 60 {
            return "\(minutes)m"
        }
        let h = minutes / 60
        let m = minutes % 60
        if m == 0 {
            return "\(h)h"
        }
        return "\(h)h \(m)m"
    }

    public func checkAutoHevySync() {
        if CadenceHostRoleStore.shared.isClientMode { return }
        if CadenceHostRoleStore.shared.isHostMode && WebRemoteService.shared.isRunning { return }
        let path = self.repoPath
        DispatchQueue.global(qos: .utility).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--auto-sync-hevy-playlists"], timeout: 120.0)
            guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any] else { return }
            let created = json.intValue(forKey: "created_count", default: 0)
            let updated = json.intValue(forKey: "updated_count", default: 0)
            if created > 0 || updated > 0 {
                DispatchQueue.main.async {
                    let total = created + updated
                    self.onStatusUpdate?("Auto-synced \(total) Hevy routine playlist(s) with Gemini!")
                    self.onNeedRefreshStatus?()
                    NotificationService.shared.notifyHevyCuration(title: "Continuum • Fit Synced", detail: "Auto-curated \(total) Hevy routine playlist(s).")
                }
            }
        }
    }

    public func formatScheduleTimeDisplay(_ time24: String) -> String {
        let parts = time24.split(separator: ":")
        guard let h = parts.first.flatMap({ Int($0) }) else { return time24 }
        let m = parts.count > 1 ? (Int(parts[1]) ?? 0) : 0
        let period = h >= 12 ? "PM" : "AM"
        let h12 = h == 0 ? 12 : (h > 12 ? h - 12 : h)
        return String(format: "%d:%02d %@", h12, m, period)
    }
}
