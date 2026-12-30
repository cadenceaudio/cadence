import SwiftUI
import AppKit

/// Canonical definition of Continuum menu bar sections
public enum CadenceSection: String, CaseIterable, Identifiable, Codable {
    case dailyPulse = "dailyPulse"
    case quickVibes = "quickVibes"
    case moodStudio = "moodStudio"
    case telemetry = "telemetry"
    case managedPlaylists = "managedPlaylists"

    public var id: String { rawValue }

    public var title: String {
        switch self {
        case .dailyPulse: return "CONTINUUM FLOW"
        case .quickVibes: return "QUICK VIBE PRESETS"
        case .moodStudio: return "AI MOOD & CONTINUUM FIT"
        case .telemetry: return "LIBRARY TELEMETRY"
        case .managedPlaylists: return "MANAGED PLAYLISTS"
        }
    }

    public var displayName: String {
        switch self {
        case .dailyPulse: return "Flow & Biometrics"
        case .quickVibes: return "Quick Vibe Presets"
        case .moodStudio: return "AI Mood Prompt & Fit"
        case .telemetry: return "Library Telemetry"
        case .managedPlaylists: return "Managed Playlists"
        }
    }

    public var iconName: String {
        switch self {
        case .dailyPulse: return "sun.horizon.fill"
        case .quickVibes: return "sparkles"
        case .moodStudio: return "wand.and.stars"
        case .telemetry: return "chart.bar.xaxis"
        case .managedPlaylists: return "music.note.list"
        }
    }

    public var iconColor: Color {
        switch self {
        case .dailyPulse: return .orange
        case .quickVibes: return .cyan
        case .moodStudio: return .purple
        case .telemetry: return .green
        case .managedPlaylists: return .blue
        }
    }

    public static let defaultOrder: [CadenceSection] = [.dailyPulse, .quickVibes, .moodStudio, .telemetry, .managedPlaylists]
    public static let defaultExpanded: Set<CadenceSection> = [.dailyPulse, .quickVibes, .moodStudio, .telemetry, .managedPlaylists]
    public static let defaultVisible: Set<CadenceSection> = [.dailyPulse, .quickVibes, .moodStudio, .telemetry, .managedPlaylists]
}

/// View presentation modes for Vibe Archetype presets
public enum VibePresetViewStyle: String, CaseIterable, Identifiable, Codable {
    case matrix4x3 = "matrix4x3"
    case segmentedTabs = "segmentedTabs"

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .matrix4x3: return "4×4 Matrix (All 16)"
        case .segmentedTabs: return "Category Tabs (Compact)"
        }
    }

    public var subtitle: String {
        switch self {
        case .matrix4x3: return "Full 4×4 grid with active inspector bar below"
        case .segmentedTabs: return "4 category tabs showing 4 rich cards with inline descriptions"
        }
    }

    public var iconName: String {
        switch self {
        case .matrix4x3: return "square.grid.3x3.fill"
        case .segmentedTabs: return "rectangle.split.3x1.fill"
        }
    }
}

/// Central persistence manager for customizable layout settings in Cadence
public final class AppLayoutConfig: ObservableObject {
    public static let shared = AppLayoutConfig()

    public static let orderKey = "cadence_section_order_v1"
    public static let defaultExpandedKey = "cadence_default_expanded_v1"
    public static let visibleKey = "cadence_visible_sections_v1"
    public static let popoverWidthKey = "CadencePopoverWidth"
    public static let popoverHeightKey = "CadencePopoverHeight"
    public static let vibeViewStyleKey = "cadence_vibe_view_style_v1"

    public static let minWidth: CGFloat = 440
    public static let defaultWidth: CGFloat = 480
    public static let wideWidth: CGFloat = 520
    public static let studioWidth: CGFloat = 640
    public static let maxWidth: CGFloat = 800

    public static let minHeight: CGFloat = 460
    public static let defaultHeight: CGFloat = 600
    public static let compactHeight: CGFloat = 480
    public static let tallHeight: CGFloat = 720

