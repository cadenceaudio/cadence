import AppKit
import Foundation

/// Active operational alert surfaced on Cadence's menu bar icon and right-click menu.
public struct CadenceMenuBarAlert: Identifiable, Equatable {
    public let id: String
    public let rank: Int // 2 = critical (red), 1 = warning (amber)
    public let title: String
    public let detail: String
    public let action: String

    public init(id: String, rank: Int, title: String, detail: String, action: String) {
        self.id = id
        self.rank = rank
        self.title = title
        self.detail = detail
        self.action = action
    }
}

/// Renders Cadence's menu bar icon with Equilibrium-style protected status indicators
/// and evaluates active operational alerts from app state.
public enum CadenceStatusItemHelper {
    public static let criticalRed = NSColor(calibratedRed: 0.95, green: 0.30, blue: 0.25, alpha: 1.0)
    public static let warningAmber = NSColor(calibratedRed: 0.98, green: 0.72, blue: 0.15, alpha: 1.0)
    public static let readyGreen = NSColor(calibratedRed: 0.20, green: 0.83, blue: 0.38, alpha: 1.0)

    /// Evaluates live app and alert state into active menu bar alerts sorted highest severity first.
    public static func activeAlerts(
        state: AppStateManager,
        webAlerts: WebAlertsService = .shared,
        now: Date = Date()
    ) -> [CadenceMenuBarAlert] {
        var alerts: [CadenceMenuBarAlert] = []

        // 0. Critical: Client Mode paired with a Remote Host that is currently unreachable
        let roleStore = CadenceHostRoleStore.shared
        var remoteHostOffline = false
        if roleStore.isClientMode, case .offline(let reason) = roleStore.connectionStatus {
            remoteHostOffline = true
            let hostLabel = roleStore.profile?.hostName ?? "Continuum Host"
            alerts.append(CadenceMenuBarAlert(
                id: "remote_host_offline",
                rank: 2,
                title: "Remote Host Unreachable (\(hostLabel))",
                detail: "\(reason). Check LAN/Tailscale or click to open Host & Remote Access.",
                action: "open_remote_web"
            ))
        }

        // 1. Critical: main music server configured but unreachable after initial status load
        if !remoteHostOffline, state.capabilities != nil {
            let mainOffline: Bool
            switch state.mainServer {
            case .plex:
                mainOffline = state.isPlexConfigured && !state.isPlexActive
            case .navidrome:
                mainOffline = state.isNavidromeConfigured && !state.isNavidromeActive
            case .jellyfin:
                mainOffline = state.isJellyfinConfigured && !state.isJellyfinActive
            }
            if mainOffline {
                let serverName = state.mainServer.displayName
                alerts.append(CadenceMenuBarAlert(
                    id: "server_offline",
                    rank: 2,
                    title: "\(serverName) Offline",
                    detail: "Cannot reach \(serverName). Click to open Music Sources & Sync.",
                    action: "open_sources"
                ))
            }
        }

        // 2. Critical: AI provider billing issue (HTTP 402)
        if state.aiUsage.providerScorecards.contains(where: { $0.billingIssue }) {
            alerts.append(CadenceMenuBarAlert(
                id: "ai_billing",
                rank: 2,
                title: "AI Provider Billing Issue (HTTP 402)",
                detail: "An AI provider returned Payment Required. Click to inspect AI Curators & Models.",
                action: "open_ai_curators"
            ))
        }

        // 3. Warning: Flow curated offline and queued for push
        if state.dailyPulsePendingOfflinePush {
            alerts.append(CadenceMenuBarAlert(
                id: "daily_pulse_queued",
                rank: 1,
                title: "Flow Queued Offline",
                detail: "Curated while offline — will push when connection is restored.",
                action: "open_daily_pulse"
            ))
        }

        // 4. Warning: Bidirectional ratings sync conflicts detected
        let conflictCount = max(state.ratingsSyncDetails.lastCounts.conflicts, state.ratingsSyncDetails.lastConflicts.count)
        if state.ratingsSyncStatus.syncEnabled &&
            (state.ratingsSyncStatus.status == "conflicts" || conflictCount > 0) {
            let countLabel = conflictCount > 0 ? " (\(conflictCount))" : ""
            alerts.append(CadenceMenuBarAlert(
                id: "ratings_conflicts",
                rank: 1,
                title: "Ratings Sync Conflicts\(countLabel) — Resolve",
                detail: "Plex and Navidrome have different ratings for the same track. Click to open Routing & Sync Rules and choose Keep Plex or Keep Nav.",
                action: "open_ratings_sync"
            ))
        }

        // 5. Warning: Scrobble service currently stale (and not muted)
        if !webAlerts.muted.contains("scrobble_stale") {
            let staleProviders = webAlerts.scrobbleHealth.values
                .filter { $0.stale }
                .sorted { $0.label < $1.label }
            if !staleProviders.isEmpty {
                let names = staleProviders.map { $0.label }.joined(separator: " & ")
                let detailText = staleProviders
                    .map { entry in
                        let reason = entry.reason.isEmpty ? "behind recent Plex plays" : entry.reason
                        return "\(entry.label): \(reason)"
                    }
                    .joined(separator: " · ")
                alerts.append(CadenceMenuBarAlert(
                    id: "scrobble_stale",
                    rank: 1,
                    title: "\(names) Stopped Updating",
                    detail: detailText,
                    action: "open_graphs"
                ))
            }
        }

        // 6. Transient status bar warning/error when no structural alert is active
        if alerts.isEmpty {
            let lowerMsg = state.statusMessage.lowercased()
            let staleRemoteUnreachable = roleStore.isClientMode
                && roleStore.connectionStatus.isConnected
                && (lowerMsg.contains("remote cadence host unreachable") || lowerMsg.contains("internet connection appears to be offline"))
            if state.statusKind == .error && !staleRemoteUnreachable {
                alerts.append(CadenceMenuBarAlert(
                    id: "status_error",
                    rank: 2,
                    title: state.statusMessage,
                    detail: "Recent operation reported an error.",
                    action: "open_diagnostics"
                ))
            } else if state.statusKind == .warning {
                alerts.append(CadenceMenuBarAlert(
                    id: "status_warning",
                    rank: 1,
                    title: state.statusMessage,
                    detail: "Recent operation reported a warning.",
                    action: "open_popover"
                ))
            }
        }

        return alerts.sorted { $0.rank > $1.rank }
    }

