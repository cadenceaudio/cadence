import SwiftUI
import AppKit

/// Standard presentation styles for DestructiveActionButton
public enum DestructiveButtonStyle {
    case borderless
    case bordered
    case textOnly
    case iconOnly
}

/// A unified, safe destructive button component with an integrated confirmation alert.
/// Eradicates duplicated Alert/confirmationDialog boilerplate across Cadence studio tabs and dialogs.
public struct DestructiveActionButton: View {
    public let title: String
    public let icon: String?
    public let confirmationTitle: String
    public let confirmationMessage: String
    public let confirmButtonTitle: String
    public let style: DestructiveButtonStyle
    public let controlSize: ControlSize
    public let tintColor: Color
    public let isEnabled: Bool
    public let action: () -> Void

    @State private var showingConfirmation: Bool = false

    public init(
        title: String,
        icon: String? = "trash",
        iconName: String? = nil,
        confirmationTitle: String = "Are you sure?",
        confirmationMessage: String = "This action cannot be undone.",
        confirmButtonTitle: String = "Delete",
        style: DestructiveButtonStyle = .bordered,
        controlSize: ControlSize = .small,
        size: ControlSize? = nil,
        tintColor: Color = .red,
        isEnabled: Bool = true,
        action: @escaping () -> Void
    ) {
        self.title = title
        self.icon = iconName ?? icon
        self.confirmationTitle = confirmationTitle
        self.confirmationMessage = confirmationMessage
        self.confirmButtonTitle = confirmButtonTitle
        self.style = style
        self.controlSize = size ?? controlSize
        self.tintColor = tintColor
        self.isEnabled = isEnabled
        self.action = action
    }

    public var body: some View {
        Button(role: .destructive, action: {
            showingConfirmation = true
        }) {
            buttonLabel
        }
        .buttonStyle(resolvedButtonStyle)
        .controlSize(controlSize)
        .disabled(!isEnabled)
        .alert(confirmationTitle, isPresented: $showingConfirmation) {
            Button(confirmButtonTitle, role: .destructive) {
                action()
            }
            Button("Cancel", role: .cancel) {}
        } message: {
            Text(confirmationMessage)
        }
    }

    @ViewBuilder
    private var buttonLabel: some View {
        switch style {
        case .iconOnly:
            if let icon = icon {
                Image(systemName: icon)
                    .foregroundColor(tintColor)
            }
        case .textOnly:
            Text(title)
                .foregroundColor(tintColor)
        case .bordered, .borderless:
            HStack(spacing: 4) {
                if let icon = icon {
                    Image(systemName: icon)
                }
                Text(title)
            }
            .foregroundColor(tintColor)
        }
    }

    private var resolvedButtonStyle: some PrimitiveButtonStyle {
        switch style {
        case .bordered:
            return AnyPrimitiveButtonStyle(.bordered)
        case .borderless, .iconOnly, .textOnly:
            return AnyPrimitiveButtonStyle(.borderless)
        }
    }
}

/// Helper to erase button styles
private struct AnyPrimitiveButtonStyle: PrimitiveButtonStyle {
    private let _makeBody: (Configuration) -> AnyView

    init<S: PrimitiveButtonStyle>(_ style: S) {
        _makeBody = { configuration in
            AnyView(style.makeBody(configuration: configuration))
        }
    }

    func makeBody(configuration: Configuration) -> some View {
        _makeBody(configuration)
    }
}