    public static var maxFitHeight: CGFloat {
        let screenHeight = NSScreen.main?.visibleFrame.height ?? 850
        return max(minHeight, min(950, screenHeight - 90))
    }

    @Published public var order: [CadenceSection] = CadenceSection.defaultOrder
    @Published public var defaultExpanded: Set<CadenceSection> = CadenceSection.defaultExpanded
    @Published public var visibleSections: Set<CadenceSection> = CadenceSection.defaultVisible
    @Published public var popoverWidth: CGFloat = 400
    @Published public var popoverHeight: CGFloat = 600
    @Published public var runtimeExpanded: Set<CadenceSection> = CadenceSection.defaultExpanded
    @Published public var vibeViewStyle: VibePresetViewStyle = .matrix4x3
    @Published public var displayMode: PopoverDisplayMode = .compact
    @Published public var compactPopoverWidth: CGFloat = 460
    @Published public var compactPopoverHeight: CGFloat = 430

    public init() {
        load()
    }

    public func load() {
        let defaults = UserDefaults.standard

        // Section Order
        if let raw = defaults.string(forKey: Self.orderKey) {
            let keys = raw.split(separator: ",").map(String.init)
            var loaded = keys.compactMap { CadenceSection(rawValue: $0) }
            for s in CadenceSection.allCases where !loaded.contains(s) {
                loaded.append(s)
            }
            self.order = loaded
        } else {
            self.order = CadenceSection.defaultOrder
        }

        // Default Expanded State
        if let raw = defaults.string(forKey: Self.defaultExpandedKey) {
            let keys = raw.split(separator: ",").map(String.init)
            self.defaultExpanded = Set(keys.compactMap { CadenceSection(rawValue: $0) })
        } else {
            self.defaultExpanded = CadenceSection.defaultExpanded
        }
        self.runtimeExpanded = self.defaultExpanded

        // Visible Sections
        if let raw = defaults.string(forKey: Self.visibleKey) {
            let keys = raw.split(separator: ",").map(String.init)
            self.visibleSections = Set(keys.compactMap { CadenceSection(rawValue: $0) })
        } else {
            self.visibleSections = CadenceSection.defaultVisible
        }

        // Popover Width
        let savedWidth = defaults.double(forKey: Self.popoverWidthKey)
        if savedWidth >= Double(Self.minWidth) {
            self.popoverWidth = CGFloat(min(Double(Self.maxWidth), max(Double(Self.minWidth), savedWidth)))
        } else {
            self.popoverWidth = Self.defaultWidth
        }

        // Popover Height
        let savedHeight = defaults.double(forKey: Self.popoverHeightKey)
        if savedHeight >= Double(Self.minHeight) {
            let maxH = Double(Self.maxFitHeight)
            self.popoverHeight = CGFloat(min(maxH, max(Double(Self.minHeight), savedHeight)))
        } else {
            self.popoverHeight = Self.defaultHeight
        }

        // Vibe View Style
        if let rawStyle = defaults.string(forKey: Self.vibeViewStyleKey),
           let style = VibePresetViewStyle(rawValue: rawStyle) {
            self.vibeViewStyle = style
        } else {
            self.vibeViewStyle = .matrix4x3
        }
        self.displayMode = PopoverDisplayMode(rawValue: defaults.string(forKey: Self.displayModeKey) ?? "") ?? .compact
        let savedCW = defaults.object(forKey: Self.compactWidthKey) != nil ? defaults.double(forKey: Self.compactWidthKey) : Double(Self.defaultCompactWidth)
        let savedCH = defaults.object(forKey: Self.compactHeightKey) != nil ? defaults.double(forKey: Self.compactHeightKey) : Double(Self.defaultCompactHeight)
        self.compactPopoverWidth = CGFloat(min(Double(Self.maxWidth), max(Double(Self.minWidth), savedCW)))
        self.compactPopoverHeight = CGFloat(min(Double(Self.maxFitHeight), max(Double(Self.compactMinHeight), savedCH)))
    }

