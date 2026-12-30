import SwiftUI

/// Collapsible, categorized view for keys stored in the encrypted Credential Vault.
struct VaultKeysCategorizedView: View {
    let keys: [String]
    @ObservedObject private var themeManager = ThemeManager.shared
    @State private var isExpanded: Bool = false

    struct KeyCategory: Identifiable {
        let id: String
        let title: String
        let icon: String
        let tint: Color
        let keys: [String]
    }

    private var categorizedKeys: [KeyCategory] {
        var ai: [String] = []
        var media: [String] = []
        var fitness: [String] = []
        var scrobblers: [String] = []
        var sonic: [String] = []
        var pulse: [String] = []
        var safeguards: [String] = []
        var other: [String] = []

        for k in keys {
            if k.hasPrefix("AI_") || k.hasPrefix("GEMINI_") || k.hasPrefix("OPENAI_") ||
                k.hasPrefix("ANTHROPIC_") || k == "ENABLE_GEMINI" || k == "ENABLE_OPENAI" ||
                k == "ENABLE_ANTHROPIC" || k == "DEFAULT_DUAL_COMPARE" || k == "CURATION_MODE" ||
                k == "CADENCE_LIFECYCLE_MODEL" {
                ai.append(k)
            } else if k.hasPrefix("PLEX_") || k.hasPrefix("NAVIDROME_") || k.hasPrefix("JELLYFIN_") ||
                k == "ENABLE_PLEX" || k == "ENABLE_NAVIDROME" || k == "ENABLE_JELLYFIN" ||
                k == "PUSH_TO_NAVIDROME" || k == "LIBRARY_SOURCE" || k == "ENABLE_RATINGS_SYNC" {
                media.append(k)
            } else if k.hasPrefix("HEVY_") || k.hasPrefix("WHOOP_") || k.hasPrefix("OURA_") ||
                k.hasPrefix("CADENCE_FIT_") {
                fitness.append(k)
            } else if k.hasPrefix("SPOTIFY_") || k.hasPrefix("LASTFM_") || k.hasPrefix("LISTENBRAINZ_") ||
                k == "ENABLE_SPOTIFY" || k == "ENABLE_LASTFM" || k == "ENABLE_LISTENBRAINZ" {
                scrobblers.append(k)
            } else if k.hasPrefix("AUDIOMUSE_") || k == "PREFER_AUDIOMUSE" {
                sonic.append(k)
            } else if k.hasPrefix("DAILY_PULSE_") || k.hasPrefix("PULSE_") || k.hasPrefix("ENABLE_DAILY_PULSE") ||
                k == "ENABLE_LIVING_PULSE" || k == "ENABLE_PULSE_AFTERNOON" || k == "ENABLE_PULSE_EVENING" ||
                k == "ENABLE_STRESS_AWARE_CURATION" || k == "USER_LOCATION" {
                pulse.append(k)
            } else if k == "ARTIST_CAP_POLICY" || k == "ENABLE_COOLDOWN_HISTORY" ||
                k == "ARTIST_COOLDOWN_DAYS" || k == "COOLDOWN_BYPASS_ARTISTS" ||
                k == "ENABLE_PLAYBACK_GUARD" || k == "EXCLUDED_GENRES" ||
                k == "EXCLUDE_INSTRUMENTAL_VERSIONS" ||
                k == "MAX_AI_PLAYLISTS" || k == "AI_PLAYLIST_RETENTION_LIMIT" ||
                k == "MIN_ARTIST_SEPARATION_TRACKS" {
                safeguards.append(k)
            } else {
                other.append(k)
            }
        }

        return [
            KeyCategory(id: "ai", title: "AI & LLM Providers", icon: "sparkles", tint: .purple, keys: ai.sorted()),
            KeyCategory(id: "media", title: "Media Servers (Plex, Navidrome, Jellyfin)", icon: "server.rack", tint: .blue, keys: media.sorted()),
            KeyCategory(id: "fitness", title: "Fitness & Biometrics (Hevy, Whoop, Oura)", icon: "heart.fill", tint: .orange, keys: fitness.sorted()),
            KeyCategory(id: "streaming", title: "Streaming & Scrobblers (Spotify, Last.fm, ListenBrainz)", icon: "waveform", tint: .green, keys: scrobblers.sorted()),
            KeyCategory(id: "sonic", title: "Acoustic & Sonic Analysis (AudioMuse)", icon: "waveform.path.ecg", tint: .mint, keys: sonic.sorted()),
            KeyCategory(id: "pulse", title: "Flow & Scheduling", icon: "clock.fill", tint: .yellow, keys: pulse.sorted()),
            KeyCategory(id: "safeguards", title: "Library Safeguards & Retention", icon: "slider.horizontal.3", tint: .cyan, keys: safeguards.sorted()),
            KeyCategory(id: "other", title: "Other Configuration", icon: "gearshape", tint: .secondary, keys: other.sorted()),
        ].filter { !$0.keys.isEmpty }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 8) {
            // Collapsible Master Header Button
            Button(action: {
                withAnimation(.easeInOut(duration: 0.18)) {
                    isExpanded.toggle()
                }
            }) {
                HStack(spacing: 6) {
                    Image(systemName: "key.fill")
                        .font(.cadenceSystem(size: 9))
                        .foregroundColor(.blue)

                    Text("CONFIGURED KEYS IN VAULT (\(keys.count)):")
                        .font(.cadenceSystem(size: 10, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)

                    Spacer()

                    if !keys.isEmpty {
                        Text("\(categorizedKeys.count) \(categorizedKeys.count == 1 ? "category" : "categories")")
                            .font(.cadenceSystem(size: 9.5, weight: .medium))
                            .foregroundColor(.cadenceSecondaryText)
                            .lineLimit(1)
                            .fixedSize(horizontal: true, vertical: false)
                    }

                    Image(systemName: isExpanded ? "chevron.up" : "chevron.down")
                        .font(.cadenceSystem(size: 9, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)

            if isExpanded {
                if keys.isEmpty {
                    Text("No keys stored yet.")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                        .padding(.vertical, 4)
                } else {
                    VStack(alignment: .leading, spacing: 10) {
                        ForEach(categorizedKeys) { cat in
                            categoryCard(cat)
                        }
                    }
                    .padding(.top, 4)
                }
            }
        }
    }

    private func categoryCard(_ cat: KeyCategory) -> some View {
        VStack(alignment: .leading, spacing: 6) {
            HStack(spacing: 5) {
                Image(systemName: cat.icon)
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(cat.tint)

                Text(cat.title)
                    .font(.cadenceSystem(size: 10, weight: .bold))
                    .foregroundColor(.primary)
                    .lineLimit(1)
                    .minimumScaleFactor(0.9)
                    .help(cat.title)

                Spacer(minLength: 8)

                Text("\(cat.keys.count) \(cat.keys.count == 1 ? "key" : "keys")")
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }

            FlowLayout(spacing: 5) {
                ForEach(cat.keys, id: \.self) { key in
                    HStack(spacing: 3.5) {
                        Image(systemName: "key.fill")
                            .font(.cadenceSystem(size: 7))
                        Text(key)
                            .font(.cadenceSystem(size: 9.5, weight: .medium, design: .monospaced))
                            .lineLimit(1)
                    }
                    .fixedSize(horizontal: true, vertical: false)
                    .padding(.horizontal, 7)
                    .padding(.vertical, 3)
                    .background(Capsule().fill(cat.tint.opacity(0.12)))
                    .foregroundColor(cat.tint)
                }
            }
        }
        .padding(9)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 6).fill(themeManager.activePalette.cardSurface.opacity(0.4)))
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.primary.opacity(0.06), lineWidth: 1))
    }
}
