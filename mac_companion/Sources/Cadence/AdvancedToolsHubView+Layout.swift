import SwiftUI

extension AdvancedToolsHubView {
    @ViewBuilder
    var hubHeaderBar: some View {
        let spacing = StudioSpacing.resolve(density: state.interfaceDensity, textScale: state.textScale)
        HStack(alignment: .center, spacing: 8) {
            CadenceBrandIconView(size: 22, solidColor: .primary)
            Text("Continuum Studio")
                .font(.headline)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
            Text(AppVersionInfo.displayString)
                .font(.cadenceSystem(size: 9.5, weight: .bold, design: .monospaced))
                .padding(.horizontal, 6).padding(.vertical, 3)
                .background(state.currentTheme.insetFill).foregroundColor(.primary)
                .themePill(theme: state.currentTheme)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
            HostModeStatusPill(state: state)
            Spacer(minLength: 12)
            hubHeaderToolbarControls
        }
        .padding(.horizontal, spacing.outerPadding)
        .padding(.vertical, max(10, spacing.headerPadding))
        .background(
            ZStack {
                state.currentTheme.canvasSurface
                state.currentTheme.cardBackgroundOverlay.opacity(0.35)
            }
        )
    }

    @ViewBuilder
    private var hubHeaderToolbarControls: some View {
        HStack(alignment: .center, spacing: 8) {
            BenchmarkStatusHeaderPill(theme: state.currentTheme)
            RateTodayHeaderButton(state: state)
            pinWindowButton
            StudioHeaderTypographyMenu(state: state, onOpenThemeStudio: openCustomThemeEditor)
            SettingsSearchBar(state: state)
            themeSwitcherMenu
            Button("Done") { UnsavedSetupGuard.shared.confirmLeave { onDismiss() } }
                .keyboardShortcut(.cancelAction)
        }
    }

    private var pinWindowButton: some View {
        Button(action: {
            withAnimation {
                state.isPinned.toggle()
                AdvancedToolsWindowController.shared.updatePinState(state.isPinned)
            }
        }) {
            Image(systemName: state.isPinned ? "pin.fill" : "pin")
                .font(.cadenceSystem(size: 11, weight: state.isPinned ? .semibold : .regular))
                .rotationEffect(.degrees(state.isPinned ? 0 : 45))
                .frame(minWidth: 28, minHeight: 24)
                .background(
                    state.currentTheme.shape(for: .control).fill(
                        state.isPinned
                            ? (state.currentTheme.isMonochrome ? Color.primary.opacity(0.12) : state.currentTheme.actionTint.opacity(0.15))
                            : state.currentTheme.cardSurface
                    )
                )
                .overlay(
                    state.currentTheme.shape(for: .control).stroke(
                        state.isPinned
                            ? (state.currentTheme.isMonochrome ? Color.primary.opacity(0.3) : state.currentTheme.actionTint.opacity(0.35))
                            : state.currentTheme.cardBorder(isSelected: false),
                        lineWidth: 1
                    )
                )
                .foregroundColor(state.isPinned ? (state.currentTheme.isMonochrome ? .primary : state.currentTheme.actionTint) : .secondary)
                .contentShape(state.currentTheme.shape(for: .control))
        }
        .buttonStyle(.plain)
        .help(state.isPinned ? "Pinned: Window stays floating on top of all apps" : "Pin Window: Keep floating on top of other apps")
    }

