import SwiftUI
import Combine

/// Workspace complexity mode: `essentials` hides power-user lab/diagnostic chrome,
/// while `advanced` exposes the full AI Shootout Lab, inline sonic/tempo controls, and Diagnostics.
public enum AppExperienceMode: String, CaseIterable, Identifiable {
    case essentials
    case advanced

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .essentials: return "Essentials"
        case .advanced: return "Advanced & Lab"
        }
    }

    public var shortLabel: String {
        switch self {
        case .essentials: return "Essentials"
        case .advanced: return "Advanced"
        }
    }

    public var iconName: String {
        switch self {
        case .essentials: return "sparkles"
        case .advanced: return "slider.horizontal.3"
        }
    }

    public static let storageKey = "CadenceExperienceMode"

    /// New installs default to `.essentials`; existing completed-onboarding installs default to `.advanced`
    /// so returning users never lose tabs unexpectedly.
    public static func loadInitial() -> AppExperienceMode {
        if let raw = UserDefaults.standard.string(forKey: storageKey),
           let parsed = AppExperienceMode(rawValue: raw) {
            return parsed
        }
        return UserDefaults.standard.bool(forKey: "CadenceHasCompletedOnboarding") ? .advanced : .essentials
    }
}

public final class AppExperienceModeStore: ObservableObject {
    public static let shared = AppExperienceModeStore()

    @Published public private(set) var mode: AppExperienceMode

    public var isAdvanced: Bool { mode == .advanced }

    private init() {
        self.mode = AppExperienceMode.loadInitial()
    }

    public func setMode(_ next: AppExperienceMode) {
        guard mode != next else { return }
        mode = next
        UserDefaults.standard.set(next.rawValue, forKey: AppExperienceMode.storageKey)
    }

    public func toggle() {
        setMode(isAdvanced ? .essentials : .advanced)
    }

    public func ensureAdvanced() {
        if !isAdvanced {
            setMode(.advanced)
        }
    }
}