    public func save() {
        let defaults = UserDefaults.standard
        defaults.set(order.map { $0.rawValue }.joined(separator: ","), forKey: Self.orderKey)
        defaults.set(defaultExpanded.map { $0.rawValue }.joined(separator: ","), forKey: Self.defaultExpandedKey)
        defaults.set(visibleSections.map { $0.rawValue }.joined(separator: ","), forKey: Self.visibleKey)
        defaults.set(Double(popoverWidth), forKey: Self.popoverWidthKey)
        defaults.set(Double(popoverHeight), forKey: Self.popoverHeightKey)
        defaults.set(vibeViewStyle.rawValue, forKey: Self.vibeViewStyleKey)
    }

    public func setVibeViewStyle(_ style: VibePresetViewStyle) {
        self.vibeViewStyle = style
        save()
    }

    public func setPopoverSize(width: CGFloat, height: CGFloat, notifyApp: Bool = true) {
        let clampedW = max(Self.minWidth, min(Self.maxWidth, width))
        let maxH = Self.maxFitHeight
        let clampedH = max(Self.minHeight, min(maxH, height))
        guard abs(self.popoverWidth - clampedW) >= 0.5 || abs(self.popoverHeight - clampedH) >= 0.5 else { return }
        self.popoverWidth = clampedW
        self.popoverHeight = clampedH
        save()
        if notifyApp {
            NotificationCenter.default.post(
                name: Notification.Name("CadenceResizePopover"),
                object: NSSize(width: clampedW, height: clampedH)
            )
        }
    }

    public func setPopoverWidth(_ width: CGFloat, notifyApp: Bool = true) {
        setPopoverSize(width: width, height: self.popoverHeight, notifyApp: notifyApp)
    }

    public func setPopoverHeight(_ height: CGFloat, notifyApp: Bool = true) {
        setPopoverSize(width: self.popoverWidth, height: height, notifyApp: notifyApp)
    }

    public func moveUp(at index: Int) {
        guard index > 0 && index < order.count else { return }
        order.swapAt(index, index - 1)
        save()
    }

    public func moveDown(at index: Int) {
        guard index >= 0 && index < order.count - 1 else { return }
        order.swapAt(index, index + 1)
        save()
    }

    public func toggleDefaultExpanded(_ section: CadenceSection) {
        if defaultExpanded.contains(section) {
            defaultExpanded.remove(section)
            runtimeExpanded.remove(section)
        } else {
            defaultExpanded.insert(section)
            runtimeExpanded.insert(section)
        }
        save()
    }

    public func toggleRuntimeExpanded(_ section: CadenceSection) {
        if runtimeExpanded.contains(section) {
            runtimeExpanded.remove(section)
        } else {
            runtimeExpanded.insert(section)
        }
    }

    public func toggleVisibility(_ section: CadenceSection) {
        if visibleSections.contains(section) {
            // Prevent hiding every single section
            if visibleSections.count > 1 {
                visibleSections.remove(section)
            }
        } else {
            visibleSections.insert(section)
        }
        save()
    }

    public func resetToDefaults() {
        self.order = CadenceSection.defaultOrder
        self.defaultExpanded = CadenceSection.defaultExpanded
        self.runtimeExpanded = CadenceSection.defaultExpanded
        self.visibleSections = CadenceSection.defaultVisible
        self.setPopoverSize(width: Self.defaultWidth, height: Self.defaultHeight)
        save()
    }
}

/// Standalone Window Controller for Cadence Popover Layout Customizer
public final class LayoutCustomizeWindowController: NSObject, NSWindowDelegate {
    public static let shared = LayoutCustomizeWindowController()

    private var window: NSWindow?

