import AppKit
import Foundation
import UserNotifications

/// Central macOS Notification Center coordinator and preference store for Cadence.
public final class NotificationService: NSObject, ObservableObject, UNUserNotificationCenterDelegate {
    public static let shared = NotificationService()

    @Published public private(set) var authorizationStatus: UNAuthorizationStatus = .notDetermined
    @Published public private(set) var alertSetting: UNNotificationSetting = .notSupported
    @Published public private(set) var alertStyle: UNAlertStyle = .none
    @Published public private(set) var isBundledApp: Bool = {
        Bundle.main.bundleIdentifier != nil && Bundle.main.bundlePath.hasSuffix(".app")
    }()
    @Published public var lastTestFeedback: String? = nil

    @Published public var notificationsEnabled: Bool = UserDefaults.standard.object(forKey: "cadence_notif_enabled") as? Bool ?? true {
        didSet { UserDefaults.standard.set(notificationsEnabled, forKey: "cadence_notif_enabled") }
    }
    @Published public var notificationSoundsEnabled: Bool = UserDefaults.standard.object(forKey: "cadence_notif_sounds_enabled") as? Bool ?? true {
        didSet { UserDefaults.standard.set(notificationSoundsEnabled, forKey: "cadence_notif_sounds_enabled") }
    }
    @Published public var notifyPlaylistPushed: Bool = UserDefaults.standard.object(forKey: "cadence_notif_playlist_pushed") as? Bool ?? true {
        didSet { UserDefaults.standard.set(notifyPlaylistPushed, forKey: "cadence_notif_playlist_pushed") }
    }
    @Published public var notifyDailyPulse: Bool = UserDefaults.standard.object(forKey: "cadence_notif_daily_pulse") as? Bool ?? true {
        didSet { UserDefaults.standard.set(notifyDailyPulse, forKey: "cadence_notif_daily_pulse") }
    }
    @Published public var notifyHevyCuration: Bool = UserDefaults.standard.object(forKey: "cadence_notif_hevy_curation") as? Bool ?? true {
        didSet { UserDefaults.standard.set(notifyHevyCuration, forKey: "cadence_notif_hevy_curation") }
    }
    @Published public var notifyWebAlerts: Bool = UserDefaults.standard.object(forKey: "cadence_notif_web_alerts") as? Bool ?? true {
        didSet { UserDefaults.standard.set(notifyWebAlerts, forKey: "cadence_notif_web_alerts") }
    }

    public var onOpenTarget: ((String) -> Void)?

    private var started = false
    private var activeObserver: NSObjectProtocol?

    private override init() {
        super.init()
    }

    public func start(onOpenTarget: ((String) -> Void)? = nil) {
        if let onOpenTarget { self.onOpenTarget = onOpenTarget }
        guard !started else { return }
        started = true
        guard isBundledApp else { return }

        let center = UNUserNotificationCenter.current()
        center.delegate = self
        if notificationsEnabled {
            center.requestAuthorization(options: [.alert, .sound]) { [weak self] _, _ in
                self?.refreshAuthorizationStatus()
            }
        } else {
            refreshAuthorizationStatus()
        }

        activeObserver = NotificationCenter.default.addObserver(
            forName: NSApplication.didBecomeActiveNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in
            self?.refreshAuthorizationStatus()
        }
    }

    public func refreshAuthorizationStatus() {
        guard isBundledApp else { return }
        UNUserNotificationCenter.current().getNotificationSettings { [weak self] settings in
            DispatchQueue.main.async {
                self?.authorizationStatus = settings.authorizationStatus
                self?.alertSetting = settings.alertSetting
                self?.alertStyle = settings.alertStyle
            }
        }
    }

