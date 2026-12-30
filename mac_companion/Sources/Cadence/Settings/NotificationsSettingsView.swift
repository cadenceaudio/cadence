import SwiftUI
import UserNotifications

/// Notifications Settings pane for Cadence (permission status, sound, and per-event triggers).
struct NotificationsSettingsView: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var notifications = NotificationService.shared
    @ObservedObject private var webAlerts = WebAlertsService.shared
    @ObservedObject private var webRemote = WebRemoteService.shared

    private let labelWidth: CGFloat = 148

    private var statusBadge: (label: String, color: Color) {
        if !notifications.isBundledApp {
            return ("App Bundle Required", .orange)
        }
        switch notifications.authorizationStatus {
        case .authorized, .provisional, .ephemeral:
            return ("Allowed", .green)
        case .denied:
            return ("Blocked in System Settings", .red)
        case .notDetermined:
            return ("Permission Needed", .orange)
        @unknown default:
            return ("Unknown", .secondary)
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: 16) {
                header
                permissionCard
                preferencesCard
                FloatingPlayerSettingsCard(state: state)
            }
            .padding(20)
        }
        .onAppear { notifications.refreshAuthorizationStatus() }
    }

    private var header: some View {
        VStack(alignment: .leading, spacing: 3) {
            Text("Notifications").font(.title3).fontWeight(.bold)
            Text("Control macOS Notification Center alerts for pushed playlists, Flow shifts, Fit syncs, and remote access.")
                .font(.caption)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private var permissionCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            HStack {
                Text("macOS Notification Center:")
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                Spacer()
                HStack(spacing: 6) {
                    Circle().fill(statusBadge.color).frame(width: 7, height: 7)
                    Text(statusBadge.label)
                        .font(.caption.weight(.semibold))
                        .foregroundColor(statusBadge.color)
                        .lineLimit(1)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 3)
                .background(Capsule().fill(statusBadge.color.opacity(0.14)))
                .fixedSize()
            }

            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                GridRow {
                    rowLabel("Permission:")
                    HStack(spacing: 10) {
                        if notifications.authorizationStatus == .notDetermined && notifications.isBundledApp {
                            Button("Allow Notifications") { notifications.requestAuthorization() }
                                .buttonStyle(.borderedProminent)
                                .tint(state.currentTheme.actionTint)
                                .controlSize(.small)
                        } else {
                            Button("Open System Settings…") { notifications.openSystemNotificationSettings() }
                                .buttonStyle(.bordered)
                                .controlSize(.small)
                        }
                        Button("Send Test Notification") { notifications.sendTestNotification() }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                            .disabled(!notifications.isBundledApp)
                    }
                }
                if let feedback = notifications.lastTestFeedback {
                    GridRow {
                        Color.clear.frame(width: labelWidth, height: 0)
                        helpText(feedback)
                    }
                }
                if notifications.authorizationStatus == .denied {
                    GridRow {
                        Color.clear.frame(width: labelWidth, height: 0)
                        Text("Enable Banners or Alerts for Continuum in macOS System Settings › Notifications.")
                            .font(.caption2)
                            .foregroundColor(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                } else if notifications.authorizationStatus == .authorized && (notifications.alertStyle == .none || notifications.alertSetting != .enabled) {
                    GridRow {
                        Color.clear.frame(width: labelWidth, height: 0)
                        Text("Desktop banners are currently blocked in System Settings (Alert Style is None).")
                            .font(.caption2)
                            .foregroundColor(.orange)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                } else if notifications.authorizationStatus == .authorized {
                    GridRow {
                        Color.clear.frame(width: labelWidth, height: 0)
                        helpText("If banners appear only in Notification Center over Jump Desktop / Screen Sharing, enable \"Allow notifications when mirroring or sharing the display\" in System Settings › Notifications.")
                    }
                }
            }
        }
        .padding(14)
        .themeCard(theme: state.currentTheme)
    }

    private var preferencesCard: some View {
        VStack(alignment: .leading, spacing: 12) {
            Text("Delivery & Event Triggers:")
                .font(.cadenceSystem(size: 10, weight: .bold))
                .foregroundColor(.cadenceSecondaryText)

            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                settingRow("Notifications:", help: "Master switch for all macOS Notification Center banners from Continuum (saved immediately).") {
                    Toggle("Enable macOS Notifications", isOn: $notifications.notificationsEnabled)
                        .font(.caption.weight(.semibold))
                }
                settingRow("Sound:", help: "Play the default macOS notification sound when banners arrive.") {
                    Toggle("Play notification sound", isOn: $notifications.notificationSoundsEnabled)
                        .font(.caption)
                        .disabled(!notifications.notificationsEnabled)
                }
                settingRow("Playlist Pushes:", help: "Notify when a playlist is pushed to \(state.enabledServersSummary).") {
                    Toggle("Notify when playlist is pushed", isOn: $notifications.notifyPlaylistPushed)
                        .font(.caption)
                }
                settingRow("Flow:", help: "Notify when a scheduled Flow shift is pushed or staged offline.") {
                    Toggle("Notify for Flow shifts", isOn: $notifications.notifyDailyPulse)
                        .font(.caption)
                }
                settingRow("Fit:", help: "Notify when Hevy workout playlists are auto-synced or curated.") {
                    Toggle("Notify when Hevy playlists curate", isOn: $notifications.notifyHevyCuration)
                        .font(.caption)
                }
                settingRow("Remote Web:", help: "Notify on device pairing, sign-in bursts, blocked networks, or remote job failures.") {
                    Toggle("Notify for Remote Web alerts", isOn: $notifications.notifyWebAlerts)
                        .font(.caption)
                }
            }
            .disabled(!notifications.notificationsEnabled)
            .opacity(notifications.notificationsEnabled ? 1.0 : 0.55)

            if webRemote.enabled && notifications.notificationsEnabled && notifications.notifyWebAlerts {
                Divider()
                DisclosureGroup("Remote Web Alert Events") {
                    VStack(alignment: .leading, spacing: 6) {
                        ForEach(webAlerts.kinds, id: \.key) { kind in
                            Toggle(kind.label, isOn: Binding(
                                get: { !webAlerts.muted.contains(kind.key) },
                                set: { webAlerts.setMuted(kind.key, !$0) }
                            ))
                            .font(.caption)
                        }
                    }
                    .padding(.top, 6)
                }
                .font(.caption)
            }
        }
        .padding(14)
        .themeCard(theme: state.currentTheme)
    }

    private func rowLabel(_ title: String) -> some View {
        Text(title)
            .font(.caption)
            .lineLimit(1)
            .frame(width: labelWidth, alignment: .leading)
    }

    private func helpText(_ text: String) -> some View {
        Text(text)
            .font(.caption2)
            .foregroundColor(.cadenceSecondaryText)
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    @ViewBuilder
    private func settingRow<Control: View>(_ title: String, help: String, @ViewBuilder control: () -> Control) -> some View {
        GridRow {
            rowLabel(title)
            control().gridColumnAlignment(.leading)
        }
        GridRow {
            Color.clear.frame(width: labelWidth, height: 0)
            helpText(help)
        }
    }
}
