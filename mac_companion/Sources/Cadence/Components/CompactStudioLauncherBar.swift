import SwiftUI

/// Single-row quick launcher strip in Compact mode to jump directly into primary Studio window tabs.
struct CompactStudioLauncherBar: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var layoutConfig = AppLayoutConfig.shared

    var body: some View {
        HStack(spacing: 6) {
            tabPill(title: "AI DJ", icon: "wand.and.stars", tab: 0, help: "Open AI DJ & Shootout Studio")
            tabPill(title: "Picks", icon: "square.grid.2x2", tab: 6, help: "Open Picks & Personal Mixes")
            if state.isFitnessEnabled {
                tabPill(title: "Fit", icon: "dumbbell.fill", tab: 2, help: "Open Fit Workouts")
            }
            tabPill(title: "Playlists", icon: "music.note.list", tab: 4, help: "Open Playlists & Archive")
            tabPill(title: "Settings", icon: "gearshape", tab: 5, help: "Open Settings")

            Spacer(minLength: 2)

            Button(action: {
                withAnimation(.easeInOut(duration: 0.16)) {
                    layoutConfig.setDisplayMode(.full)
                }
            }) {
                HStack(spacing: 3) {
                    Image(systemName: "rectangle.expand.vertical")
                        .font(.cadenceSystem(size: 9))
                    Text("Full")
                        .font(.cadenceSystem(size: 9.5, weight: .semibold))
                        .lineLimit(1)
                }
                .foregroundColor(.cadenceSecondaryText)
                .padding(.horizontal, 7)
                .frame(minHeight: 24)
                .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface))
                .overlay(
                    RoundedRectangle(cornerRadius: 6)
                        .strokeBorder(state.currentTheme.cardBorder(isSelected: false), lineWidth: 0.75)
                )
            }
            .buttonStyle(.plain)
            .fixedSize(horizontal: true, vertical: false)
            .help("Switch to Full menu bar layout")
        }
        .padding(.horizontal, 12)
    }

    private func tabPill(title: String, icon: String, tab: Int, help: String) -> some View {
        Button(action: {
            AdvancedToolsWindowController.shared.show(state: state, initialTab: tab)
        }) {
            HStack(spacing: 4) {
                Image(systemName: icon)
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(state.currentTheme.actionTint)
                Text(title)
                    .font(.cadenceSystem(size: 9.5, weight: .semibold))
                    .foregroundColor(.primary)
                    .lineLimit(1)
            }
            .padding(.horizontal, 7)
            .frame(minHeight: 24)
            .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface))
            .overlay(
                RoundedRectangle(cornerRadius: 6)
                    .strokeBorder(state.currentTheme.cardBorder(isSelected: false), lineWidth: 0.75)
            )
        }
        .buttonStyle(.plain)
        .fixedSize(horizontal: true, vertical: false)
        .help(help)
    }
}