    public func requestAuthorization() {
        guard isBundledApp else {
            lastTestFeedback = "Build Continuum.app to enable macOS Notification Center."
            return
        }
        UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound]) { [weak self] granted, error in
            DispatchQueue.main.async {
                if let error = error {
                    self?.lastTestFeedback = "Permission error: \(error.localizedDescription)"
                } else {
                    self?.lastTestFeedback = granted ? "macOS notifications allowed." : "Permission denied — open System Settings to allow."
                }
                self?.refreshAuthorizationStatus()
            }
        }
    }

    public func openSystemNotificationSettings() {
        let bundleId = Bundle.main.bundleIdentifier ?? "com.evilkittens.cadence"
        let specific = URL(string: "x-apple.systempreferences:com.apple.Notifications-Settings.extension?id=\(bundleId)")
        let fallback = URL(string: "x-apple.systempreferences:com.apple.Notifications-Settings.extension")
        if let url = specific, NSWorkspace.shared.open(url) { return }
        if let url = fallback { NSWorkspace.shared.open(url) }
    }

    public func sendTestNotification() {
        guard isBundledApp else {
            lastTestFeedback = "Notifications require running the signed Continuum.app bundle."
            return
        }
        UNUserNotificationCenter.current().getNotificationSettings { [weak self] settings in
            DispatchQueue.main.async {
                guard let self = self else { return }
                self.authorizationStatus = settings.authorizationStatus
                self.alertSetting = settings.alertSetting
                self.alertStyle = settings.alertStyle
                if settings.authorizationStatus == .denied {
                    self.lastTestFeedback = "Notifications are disabled for Continuum in macOS System Settings."
                    return
                }
                if settings.authorizationStatus == .notDetermined {
                    self.requestAuthorization()
                    return
                }
                self.postNotification(
                    identifier: "cadence-test-\(UUID().uuidString)",
                    title: "Continuum • Test Notification",
                    body: "macOS Notification Center alerts are active.",
                    threadId: "cadence.test",
                    userInfo: ["target": "notifications"]
                )
                if settings.alertStyle == .none || settings.alertSetting != .enabled {
                    self.lastTestFeedback = "Sent to Notification Center (macOS Desktop banners are off for this app)."
                } else {
                    self.lastTestFeedback = "Test notification sent."
                }
            }
        }
    }

    // MARK: - Event Triggers

    public func notifyPlaylistPushed(title: String, summary: String, trackCount: Int, isDailyPulse: Bool = false) {
        guard notificationsEnabled else { return }
        if isDailyPulse {
            guard notifyDailyPulse else { return }
            postNotification(
                identifier: "cadence-pulse-\(UUID().uuidString)",
                title: "Continuum • Flow Pushed",
                body: "\"\(title)\" sent to \(summary) (\(trackCount) tracks).",
                threadId: "cadence.daily-pulse",
                userInfo: ["target": "daily_pulse"]
            )
        } else {
            guard notifyPlaylistPushed else { return }
            postNotification(
                identifier: "cadence-push-\(UUID().uuidString)",
                title: "Continuum • Playlist Pushed",
                body: "\"\(title)\" successfully sent to \(summary) (\(trackCount) tracks).",
                threadId: "cadence.playlists",
                userInfo: ["target": "playlists"]
            )
        }
    }

    public func notifyDailyPulseShift(title: String, detail: String) {
        guard notificationsEnabled, notifyDailyPulse else { return }
        postNotification(
            identifier: "cadence-pulse-\(UUID().uuidString)",
            title: "Continuum • Flow Ready",
            body: "\(title) — \(detail)",
            threadId: "cadence.daily-pulse",
            userInfo: ["target": "daily_pulse"]
        )
    }

    public func notifyHevyCuration(title: String, detail: String) {
        guard notificationsEnabled, notifyHevyCuration else { return }
        postNotification(
            identifier: "cadence-fit-\(UUID().uuidString)",
            title: title,
            body: detail,
            threadId: "cadence.fit",
            userInfo: ["target": "cadence_fit"]
        )
    }

    public func postWebAlert(text: String) {
        guard notificationsEnabled, notifyWebAlerts else { return }
        postNotification(
            identifier: "cadence-web-\(UUID().uuidString)",
            title: "Continuum Remote",
            body: text,
            threadId: "cadence.web-alerts",
            userInfo: ["target": "remote_web"]
        )
    }

    // MARK: - Dispatch & Delegate

    private func postNotification(
        identifier: String,
        title: String,
        body: String,
        threadId: String,
        userInfo: [AnyHashable: Any]
    ) {
        guard isBundledApp else { return }
        let content = UNMutableNotificationContent()
        content.title = title
        content.body = body
        content.threadIdentifier = threadId
        content.userInfo = userInfo
        if notificationSoundsEnabled {
            content.sound = .default
        }
        let request = UNNotificationRequest(identifier: identifier, content: content, trigger: nil)
        UNUserNotificationCenter.current().add(request)
    }

    public func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        willPresent notification: UNNotification,
        withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void
    ) {
        guard notificationsEnabled else {
            completionHandler([])
            return
        }
        completionHandler(notificationSoundsEnabled ? [.banner, .list, .sound] : [.banner, .list])
    }

    public func userNotificationCenter(
        _ center: UNUserNotificationCenter,
        didReceive response: UNNotificationResponse,
        withCompletionHandler completionHandler: @escaping () -> Void
    ) {
        let target = response.notification.request.content.userInfo["target"] as? String
        DispatchQueue.main.async { [weak self] in
            if let target { self?.onOpenTarget?(target) }
            completionHandler()
        }
    }
}
