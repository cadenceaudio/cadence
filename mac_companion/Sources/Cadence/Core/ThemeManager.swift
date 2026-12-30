import SwiftUI
import AppKit
import Foundation

// MARK: - Central Theme Storage & Custom Manager

public final class ThemeManager: ObservableObject {
    public static let shared = ThemeManager()
    private static let activeThemeIdKey = "CadenceActiveThemeId"
    private static let textScaleKey = "cadence_app_text_scale"
    private static let textWeightKey = "cadence_app_text_weight"
    private static let interfaceDensityKey = "cadence_interface_density"
    private static let artTintLevelKey = "cadence_art_tint_level"
    public static let wallpaperHarmonyKey = "cadence_wallpaper_harmony_mode"
    public static let wallpaperSurfaceTintKey = "cadence_wallpaper_surface_tint"
    private static let customThemesFileName = "custom_themes.json"
    public static var isApplyingWebSync = false

    private var wallpaperObserver: WallpaperChangeObserver?
    private var isReloadingRole = false
    private var lastLoadedRoleScope: String

    private static var roleScopeSuffix: String {
        let snap = CadenceHostRoleStore.shared.currentSnapshot()
        if snap.role == .client, let devId = snap.profile?.deviceId, !devId.isEmpty {
            return "client.\(devId)"
        }
        return snap.role.rawValue
    }

    private static var scopedActiveThemeIdKey: String { "\(activeThemeIdKey).\(roleScopeSuffix)" }
    private static var scopedWallpaperHarmonyKey: String { "\(wallpaperHarmonyKey).\(roleScopeSuffix)" }
    private static var scopedWallpaperSurfaceTintKey: String { "\(wallpaperSurfaceTintKey).\(roleScopeSuffix)" }

    private static func readScopedString(scopedKey: String, legacyKey: String, defaultValue: String) -> String {
        let defaults = UserDefaults.standard
        if let val = defaults.string(forKey: scopedKey) {
            return val
        }
        if let legacy = defaults.string(forKey: legacyKey) {
            defaults.set(legacy, forKey: scopedKey)
            return legacy
        }
        return defaultValue
    }

    private static func readScopedBool(scopedKey: String, legacyKey: String) -> Bool {
        let defaults = UserDefaults.standard
        if defaults.object(forKey: scopedKey) != nil {
            return defaults.bool(forKey: scopedKey)
        }
        if defaults.object(forKey: legacyKey) != nil {
            let legacy = defaults.bool(forKey: legacyKey)
            defaults.set(legacy, forKey: scopedKey)
            return legacy
        }
        return false
    }

    @Published public var activePalette: ThemePalette {
        didSet {
            guard oldValue != activePalette else { return }
            UserDefaults.standard.set(activePalette.id, forKey: Self.scopedActiveThemeIdKey)
            if activePalette.id == WallpaperPaletteSynthesizer.dynamicPaletteId {
                startWallpaperObserverIfNeeded()
            } else {
                wallpaperObserver?.stop()
            }
            if !Self.isApplyingWebSync {
                persistActiveThemeId()
                if !isReloadingRole {
                    HostCompanionService.shared.syncActiveThemeToHost()
                }
            }
            let winColor = NSColor(activePalette.windowSurface)
            DispatchQueue.main.async {
                AdvancedToolsWindowController.shared.activeWindow?.backgroundColor = winColor
            }
        }
    }

    @Published public var textScale: AppTextScale {
        didSet {
            UserDefaults.standard.set(textScale.rawValue, forKey: Self.textScaleKey)
        }
    }

    @Published public var textWeight: AppTextWeight {
        didSet {
            UserDefaults.standard.set(textWeight.rawValue, forKey: Self.textWeightKey)
        }
    }

    @Published public var interfaceDensity: AppInterfaceDensity {
        didSet {
            UserDefaults.standard.set(interfaceDensity.rawValue, forKey: Self.interfaceDensityKey)
        }
    }

    @Published public var artTintLevel: AppArtTintLevel {
        didSet {
            UserDefaults.standard.set(artTintLevel.rawValue, forKey: Self.artTintLevelKey)
        }
    }

    @Published public var customPalettes: [ThemePalette] = []
    @Published public var extractedWallpaperSwatches: [String] = []
    @Published public var wallpaperUsedFallback: Bool = false
    @Published public var wallpaperSourceLabel: String = ""