    public static func statusToolTip(state: AppStateManager) -> String {
        let alerts = activeAlerts(state: state)
        if let top = alerts.first {
            return "Continuum — \(top.title)"
        }
        let roleStore = CadenceHostRoleStore.shared
        if roleStore.isClientMode {
            let hostLabel = roleStore.profile?.hostName ?? "Remote Host"
            return "Continuum — Remote: \(hostLabel) (\(roleStore.connectionStatus.statusLabel))"
        }
        if roleStore.isHostMode {
            return WebRemoteService.shared.isRunning
                ? "Continuum — Host Mode Active"
                : "Continuum — Host Mode (Server Stopped)"
        }
        if let pending = state.pendingPlaylist {
            let name = pending.title.isEmpty ? "Staged Mix" : pending.title
            return "Continuum — Staged Mix Ready: \(name)"
        }
        return "Continuum"
    }

    public static func healthyRoleMenuSummary() -> (title: String, toolTip: String)? {
        let roleStore = CadenceHostRoleStore.shared
        if roleStore.isClientMode {
            let hostLabel = roleStore.profile?.hostName ?? "Remote Host"
            let baseURL = roleStore.profile?.baseURL ?? hostLabel
            switch roleStore.connectionStatus {
            case .connected:
                return ("🟢 Remote: \(hostLabel) (\(roleStore.connectionStatus.statusLabel))",
                        "Connected over HTTPS to \(baseURL)")
            case .reconnecting, .idle:
                return ("🟠 Connecting to \(hostLabel)…",
                        "Establishing HTTPS connection to \(baseURL)")
            case .offline:
                return nil
            }
        }
        if roleStore.isHostMode {
            return WebRemoteService.shared.isRunning
                ? ("🟢 Host Mode Active", "Serving 24/7 scheduler, Web UI, and Mac Companions.")
                : ("🟠 Host Mode (Web Server Stopped)", "Open Settings › Remote Web Access to start server.")
        }
        return nil
    }

    public static func statusItemSnapshot(state: AppStateManager) -> (alertRank: Int, hasPending: Bool, signature: String, toolTip: String) {
        let alerts = activeAlerts(state: state)
        let alertRank = alerts.map { $0.rank }.max() ?? 0
        let hasPending = state.pendingPlaylist != nil
        let isBusy = state.isGenerating || state.isGeneratingDailyPulse
        let hasProvider = state.plexConfigured || state.navidromeConfigured
        let roleStore = CadenceHostRoleStore.shared
        let sig = "\(alertRank)|\(hasPending)|\(isBusy)|\(hasProvider)|\(state.appAppearanceMode.rawValue)|\(roleStore.role.rawValue)|\(roleStore.connectionStatus.statusLabel)|\(state.statusKind.rawValue)|\(state.statusMessage)"
        let tip = statusToolTip(state: state)
        return (alertRank, hasPending, sig, tip)
    }

