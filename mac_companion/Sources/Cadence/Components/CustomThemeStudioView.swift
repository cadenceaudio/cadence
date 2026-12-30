import SwiftUI
import AppKit

/// Interactive Custom Theme Studio & Palette Manager
/// Allows users to preview, create, customize, and save bespoke color palettes with real-time feedback
/// and switch interface appearance modes (Follow System, Dark, Light).
public struct CustomThemeStudioView: View {
    @ObservedObject var state: AppStateManager

    @State private var newThemeName: String = "My Bespoke Palette"
    @State private var customPrimaryColor: Color = Color(red: 0.84, green: 0.58, blue: 0.22)
    @State private var customSecondaryColor: Color = Color(red: 0.74, green: 0.48, blue: 0.32)
    @State private var customWaveformColor: Color = Color(red: 0.84, green: 0.58, blue: 0.22)
    @State private var sharedCardBorderHex: String? = nil
    @State private var sharedWellWashHex: String? = nil
    @State private var sharedBadgeFillHex: String? = nil
    @State private var sharedPrimarySurfaceHex: String? = nil
    @State private var sharedTextColorHex: String? = nil
    @State private var isMonochrome: Bool = false

    @State private var editMode: ThemeEditorMode = .both
    @State private var lightOverrides = ThemeModeOverrides()
    @State private var darkOverrides = ThemeModeOverrides()
    @State private var shapeStyle: ThemeShapeStyle = .soft
    @State private var cardRadius: CGFloat = 20
    @State private var controlRadius: CGFloat = 18
    @State private var shadowStrength: Double = 1.0
    @State private var labelStyle: ThemeLabelStyle = .caps

    @State private var isCreatingNew: Bool = false
    @State private var saveConfirmationMessage: String? = nil