    @Published public var wallpaperHarmonyMode: WallpaperHarmonyMode {
        didSet {
            UserDefaults.standard.set(wallpaperHarmonyMode.rawValue, forKey: Self.scopedWallpaperHarmonyKey)
            if !isReloadingRole && isWallpaperThemeActive {
                refreshWallpaperPalette(applyIfActive: true)
            }
        }
    }

    @Published public var wallpaperSurfaceTint: Bool {
        didSet {
            UserDefaults.standard.set(wallpaperSurfaceTint, forKey: Self.scopedWallpaperSurfaceTintKey)
            if !isReloadingRole && isWallpaperThemeActive {
                refreshWallpaperPalette(applyIfActive: true)
            }
        }
    }

    public var isWallpaperThemeActive: Bool {
        activePalette.id == WallpaperPaletteSynthesizer.dynamicPaletteId
    }

    public init() {
        self.textWeight = AppTextWeight(rawValue: UserDefaults.standard.integer(forKey: Self.textWeightKey)) ?? .light
        let savedScale = UserDefaults.standard.integer(forKey: Self.textScaleKey)
        self.textScale = AppTextScale(rawValue: savedScale) ?? .standard
        let savedDensity = UserDefaults.standard.string(forKey: Self.interfaceDensityKey) ?? ""
        self.interfaceDensity = AppInterfaceDensity(rawValue: savedDensity) ?? .comfortable
        let savedTint = UserDefaults.standard.string(forKey: Self.artTintLevelKey) ?? ""
        self.artTintLevel = AppArtTintLevel(rawValue: savedTint) ?? .subtle

        self.lastLoadedRoleScope = Self.roleScopeSuffix
        let savedHarmony = Self.readScopedString(
            scopedKey: Self.scopedWallpaperHarmonyKey,
            legacyKey: Self.wallpaperHarmonyKey,
            defaultValue: WallpaperHarmonyMode.tonal.rawValue
        )
        let initialHarmony = WallpaperHarmonyMode(rawValue: savedHarmony) ?? .tonal
        let initialSurfaceTint = Self.readScopedBool(
            scopedKey: Self.scopedWallpaperSurfaceTintKey,
            legacyKey: Self.wallpaperSurfaceTintKey
        )
        self.wallpaperHarmonyMode = initialHarmony
        self.wallpaperSurfaceTint = initialSurfaceTint

        let savedId = Self.readScopedString(
            scopedKey: Self.scopedActiveThemeIdKey,
            legacyKey: Self.activeThemeIdKey,
            defaultValue: "cadenceSignature"
        )
        let loadedCustom = Self.loadCustomThemesFromDisk()
        self.customPalettes = loadedCustom

        let allAvailable = ThemePalette.allBuiltInPresets + loadedCustom
        if savedId == WallpaperPaletteSynthesizer.dynamicPaletteId {
            let extracted = WallpaperColorExtractor.extractFromCurrentDesktop(target: WallpaperScreenTarget.capture())
            let swatches = extracted.swatches.map(\.hexString)
            self.extractedWallpaperSwatches = swatches
            self.wallpaperUsedFallback = extracted.usedFallback
            self.wallpaperSourceLabel = extracted.sourceLabel
            let label = extracted.sourceLabel
            let swatchList = swatches.joined(separator: ", ")
            Task { @MainActor in
                LogManager.shared.log("[Theme] Wallpaper source on boot: \(label) → \(swatchList)", level: .info, category: "THEME")
            }
            self.activePalette = Self.buildCadenceWallpaperPalette(
                from: extracted,
                mode: initialHarmony,
                surfaceTint: initialSurfaceTint
            )
            startWallpaperObserverIfNeeded()
        } else if let matched = allAvailable.first(where: { $0.id == savedId || $0.id == Self.migrateLegacyThemeId(savedId) }) {
            self.activePalette = matched
        } else {
            self.activePalette = ThemePalette.cadenceSignature
        }
        persistActiveThemeId()
    }

