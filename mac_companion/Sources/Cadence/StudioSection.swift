import SwiftUI

public enum StudioSection: Int, CaseIterable, Identifiable {
    // Tier 1: Sources & Curation
    case sources = 0
    case aiCurators = 1
    case dailyPulse = 2
    case fitness = 3
    // Tier 2: Automation & Appearance
    case themeStudio = 4
    // Tier 3: System & Platform
    case diagnostics = 5
    case security = 6
    case help = 7
    // Remote browser control
    case remoteWeb = 8
    case notifications = 9

    public var id: Int { rawValue }

    public static var visibleCases: [StudioSection] {
        allCases.filter { section in
            if section == .remoteWeb && !CadenceEdition.showRemoteWeb { return false }
            return true
        }
    }

    public var title: String {
        switch self {
        case .sources: return "Music Sources & Sync"
        case .aiCurators: return "AI Curators & Models"
        case .dailyPulse: return "Flow & Guardrails"
        case .fitness: return "Fitness & Biometrics"
        case .diagnostics: return "Diagnostics & Logs"
        case .help: return "Help & Setup Guide"
        case .security: return "Security, Vault & Backups"
        case .themeStudio: return "Theme Studio & Palettes"
        case .notifications: return "Notifications"
        case .remoteWeb: return "Remote Web Access"
        }
    }

    public var subtitle: String {
        switch self {
        case .sources: return "Media Servers, Graphs & Sync"
        case .aiCurators: return "Gemini, ChatGPT & Claude Keys"
        case .dailyPulse: return "Schedule, Weather & Genres"
        case .fitness: return "Baselines, Wearables & Resistance"
        case .diagnostics: return "Tests & System Logs"
        case .help: return "Ecosystem Guide, Setup & Docs"
        case .security: return "Local Vault, Keychain & Shared Backups"
        case .themeStudio: return "Live preview, custom colors & tokens"
        case .notifications: return "macOS Alerts, Sound & Triggers"
        case .remoteWeb: return "Browser control, pairing & history"
        }
    }

    public var iconName: String {
        switch self {
        case .sources: return "music.note.house.fill"
        case .aiCurators: return "sparkles"
        case .dailyPulse: return "sun.haze.fill"
        case .fitness: return "dumbbell.fill"
        case .diagnostics: return "waveform.path.ecg.rectangle"
        case .help: return "questionmark.circle.fill"
        case .security: return "lock.shield.fill"
        case .themeStudio: return "paintpalette.fill"
        case .notifications: return "bell.badge.fill"
        case .remoteWeb: return "iphone.and.arrow.forward"
        }
    }
}
