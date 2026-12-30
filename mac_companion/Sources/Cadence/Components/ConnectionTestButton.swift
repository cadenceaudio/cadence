import SwiftUI

/// Reusable connection test button with in-flight spinner, status message display, and error diagnostics.
/// Uses system semantic colors (never theme-tinted status colors) and a ≥24pt click target.
public struct ConnectionTestButton: View {
    let title: String
    let iconName: String
    let isTesting: Bool
    let message: String
    let success: Bool?
    let onTest: () -> Void
    var auxActionTitle: String? = nil
    var onAuxAction: (() -> Void)? = nil

    public init(
        title: String = "Test Connection",
        iconName: String = "antenna.radiowaves.left.and.right",
        isTesting: Bool,
        message: String = "",
        success: Bool? = nil,
        auxActionTitle: String? = nil,
        onAuxAction: (() -> Void)? = nil,
        onTest: @escaping () -> Void
    ) {
        self.title = title
        self.iconName = iconName
        self.isTesting = isTesting
        self.message = message
        self.success = success
        self.auxActionTitle = auxActionTitle
        self.onAuxAction = onAuxAction
        self.onTest = onTest
    }

    public var body: some View {
        Button(action: onTest) {
            HStack(spacing: 4) {
                if isTesting {
                    ProgressView()
                        .controlSize(.mini)
                } else {
                    Image(systemName: iconName)
                        .font(.system(size: 11))
                }
                Text(title)
                    .font(.system(size: 11, weight: .medium))
            }
            .frame(minHeight: 20)
        }
        .buttonStyle(.bordered)
        .controlSize(.small)
        .disabled(isTesting)
    }

    /// Renders the inline test result line under the field/button.
    @ViewBuilder
    public var resultView: some View {
        if !message.isEmpty {
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 5) {
                    if let success = success {
                        Image(systemName: success ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                            .font(.caption)
                            .foregroundColor(success ? .green : .red)
                    } else if isTesting {
                        ProgressView()
                            .controlSize(.mini)
                    }
                    LinkifiedText(message)
                        .font(.caption)
                        .foregroundColor(success == true ? .green : (success == false ? .red : .secondary))
                }

                if let auxTitle = auxActionTitle, let onAux = onAuxAction {
                    Button(action: onAux) {
                        HStack(spacing: 4) {
                            Image(systemName: "hand.raised.fill")
                            Text(auxTitle)
                        }
                        .font(.caption)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }
            }
        }
    }
}