    /// Reloads the role-scoped theme and wallpaper preferences after switching between Standalone, Host, and Remote Client.
    public func reloadThemeForRoleChange() {
        let scope = Self.roleScopeSuffix
        guard scope != lastLoadedRoleScope else { return }
        lastLoadedRoleScope = scope
        isReloadingRole = true
        defer { isReloadingRole = false }

        let savedHarmony = Self.readScopedString(
            scopedKey: Self.scopedWallpaperHarmonyKey,
            legacyKey: Self.wallpaperHarmonyKey,
            defaultValue: WallpaperHarmonyMode.tonal.rawValue
        )
        let nextHarmony = WallpaperHarmonyMode(rawValue: savedHarmony) ?? .tonal
        let nextTint = Self.readScopedBool(
            scopedKey: Self.scopedWallpaperSurfaceTintKey,
            legacyKey: Self.wallpaperSurfaceTintKey
        )
        self.wallpaperHarmonyMode = nextHarmony
        self.wallpaperSurfaceTint = nextTint

        let savedId = Self.readScopedString(
            scopedKey: Self.scopedActiveThemeIdKey,
            legacyKey: Self.activeThemeIdKey,
            defaultValue: "cadenceSignature"
        )
        if savedId == WallpaperPaletteSynthesizer.dynamicPaletteId {
            let target = WallpaperScreenTarget.capture(preferredWindow: AdvancedToolsWindowController.shared.activeWindow)
            let extracted = WallpaperColorExtractor.extractFromCurrentDesktop(target: target)
            let swatches = extracted.swatches.map(\.hexString)
            self.extractedWallpaperSwatches = swatches
            self.wallpaperUsedFallback = extracted.usedFallback
            self.wallpaperSourceLabel = extracted.sourceLabel
            self.activePalette = Self.buildCadenceWallpaperPalette(from: extracted, mode: nextHarmony, surfaceTint: nextTint)
        } else if let matched = allPalettes.first(where: { $0.id == savedId || $0.id == Self.migrateLegacyThemeId(savedId) }) {
            self.activePalette = matched
        } else {
            self.activePalette = ThemePalette.cadenceSignature
        }
        persistActiveThemeId()
    }

    public var allPalettes: [ThemePalette] {
        ThemePalette.allBuiltInPresets + customPalettes
    }

    public func selectTheme(byId id: String) {
        if id == WallpaperPaletteSynthesizer.dynamicPaletteId {
            activateWallpaperTheme()
            return
        }
        if let found = allPalettes.first(where: { $0.id == id }) {
            self.activePalette = found
        }
    }

    public func activateWallpaperTheme() {
        refreshWallpaperPalette(applyIfActive: false, forceApply: true)
    }