    private var themeSwitcherMenu: some View {
        Menu {
            ForEach(state.availableThemes) { theme in
                Button(action: { state.currentTheme = theme }) {
                    HStack {
                        if state.currentTheme.id == theme.id { Image(systemName: "checkmark") }
                        Image(systemName: theme.iconName)
                        Text("\(theme.displayName) — \(theme.subtitle)")
                    }
                }
            }
            Divider()
            Button(action: openCustomThemeEditor) {
                HStack { Image(systemName: "paintpalette.fill"); Text("Custom Theme Studio...") }
            }
        } label: {
            Image(systemName: state.currentTheme.iconName)
                .font(.cadenceSystem(size: 11, weight: .medium))
                .foregroundColor(state.currentTheme.isMonochrome ? .secondary : state.currentTheme.actionTint)
                .frame(minWidth: 28, minHeight: 24)
                .background(state.currentTheme.cardSurface).themePill(theme: state.currentTheme)
                .overlay(state.currentTheme.shape(for: .control).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
        }
        .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
        .help("Theme: \(state.currentTheme.displayName) — \(state.currentTheme.subtitle)")
    }

    private func openCustomThemeEditor() {
        withAnimation {
            state.activeStudioTab = 5
            selectedSection = .themeStudio
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.08) {
            NotificationCenter.default.post(name: Notification.Name("CadenceOpenCustomThemeEditor"), object: nil)
        }
    }

    @ViewBuilder
    var studioNavigationBar: some View {
        StudioTabBarWithNowPlaying(state: state) {
            StudioThemedSegmentedBar(
                items: studioNavigationItems,
                selection: UnsavedSetupGuard.shared.guarded($state.activeStudioTab, protecting: 5),
                theme: state.currentTheme
            )
        }
        .frame(maxWidth: .infinity)
        .background(state.currentTheme.canvasSurface)
    }

    private var studioNavigationItems: [StudioThemedSegmentedBar.Item] {
        let isAdvanced = AppExperienceModeStore.shared.isAdvanced
        var items: [StudioThemedSegmentedBar.Item] = [
            .init(tag: 0, title: isAdvanced ? "AI DJ & Shootout" : "AI DJ"),
            .init(tag: 1, title: "Flow"),
        ]
        if state.isFitnessEnabled {
            items.append(.init(tag: 2, title: "Fit"))
        }
        items.append(contentsOf: [
            .init(tag: 6, title: "Picks"),
            .init(tag: 3, title: "Crate Digger"),
            .init(tag: 4, title: "Playlists & Archive"),
            .init(tag: 5, title: "Settings"),
        ])
        return items
    }

    @ViewBuilder
    var studioTabContent: some View {
        Group {
            switch state.activeStudioTab {
            case 0: AIDjShootoutLabTab(state: state)
            case 1: DailyPulseStudioTab(state: state)
            case 2:
                if state.isFitnessEnabled { HevyWorkoutsStudioTab(state: state) } else { AIDjShootoutLabTab(state: state) }
            case 3: CrateDiggerStudioTab(state: state)
            case 6: CadencePicksStudioTab(state: state)
            case 4: AIPlaylistsStudioTab(state: state)
            case 5: smartSetupSettingsView
            default: AIDjShootoutLabTab(state: state)
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .background(state.currentTheme.canvasSurface)
    }

    @ViewBuilder
    var smartSetupSettingsView: some View {
        HStack(spacing: 0) {
            smartSetupSidebar
            Divider()
            VStack(spacing: 0) {
                smartSetupUnsavedChangesBanner
                smartSetupDetailPane.frame(maxWidth: .infinity, maxHeight: .infinity)
            }
            .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity)
            .background(state.currentTheme.canvasSurface)
            .id("studio-tab-scale-\(state.textScale.rawValue)-\(state.textWeight.rawValue)-\(state.interfaceDensity.rawValue)")
        }
        .frame(minWidth: 0, maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .alert("Clear Scrobble Data?", isPresented: $showClearScrobblesAlert) {
            Button("Cancel", role: .cancel) { }
            Button("Clear All External Scrobbles", role: .destructive) { clearScrobbleData() }
        } message: {
            Text("This will purge all cached external scrobble telemetry and reset scrobble sync. Your local media server play counts will remain completely untouched.")
        }
    }

    @ViewBuilder
    private var smartSetupSidebar: some View {
        let isAdvanced = AppExperienceModeStore.shared.isAdvanced
        VStack(alignment: .leading, spacing: 6) {
            ScrollView {
                VStack(alignment: .leading, spacing: 14) {
                    sidebarTier("Sources & Curation", sections: [.sources, .aiCurators, .dailyPulse, .fitness])
                    sidebarTier("Automation & Appearance", sections: [.themeStudio, .notifications, .remoteWeb])
                    sidebarTier("System & Platform", sections: isAdvanced ? [.diagnostics, .security, .help] : [.security, .help])
                }
                .padding(.vertical, 4)
            }
            Spacer()
            Divider().padding(.vertical, 4)
            Button(action: {
                withAnimation(.easeInOut(duration: 0.15)) {
                    AppExperienceModeStore.shared.toggle()
                    if !AppExperienceModeStore.shared.isAdvanced && selectedSection == .diagnostics {
                        selectedSection = .sources
                    }
                }
            }) {
                HStack(spacing: 6) {
                    Image(systemName: isAdvanced ? "slider.horizontal.3" : "sparkles")
                    Text(isAdvanced ? "Advanced & Lab: On" : "Show Advanced & Lab")
                        .font(.cadenceSystem(size: 11, weight: .medium))
                        .lineLimit(1)
                    Spacer()
                }
                .padding(.vertical, 4)
                .padding(.horizontal, 4)
            }
            .buttonStyle(.bordered)
            .tint(isAdvanced ? state.currentTheme.actionTint : state.currentTheme.buttonBorderTint)
            .controlSize(.small)
            .help("Switch between Essentials and Advanced & Lab workspace modes")
            Button(action: { showOnboardingWizard = true }) {
                HStack {
                    Spacer(); Image(systemName: "wand.and.stars")
                    Text("Onboarding Wizard").font(.cadenceSystem(size: 11, weight: .medium)); Spacer()
                }
                .padding(.vertical, 4)
            }
            .buttonStyle(.bordered).tint(state.currentTheme.buttonBorderTint).controlSize(.small)
            .help("Launch the step-by-step onboarding wizard sheet")

            if let saveErr = saveErrorMessage, !saveErr.isEmpty {
                Text(saveErr)
                    .font(.caption2)
                    .foregroundColor(.red)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.bottom, 2)
            }
            Button(action: saveSettings) {
                HStack {
                    Spacer()
                    Image(systemName: isSavedFeedback ? "checkmark.circle.fill" : (hasUnsavedChanges ? "exclamationmark.circle.fill" : "checkmark.circle.fill"))
                    Text(isSavedFeedback ? "Settings Saved!" : (hasUnsavedChanges ? "Save Unsaved Changes" : "Save All Settings")).fontWeight(.semibold)
                    Spacer()
                }
                .padding(.vertical, 6)
            }
            .buttonStyle(.borderedProminent)
            .tint(isSavedFeedback ? Color.green : (hasUnsavedChanges ? Color.orange : state.currentTheme.actionTint))
            .help("Save all changes to credentials.env")
        }
        .padding(12)
        .frame(width: state.textScale.scaledSidebarWidth(base: 265, incrementPerStep: 18))
        .background(state.currentTheme.sidebarSurface)
        .animation(.easeInOut(duration: 0.16), value: state.textScale)
    }

    @ViewBuilder
    private func sidebarTier(_ title: String, sections: [StudioSection]) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            Text(title).themeSectionLabel().foregroundColor(.cadenceSecondaryText).padding(.horizontal, 10).padding(.top, 4)
            ForEach(sections) { sec in sidebarSectionButton(sec) }
        }
    }

