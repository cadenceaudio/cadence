import Foundation

/// One searchable setting or help guide. `tab` is the Studio tab (0 AI DJ, 1 Flow, 2 Fit,
/// 3 Crate Digger, 4 Playlists & Archive, 5 Smart Setup, 6 Picks); `section` picks the Smart Setup page.
struct SettingsEntry: Identifiable {
    let title: String
    let keywords: String
    let tab: Int
    let section: StudioSection?
    let musicSubTab: MusicSourceSubTab?
    let helpTopic: HelpTopic?
    let location: String
    let publicVisible: Bool

    var id: String {
        "\(tab)-\(section?.rawValue ?? -1)-\(musicSubTab?.rawValue ?? "")-\(helpTopic?.rawValue ?? "")-\(title)"
    }

    init(
        title: String,
        keywords: String,
        tab: Int,
        section: StudioSection?,
        musicSubTab: MusicSourceSubTab? = nil,
        helpTopic: HelpTopic? = nil,
        location: String,
        publicVisible: Bool = true
    ) {
        self.title = title
        self.keywords = keywords
        self.tab = tab
        self.section = section
        self.musicSubTab = musicSubTab
        self.helpTopic = helpTopic
        self.location = location
        self.publicVisible = publicVisible
    }
}

enum SettingsSearch {
    static func results(_ query: String, fitnessEnabled: Bool) -> [SettingsEntry] {
        let tokens = query.lowercased().split(separator: " ").map(String.init)
        guard !tokens.isEmpty else { return [] }
        let scored: [(SettingsEntry, Int)] = entries.compactMap { e in
            if CadenceEdition.isPublic && !e.publicVisible { return nil }
            if e.tab == 2 && !fitnessEnabled { return nil }
            let title = e.title.lowercased()
            let hay = title + " " + e.keywords.lowercased() + " " + e.location.lowercased()
            guard tokens.allSatisfy({ matchesToken($0, in: hay) }) else { return nil }
            return (e, tokens.filter { matchesToken($0, in: title) }.count)
        }
        return scored.sorted { $0.1 > $1.1 }.map { $0.0 }
    }

    private static func matchesToken(_ token: String, in haystack: String) -> Bool {
        if haystack.contains(token) { return true }
        if token.hasSuffix("s") && token.count > 3 && haystack.contains(String(token.dropLast())) { return true }
        return haystack.contains(token + "s")
    }

