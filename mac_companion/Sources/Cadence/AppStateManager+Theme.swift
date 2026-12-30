import Combine
import SwiftUI

// MARK: - AppStateManager Theme Extensions

public extension AppStateManager {
    func wireThemeObserver() {
        ThemeManager.shared.$activePalette
            .removeDuplicates()
            .receive(on: DispatchQueue.main)
            .sink { [weak self] palette in
                guard let self = self, self.currentTheme != palette else { return }
                self.currentTheme = palette
            }
            .store(in: &cancellables)

        CadenceHostRoleStore.shared.$role
            .removeDuplicates()
            .dropFirst()
            .receive(on: DispatchQueue.main)
            .sink { _ in
                ThemeManager.shared.reloadThemeForRoleChange()
            }
            .store(in: &cancellables)

        wireConnectionStatusObserver()
    }

    func syncCurrentThemeDidSet() {
        if ThemeManager.shared.activePalette != currentTheme {
            ThemeManager.shared.activePalette = currentTheme
        } else if CadenceHostRoleStore.shared.isClientMode {
            HostCompanionService.shared.syncActiveThemeToHost()
        }
    }

    func setTextScale(_ scale: AppTextScale) {
        ThemeManager.shared.textScale = scale
        self.textScale = scale
    }

    func setInterfaceDensity(_ density: AppInterfaceDensity) {
        ThemeManager.shared.interfaceDensity = density
        self.interfaceDensity = density
    }

    func scaledColumnWidth(_ baseWidth: CGFloat) -> CGFloat {
        ThemeManager.shared.scaledColumnWidth(baseWidth)
    }

    var availableThemes: [ThemePalette] {
        ThemeManager.shared.allPalettes
    }

    func saveCustomTheme(
        name: String,
        primaryColor: Color,
        secondaryColor: Color,
        waveformColor: Color? = nil,
        cardBorderColor: Color? = nil,
        wellWashColor: Color? = nil,
        badgeFillColor: Color? = nil,
        primarySurfaceColor: Color? = nil,
        textColor: Color? = nil,
        lightOverrides: ThemeModeOverrides? = nil,
        darkOverrides: ThemeModeOverrides? = nil,
        shapeStyle: ThemeShapeStyle? = .soft,
        cardRadius: CGFloat? = nil,
        controlRadius: CGFloat? = nil,
        shadowStrength: Double? = nil,
        labelStyle: ThemeLabelStyle? = nil
    ) {
        ThemeManager.shared.saveCustomTheme(
            name: name,
            primaryHex: primaryColor.toHex(),
            secondaryHex: secondaryColor.toHex(),
            waveformHex: waveformColor?.toHex(),
            cardBorderHex: cardBorderColor?.toHex(),
            wellWashHex: wellWashColor?.toHex(),
            badgeFillHex: badgeFillColor?.toHex(),
            primarySurfaceHex: primarySurfaceColor?.toHex(),
            textColorHex: textColor?.toHex(),
            lightOverrides: lightOverrides,
            darkOverrides: darkOverrides,
            shapeStyle: shapeStyle,
            cardRadius: cardRadius,
            controlRadius: controlRadius,
            shadowStrength: shadowStrength,
            labelStyle: labelStyle
        )
        self.currentTheme = ThemeManager.shared.activePalette
    }

    func deleteCustomTheme(palette: ThemePalette) {
        ThemeManager.shared.deleteCustomTheme(byId: palette.id)
        self.currentTheme = ThemeManager.shared.activePalette
    }

    func deleteCustomTheme(byId id: String) {
        ThemeManager.shared.deleteCustomTheme(byId: id)
        self.currentTheme = ThemeManager.shared.activePalette
    }
}
