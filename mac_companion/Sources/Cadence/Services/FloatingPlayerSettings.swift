import Foundation

/// Presentation mode for the optional floating playback & rating controls.
public enum FloatingPlayerMode: String, CaseIterable, Identifiable, Codable {
    case off = "off"
    case unratedNudge = "unrated_nudge"
    case alwaysFloating = "always_floating"

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .off: return "Off"
        case .unratedNudge: return "Unrated Track Nudge"
        case .alwaysFloating: return "Floating Mini Player"
        }
    }

    public var shortLabel: String {
        switch self {
        case .off: return "Off"
        case .unratedNudge: return "Unrated Nudge"
        case .alwaysFloating: return "Mini Player"
        }
    }

    public var iconName: String {
        switch self {
        case .off: return "pip.remove"
        case .unratedNudge: return "star.bubble"
        case .alwaysFloating: return "pip.enter"
        }
    }

    public var subtitle: String {
        switch self {
        case .off:
            return "Playback and rating controls stay in the Menu Bar popover and Studio strip."
        case .unratedNudge:
            return "Drops a small rating pill under the menu bar icon for 10s when an unrated track finishes."
        case .alwaysFloating:
            return "Small always-on-top draggable pill with playback and 1–5★ rating controls."
        }
    }
}

/// Screen corners for quick-snapping the Floating Mini Player.
public enum FloatingPlayerCorner: String, CaseIterable, Identifiable {
    case topLeft = "top_left"
    case topRight = "top_right"
    case bottomLeft = "bottom_left"
    case bottomRight = "bottom_right"

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .topLeft: return "Top Left"
        case .topRight: return "Top Right"
        case .bottomLeft: return "Bottom Left"
        case .bottomRight: return "Bottom Right"
        }
    }

    public var iconName: String {
        switch self {
        case .topLeft: return "arrow.up.left.square"
        case .topRight: return "arrow.up.right.square"
        case .bottomLeft: return "arrow.down.left.square"
        case .bottomRight: return "arrow.down.right.square"
        }
    }
}

/// Persisted preferences for the optional Floating Mini Player & Unrated Track Nudge (off by default).
public final class FloatingPlayerSettings: ObservableObject {
    public static let shared = FloatingPlayerSettings()

    public static let modeKey = "cadence_floating_player_mode_v1"
    public static let autoHideKey = "cadence_floating_player_autohide_v1"
    public static let allSpacesKey = "cadence_floating_player_all_spaces_v1"
    public static let autoShrinkKey = "cadence_floating_player_autoshrink_v1"
    public static let visualNudgeKey = "cadence_floating_player_visual_nudge_v1"
    public static let originKey = "cadence_floating_player_origin_v1"
    public static let changedNotification = Notification.Name("CadenceFloatingPlayerSettingsChanged")

    @Published public var mode: FloatingPlayerMode {
        didSet {
            guard mode != oldValue else { return }
            UserDefaults.standard.set(mode.rawValue, forKey: Self.modeKey)
            NotificationCenter.default.post(name: Self.changedNotification, object: mode)
        }
    }

    @Published public var autoHideWhenIdle: Bool {
        didSet {
            guard autoHideWhenIdle != oldValue else { return }
            UserDefaults.standard.set(autoHideWhenIdle, forKey: Self.autoHideKey)
            NotificationCenter.default.post(name: Self.changedNotification, object: mode)
        }
    }

    @Published public var showOnAllSpaces: Bool {
        didSet {
            guard showOnAllSpaces != oldValue else { return }
            UserDefaults.standard.set(showOnAllSpaces, forKey: Self.allSpacesKey)
            NotificationCenter.default.post(name: Self.changedNotification, object: mode)
        }
    }

    @Published public var autoShrink: Bool {
        didSet {
            guard autoShrink != oldValue else { return }
            UserDefaults.standard.set(autoShrink, forKey: Self.autoShrinkKey)
            NotificationCenter.default.post(name: Self.changedNotification, object: mode)
        }
    }

    @Published public var unratedVisualNudge: Bool {
        didSet {
            guard unratedVisualNudge != oldValue else { return }
            UserDefaults.standard.set(unratedVisualNudge, forKey: Self.visualNudgeKey)
            NotificationCenter.default.post(name: Self.changedNotification, object: mode)
        }
    }

    private init() {
        let defaults = UserDefaults.standard
        if let raw = defaults.string(forKey: Self.modeKey),
           let parsed = FloatingPlayerMode(rawValue: raw) {
            self.mode = parsed
        } else {
            self.mode = .off
        }
        self.autoHideWhenIdle = defaults.object(forKey: Self.autoHideKey) as? Bool ?? true
        self.showOnAllSpaces = defaults.object(forKey: Self.allSpacesKey) as? Bool ?? true
        self.autoShrink = defaults.object(forKey: Self.autoShrinkKey) as? Bool ?? true
        self.unratedVisualNudge = defaults.object(forKey: Self.visualNudgeKey) as? Bool ?? true
    }

    public func cycleMode() {
        switch mode {
        case .off: mode = .unratedNudge
        case .unratedNudge: mode = .alwaysFloating
        case .alwaysFloating: mode = .off
        }
    }
}
