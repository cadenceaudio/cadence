import SwiftUI

/// Presentation mode for the Continuum menu bar popover.
public enum PopoverDisplayMode: String, CaseIterable, Identifiable, Codable {
    case compact = "compact"
    case full = "full"

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .compact: return "Compact"
        case .full: return "Full"
        }
    }

    public var shortLabel: String { displayName }

    public var subtitle: String {
        switch self {
        case .compact: return "Glanceable companion: Flow, smart vibe picks, and Studio shortcuts."
        case .full: return "All menu bar cards controlled by your Section Organizer."
        }
    }

    public var iconName: String {
        switch self {
        case .compact: return "rectangle.compress.vertical"
        case .full: return "rectangle.expand.vertical"
        }
    }
}

public extension AppLayoutConfig {
    static let displayModeKey = "cadence_popover_display_mode_v1"
    static let compactWidthKey = "CadenceCompactPopoverWidth"
    static let compactHeightKey = "CadenceCompactPopoverHeight"
    static let compactMinHeight: CGFloat = 340
    static let defaultCompactWidth: CGFloat = 460
    static let defaultCompactHeight: CGFloat = 430

    var activeMinHeight: CGFloat {
        displayMode == .compact ? Self.compactMinHeight : Self.minHeight
    }

    var effectiveWidth: CGFloat {
        displayMode == .compact ? compactPopoverWidth : popoverWidth
    }

    var effectiveHeight: CGFloat {
        displayMode == .compact ? compactPopoverHeight : popoverHeight
    }

    func setDisplayMode(_ mode: PopoverDisplayMode, notifyApp: Bool = true) {
        self.displayMode = mode
        UserDefaults.standard.set(mode.rawValue, forKey: Self.displayModeKey)
        if notifyApp {
            NotificationCenter.default.post(
                name: Notification.Name("CadenceResizePopover"),
                object: NSSize(width: effectiveWidth, height: effectiveHeight)
            )
        }
    }

    func saveActivePopoverSize(width: CGFloat, height: CGFloat, notifyApp: Bool = false) {
        let clampedW = max(Self.minWidth, min(Self.maxWidth, width))
        let clampedH = max(activeMinHeight, min(Self.maxFitHeight, height))
        if displayMode == .compact {
            compactPopoverWidth = clampedW
            compactPopoverHeight = clampedH
            let defaults = UserDefaults.standard
            defaults.set(Double(clampedW), forKey: Self.compactWidthKey)
            defaults.set(Double(clampedH), forKey: Self.compactHeightKey)
            if notifyApp {
                NotificationCenter.default.post(
                    name: Notification.Name("CadenceResizePopover"),
                    object: NSSize(width: clampedW, height: clampedH)
                )
            }
        } else {
            setPopoverSize(width: clampedW, height: clampedH, notifyApp: notifyApp)
        }
    }
}
