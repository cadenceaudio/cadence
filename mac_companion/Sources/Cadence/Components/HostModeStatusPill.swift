import SwiftUI

/// Compact pill badge displayed in the Popover & Studio headers when running in Host Mode or Remote Client Mode.
/// Uses protected status colors (green/orange/red) and opens Settings › Remote Access on click.
public struct HostModeStatusPill: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var roleStore = CadenceHostRoleStore.shared
    public var compact: Bool = false

    public init(state: AppStateManager, compact: Bool = false) {
        self.state = state
        self.compact = compact
    }

    public var body: some View {
        if roleStore.role != .standalone {
            Button(action: {
                AdvancedToolsWindowController.shared.show(state: state, initialTab: 5, initialSection: .remoteWeb)
            }) {
                HStack(spacing: 4) {
                    Circle()
                        .fill(dotColor)
                        .frame(width: 6, height: 6)
                    Image(systemName: roleStore.role == .host ? "server.rack" : "antenna.radiowaves.left.and.right")
                        .font(.cadenceSystem(size: compact ? 9 : 10, weight: .semibold))
                    Text(pillLabel)
                        .font(.cadenceSystem(size: compact ? 9.5 : 10.5, weight: .semibold))
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
                .padding(.horizontal, compact ? 6 : 8)
                .padding(.vertical, compact ? 2.5 : 3.5)
                .background(dotColor.opacity(0.14))
                .overlay(
                    Capsule().stroke(dotColor.opacity(0.35), lineWidth: 1)
                )
                .clipShape(Capsule())
                .foregroundColor(dotColor)
            }
            .buttonStyle(.plain)
            .help(tooltipText)
        }
    }

    private var dotColor: Color {
        if roleStore.role == .host {
            return WebRemoteService.shared.isRunning ? .green : .orange
        }
        switch roleStore.connectionStatus {
        case .connected: return .green
        case .reconnecting, .idle: return .orange
        case .offline: return .red
        }
    }

    private var pillLabel: String {
        if roleStore.role == .host {
            return compact ? "Host" : "Host Mode"
        }
        let name = roleStore.profile?.hostName ?? "Remote"
        if case .offline = roleStore.connectionStatus {
            return compact ? "Offline" : "Host Offline"
        }
        return compact ? name : "Remote: \(name)"
    }

    private var tooltipText: String {
        if roleStore.role == .host {
            return "Continuum Host Mode — serving 24/7 scheduler, Web UI, and native Mac Companions. Click to manage."
        }
        let host = roleStore.profile?.baseURL ?? ""
        return "Connected to remote Continuum Host (\(host)) — \(roleStore.connectionStatus.statusLabel). Click to manage."
    }
}