    public func refreshWallpaperPalette(applyIfActive: Bool = true, forceApply: Bool = false) {
        let mode = wallpaperHarmonyMode
        let tint = wallpaperSurfaceTint
        let target = WallpaperScreenTarget.capture(preferredWindow: AdvancedToolsWindowController.shared.activeWindow)
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            let extracted = WallpaperColorExtractor.extractFromCurrentDesktop(target: target)
            let synthesized = Self.buildCadenceWallpaperPalette(from: extracted, mode: mode, surfaceTint: tint)
            DispatchQueue.main.async {
                guard let self = self else { return }
                let swatches = extracted.swatches.map(\.hexString)
                let changed = (swatches != self.extractedWallpaperSwatches || extracted.sourceLabel != self.wallpaperSourceLabel)
                self.extractedWallpaperSwatches = swatches
                self.wallpaperUsedFallback = extracted.usedFallback
                self.wallpaperSourceLabel = extracted.sourceLabel
                if changed {
                    let label = extracted.sourceLabel
                    let swatchList = swatches.joined(separator: ", ")
                    Task { @MainActor in
                        LogManager.shared.log("[Theme] Extracted wallpaper from \(label) → \(swatchList)", level: .info, category: "THEME")
                    }
                }
                if forceApply || (applyIfActive && self.isWallpaperThemeActive) {
                    self.activePalette = synthesized
                    AdvancedToolsWindowController.shared.activeWindow?.backgroundColor = NSColor(synthesized.windowSurface)
                }
            }
        }
    }

    public func saveCurrentWallpaperPaletteAsCustom(name: String? = nil) {
        let p = activePalette
        let finalName = (name?.trimmingCharacters(in: .whitespacesAndNewlines)).flatMap { $0.isEmpty ? nil : $0 }
            ?? "Wallpaper (\(wallpaperHarmonyMode.displayName))"
        saveCustomTheme(
            name: finalName,
            primaryHex: p.primaryAccentHex,
            secondaryHex: p.secondaryAccentHex,
            waveformHex: p.waveformHex,
            cardBorderHex: p.cardBorderHex,
            wellWashHex: p.wellWashHex,
            badgeFillHex: p.badgeFillHex,
            primarySurfaceHex: p.primarySurfaceHex,
            textColorHex: p.textColorHex,
            lightOverrides: p.lightOverrides,
            darkOverrides: p.darkOverrides,
            shapeStyle: p.shapeStyle ?? .soft,
            cardRadius: p.cardRadius,
            controlRadius: p.controlRadius,
            shadowStrength: p.shadowStrength,
            labelStyle: p.labelStyle
        )
    }

    private func startWallpaperObserverIfNeeded() {
        if wallpaperObserver == nil {
            wallpaperObserver = WallpaperChangeObserver { [weak self] in
                self?.refreshWallpaperPalette(applyIfActive: true)
            }
        }
        wallpaperObserver?.start()
    }

    /// Adapts Equilibrium's synthesized dynamic palette to Cadence's Soft Light / Soft Dark 3-tier surface system
    /// so surface tinting blends cleanly into both Dark Mode and Light Mode without dark charcoal bleeding into Light Mode.
    private static func buildCadenceWallpaperPalette(
        from extraction: WallpaperExtractionResult,
        mode: WallpaperHarmonyMode,
        surfaceTint: Bool
    ) -> ThemePalette {
        var palette = WallpaperPaletteSynthesizer.synthesize(from: extraction, mode: mode, surfaceTint: surfaceTint)
        guard surfaceTint else {
            palette.primarySurfaceHex = nil
            palette.windowSurfaceHex = nil
            palette.lightOverrides = nil
            palette.darkOverrides = nil
            return palette
        }

        let accent = rgb(fromHex: palette.primaryAccentHex)
        let darkCanvas = ExtractedRGB(r: 0.039, g: 0.039, b: 0.043).blended(with: accent, fraction: 0.045).hexString
        let darkSidebar = ExtractedRGB(r: 0.067, g: 0.067, b: 0.075).blended(with: accent, fraction: 0.045).hexString
        let darkCard = ExtractedRGB(r: 0.090, g: 0.090, b: 0.098).blended(with: accent, fraction: 0.055).hexString

        palette.primarySurfaceHex = nil
        palette.windowSurfaceHex = darkCanvas
        palette.darkOverrides = ThemeModeOverrides(
            canvasHex: darkCanvas,
            sidebarHex: darkSidebar,
            cardHex: darkCard
        )
        palette.lightOverrides = ThemeModeOverrides.tintedLight(fromAccent: accent)
        return palette
    }

    private static func rgb(fromHex hex: String) -> ExtractedRGB {
        let clean = hex.trimmingCharacters(in: CharacterSet.alphanumerics.inverted)
        var int: UInt64 = 0
        Scanner(string: clean).scanHexInt64(&int)
        if clean.count == 6 {
            return ExtractedRGB(
                r: Double((int >> 16) & 0xFF) / 255.0,
                g: Double((int >> 8) & 0xFF) / 255.0,
                b: Double(int & 0xFF) / 255.0
            )
        }
        return ExtractedRGB(r: 0.84, g: 0.58, b: 0.22)
    }

    public func setTextScale(_ scale: AppTextScale) {
        self.textScale = scale
    }

    /// Equilibrium-aligned column scaling (+6% per step)
    public func scaledColumnWidth(_ baseWidth: CGFloat) -> CGFloat {
        round(baseWidth * (1.0 + (CGFloat(textScale.rawValue) * 0.06)))
    }

    public func saveCustomTheme(
        name: String,
        primaryHex: String,
        secondaryHex: String,
        waveformHex: String? = nil,
        cardBorderHex: String? = nil,
        wellWashHex: String? = nil,
        badgeFillHex: String? = nil,
        primarySurfaceHex: String? = nil,
        textColorHex: String? = nil,
        lightOverrides: ThemeModeOverrides? = nil,
        darkOverrides: ThemeModeOverrides? = nil,
        shapeStyle: ThemeShapeStyle? = .soft,
        cardRadius: CGFloat? = nil,
        controlRadius: CGFloat? = nil,
        shadowStrength: Double? = nil,
        labelStyle: ThemeLabelStyle? = nil
    ) {
        let cleanId = "custom_" + UUID().uuidString.prefix(8).lowercased()
        let newPalette = ThemePalette(
            id: cleanId,
            displayName: name.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? "Custom Palette" : name,
            subtitle: "User custom theme palette",
            iconName: "paintpalette.fill",
            primaryAccentHex: primaryHex,
            secondaryAccentHex: secondaryHex,
            isMonochrome: false,
            isCustom: true,
            waveformHex: waveformHex,
            cardBorderHex: cardBorderHex,
            wellWashHex: wellWashHex,
            badgeFillHex: badgeFillHex,
            primarySurfaceHex: primarySurfaceHex,
            textColorHex: textColorHex,
            lightOverrides: lightOverrides,
            darkOverrides: darkOverrides,
            shapeStyle: shapeStyle ?? .soft,
            cardRadius: cardRadius,
            controlRadius: controlRadius,
            shadowStrength: shadowStrength,
            labelStyle: labelStyle
        )
        customPalettes.append(newPalette)
        persistCustomThemes()
        self.activePalette = newPalette
    }

    public func deleteCustomTheme(byId id: String) {
        customPalettes.removeAll(where: { $0.id == id })
        persistCustomThemes()
        if activePalette.id == id {
            activePalette = ThemePalette.cadenceSignature
        }
    }

    private func persistActiveThemeId() {
        // Only Standalone and Host modes own local active_theme.json for the embedded web server.
        guard !CadenceHostRoleStore.shared.isClientMode else { return }
        let targetUrl = StorageManager.shared.appSupportDir.appendingPathComponent("active_theme.json")
        var payload: [String: Any] = ["id": activePalette.id]
        if activePalette.id == WallpaperPaletteSynthesizer.dynamicPaletteId {
            var palDict: [String: Any] = [
                "id": activePalette.id,
                "displayName": activePalette.displayName,
                "subtitle": activePalette.subtitle,
                "primaryAccentHex": activePalette.primaryAccentHex,
                "secondaryAccentHex": activePalette.secondaryAccentHex,
                "isMonochrome": false,
            ]
            if let wf = activePalette.waveformHex { palDict["waveformHex"] = wf }
            if let ps = activePalette.primarySurfaceHex { palDict["primarySurfaceHex"] = ps }
            if let ws = activePalette.windowSurfaceHex { palDict["windowSurfaceHex"] = ws }
            if let light = encodeOverrides(activePalette.lightOverrides) { palDict["lightOverrides"] = light }
            if let dark = encodeOverrides(activePalette.darkOverrides) { palDict["darkOverrides"] = dark }
            payload["palette"] = palDict
        }
        if let data = try? JSONSerialization.data(withJSONObject: payload) {
            try? data.write(to: targetUrl, options: .atomic)
        }
    }

    private func encodeOverrides(_ ov: ThemeModeOverrides?) -> [String: String]? {
        guard let ov = ov, !ov.isEmpty else { return nil }
        var out: [String: String] = [:]
        if let v = ov.canvasHex { out["canvasHex"] = v }
        if let v = ov.sidebarHex { out["sidebarHex"] = v }
        if let v = ov.cardHex { out["cardHex"] = v }
        if let v = ov.borderHex { out["borderHex"] = v }
        if let v = ov.badgeFillHex { out["badgeFillHex"] = v }
        if let v = ov.wellHex { out["wellHex"] = v }
        if let v = ov.accentHex { out["accentHex"] = v }
        if let v = ov.textHex { out["textHex"] = v }
        return out.isEmpty ? nil : out
    }

    private func persistCustomThemes() {
        let appSupport = StorageManager.shared.appSupportDir
        let targetUrl = appSupport.appendingPathComponent(Self.customThemesFileName)
        do {
            let data = try JSONEncoder().encode(customPalettes)
            try data.write(to: targetUrl, options: .atomic)
        } catch {
            print("Failed to persist custom themes: \(error)")
        }
    }

    private static func loadCustomThemesFromDisk() -> [ThemePalette] {
        let appSupport = StorageManager.shared.appSupportDir
        let targetUrl = appSupport.appendingPathComponent(customThemesFileName)
        guard FileManager.default.fileExists(atPath: targetUrl.path) else { return [] }
        do {
            let data = try Data(contentsOf: targetUrl)
            return try JSONDecoder().decode([ThemePalette].self, from: data)
        } catch {
            print("Failed to load custom themes from disk: \(error)")
            return []
        }
    }

    private static func migrateLegacyThemeId(_ id: String) -> String {
        switch id {
        case "plexSignature": return "cadenceSignature"
        default: return id
        }
    }
}