    @ViewBuilder
    private var smartSetupDetailPane: some View {
        switch selectedSection {
        case .sources: musicSourcesSectionView
        case .aiCurators: aiCuratorsSectionView
        case .dailyPulse: dailyPulseAndGuardrailsSectionView
        case .fitness: fitnessAndBiometricsSectionView
        case .diagnostics: diagnosticsAndLogsView
        case .help: helpAndSetupGuideView
        case .security: SecuritySectionView(state: state)
        case .remoteWeb: RemoteWebAccessView(state: state)
        case .notifications: NotificationsSettingsView(state: state)
        case .themeStudio: CustomThemeStudioView(state: state)
        }
    }

    @ViewBuilder
    func sidebarSectionButton(_ sec: StudioSection) -> some View {
        let isSelected = (selectedSection == sec)
        let isDirty = dirtySections.contains(sec)
        let iconFrameWidth = state.textScale.scaledDimension(18, incrementPerStep: 1.5)
        Button(action: { withAnimation(.easeInOut(duration: 0.15)) { selectedSection = sec } }) {
            HStack(spacing: 9) {
                Image(systemName: sec.iconName).font(.cadenceSystem(size: 12.5, weight: .semibold))
                    .foregroundColor(isSelected ? state.currentTheme.readableAccent : .secondary).frame(width: iconFrameWidth)
                VStack(alignment: .leading, spacing: 1) {
                    Text(sec.title).font(.cadenceSystem(size: 11.5, weight: isSelected ? .bold : .medium))
                        .foregroundColor(isSelected ? .primary : .primary.opacity(0.85)).lineLimit(1).minimumScaleFactor(0.92)
                    Text(sec.subtitle).font(.cadenceSystem(size: 9)).foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1).minimumScaleFactor(0.92)
                }
                Spacer(minLength: 0)
                if isDirty { Circle().fill(Color.orange).frame(width: 6, height: 6).help("Unsaved changes in \(sec.title)") }
            }
            .padding(.horizontal, 9).padding(.vertical, 6.5)
            .background(state.currentTheme.shape(for: .control).fill(isSelected ? state.currentTheme.actionTint.opacity(0.16) : Color.clear))
            .overlay(state.currentTheme.shape(for: .control).strokeBorder(isSelected ? state.currentTheme.actionTint.opacity(0.35) : Color.clear, lineWidth: 1))
        }
        .buttonStyle(.plain)
    }
}