    private var effectiveIsMonochrome: Bool {
        if !isMonochrome { return false }
        let hex = customPrimaryColor.toHex().uppercased()
        return hex == "#FFFFFF" || hex == "#141416" || hex == "#000000"
    }

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        ScrollViewReader { proxy in
            ScrollView {
                VStack(spacing: 16) {
                    // Card 1: App Interface & Appearance Mode (System / Dark / Light)
                    appearanceModeCard

                    // Card 1a: Dynamic Desktop Wallpaper Theme Engine
                    WallpaperThemeCard(state: state)

                    // Card 1b: Typography & Display Format (Consolidated font scaling, weight & clock)
                    ThemeTypographyScaleCard(state: state)

                    // Card 2: Preset Themes Roster
                    BuiltInThemesCard(
                        state: state,
                        onApply: { preset in
                            state.currentTheme = preset
                            seed(from: preset, markCustomizing: false)
                        },
                        onCustomize: { preset in
                            seed(from: preset, markCustomizing: true)
                            newThemeName = "\(preset.displayName) (Bespoke)"
                        }
                    )

                    // Card 3: Bespoke Palette Designer & Live Multi-Element Showcase
                    paletteDesignerCard
                        .id("paletteDesignerCard")

                    // Card 4: User Custom Palettes Roster
                    if !ThemeManager.shared.customPalettes.isEmpty {
                        userCustomPalettesCard
                    }
                }
                .padding(20)
            }
            .onAppear {
                seed(from: state.currentTheme, markCustomizing: false)
            }
            .onChange(of: state.currentTheme) { newTheme in
                seed(from: newTheme, markCustomizing: false)
            }
            .onReceive(NotificationCenter.default.publisher(for: Notification.Name("CadenceOpenCustomThemeEditor"))) { _ in
                withAnimation(.easeInOut(duration: 0.25)) {
                    isCreatingNew = true
                    proxy.scrollTo("paletteDesignerCard", anchor: .top)
                }
            }
        }
    }

    // MARK: - Card 1: Appearance Mode
    private var appearanceModeCard: some View {
        SettingsBubbleCard(
            title: "Interface Appearance & Light/Dark Mode",
            subtitle: "Select whether Continuum follows macOS system appearance or locks to Dark or Light mode.",
            icon: "circle.lefthalf.filled",
            accentColor: state.currentTheme.actionTint,
            actions: { HelpSheetButton(state: state, topic: .themeStudio) }
        ) {
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 12) {
                    ForEach(AppAppearanceMode.allCases) { mode in
                        let isSelected = state.appAppearanceMode == mode
                        Button(action: {
                            state.setAppearanceMode(mode)
                        }) {
                            HStack(spacing: 6) {
                                Image(systemName: mode.iconName)
                                    .font(.cadenceSystem(size: 11, weight: .semibold))
                                Text(mode.displayName)
                                    .font(.cadenceSystem(size: 11.5, weight: isSelected ? .bold : .medium))
                            }
                            .padding(.horizontal, 12)
                            .padding(.vertical, 7)
                            .background(
                                RoundedRectangle(cornerRadius: 7)
                                    .fill(isSelected ? state.currentTheme.actionTint.opacity(0.20) : Color.primary.opacity(0.05))
                            )
                            .overlay(
                                RoundedRectangle(cornerRadius: 7)
                                    .stroke(isSelected ? state.currentTheme.actionTint : Color.primary.opacity(0.10), lineWidth: 1)
                            )
                            .foregroundColor(isSelected ? state.currentTheme.actionTint : .primary)
                        }
                        .buttonStyle(.plain)
                    }
                }

                Text("Applies dynamically to all Continuum windows, popovers, and controls across any chosen color palette.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)

                Divider().opacity(0.4)

                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Text("App Switcher & Window Presence (⌘+Tab):")
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                        Spacer()
                    }

                    HStack(spacing: 8) {
                        ForEach(AppSwitcherMode.allCases) { mode in
                            let isSelected = state.appSwitcherMode == mode
                            Button(action: {
                                state.setAppSwitcherMode(mode)
                            }) {
                                HStack(spacing: 5) {
                                    Image(systemName: mode.iconName)
                                        .font(.cadenceSystem(size: 10, weight: .semibold))
                                    Text(mode.displayName)
                                        .font(.cadenceSystem(size: 11, weight: isSelected ? .bold : .medium))
                                }
                                .padding(.horizontal, 10)
                                .padding(.vertical, 5)
                                .background(
                                    RoundedRectangle(cornerRadius: 6)
                                        .fill(isSelected ? state.currentTheme.actionTint.opacity(0.18) : Color.primary.opacity(0.04))
                                )
                                .overlay(
                                    RoundedRectangle(cornerRadius: 6)
                                        .stroke(isSelected ? state.currentTheme.actionTint : Color.primary.opacity(0.08), lineWidth: 1)
                                )
                                .foregroundColor(isSelected ? state.currentTheme.actionTint : .primary)
                            }
                            .buttonStyle(.plain)
                        }
                    }

                    Text("Enables native ⌘+Tab App Switcher icon and ⌘+` window cycling between Studio and Popover.")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                }
            }
        }
    }

    // MARK: - Card 3: Palette Designer & Showcase
    private var paletteDesignerCard: some View {
        SettingsBubbleCard(
            title: "Custom Palette Studio & Token Editor",
            subtitle: "Fine-tune granular colors for buttons, waveforms, tags, badges, and card surfaces.",
            icon: "slider.horizontal.3",
            accentColor: state.currentTheme.actionTint,
            actions: {
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.2)) {
                        seed(from: state.currentTheme, markCustomizing: false)
                        isCreatingNew = false
                    }
                }) {
                    HStack(spacing: 4) {
                        Image(systemName: isCreatingNew ? "arrow.counterclockwise" : "plus")
                        Text(isCreatingNew ? "Reset to Active" : "New Palette")
                    }
                    .font(.cadenceSystem(size: 11, weight: .semibold))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
            }
        ) {
            VStack(alignment: .leading, spacing: 14) {
                // Theme Name Input
                HStack(spacing: 12) {
                    Text("Palette Name:")
                        .font(.cadenceSystem(size: 11.5, weight: .medium))
                        .foregroundColor(.cadenceSecondaryText)
                        .frame(width: 95, alignment: .leading)
                    TextField("Palette Name", text: $newThemeName)
                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                        .controlSize(.small)
                }

                Divider().opacity(0.4)

                // Granular Shape & Color Token Editor
                ThemeShapeEditor(
                    editMode: $editMode,
                    lightOverrides: $lightOverrides,
                    darkOverrides: $darkOverrides,
                    shapeStyle: $shapeStyle,
                    cardRadius: $cardRadius,
                    controlRadius: $controlRadius,
                    shadowStrength: $shadowStrength,
                    labelStyle: $labelStyle,
                    customPrimaryColor: $customPrimaryColor,
                    customSecondaryColor: $customSecondaryColor,
                    customWaveformColor: $customWaveformColor,
                    customCardBorderColor: sharedBinding(hex: $sharedCardBorderHex, fallback: "#28282b"),
                    customWellWashColor: sharedBinding(hex: $sharedWellWashHex, fallback: "#202023"),
                    customBadgeFillColor: sharedBinding(hex: $sharedBadgeFillHex, fallback: "#242426"),
                    customPrimarySurfaceColor: sharedBinding(hex: $sharedPrimarySurfaceHex, fallback: "#171719"),
                    customTextColor: sharedBinding(hex: $sharedTextColorHex, fallback: "#ffffff"),
                    onResetShape: {
                        shapeStyle = state.currentTheme.shapeStyle ?? .soft
                        cardRadius = state.currentTheme.radius(for: .card)
                        controlRadius = state.currentTheme.radius(for: .control)
                        shadowStrength = state.currentTheme.shadowStrength ?? 1.0
                        labelStyle = state.currentTheme.labelStyle ?? .caps
                    },
                    onResetColors: {
                        seed(from: state.currentTheme, markCustomizing: isCreatingNew)
                    }
                )

                Divider().opacity(0.4)

                // Live Interactive Component Showcase Preview
                VStack(alignment: .leading, spacing: 6) {
                    Text("LIVE DUAL-MODE SHOWCASE (SOLID TOKENS)")
                        .themeSectionLabel()
                        .foregroundColor(.cadenceSecondaryText)

                    ThemePreviewCard(
                        primaryColor: customPrimaryColor,
                        secondaryColor: customSecondaryColor,
                        waveformColor: customWaveformColor,
                        cardBorderHex: sharedCardBorderHex,
                        wellWashHex: sharedWellWashHex,
                        badgeFillHex: sharedBadgeFillHex,
                        primarySurfaceHex: sharedPrimarySurfaceHex,
                        textColor: sharedTextColorHex.map { Color(hex: $0) },
                        textColorHex: sharedTextColorHex,
                        themeName: isCreatingNew ? (newThemeName.isEmpty ? "Bespoke Palette" : newThemeName) : state.currentTheme.displayName,
                        isMonochrome: effectiveIsMonochrome,
                        lightOverrides: lightOverrides.isEmpty ? nil : lightOverrides,
                        darkOverrides: darkOverrides.isEmpty ? nil : darkOverrides,
                        shapeStyle: shapeStyle,
                        cardRadius: cardRadius,
                        controlRadius: controlRadius,
                        shadowStrength: shadowStrength,
                        labelStyle: labelStyle
                    )
                }

                // Action Bar
                HStack {
                    if let msg = saveConfirmationMessage {
                        HStack(spacing: 4) {
                            Image(systemName: "checkmark.circle.fill")
                            Text(msg)
                        }
                        .font(.cadenceSystem(size: 11, weight: .semibold))
                        .foregroundColor(.green)
                    }

                    Spacer()

                    Button(action: {
                        saveCustomTheme()
                    }) {
                        HStack(spacing: 5) {
                            Image(systemName: "square.and.arrow.down.fill")
                            Text("Save & Apply Theme")
                        }
                        .font(.cadenceSystem(size: 11, weight: .bold))
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(customPrimaryColor)
                    .controlSize(.small)
                }
            }
        }
    }

    // MARK: - Card 4: User Custom Palettes Roster
    private var userCustomPalettesCard: some View {
        SettingsBubbleCard(
            title: "Your Saved Custom Palettes",
            subtitle: "Manage, apply, or delete custom palettes created on this Mac.",
            icon: "folder.fill",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(spacing: 8) {
                ForEach(ThemeManager.shared.customPalettes) { palette in
                    let isCurrent = (state.currentTheme.id == palette.id)
                    HStack(spacing: 10) {
                        Circle()
                            .fill(palette.primaryAccent)
                            .frame(width: 10, height: 10)

                        Circle()
                            .fill(palette.secondaryAccent)
                            .frame(width: 10, height: 10)

                        Circle()
                            .fill(palette.waveformColor)
                            .frame(width: 10, height: 10)

                        Text(palette.displayName)
                            .font(.cadenceSystem(size: 11.5, weight: .semibold))

                        Spacer()

                        if isCurrent {
                            Text("Active")
                                .font(.cadenceSystem(size: 9.5, weight: .bold))
                                .foregroundColor(palette.actionTint)
                                .padding(.horizontal, 7)
                                .padding(.vertical, 3)
                                .background(palette.actionTint.opacity(0.16))
                                .cornerRadius(4)
                        } else {
                            Button("Apply") {
                                state.currentTheme = palette
                                seed(from: palette, markCustomizing: false)
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.mini)
                        }

                        DestructiveActionButton(
                            title: "",
                            icon: "trash",
                            confirmationTitle: "Delete '\(palette.displayName)'?",
                            confirmationMessage: "This custom theme palette will be permanently removed.",
                            confirmButtonTitle: "Delete Palette",
                            style: .iconOnly,
                            controlSize: .mini,
                            tintColor: .red.opacity(0.8)
                        ) {
                            state.deleteCustomTheme(palette: palette)
                        }
                    }
                    .padding(.horizontal, 10)
                    .padding(.vertical, 7)
                    .background(
                        ZStack {
                            RoundedRectangle(cornerRadius: 6, style: .continuous)
                                .fill(Color.cadenceInsetWell(darkAlpha: 0.26))
                            RoundedRectangle(cornerRadius: 6, style: .continuous)
                                .fill(state.currentTheme.wellWashColor)
                            RoundedRectangle(cornerRadius: 6, style: .continuous)
                                .strokeBorder(Color.primary.opacity(0.10), lineWidth: 1)
                        }
                    )
                }
            }
        }
    }

    private func sharedBinding(hex: Binding<String?>, fallback: String) -> Binding<Color> {
        Binding<Color>(
            get: {
                if let h = hex.wrappedValue, !h.isEmpty { return Color(hex: h) }
                return Color(hex: fallback)
            },
            set: { newColor in
                hex.wrappedValue = newColor.toHex()
            }
        )
    }

    private func seed(from theme: ThemePalette, markCustomizing: Bool = false) {
        customPrimaryColor = theme.primaryAccent
        customSecondaryColor = theme.secondaryAccent
        customWaveformColor = theme.waveformColor
        sharedCardBorderHex = theme.cardBorderHex
        sharedWellWashHex = theme.wellWashHex
        sharedBadgeFillHex = theme.badgeFillHex
        let rawSurf = theme.primarySurfaceHex?.uppercased()
        sharedPrimarySurfaceHex = (rawSurf == "#0D000000" || rawSurf == "#5E000000") ? nil : theme.primarySurfaceHex
        sharedTextColorHex = theme.textColorHex
        isMonochrome = theme.isMonochrome
        lightOverrides = theme.lightOverrides ?? ThemeModeOverrides()
        darkOverrides = theme.darkOverrides ?? ThemeModeOverrides()
        shapeStyle = theme.shapeStyle ?? .soft
        cardRadius = theme.radius(for: .card)
        controlRadius = theme.radius(for: .control)
        shadowStrength = theme.shadowStrength ?? 1.0
        labelStyle = theme.labelStyle ?? .caps
        newThemeName = theme.isCustom ? theme.displayName : "\(theme.displayName) Custom"
        isCreatingNew = markCustomizing
    }

    private func saveCustomTheme() {
        let name = newThemeName.trimmingCharacters(in: .whitespacesAndNewlines)
        let finalName = name.isEmpty ? "My Bespoke Palette" : name
        state.saveCustomTheme(
            name: finalName,
            primaryColor: customPrimaryColor,
            secondaryColor: customSecondaryColor,
            waveformColor: customWaveformColor,
            cardBorderColor: sharedCardBorderHex.map { Color(hex: $0) },
            wellWashColor: sharedWellWashHex.map { Color(hex: $0) },
            badgeFillColor: sharedBadgeFillHex.map { Color(hex: $0) },
            primarySurfaceColor: sharedPrimarySurfaceHex.map { Color(hex: $0) },
            textColor: sharedTextColorHex.map { Color(hex: $0) },
            lightOverrides: lightOverrides.isEmpty ? nil : lightOverrides,
            darkOverrides: darkOverrides.isEmpty ? nil : darkOverrides,
            shapeStyle: shapeStyle,
            cardRadius: cardRadius,
            controlRadius: controlRadius,
            shadowStrength: shadowStrength,
            labelStyle: labelStyle
        )
        saveConfirmationMessage = "Saved and applied!"
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
            saveConfirmationMessage = nil
        }
    }
}
