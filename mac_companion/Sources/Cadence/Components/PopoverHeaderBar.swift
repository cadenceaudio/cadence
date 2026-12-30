import SwiftUI

/// Popover header: brand, source chip, Sync, Studio, Pin, and an overflow menu for the rest.
struct PopoverHeaderBar: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var layoutConfig = AppLayoutConfig.shared
    @ObservedObject private var floatingSettings = FloatingPlayerSettings.shared

    var body: some View {
        HStack(spacing: 8) {
            CadenceBrandIconView(
                size: 20,
                solidColor: state.currentTheme.isMonochrome ? .primary : state.currentTheme.actionTint
            )
            Text("Continuum")
                .font(.cadenceHeadline)
                .fontWeight(.bold)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)

            sourceChip
            HostModeStatusPill(state: state, compact: true)

            Spacer(minLength: 4)

            syncButton
            studioButton
            overflowMenu
            pinButton
        }
        .padding(.horizontal, 16)
        .padding(.vertical, 10)
    }

    // MARK: - Source chip

    @ViewBuilder
    private var sourceChip: some View {
        // Active Source & Dynamic Music Provider Switcher Pill
        let activeKinds = state.activeServers
        let mainKind = state.mainServer
        let availableSourceCount = activeKinds.count
        let hasMultipleProfiles = state.enablePlex && !state.homeUsers.isEmpty
        let showDropdownMenu = availableSourceCount > 1 || hasMultipleProfiles

        let sourceIcon: String = {
            switch mainKind {
            case .navidrome: return "antenna.radiowaves.left.and.right"
            case .jellyfin: return ServerKind.jellyfin.icon
            case .plex: return "person.crop.circle.fill"
            }
        }()
        let sourceTint: Color = {
            switch mainKind {
            case .navidrome: return .blue
            case .jellyfin: return ServerKind.jellyfin.brandColor
            case .plex: return state.currentTheme.actionTint
            }
        }()
        let sourceText: String = {
            if mainKind == .plex {
                return state.currentUserName.isEmpty ? "Plex Media Server" : state.currentUserName
            }
            return mainKind.displayName
        }()

        if showDropdownMenu {
            Menu {
                if availableSourceCount > 1 {
                    Section(header: Text("Active Music Source")) {
                        ForEach(activeKinds) { kind in
                            Button(action: {
                                if state.librarySource != kind.rawValue {
                                    state.setLibrarySource(kind.rawValue)
                                }
                            }) {
                                HStack(spacing: 4) {
                                    if mainKind == kind { Image(systemName: "checkmark") }
                                    Label(kind == .plex ? "Plex Media Server (\(state.currentUserName))" : kind.displayName,
                                          systemImage: kind == .plex ? "server.rack" : kind.icon)
                                }
                            }
                        }
                    }
                }

                if state.enablePlex && !state.homeUsers.isEmpty {
                    if availableSourceCount > 1 {
                        Divider()
                    }
                    Section(header: Text("Plex Home Profile")) {
                        ForEach(state.homeUsers) { u in
                            Button(action: {
                                if state.librarySource != "plex" {
                                    state.setLibrarySource("plex")
                                }
                                if u.protected && u.id != state.currentUserUuid {
                                    AdvancedToolsWindowController.shared.show(state: state, initialSection: .sources)
                                } else {
                                    state.switchUser(uuid: u.id)
                                }
                            }) {
                                HStack(spacing: 4) {
                                    if state.librarySource == "plex" && (u.id == state.currentUserUuid || u.title == state.currentUserName) {
                                        Image(systemName: "checkmark")
                                    }
                                    Text("\(u.title)\(u.admin ? " (Admin)" : "")")
                                    if u.protected {
                                        Image(systemName: "lock.fill")
                                            .font(.cadenceSystem(size: 8))
                                            .foregroundColor(.cadenceSecondaryText)
                                    }
                                }
                            }
                        }
                    }
                }

                Divider()
                Button("Manage Sources & Profiles in Settings...") {
                    AdvancedToolsWindowController.shared.show(state: state, initialSection: .sources)
                }
            } label: {
                HStack(spacing: 4) {
                    Image(systemName: sourceIcon)
                        .font(.system(size: 10))
                        .foregroundColor(sourceTint)
                    Text(sourceText)
                        .font(.system(size: 10, weight: .semibold))
                        .foregroundColor(.primary)
                        .lineLimit(1)
                    Image(systemName: "chevron.down")
                        .font(.system(size: 7.5))
                        .foregroundColor(.cadenceSecondaryText)
                }
                .padding(.horizontal, 6)
                .padding(.vertical, 3)
                .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface))
            }
            .menuStyle(.borderlessButton)
            .menuIndicator(.hidden)
            .help("Active source: \(sourceText) (Click to switch source or profile)")
        } else {
            Button(action: {
                AdvancedToolsWindowController.shared.show(state: state, initialSection: .sources)
            }) {
                HStack(spacing: 4) {
                    Image(systemName: sourceIcon)
                        .font(.system(size: 10))
                        .foregroundColor(sourceTint)
                    Text(sourceText)
                        .font(.system(size: 10, weight: .semibold))
                        .foregroundColor(.primary)
                        .lineLimit(1)
                }
                .padding(.horizontal, 6)
                .padding(.vertical, 3)
                .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface))
            }
            .buttonStyle(.plain)
            .help("Active source: \(sourceText) (Click to configure sources)")
        }
    }

    // MARK: - Controls

    private var syncButton: some View {
        Button(action: { state.syncPlexLibrary() }) {
            HStack(spacing: 4) {
                if state.isSyncing {
                    ProgressView().controlSize(.mini)
                } else {
                    Image(systemName: "arrow.triangle.2.circlepath")
                        .font(.system(size: 10, weight: .bold))
                }
                Text("Sync")
                    .font(.system(size: 11, weight: .semibold))
                    .lineLimit(1)
            }
            .fixedSize(horizontal: true, vertical: false)
            .padding(.horizontal, 7)
            .padding(.vertical, 3)
            .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.actionTint.opacity(0.18)))
            .foregroundColor(state.currentTheme.actionTint)
        }
        .buttonStyle(.plain)
        .disabled(state.isSyncing)
    }

    private var studioButton: some View {
        Button(action: { AdvancedToolsWindowController.shared.show(state: state) }) {
            HStack(spacing: 4) {
                Image(systemName: "slider.horizontal.3")
                    .font(.system(size: 10, weight: .semibold))
                Text("Studio")
                    .font(.system(size: 11, weight: .semibold))
                    .lineLimit(1)
            }
            .fixedSize(horizontal: true, vertical: false)
            .padding(.horizontal, 7)
            .padding(.vertical, 3)
            .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.cardSurface))
            .overlay(
                RoundedRectangle(cornerRadius: 6)
                    .strokeBorder(state.currentTheme.cardBorder(isSelected: false), lineWidth: 0.75)
            )
            .foregroundColor(.primary)
        }
        .buttonStyle(.plain)
        .help("Continuum Studio & Tools Workstation — AI DJ, Continuous, Workouts & Setup (⌘,)")
    }

    private var pinButton: some View {
        Button(action: { withAnimation { state.isPinned.toggle() } }) {
            Image(systemName: state.isPinned ? "pin.fill" : "pin")
                .font(.system(size: 11))
                .foregroundColor(state.isPinned ? state.currentTheme.actionTint : .secondary)
        }
        .buttonStyle(.plain)
        .help(state.isPinned ? "Pinned: Window stays open when clicking outside" : "Unpinned: Closes automatically on outside click")
    }

    // MARK: - Overflow menu

    private var overflowMenu: some View {
        Menu {
            Section(header: Text("Menu Bar Mode")) {
                Picker("Menu Bar Mode", selection: Binding(
                    get: { layoutConfig.displayMode },
                    set: { layoutConfig.setDisplayMode($0) }
                )) {
                    ForEach(PopoverDisplayMode.allCases) { mode in
                        Text("\(mode.displayName) Mode").tag(mode)
                    }
                }
                .pickerStyle(.inline)
                .labelsHidden()
            }

            Menu {
                Picker("Mode", selection: $floatingSettings.mode) {
                    ForEach(FloatingPlayerMode.allCases) { mode in
                        Text(mode.displayName).tag(mode)
                    }
                }
                .pickerStyle(.inline)
                .labelsHidden()

                if floatingSettings.mode == .alwaysFloating {
                    Divider()
                    Toggle("Auto-Shrink to Art & Title", isOn: $floatingSettings.autoShrink)
                    Toggle("Visual Nudge for Unrated Track", isOn: $floatingSettings.unratedVisualNudge)
                    Toggle("Auto-Hide When Idle", isOn: $floatingSettings.autoHideWhenIdle)
                    Menu("Snap to Corner") {
                        ForEach(FloatingPlayerCorner.allCases) { corner in
                            Button(action: { FloatingNowPlayingWindowController.shared.snapToCorner(corner) }) {
                                Label(corner.displayName, systemImage: corner.iconName)
                            }
                        }
                    }
                }
            } label: {
                Label("Mini Player & Nudge", systemImage: floatingSettings.mode.iconName)
            }

            Divider()

            Menu {
                ForEach(AppTextScale.allCases) { scale in
                    Button(action: {
                        withAnimation(.easeInOut(duration: 0.15)) { state.setTextScale(scale) }
                    }) {
                        Label(scale.displayName, systemImage: state.textScale == scale ? "checkmark" : scale.iconName)
                    }
                }
            } label: {
                Label("Text Size", systemImage: "textformat.size")
            }

            Menu {
                ForEach(state.availableThemes) { theme in
                    Button(action: { state.currentTheme = theme }) {
                        Label("\(theme.displayName) — \(theme.subtitle)",
                              systemImage: state.currentTheme.id == theme.id ? "checkmark" : theme.iconName)
                    }
                }
                Divider()
                Button("Custom Theme Studio...") {
                    AdvancedToolsWindowController.shared.show(state: state, initialSection: .themeStudio)
                }
            } label: {
                Label("Theme", systemImage: "paintpalette")
            }

            Divider()

            Button(action: { LayoutCustomizeWindowController.shared.show() }) {
                Label("Customize Cards & Layout...", systemImage: "rectangle.3.group")
            }
            Button(action: {
                AdvancedToolsWindowController.shared.show(state: state, initialSection: .help)
            }) {
                Label("Help & Setup Guide...", systemImage: "questionmark.circle")
            }
        } label: {
            Image(systemName: "ellipsis.circle")
                .font(.system(size: 12))
                .foregroundColor(.cadenceSecondaryText)
        }
        .menuStyle(.borderlessButton)
        .menuIndicator(.hidden)
        .fixedSize()
        .help("Text Size, Theme, Layout, Help")
    }
}