    static let entries: [SettingsEntry] = [
        // Playlists & Archive
        .init(title: "Server Playlist Limit", keywords: "max playlists roster cap recycle oldest plex limit count ai fit", tab: 4, section: nil, location: "Playlists & Archive › Active on Server (chip)"),
        .init(title: "Server Playlist Limit", keywords: "max playlists roster cap recycle oldest plex limit", tab: 5, section: .dailyPulse, location: "Settings › Flow & Guardrails"),
        .init(title: "Generation Archive", keywords: "history re-push repush archived stage continuous rate rating ratings thumbs up ok down", tab: 4, section: nil, location: "Playlists & Archive"),
        .init(title: "Active on Server", keywords: "plex navidrome jellyfin delete playlists live rate rating ratings thumbs up ok down", tab: 4, section: nil, location: "Playlists & Archive"),
        .init(title: "Staged Queue", keywords: "pending push review", tab: 4, section: nil, location: "Playlists & Archive"),
        // Flow
        .init(title: "Flow Schedule", keywords: "shifts morning afternoon evening time circadian living pulse", tab: 1, section: nil, location: "Flow"),
        .init(title: "Target Duration", keywords: "length minutes daily mix", tab: 1, section: nil, location: "Flow"),
        .init(title: "Auto-Curator Model", keywords: "gemini gpt openai local model scheduled", tab: 1, section: nil, location: "Flow"),
        .init(title: "Curation Mode", keywords: "familiar discovery balanced", tab: 1, section: nil, location: "Flow"),
        .init(title: "Daily Curation Method", keywords: "context circadian mirror picks hybrid sonic drift bass showcase headphones rotate", tab: 1, section: nil, location: "Flow"),
        .init(title: "Playlist Lifecycle", keywords: "evergreen shifts morning afternoon evening rolling continuous daily keep days", tab: 1, section: nil, location: "Flow"),
        .init(title: "Sonic Bridges", keywords: "audiomuse acoustic flow transitions", tab: 1, section: nil, location: "Flow"),
        .init(title: "Generate & Push Now", keywords: "run manual stage continuous", tab: 1, section: nil, location: "Flow"),
        .init(title: "Rate Today & Mix Ratings", keywords: "rate today mix rating ratings thumbs up ok down feedback daily rotate method archive active server", tab: 1, section: nil, location: "Studio Header › Rate Today · Flow · Playlists & Archive"),
        .init(title: "Learned Method Ratings & Reset", keywords: "reset learned ratings cumulative method scores decay 30 day outcomes", tab: 1, section: nil, location: "Flow › Learned Method Ratings"),
        // AI DJ, Crate Digger
        .init(title: "AI DJ & Shootout", keywords: "dual compare a/b gemini chatgpt claude local llm lm studio judge", tab: 0, section: nil, location: "AI DJ & Shootout"),
        .init(title: "AI Curation Method", keywords: "adaptive sonic chain deep dynamics lra album vault instrumental flow external radar bass showcase sub-bass headphones beatmatch bpm camelot rotate", tab: 0, section: nil, location: "AI DJ & Shootout"),
        .init(title: "Tempo & Key Alignment (Beatmatch)", keywords: "tempo bpm camelot harmonic key beatmatch corridor velvet boogie club high voltage sprint progressive ramp", tab: 0, section: nil, location: "AI DJ & Shootout · Flow · Fit"),
        .init(title: "Crate Digger", keywords: "discovery wishlist lastfm listenbrainz", tab: 3, section: nil, location: "Crate Digger"),
        // Fit
        .init(title: "Fit Method", keywords: "auto routine plateau interval wave pyramid ramp deload flow fast relay beatmatch bpm camelot rotate", tab: 2, section: nil, location: "Fit"),
        .init(title: "Fit Push Target", keywords: "hevy workout destination plex navidrome jellyfin server target push", tab: 5, section: .fitness, location: "Settings › Fitness & Biometrics · Fit"),
        .init(title: "Time Padding", keywords: "hevy workout minutes percent buffer 0 25 50 exact heavy rest", tab: 2, section: nil, location: "Fit"),
        .init(title: "Hevy Routine Playlists", keywords: "hevy sync limit routines workout playlists", tab: 2, section: nil, location: "Fit"),
        // Music Sources & Sync — Media Servers
        .init(title: "Plex Media Server", keywords: "plex server url token library music section media", tab: 5, section: .sources, musicSubTab: .servers, location: "Settings › Music Sources & Sync › Media Servers"),
        .init(title: "Navidrome (Subsonic API)", keywords: "navidrome subsonic server mirror push", tab: 5, section: .sources, musicSubTab: .servers, location: "Settings › Music Sources & Sync › Media Servers"),
        .init(title: "Jellyfin Music Server", keywords: "jellyfin server api key main server push", tab: 5, section: .sources, musicSubTab: .servers, location: "Settings › Music Sources & Sync › Media Servers"),
        .init(title: "Library Sync", keywords: "ingest index refresh tags", tab: 5, section: .sources, musicSubTab: .servers, location: "Settings › Music Sources & Sync › Media Servers"),
        // Music Sources & Sync — Sonic & Crowd Graphs
        .init(title: "AudioMuse-AI (Sonic Vectors)", keywords: "audiomuse clap sonic similarity vector song path bridges", tab: 5, section: .sources, musicSubTab: .graphs, location: "Settings › Music Sources & Sync › Sonic & Crowd Graphs"),
        .init(title: "BPM & Harmonic Key Index (Deezer Fallback)", keywords: "bpm tempo camelot key hydration audiomuse navidrome tags deezer fallback sync", tab: 5, section: .sources, musicSubTab: .graphs, helpTopic: .acoustic, location: "Settings › Music Sources & Sync › Sonic & Crowd Graphs"),
        .init(title: "Last.fm & ListenBrainz Scrobble Graphs", keywords: "lastfm listenbrainz scrobble stale crowd graph similarity musicbrainz", tab: 5, section: .sources, musicSubTab: .graphs, location: "Settings › Music Sources & Sync › Sonic & Crowd Graphs"),
        .init(title: "ListenBrainz Backup Mirror & Koito", keywords: "listenbrainz primary backup mirror koito self-hosted server url token fallback scrobble", tab: 5, section: .sources, musicSubTab: .graphs, location: "Settings › Music Sources & Sync › Sonic & Crowd Graphs"),
        // Music Sources & Sync — Routing & Sync Rules
        .init(title: "Main Server & Publishing Destinations", keywords: "library source routing push destinations rolling retention", tab: 5, section: .sources, musicSubTab: .routing, location: "Settings › Music Sources & Sync › Routing & Sync Rules"),
        .init(title: "Picks", keywords: "genre tracks keep playlist count picks settings refresh pushed weekly daily", tab: 5, section: .sources, musicSubTab: .routing, location: "Settings › Music Sources & Sync › Routing & Sync Rules"),
        .init(title: "Picks", keywords: "genre picks pin hide send plex navidrome remove", tab: 6, section: nil, location: "Picks"),
        .init(title: "Personal Mixes", keywords: "personal mixes rediscover daily mix on repeat fresh arrivals bass beats sub-bass low-end auto publish plex navidrome jellyfin", tab: 6, section: nil, location: "Picks › Personal Mixes"),
        .init(title: "Personal Mixes Settings", keywords: "personal mixes rediscover daily mix on repeat fresh arrivals bass beats sub-bass low-end auto publish track count sort", tab: 5, section: .sources, musicSubTab: .routing, location: "Settings › Music Sources & Sync › Routing & Sync Rules"),
        .init(title: "Apple Music & Playlisty Handoff", keywords: "apple music playlisty shortcuts siri signed shortcut plif m3u export stream itunes handoff send prune retention limit icloud cleanup", tab: 5, section: .sources, musicSubTab: .routing, location: "Settings › Music Sources & Sync › Routing & Sync Rules"),
        .init(title: "Install Signed Shortcuts", keywords: "install signed shortcuts siri apple music playlisty cadence to apple music automation background", tab: 5, section: .sources, musicSubTab: .routing, location: "Settings › Music Sources & Sync › Routing & Sync Rules"),
        .init(title: "Playlisty Handoff Mode", keywords: "playlisty mode plif interactive preview background siri shortcut icloud inbox auto-export", tab: 5, section: .sources, musicSubTab: .routing, location: "Settings › Music Sources & Sync › Routing & Sync Rules"),
        .init(title: "Export .m3u8 & .plif Playlists", keywords: "export playlist download m3u m3u8 plif vlc itunes apple music streaming tracklist", tab: 4, section: nil, location: "Playlists & Archive › Staged & Active"),
        .init(title: "Bidirectional Ratings Sync (Plex ↔ Navidrome)", keywords: "rating ratings star stars heart favorite sync plex navidrome subsonic conflict conflicts resolve keep", tab: 5, section: .sources, musicSubTab: .routing, location: "Settings › Music Sources & Sync › Routing & Sync Rules"),
        .init(title: "Resolve Ratings Sync Conflicts", keywords: "rating ratings conflict conflicts resolve keep plex keep nav mismatch amber menu bar", tab: 5, section: .sources, musicSubTab: .routing, location: "Settings › Music Sources & Sync › Routing & Sync Rules"),
        .init(title: "Navibeat-Safe Playlist Names", keywords: "navibeat folder separator hyphen normalize rename playlist names trip-hop post-op", tab: 5, section: .sources, musicSubTab: .routing, location: "Settings › Music Sources & Sync › Routing & Sync Rules"),
        // AI Curators & Models
        .init(title: "Gemini, OpenAI & Claude Keys", keywords: "api key model provider chatgpt claude anthropic", tab: 5, section: .aiCurators, location: "Settings › AI Curators & Models"),
        .init(title: "Default to Dual A/B Shootout", keywords: "compare two models", tab: 5, section: .aiCurators, location: "Settings › AI Curators & Models"),
        // Flow & Guardrails
        .init(title: "Custom Exclusions", keywords: "genres excluded blocked country classical holiday instrumental karaoke versions title", tab: 5, section: .dailyPulse, location: "Settings › Flow & Guardrails"),
        .init(title: "Artist Cooldown", keywords: "repeat days cooldown artist history guardrails", tab: 5, section: .dailyPulse, location: "Settings › Flow & Guardrails"),
        .init(title: "Cooldown Bypass", keywords: "repeat days cooldown artist bypass exempt", tab: 5, section: .dailyPulse, location: "Settings › Flow & Guardrails"),
        .init(title: "Weather & Location", keywords: "city forecast", tab: 5, section: .dailyPulse, location: "Settings › Flow & Guardrails"),
        // Fitness & Biometrics
        .init(title: "Equilibrium Bridge (Local & LAN mDNS)", keywords: "equilibrium bridge mdns bonjour lan https tls token pairing token cloud & developer cadence bridge copy token wifi subnet readiness sleep wake hrv rhr workout peloton hevy apple health oura whoop split chip privacy", tab: 5, section: .fitness, location: "Settings › Fitness & Biometrics", publicVisible: false),
        .init(title: "Hevy API Key", keywords: "workout fitness apple health", tab: 5, section: .fitness, location: "Settings › Fitness & Biometrics"),
        .init(title: "Time Padding (Hevy)", keywords: "workout minutes percent buffer", tab: 5, section: .fitness, location: "Settings › Fitness & Biometrics"),
        .init(title: "Oura Ring, WHOOP & Readiness CSV", keywords: "oura whoop readiness csv equilibrium biometric wearable sleep recovery", tab: 5, section: .fitness, location: "Settings › Fitness & Biometrics", publicVisible: false),
        .init(title: "Athlete Profile & Circadian Baselines", keywords: "wake bedtime baseline workout energy vibe", tab: 5, section: .fitness, location: "Settings › Fitness & Biometrics"),
        // Theme, Notifications, Remote Web, Diagnostics, Security
        .init(title: "Time Format", keywords: "12 hour 24 hour clock am pm", tab: 5, section: .themeStudio, location: "Settings › Theme Studio & Palettes"),
        .init(title: "Interface Density (Compact / Comfortable)", keywords: "density compact comfortable padding spacing studio layout aa font scale", tab: 5, section: .themeStudio, location: "Settings › Theme Studio & Palettes"),
        .init(title: "Experience Mode (Essentials / Advanced)", keywords: "essentials advanced lab simple progressive disclosure workspace mode shootout diagnostics", tab: 5, section: .themeStudio, location: "Studio Header (Aa) · Settings Sidebar"),
        .init(title: "Themes & Palettes", keywords: "color appearance custom theme dark light dynamic wallpaper harmony surface tint", tab: 5, section: .themeStudio, location: "Settings › Theme Studio & Palettes"),
        .init(title: "Notifications & Menu Bar Indicators", keywords: "macos notification center alerts banner sound permission test triggers playlist daily cadence hevy remote web menu bar color dot green amber red", tab: 5, section: .notifications, location: "Settings › Notifications"),
        .init(title: "Floating Mini Player & Rating Nudge", keywords: "floating mini player pip always on top unrated track nudge reminder rate last track menu bar auto hide spaces shrink collapse expand hover corner snap drag visual nudge pulse progress bar time remaining", tab: 5, section: .notifications, helpTopic: .floatingPlayer, location: "Settings › Notifications · Menu Bar ⋯"),
        .init(title: "Notification Sound & Triggers", keywords: "mute silent sound alert playlist pushed daily pulse cadence fit", tab: 5, section: .notifications, location: "Settings › Notifications"),
        .init(title: "Host Mode & Remote Mac Client", keywords: "host mode remote client mac companion dedicated server docker daemon 24/7 scheduler pair unpair standalone tls fingerprint", tab: 5, section: .remoteWeb, helpTopic: .remoteWeb, location: "Settings › Remote Web Access"),
        .init(title: "Remote Web Access & Pairing", keywords: "remote web access browser pwa pairing key tailscale lan https device edit permission", tab: 5, section: .remoteWeb, location: "Settings › Remote Web Access"),
        .init(title: "Artwork Cache", keywords: "album art thumbnail purge clean footprint lru", tab: 5, section: .remoteWeb, location: "Settings › Remote Web Access"),
        .init(title: "Diagnostics & Logs", keywords: "tests system log errors", tab: 5, section: .diagnostics, location: "Settings › Diagnostics & Logs"),
        .init(title: "Security, Vault & Backups", keywords: "keychain encrypted credentials backups backup zip", tab: 5, section: .security, location: "Settings › Security, Vault & Backups"),
        .init(title: "View Stored Vault Secrets", keywords: "inspect view reveal copy tokens passwords vault passphrase", tab: 5, section: .security, helpTopic: .security, location: "Settings › Security, Vault & Backups"),
        // Help & Setup Guide (All Topics)
        .init(title: "Help & Setup Guide", keywords: "docs wizard onboarding help guide", tab: 5, section: .help, location: "Settings › Help & Setup Guide"),
        .init(title: "Guide: Music Services & Intelligence Graphs", keywords: "help guide " + HelpTopic.ecosystem.searchKeywords, tab: 5, section: .help, helpTopic: .ecosystem, location: "Help & Setup Guide › Music Services"),
        .init(title: "Guide: Playlists & Generation Archive", keywords: "help guide " + HelpTopic.playlistsArchive.searchKeywords, tab: 5, section: .help, helpTopic: .playlistsArchive, location: "Help & Setup Guide › Playlists & Archive"),
        .init(title: "Guide: Floating Mini Player & Rating Nudge", keywords: "help guide " + HelpTopic.floatingPlayer.searchKeywords, tab: 5, section: .help, helpTopic: .floatingPlayer, location: "Help & Setup Guide › Floating Mini Player"),
        .init(title: "Guide: Bidirectional Ratings Sync & Conflicts", keywords: "help guide " + HelpTopic.ratingsSync.searchKeywords, tab: 5, section: .help, helpTopic: .ratingsSync, location: "Help & Setup Guide › Ratings Sync & Conflicts"),
        .init(title: "Guide: Notifications & Menu Bar Indicators", keywords: "help guide " + HelpTopic.notifications.searchKeywords, tab: 5, section: .help, helpTopic: .notifications, location: "Help & Setup Guide › Notifications"),
        .init(title: "Guide: Flow Auto-Push", keywords: "help guide " + HelpTopic.dailyPulse.searchKeywords, tab: 5, section: .help, helpTopic: .dailyPulse, location: "Help & Setup Guide › Flow"),
        .init(title: "Guide: Vibe Archetypes", keywords: "help guide " + HelpTopic.vibe.searchKeywords, tab: 5, section: .help, helpTopic: .vibe, location: "Help & Setup Guide › Vibe Archetypes"),
        .init(title: "Guide: Picks & Personal Mixes", keywords: "help guide " + HelpTopic.picksMixes.searchKeywords, tab: 5, section: .help, helpTopic: .picksMixes, location: "Help & Setup Guide › Picks & Personal Mixes"),
        .init(title: "Guide: Fit Workout Soundtracks (Hevy)", keywords: "help guide " + HelpTopic.fitWorkouts.searchKeywords, tab: 5, section: .help, helpTopic: .fitWorkouts, location: "Help & Setup Guide › Fit Workouts"),
        .init(title: "Guide: Crate Digger Discovery", keywords: "help guide " + HelpTopic.crateDigger.searchKeywords, tab: 5, section: .help, helpTopic: .crateDigger, location: "Help & Setup Guide › Crate Digger"),
        .init(title: "Guide: AI Curators, Local LLMs & Zero-Key", keywords: "help guide " + HelpTopic.aiCurators.searchKeywords, tab: 5, section: .help, helpTopic: .aiCurators, location: "Help & Setup Guide › AI Curators"),
        .init(title: "Guide: Curation Methods & Strategies", keywords: "help guide " + HelpTopic.curationMethods.searchKeywords, tab: 5, section: .help, helpTopic: .curationMethods, location: "Help & Setup Guide › Curation Methods"),
        .init(title: "Guide: Acoustic Loudness & Skips", keywords: "help guide " + HelpTopic.acoustic.searchKeywords, tab: 5, section: .help, helpTopic: .acoustic, location: "Help & Setup Guide › Acoustic Loudness"),
        .init(title: "Guide: Readiness & Biometrics", keywords: "help guide " + HelpTopic.biometrics.searchKeywords, tab: 5, section: .help, helpTopic: .biometrics, location: "Help & Setup Guide › Biometrics"),
        .init(title: "Guide: Remote Web Access", keywords: "help guide " + HelpTopic.remoteWeb.searchKeywords, tab: 5, section: .help, helpTopic: .remoteWeb, location: "Help & Setup Guide › Remote Web Access"),
        .init(title: "Guide: Security, Vault & Backups", keywords: "help guide " + HelpTopic.security.searchKeywords, tab: 5, section: .help, helpTopic: .security, location: "Help & Setup Guide › Security & Vault"),
        .init(title: "Guide: Theme Studio & Palettes", keywords: "help guide " + HelpTopic.themeStudio.searchKeywords, tab: 5, section: .help, helpTopic: .themeStudio, location: "Help & Setup Guide › Theme Studio"),
        .init(title: "Guide: Apple Music & Playlisty Handoff", keywords: "help guide " + HelpTopic.appleMusic.searchKeywords, tab: 5, section: .help, helpTopic: .appleMusic, location: "Help & Setup Guide › Apple Music & Playlisty"),
        .init(title: "Guide: Diagnostics & Logs", keywords: "help guide " + HelpTopic.diagnostics.searchKeywords, tab: 5, section: .help, helpTopic: .diagnostics, location: "Help & Setup Guide › Diagnostics & Logs"),
        .init(title: "Guide: Keyboard Shortcuts", keywords: "help guide " + HelpTopic.shortcuts.searchKeywords, tab: 5, section: .help, helpTopic: .shortcuts, location: "Help & Setup Guide › Keyboard Shortcuts"),
    ]
}
