import SwiftUI
import AppKit

/// Unified translucent card container used throughout Continuum Studio & Setup Workstations.
public struct SettingsBubbleCard<Content: View, Actions: View>: View {
    @ObservedObject private var themeManager = ThemeManager.shared
    public let title: String
    public let subtitle: String
    public let icon: String
    public let accentColor: Color
    @ViewBuilder public let actions: Actions
    @ViewBuilder public let content: Content

    public init(
        title: String,
        subtitle: String,
        icon: String,
        accentColor: Color,
        @ViewBuilder actions: () -> Actions,
        @ViewBuilder content: () -> Content
    ) {
        self.title = title
        self.subtitle = subtitle
        self.icon = icon
        self.accentColor = accentColor
        self.actions = actions()
        self.content = content()
    }

    public var body: some View {
        let palette = themeManager.activePalette
        VStack(alignment: .leading, spacing: 12) {
            HStack(alignment: .center, spacing: 10) {
                ZStack {
                    RoundedRectangle(cornerRadius: 7, style: .continuous)
                        .fill(accentColor.opacity(0.15))
                        .frame(width: 28, height: 28)
                    Image(systemName: icon)
                        .font(.cadenceSystem(size: 13, weight: .semibold))
                        .foregroundColor(accentColor)
                }

                VStack(alignment: .leading, spacing: 2) {
                    Text(title)
                        .font(.cadenceSystem(size: 13.5, weight: .bold))
                        .foregroundColor(.primary)
                    Text(subtitle)
                        .font(.cadenceSystem(size: 11))
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Spacer()

                actions
            }

            Divider()
                .opacity(0.45)

            content
        }
        .padding(16)
        .themeCard(theme: palette)
    }
}

public extension SettingsBubbleCard where Actions == EmptyView {
    init(
        title: String,
        subtitle: String,
        icon: String,
        accentColor: Color,
        @ViewBuilder content: () -> Content
    ) {
        self.init(
            title: title,
            subtitle: subtitle,
            icon: icon,
            accentColor: accentColor,
            actions: { EmptyView() },
            content: content
        )
    }
}
