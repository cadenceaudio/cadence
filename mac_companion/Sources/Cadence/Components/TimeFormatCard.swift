import SwiftUI

/// Settings card for the app-wide 12-hour / 24-hour clock preference (`ClockFormat`).
/// Retained for backward-compatibility; now integrated into `ThemeTypographyScaleCard`.
public struct TimeFormatCard: View {
    @ObservedObject var state: AppStateManager

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        EmptyView()
    }
}