    /// Menu bar icon. `alertRank` (1 warning, 2 critical) outranks the green "staged mix ready" state;
    /// amber, red, and green are protected status colors matching Equilibrium.
    public static func makeStatusItemIcon(hasNotification: Bool, alertRank: Int = 0) -> NSImage {
        let tint: NSColor?
        switch alertRank {
        case 2...: tint = criticalRed
        case 1: tint = warningAmber
        default: tint = hasNotification ? readyGreen : nil
        }

        let size = NSSize(width: 18, height: 18)
        let icon = NSImage(size: size, flipped: false) { _ in
            guard let ctx = NSGraphicsContext.current?.cgContext else { return false }
            ctx.saveGState()

            let strokeColor = tint ?? NSColor.black
            if tint != nil {
                // Match Equilibrium's 16x16 emblem inset so the top-right badge dot clears the emblem cleanly.
                ctx.scaleBy(x: 16.0 / 18.0, y: 16.0 / 18.0)
            }

            drawCadenceEmblem(color: strokeColor)
            ctx.restoreGState()

            if let badgeColor = tint {
                let dotRect = NSRect(x: 12.0, y: 12.0, width: 5.5, height: 5.5)
                let dotPath = NSBezierPath(ovalIn: dotRect)
                badgeColor.setFill()
                dotPath.fill()

                // Crisp outline for contrast against any menu bar wallpaper
                NSColor.black.withAlphaComponent(0.45).setStroke()
                dotPath.lineWidth = 0.75
                dotPath.stroke()
            }

            return true
        }

        icon.isTemplate = (tint == nil)
        return icon
    }

    private static func drawCadenceEmblem(color: NSColor) {
        let center = CGPoint(x: 8.2, y: 9.0)

        // 1. Bold 'C' Lettermark
        let cPath = NSBezierPath()
        cPath.appendArc(
            withCenter: center,
            radius: 6.2,
            startAngle: 48.0,
            endAngle: 312.0,
            clockwise: false
        )
        cPath.lineWidth = 2.15
        cPath.lineCapStyle = .round
        color.setStroke()
        cPath.stroke()

        // 2. Acoustic Pulse Waveform (Inside the 'C')
        let wavePath = NSBezierPath()
        wavePath.move(to: NSPoint(x: 3.1, y: 9.0))
        wavePath.line(to: NSPoint(x: 4.6, y: 9.0))
        wavePath.line(to: NSPoint(x: 5.4, y: 10.1))  // Gentle initial bump
        wavePath.line(to: NSPoint(x: 6.4, y: 7.4))   // First trough
        wavePath.line(to: NSPoint(x: 7.6, y: 12.1))  // Main tall peak (clears C inner radius)
        wavePath.line(to: NSPoint(x: 8.8, y: 5.9))   // Main deep trough
        wavePath.line(to: NSPoint(x: 10.0, y: 10.5)) // Secondary peak
        wavePath.line(to: NSPoint(x: 10.9, y: 8.3))  // Small settle dip
        wavePath.line(to: NSPoint(x: 11.6, y: 9.0))  // Return to baseline
        wavePath.line(to: NSPoint(x: 13.0, y: 9.0))  // Meets inner acoustic arc

        wavePath.lineWidth = 1.25
        wavePath.lineCapStyle = .round
        wavePath.lineJoinStyle = .round
        color.setStroke()
        wavePath.stroke()

        // 3. Concentric Acoustic Arcs (Right side ' )) ')
        let innerArc = NSBezierPath()
        innerArc.appendArc(
            withCenter: center,
            radius: 4.85,
            startAngle: -32.0,
            endAngle: 32.0,
            clockwise: false
        )
        innerArc.lineWidth = 1.35
        innerArc.lineCapStyle = .round
        color.setStroke()
        innerArc.stroke()

        let outerArc = NSBezierPath()
        outerArc.appendArc(
            withCenter: center,
            radius: 7.25,
            startAngle: -35.0,
            endAngle: 35.0,
            clockwise: false
        )
        outerArc.lineWidth = 1.35
        outerArc.lineCapStyle = .round
        color.setStroke()
        outerArc.stroke()
    }
}
