import SwiftUI

/// Sections of the Help & Setup Guide that a settings card can link to.
public enum HelpTopic: String, CaseIterable, Hashable {
    case ecosystem, playlistsArchive, floatingPlayer, ratingsSync, notifications, dailyPulse, vibe, picksMixes, fitWorkouts, crateDigger, aiCurators, curationMethods, acoustic, biometrics, remoteWeb, security, themeStudio, appleMusic, diagnostics, shortcuts

    public var title: String {
        switch self {
        case .ecosystem: return "Music Services & Intelligence Graphs"
        case .playlistsArchive: return "Playlists & Generation Archive"
        case .floatingPlayer: return "Floating Mini Player & Rating Nudge"
        case .ratingsSync: return "Bidirectional Ratings Sync & Conflicts"
        case .notifications: return "Notifications & Menu Bar Indicators"
        case .dailyPulse: return "Flow Auto-Push"
        case .vibe: return "Vibe Archetypes"
        case .picksMixes: return "Picks & Personal Mixes"
        case .fitWorkouts: return "Fit Workout Soundtracks (Hevy)"
        case .crateDigger: return "Crate Digger Discovery"
        case .aiCurators: return "AI Curators, Local LLMs & Zero-Key"
        case .curationMethods: return "Curation Methods & Strategies"
        case .acoustic: return "Acoustic Loudness & Skips"
        case .biometrics: return "Readiness & Biometrics"
        case .remoteWeb: return "Remote Web Access"
        case .security: return "Security, Vault & Backups"
        case .themeStudio: return "Theme Studio & Palettes"
        case .appleMusic: return "Apple Music & Playlisty Handoff"
        case .diagnostics: return "Diagnostics & Logs"
        case .shortcuts: return "Keyboard Shortcuts"
        }
    }

    public var searchKeywords: String {
        switch self {
        case .ecosystem:
            return "plex navidrome jellyfin audiomuse lastfm listenbrainz scrobble sonic bridges graphs music servers"
        case .playlistsArchive:
            return "playlists generation archive active on server delete cleanup batch select provenance audit"
        case .floatingPlayer:
            return "floating mini player pip always on top unrated track nudge reminder rate last track menu bar auto hide spaces shortcut shrink collapse expand hover corner snap drag visual nudge pulse progress bar scrub seek time remaining"
        case .ratingsSync:
            return "rating ratings star stars heart favorite bidirectional sync plex navidrome subsonic conflict conflicts resolve keep plex keep nav mismatch"
        case .notifications:
            return "notification notifications alerts sound banner menu bar icon green amber red yellow orange dot status offline"
        case .dailyPulse:
            return "daily cadence pulse schedule shifts morning afternoon evening wake sleep offline queue auto push rate today mix rating feedback instrumental karaoke exclude"
        case .vibe:
            return "vibe archetypes presets rolling retention continuous daily shifts days"
        case .picksMixes:
            return "picks genre mixes personal mixes rediscover daily mix on repeat fresh arrivals bass beats auto publish keep"
        case .fitWorkouts:
            return "fit hevy workouts routines tempo pacing padding minutes push target genre steering"
        case .crateDigger:
            return "crate digger discovery lens wishlist hidden library gems contemporaries roots next wave graph"
        case .aiCurators:
            return "gemini openai chatgpt anthropic claude local llm lm studio ollama smart dj zero key api key dual shootout a/b judge cost latency billing 402"
        case .curationMethods:
            return "curation method adaptive sonic chain deep dynamics album vault instrumental flow external radar bass showcase sub-bass headphones dynamics circadian mirror picks hybrid rotate plateau interval wave pyramid deload fast relay beatmatch bpm camelot tempo key rate mix feedback"
        case .acoustic:
            return "acoustic loudness lufs lra dynamic range bayesian skip filter quarantine era normalization bpm camelot key tempo deezer audiomuse navidrome"
        case .biometrics:
            return "readiness biometrics equilibrium bridge mdns bonjour lan https tls token apple health oura whoop hevy peloton csv sleep wake hrv rhr workout recovery split chip privacy"
        case .remoteWeb:
            return "remote web access browser pwa pairing key tailscale lan https device edit permission host mode remote client mac companion docker daemon 24/7 scheduler tls fingerprint"
        case .security:
            return "security vault encrypted credentials keychain passphrase backup restore zip"
        case .themeStudio:
            return "theme studio palette colors dark light appearance font typography 12h 24h clock dynamic wallpaper harmony surface tint"
        case .appleMusic:
            return "apple music playlisty siri shortcuts plif m3u m3u8 export icloud inbox automation"
        case .diagnostics:
            return "diagnostics health check logs unit tests bundle error fault"
        case .shortcuts:
            return "keyboard shortcuts hotkeys command keybindings space play pause rate stars previous next track"
        }
    }
}

/// A (?) button that opens the Help & Setup Guide in a sheet, scrolled to `topic`.
/// The sheet is self-contained: closing it never touches the settings window behind it.
struct HelpSheetButton: View {
    @ObservedObject var state: AppStateManager
    let topic: HelpTopic
    @State private var isPresented = false

    var body: some View {
        Button { isPresented = true } label: {
            Image(systemName: "questionmark.circle")
                .font(.cadenceSystem(size: 14))
                .frame(minWidth: 24, minHeight: 24)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .foregroundColor(.cadenceSecondaryText)
        .help("Open Help: \(topic.title)")
        .accessibilityLabel("Open Help: \(topic.title)")
        .sheet(isPresented: $isPresented) {
            HelpGuideSheet(state: state, topic: topic) { isPresented = false }
        }
    }
}

struct HelpGuideSheet: View {
    @ObservedObject var state: AppStateManager
    let topic: HelpTopic
    let onDone: () -> Void

    var body: some View {
        VStack(spacing: 0) {
            HStack {
                Text("Help & Setup Guide")
                    .font(.headline)
                    .lineLimit(1)
                Spacer()
                Button("Done", action: onDone)
                    .keyboardShortcut(.defaultAction)
                    .frame(minHeight: 24)
            }
            .padding(.horizontal, 20)
            .padding(.vertical, 12)
            Divider()
            HelpAndSetupGuideView(state: state, scrollTo: topic)
        }
        .frame(minWidth: 680, idealWidth: 720, minHeight: 560, idealHeight: 640)
        .background(state.currentTheme.windowSurface)
    }
}
