import SwiftUI

// MARK: - Studio Header Typography Menu (Equilibrium Style, No pt Badge in Header)
public struct StudioHeaderTypographyMenu: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var experienceStore = AppExperienceModeStore.shared
    var onOpenThemeStudio: (() -> Void)? = nil

    public init(state: AppStateManager, onOpenThemeStudio: (() -> Void)? = nil) {
        self.state = state
        self.onOpenThemeStudio = onOpenThemeStudio
    }

    public var body: some View {
        Menu {
            ForEach(AppTextScale.allCases) { scale in
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.15)) {
                        state.setTextScale(scale)
                    }
                }) {
                    HStack {
                        if state.textScale == scale {
                            Image(systemName: "checkmark")
                        }
                        Image(systemName: scale.iconName)
                        Text(scale.displayName)
                    }
                }
            }
            Divider()
            ForEach(AppInterfaceDensity.allCases) { density in
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.15)) {
                        state.setInterfaceDensity(density)
                    }
                }) {
                    HStack {
                        if state.interfaceDensity == density {
                            Image(systemName: "checkmark")
                        }
                        Image(systemName: density.iconName)
                        Text("Density: \(density.displayName)")
                    }
                }
            }
            Divider()
            ForEach(AppExperienceMode.allCases) { expMode in
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.15)) {
                        experienceStore.setMode(expMode)
                    }
                }) {
                    HStack {
                        if experienceStore.mode == expMode {
                            Image(systemName: "checkmark")
                        }
                        Image(systemName: expMode.iconName)
                        Text("Workspace: \(expMode.displayName)")
                    }
                }
            }
            Divider()
            Button(action: {
                onOpenThemeStudio?()
            }) {
                HStack {
                    Image(systemName: "textformat.size")
                    Text("Typography & Theme Studio...")
                }
            }
        } label: {
            Text("Aa")
                .font(.system(size: 11.5, weight: .bold, design: .rounded))
                .foregroundColor(state.currentTheme.isMonochrome ? .secondary : state.currentTheme.actionTint)
                .padding(.horizontal, 8)
                .frame(minWidth: 28, minHeight: 24)
                .background(state.currentTheme.cardSurface)
                .themePill(theme: state.currentTheme)
                .overlay(
                    state.currentTheme.shape(for: .control)
                        .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                )
        }
        .menuStyle(.borderlessButton)
        .menuIndicator(.hidden)
        .fixedSize()
        .help("Interface Text Scale: \(state.textScale.displayName) · Density: \(state.interfaceDensity.displayName) — Click to change")
    }
}

// MARK: - Compact Popover Typography Menu (Matches Equilibrium Popover Selector Style)
public struct PopoverTypographyMenu: View {
    @ObservedObject var state: AppStateManager

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        Menu {
            ForEach(AppTextScale.allCases) { scale in
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.15)) {
                        state.setTextScale(scale)
                    }
                }) {
                    HStack {
                        if state.textScale == scale {
                            Image(systemName: "checkmark")
                        }
                        Image(systemName: scale.iconName)
                        Text(scale.displayName)
                    }
                }
            }
        } label: {
            Image(systemName: "textformat.size")
                .font(.system(size: 11))
                .foregroundColor(state.currentTheme.isMonochrome ? .secondary : state.currentTheme.actionTint.opacity(0.92))
        }
        .menuStyle(.borderlessButton)
        .fixedSize()
        .help("Text Size: \(state.textScale.displayName) — Click to change")
    }
}