    public func show() {
        if let existing = window {
            NSApp.activate(ignoringOtherApps: true)
            existing.makeKeyAndOrderFront(nil)
            return
        }

        let layoutView = LayoutCustomizeView { [weak self] in
            self?.close()
        }

        let hostingView = NSHostingView(rootView: layoutView)

        let win = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 510, height: 600),
            styleMask: [.titled, .closable, .miniaturizable],
            backing: .buffered,
            defer: false
        )
        win.title = "Continuum — Customize Popover Layout"
        win.contentView = hostingView
        win.delegate = self
        win.center()
        win.isReleasedWhenClosed = false

        self.window = win
        NSApp.activate(ignoringOtherApps: true)
        win.makeKeyAndOrderFront(nil)
    }

    public func close() {
        window?.orderOut(nil)
        window = nil
    }

    public func windowWillClose(_ notification: Notification) {
        window = nil
    }
}

/// View for customizing popover section ordering, visibility, and default collapsed/expanded states
struct LayoutCustomizeView: View {
    @ObservedObject var config = AppLayoutConfig.shared
    @ObservedObject var themeManager = ThemeManager.shared
    var onDismiss: () -> Void

    private var cardSurface: Color {
        themeManager.activePalette.cardSurface
    }

    var body: some View {
        VStack(spacing: 0) {
            // Header Bar
            HStack {
                VStack(alignment: .leading, spacing: 2) {
                    Text("Customize Popover Layout")
                        .font(.headline)
                        .fontWeight(.bold)
                    Text("Reorder sections, choose default state, and toggle visibility.")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                }
                Spacer()
                Button("Done") {
                    onDismiss()
                }
                .keyboardShortcut(.defaultAction)
            }
            .padding(.horizontal, 20)
            .padding(.top, 18)
            .padding(.bottom, 12)

            Divider()

            PopoverModeSettingsCard(config: config)

            // Popover Dimensions (Width & Height) Customization Card
            VStack(alignment: .leading, spacing: 8) {
                HStack {
                    HStack(spacing: 6) {
                        Image(systemName: "arrow.up.left.and.arrow.down.right")
                            .font(.system(size: 13))
                            .foregroundColor(.cyan)
                        Text("Menu Bar Window Dimensions")
                            .font(.system(size: 12, weight: .bold))
                    }
                    Spacer()
                    Text("\(Int(config.popoverWidth)) × \(Int(config.popoverHeight)) pt")
                        .font(.system(size: 11.5, weight: .semibold, design: .monospaced))
                        .foregroundColor(.primary)
                        .padding(.horizontal, 7)
                        .padding(.vertical, 2.5)
                        .background(cardSurface)
                        .cornerRadius(5)
                }

                // Width Slider & Presets
                HStack(spacing: 8) {
                    Text("Width:")
                        .font(.system(size: 10.5, weight: .semibold))
                        .foregroundColor(.cadenceSecondaryText)
                        .frame(width: 44, alignment: .leading)
                    Slider(
                        value: Binding(
                            get: { config.popoverWidth },
                            set: { config.setPopoverWidth(round($0 / 10) * 10) }
                        ),
                        in: AppLayoutConfig.minWidth...AppLayoutConfig.maxWidth
                    )
                }

                HStack(spacing: 8) {
                    widthPresetButton(title: "Compact", width: AppLayoutConfig.minWidth)
                    widthPresetButton(title: "Standard", width: AppLayoutConfig.defaultWidth)
                    widthPresetButton(title: "Wide", width: AppLayoutConfig.wideWidth)
                    widthPresetButton(title: "Studio", width: AppLayoutConfig.studioWidth)
                }

                Divider()
                    .opacity(0.4)

                // Height Slider & Presets
                HStack(spacing: 8) {
                    Text("Height:")
                        .font(.system(size: 10.5, weight: .semibold))
                        .foregroundColor(.cadenceSecondaryText)
                        .frame(width: 44, alignment: .leading)
                    Slider(
                        value: Binding(
                            get: { config.popoverHeight },
                            set: { config.setPopoverHeight(round($0 / 10) * 10) }
                        ),
                        in: AppLayoutConfig.minHeight...AppLayoutConfig.maxFitHeight
                    )
                }

                HStack(spacing: 8) {
                    heightPresetButton(title: "Compact", height: AppLayoutConfig.compactHeight)
                    heightPresetButton(title: "Standard", height: AppLayoutConfig.defaultHeight)
                    heightPresetButton(title: "Tall", height: AppLayoutConfig.tallHeight)
                    heightPresetButton(title: "Max Fit", height: AppLayoutConfig.maxFitHeight)
                }

                Text("Tip: Drag the bottom-right corner handle on the menu bar window to resize width & height freely.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)

                Divider()
                    .opacity(0.4)

                // Vibe Preset Studio Layout Selection (Option A vs Option B)
                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Image(systemName: "sparkles")
                            .font(.system(size: 11))
                            .foregroundColor(.purple)
                        Text("Vibe Preset Studio View Style:")
                            .font(.system(size: 11, weight: .bold))
                        Spacer()
                    }

                    Picker("", selection: Binding(
                        get: { config.vibeViewStyle },
                        set: { config.setVibeViewStyle($0) }
                    )) {
                        ForEach(VibePresetViewStyle.allCases) { style in
                            Label(style.displayName, systemImage: style.iconName).tag(style)
                        }
                    }
                    .pickerStyle(.segmented)

                    Text(config.vibeViewStyle.subtitle)
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                }
            }
            .padding(12)
            .background(cardSurface.opacity(0.5))
            .cornerRadius(8)
            .padding(.horizontal, 16)
            .padding(.top, 8)

            Divider()
                .padding(.top, 4)

            // Reorderable & Configurable Section List
            ScrollView {
                VStack(spacing: 10) {
                    ForEach(Array(config.order.enumerated()), id: \.element.id) { index, section in
                        let isVisible = config.visibleSections.contains(section)
                        let isExpandedDefault = config.defaultExpanded.contains(section)

                        HStack(spacing: 12) {
                            // Up / Down Reorder Buttons
                            VStack(spacing: 2) {
                                Button(action: {
                                    withAnimation(.easeInOut(duration: 0.15)) {
                                        config.moveUp(at: index)
                                    }
                                }) {
                                    Image(systemName: "chevron.up")
                                        .font(.system(size: 10, weight: .bold))
                                        .frame(width: 22, height: 16)
                                }
                                .buttonStyle(.bordered)
                                .disabled(index == 0)

                                Button(action: {
                                    withAnimation(.easeInOut(duration: 0.15)) {
                                        config.moveDown(at: index)
                                    }
                                }) {
                                    Image(systemName: "chevron.down")
                                        .font(.system(size: 10, weight: .bold))
                                        .frame(width: 22, height: 16)
                                }
                                .buttonStyle(.bordered)
                                .disabled(index == config.order.count - 1)
                            }

                            // Section Icon & Title
                            HStack(spacing: 8) {
                                Image(systemName: section.iconName)
                                    .font(.system(size: 14))
                                    .foregroundColor(isVisible ? section.iconColor : .secondary)
                                    .frame(width: 20)

                                VStack(alignment: .leading, spacing: 2) {
                                    Text(section.displayName)
                                        .font(.system(size: 12, weight: .semibold))
                                        .foregroundColor(isVisible ? .primary : .secondary)
                                    Text(index == 0 ? "Top Section" : "Position \(index + 1)")
                                        .font(.caption2)
                                        .foregroundColor(.cadenceSecondaryText)
                                }
                            }

                            Spacer()

                            // Visibility Toggle
                            Button(action: {
                                withAnimation {
                                    config.toggleVisibility(section)
                                }
                            }) {
                                Image(systemName: isVisible ? "eye.fill" : "eye.slash.fill")
                                    .font(.system(size: 12))
                                    .foregroundColor(isVisible ? .primary : .secondary.opacity(0.6))
                                    .frame(width: 28, height: 26)
                                    .background(
                                        RoundedRectangle(cornerRadius: 6)
                                            .fill(cardSurface)
                                    )
                            }
                            .buttonStyle(.plain)
                            .help(isVisible ? "Visible in popover (click to hide)" : "Hidden from popover (click to show)")

                            // Default State (Collapsed vs Expanded)
                            Button(action: {
                                withAnimation {
                                    config.toggleDefaultExpanded(section)
                                }
                            }) {
                                HStack(spacing: 4) {
                                    Image(systemName: isExpandedDefault ? "arrow.down.right.and.arrow.up.left" : "arrow.up.left.and.arrow.down.right")
                                        .font(.system(size: 9))
                                    Text(isExpandedDefault ? "Expanded" : "Collapsed")
                                        .font(.system(size: 11, weight: .medium))
                                }
                                .padding(.horizontal, 8)
                                .padding(.vertical, 5)
                                .background(
                                    RoundedRectangle(cornerRadius: 6)
                                        .fill(isExpandedDefault ? Color.cyan.opacity(0.18) : cardSurface)
                                )
                                .foregroundColor(isExpandedDefault ? Color.cyan : .secondary)
                            }
                            .buttonStyle(.plain)
                            .help("Click to toggle default initial state when popover opens")
                        }
                        .padding(10)
                        .background(
                            RoundedRectangle(cornerRadius: 8)
                                .fill(themeManager.activePalette.windowSurface)
                                .shadow(color: Color.black.opacity(0.04), radius: 1, x: 0, y: 1)
                        )
                        .opacity(isVisible ? 1.0 : 0.6)
                    }
                }
                .padding(16)
            }

            Divider()

            // Footer Bar
            HStack {
                Button(action: {
                    withAnimation {
                        config.resetToDefaults()
                    }
                }) {
                    HStack(spacing: 4) {
                        Image(systemName: "arrow.counterclockwise")
                        Text("Reset to Defaults")
                    }
                    .font(.system(size: 11))
                }
                .buttonStyle(.bordered)
                .controlSize(.small)

                Spacer()

                Text("Changes apply immediately to your menu bar popover.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
        }
        .frame(width: 510, height: 650)
    }

    private func widthPresetButton(title: String, width: CGFloat) -> some View {
        let isSelected = abs(config.popoverWidth - width) < 5
        return Button(action: {
            withAnimation(.spring(response: 0.25, dampingFraction: 0.8)) {
                config.setPopoverWidth(width)
            }
        }) {
            Text("\(title) (\(Int(width)))")
                .font(.system(size: 10.5, weight: isSelected ? .bold : .regular))
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(isSelected ? Color.cyan.opacity(0.2) : cardSurface)
                .foregroundColor(isSelected ? .cyan : .primary)
                .cornerRadius(5)
                .overlay(
                    RoundedRectangle(cornerRadius: 5)
                        .stroke(isSelected ? Color.cyan : Color(NSColor.separatorColor).opacity(0.35), lineWidth: 1)
                )
        }
        .buttonStyle(.plain)
    }

    private func heightPresetButton(title: String, height: CGFloat) -> some View {
        let isSelected = abs(config.popoverHeight - height) < 5
        return Button(action: {
            withAnimation(.spring(response: 0.25, dampingFraction: 0.8)) {
                config.setPopoverHeight(height)
            }
        }) {
            Text("\(title) (\(Int(height)))")
                .font(.system(size: 10.5, weight: isSelected ? .bold : .regular))
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(isSelected ? Color.cyan.opacity(0.2) : cardSurface)
                .foregroundColor(isSelected ? .cyan : .primary)
                .cornerRadius(5)
                .overlay(
                    RoundedRectangle(cornerRadius: 5)
                        .stroke(isSelected ? Color.cyan : Color(NSColor.separatorColor).opacity(0.35), lineWidth: 1)
                )
        }
        .buttonStyle(.plain)
    }
}
