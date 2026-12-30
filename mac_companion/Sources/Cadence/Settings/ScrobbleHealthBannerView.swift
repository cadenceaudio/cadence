import SwiftUI

/// Inline amber warning shown inside a scrobble provider card when live health detects stale or failing listens.
struct ScrobbleHealthBannerView: View {
    let health: WebAlertsService.ScrobbleProviderHealth
    let isRechecking: Bool
    let onRecheck: () -> Void
    var pauseLabel: String? = nil
    var onPause: (() -> Void)? = nil

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(alignment: .center, spacing: 8) {
                Image(systemName: "exclamationmark.triangle.fill")
                    .foregroundColor(.orange)
                    .font(.caption)

                Text("\(health.label) Stopped Updating")
                    .font(.caption.weight(.semibold))
                    .foregroundColor(.primary)
                    .lineLimit(1)
                    .help("\(health.label) Stopped Updating")

                Spacer()

                if let onPause {
                    Button(pauseLabel ?? "Pause \(health.label)", action: onPause)
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .frame(minHeight: 24)
                        .help("Pause \(health.label) integration")
                }

                Button(action: onRecheck) {
                    if isRechecking {
                        ProgressView().controlSize(.mini)
                    } else {
                        Text("Re-check")
                    }
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .frame(minHeight: 24)
                .disabled(isRechecking)
                .help("Re-check \(health.label) scrobble freshness now")
            }

            if !health.reason.isEmpty {
                Text(health.reason)
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }

            if !health.hint.isEmpty {
                Text(health.hint)
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .padding(10)
        .background(RoundedRectangle(cornerRadius: 8).fill(Color.orange.opacity(0.12)))
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(Color.orange.opacity(0.35), lineWidth: 1))
    }
}
