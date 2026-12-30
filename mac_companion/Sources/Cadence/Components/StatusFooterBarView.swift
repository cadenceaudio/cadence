import SwiftUI

public enum StatusKind: String, Codable {
    case idle
    case inProgress
    case success
    case warning
    case error

    public var accessibilityLabel: String {
        switch self {
        case .idle: return "Status: Idle"
        case .inProgress: return "Status: In Progress"
        case .success: return "Status: Success"
        case .warning: return "Status: Warning"
        case .error: return "Status: Error"
        }
    }
}

public struct StatusFooterBarView: View {
    @ObservedObject var state: AppStateManager

    public init(state: AppStateManager) {
        self.state = state
    }

    private var effectiveKind: StatusKind {
        if state.isSyncing || state.isGenerating || state.isGeneratingDailyPulse || state.isPushing {
            return .inProgress
        }
        return state.statusKind
    }

    public var body: some View {
        HStack(spacing: 6) {
            statusIcon
            statusText
            Spacer()

            Button("Open \(state.activeSourceDisplayName)") {
                state.openInBrowser()
            }
            .buttonStyle(.plain)
            .font(.cadenceSystem(size: 10))
            .foregroundColor(state.currentTheme.actionTint)
            .lineLimit(1)
            .fixedSize(horizontal: true, vertical: false)
            .help("Open \(state.activeSourceDisplayName) in default browser")

            Button(action: {
                AboutWindowController.shared.show()
            }) {
                Text(AppVersionInfo.displayString)
                    .font(.cadenceSystem(size: 9, weight: .semibold, design: .monospaced))
                    .padding(.horizontal, 5)
                    .padding(.vertical, 1.5)
                    .background(Color.primary.opacity(0.06))
                    .cornerRadius(4)
                    .foregroundColor(.cadenceSecondaryText)
            }
            .buttonStyle(.plain)
            .help("About Continuum (\(AppVersionInfo.fullDisplayString))")

            Button("Quit") {
                NSApplication.shared.terminate(nil)
            }
            .buttonStyle(.plain)
            .font(.cadenceSystem(size: 10))
            .foregroundColor(.cadenceSecondaryText)

            // Window Resize Pull Handle
            ResizeHandleView(state: state)
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 8)
        .background(state.currentTheme.canvasSurface)
    }

    @ViewBuilder
    private var statusIcon: some View {
        switch effectiveKind {
        case .inProgress:
            ProgressView()
                .controlSize(.mini)
                .accessibilityLabel("Operation in progress")
        case .error:
            Image(systemName: "exclamationmark.circle.fill")
                .font(.cadenceSystem(size: 9))
                .foregroundColor(.red)
                .accessibilityLabel("Status: Error")
        case .warning:
            Image(systemName: "exclamationmark.triangle.fill")
                .font(.cadenceSystem(size: 9))
                .foregroundColor(.orange)
                .accessibilityLabel("Status: Warning")
        case .success:
            Image(systemName: "checkmark.circle.fill")
                .font(.cadenceSystem(size: 9))
                .foregroundColor(.green)
                .accessibilityLabel("Status: Success")
        case .idle:
            let sourceReady = state.plexConfigured
            if !sourceReady {
                Circle()
                    .fill(Color.red)
                    .frame(width: 6, height: 6)
                    .accessibilityLabel("Status: \(state.activeSourceDisplayName) Offline or Not Configured")
                    .help("\(state.activeSourceDisplayName) is not configured.")
            } else if state.aiConfigured {
                Circle()
                    .fill(Color.green)
                    .frame(width: 6, height: 6)
                    .accessibilityLabel("Status: Ready with AI curator")
                    .help("Ready: library and AI curator connected.")
            } else {
                Circle()
                    .fill(Color.cyan)
                    .frame(width: 6, height: 6)
                    .accessibilityLabel("Status: Ready with offline curator")
                    .help("No AI key set: using the offline curator.")
            }
        }
    }

    @ViewBuilder
    private var statusText: some View {
        if state.isSyncing, let pct = state.telemetryService.syncProgressPct, pct > 0 {
            Text("\(state.statusMessage) (\(Int(pct))%)")
                .font(.cadenceSystem(size: 10, weight: .medium))
                .foregroundColor(state.currentTheme.actionTint)
                .lineLimit(1)
        } else {
            LinkifiedText(state.statusMessage)
                .font(.cadenceSystem(size: 10))
                .foregroundColor(effectiveKind == .error ? .red : .cadenceSecondaryText)
                .lineLimit(1)
        }
    }
}
