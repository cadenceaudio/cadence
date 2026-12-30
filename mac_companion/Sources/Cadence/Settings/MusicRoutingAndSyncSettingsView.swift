import SwiftUI

/// Section 0, Sub-Tab 3: Routing & Sync Rules
/// Contains Primary Music Curation Source, Playlist Publishing Destinations, Rolling Daily Retention,
/// and Bidirectional Ratings Sync (Plex ↔ Navidrome).
public struct MusicRoutingAndSyncSettingsView: View {
    @ObservedObject var state: AppStateManager

    @Binding var librarySource: String
    @Binding var enablePlex: Bool
    @Binding var enableNavidrome: Bool
    @Binding var enableJellyfin: Bool
    @Binding var plexUrl: String
    @Binding var navidromeUrl: String
    let jellyfinUrl: String

    private var enabledIds: Set<String> {
        var ids = Set<String>()
        if enablePlex { ids.insert("plex") }
        if enableNavidrome { ids.insert("navidrome") }
        if enableJellyfin { ids.insert("jellyfin") }
        return ids
    }

    public init(
        state: AppStateManager,
        librarySource: Binding<String>,
        enablePlex: Binding<Bool>,
        enableNavidrome: Binding<Bool>,
        enableJellyfin: Binding<Bool>,
        plexUrl: Binding<String>,
        navidromeUrl: Binding<String>,
        jellyfinUrl: String
    ) {
        self.state = state
        self._librarySource = librarySource
        self._enablePlex = enablePlex
        self._enableNavidrome = enableNavidrome
        self._enableJellyfin = enableJellyfin
        self._plexUrl = plexUrl
        self._navidromeUrl = navidromeUrl
        self.jellyfinUrl = jellyfinUrl
    }

    public var body: some View {
        VStack(spacing: 16) {
            primarySourceCardSection
            publishingDestinationsCardSection
            PlaylistySyncSettingsCard(state: state)
            if enableNavidrome && enablePlex {
                ratingsSyncCardSection
            }
        }
    }

    // MARK: - 1. Primary Music Curation Source
    private var primarySourceCardSection: some View {
        SettingsBubbleCard(
            title: "Main Server (Curation Source)",
            subtitle: "Select which music catalog Continuum indexes, searches, and curates playlists from.",
            icon: "music.note.house.fill",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 10) {
                HStack {
                    Text("Main Server:")
                        .frame(width: 140, alignment: .leading)
                    Picker("", selection: Binding(
                        get: { ServerKind.resolvedMain(requested: librarySource, enabled: enabledIds) },
                        set: { librarySource = $0 }
                    )) {
                        ForEach(ServerKind.allCases.filter { enabledIds.contains($0.rawValue) }) { kind in
                            Text(kind.displayName).tag(kind.rawValue)
                        }
                    }
                    .pickerStyle(.segmented)
                    .onChange(of: librarySource) { newVal in
                        state.setLibrarySource(newVal)
                    }
                }

                Text(mainServerBlurb)
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var mainServerBlurb: String {
        switch ServerKind(rawValue: ServerKind.resolvedMain(requested: librarySource, enabled: enabledIds)) ?? .plex {
        case .navidrome: return "Navidrome Main: curates from your self-hosted Navidrome server using OpenSubsonic tags and AudioMuse AI similarity."
        case .jellyfin: return "Jellyfin Main: curates from your Jellyfin music library. Jellyfin has no star ratings, so rating-based filters see its tracks as unrated."
        case .plex: return "Plex Main: curates from your local Plex Media Server catalog with high-dimensional Sonic Analysis."
        }
    }

    // MARK: - Destination row

    private func destinationRow(_ kind: ServerKind, enabled: Bool, url: String, isOn: Bool,
                                setOn: @escaping (Bool) -> Void, blurb: String) -> some View {
        HStack(alignment: .top, spacing: 12) {
            Toggle("", isOn: Binding(get: { isOn }, set: setOn))
                .labelsHidden()
                .disabled(!enabled)

            VStack(alignment: .leading, spacing: 3) {
                HStack {
                    Text(kind.displayName)
                        .font(.cadenceSystem(size: 13, weight: .semibold))
                        .lineLimit(1)
                    if enabled {
                        Text("• \(url.isEmpty ? "Connected" : url)")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .lineLimit(1)
                            .truncationMode(.middle)
                            .help(url)
                    } else {
                        Text("• (Integration disabled)")
                            .font(.caption2)
                            .foregroundColor(.orange)
                    }
                }
                Text(blurb)
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    // MARK: - 2. Playlist Publishing Destinations & Rolling Retention
    private var publishingDestinationsCardSection: some View {
        SettingsBubbleCard(
            title: "Playlist Publishing Destinations",
            subtitle: "Select which connected music servers receive your curated playlists (Flow, AI DJ, and Workouts).",
            icon: "arrow.triangle.branch",
            accentColor: .indigo
        ) {
            VStack(alignment: .leading, spacing: 14) {
                destinationRow(.plex, enabled: enablePlex, url: plexUrl, isOn: state.pushToPlex,
                               setOn: { state.setPushToPlex($0) },
                               blurb: "Publishes playlists directly to Plex Media Server with automatic rolling daily retention.")
                Divider().opacity(0.4)
                destinationRow(.navidrome, enabled: enableNavidrome, url: navidromeUrl, isOn: state.pushToNavidrome,
                               setOn: { state.setPushToNavidrome($0) },
                               blurb: "Publishes playlists directly to your self-hosted Navidrome server via Subsonic REST API with rolling retention.")
                Divider().opacity(0.4)
                destinationRow(.jellyfin, enabled: enableJellyfin, url: jellyfinUrl, isOn: state.jellyfin.pushEnabled,
                               setOn: { state.setPushToJellyfin($0) },
                               blurb: "Publishes playlists to your Jellyfin server with rolling daily retention.")

                Divider().opacity(0.6)

                // Rolling Retention Setting
                HStack(spacing: 12) {
                    Image(systemName: "clock.arrow.circlepath")
                        .foregroundColor(.indigo)
                        .font(.cadenceSystem(size: 14))

                    VStack(alignment: .leading, spacing: 2) {
                        Text(state.isRollingDailyLifecycle
                            ? "Rolling Daily Retention ([Continuum] - Daily)"
                            : (state.isEvergreenShiftsLifecycle
                                ? "Flow Retention (Evergreen Shifts)"
                                : "Flow Retention (Continuous Mode)"))
                            .font(.cadenceSystem(size: 12, weight: .semibold))
                        Text(state.isRollingDailyLifecycle
                            ? "Automatically keeps the newest [Continuum] - Daily • <Day> mixes and prunes older ones across all active destinations."
                            : (state.isEvergreenShiftsLifecycle
                                ? "Maintains [Continuum] - Flow · Morning, · Afternoon, and · Evening in-place across active destinations (3 playlists retained)."
                                : "Updates a single [Continuum] - Flow playlist in-place across active destinations (1 playlist retained)."))
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                    }

                    Spacer()

                    if state.isRollingDailyLifecycle {
                        HStack(spacing: 8) {
                            Button(action: {
                                if state.dailyPulseRetentionDays > 1 {
                                    state.setDailyPulseRetentionDays(state.dailyPulseRetentionDays - 1)
                                }
                            }) {
                                Image(systemName: "minus")
                                    .font(.caption2)
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.mini)
                            .disabled(state.dailyPulseRetentionDays <= 1)

                            Text("\(state.dailyPulseRetentionDays) days")
                                .font(.cadenceSystem(size: 12, weight: .bold, design: .monospaced))
                                .frame(width: 55, alignment: .center)

                            Button(action: {
                                if state.dailyPulseRetentionDays < 30 {
                                    state.setDailyPulseRetentionDays(state.dailyPulseRetentionDays + 1)
                                }
                            }) {
                                Image(systemName: "plus")
                                    .font(.caption2)
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.mini)
                            .disabled(state.dailyPulseRetentionDays >= 30)
                        }
                    } else {
                        Text("In-Place (1 mix)")
                            .font(.cadenceSystem(size: 11, weight: .semibold, design: .monospaced))
                            .foregroundColor(state.currentTheme.actionTint)
                            .padding(.horizontal, 8)
                            .padding(.vertical, 3)
                            .background(RoundedRectangle(cornerRadius: 6).fill(state.currentTheme.actionTint.opacity(0.12)))
                    }
                }
                .padding(8)
                .background(Color.secondary.opacity(0.06))
                .cornerRadius(8)

                Divider().opacity(0.4)
                CadencePicksSettingsSection(state: state)
                    .padding(8)
                    .background(Color.secondary.opacity(0.06))
                    .cornerRadius(8)

                PersonalMixesSettingsSection(state: state)
                    .padding(8)
                    .background(Color.secondary.opacity(0.06))
                    .cornerRadius(8)

                // Rolling Non-Daily AI Playlist Retention Setting
                HStack(spacing: 12) {
                    Image(systemName: "sparkles.rectangle.stack")
                        .foregroundColor(.purple)
                        .font(.cadenceSystem(size: 14))

                    VStack(alignment: .leading, spacing: 2) {
                        Text("Rolling AI Playlist Retention")
                            .font(.cadenceSystem(size: 12, weight: .semibold))
                        Text("Automatically keeps newest [Continuum AI] & [Continuum Fit] mixes and prunes older ones across servers.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                    }

                    Spacer()

                    HStack(spacing: 8) {
                        Button(action: {
                            if state.aiPlaylistRetentionLimit > 5 {
                                state.setAIPlaylistRetentionLimit(state.aiPlaylistRetentionLimit - 5)
                            }
                        }) {
                            Image(systemName: "minus")
                                .font(.caption2)
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.mini)
                        .disabled(state.aiPlaylistRetentionLimit <= 5)

                        Text(state.aiPlaylistRetentionLimit == 0 ? "Off" : "\(state.aiPlaylistRetentionLimit) sets")
                            .font(.cadenceSystem(size: 12, weight: .bold, design: .monospaced))
                            .frame(width: 65, alignment: .center)

                        Button(action: {
                            if state.aiPlaylistRetentionLimit < 100 {
                                state.setAIPlaylistRetentionLimit(state.aiPlaylistRetentionLimit + 5)
                            }
                        }) {
                            Image(systemName: "plus")
                                .font(.caption2)
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.mini)
                        .disabled(state.aiPlaylistRetentionLimit >= 100)
                    }
                }
                .padding(8)
                .background(Color.secondary.opacity(0.06))
                .cornerRadius(8)

                PlaylistTitleNormalizationSection(state: state)
                    .padding(8)
                    .background(Color.secondary.opacity(0.06))
                    .cornerRadius(8)
            }
        }
    }

    // MARK: - 3. Bidirectional Ratings Sync (Plex ↔ Navidrome)
    private var ratingsSyncCardSection: some View {
        SettingsBubbleCard(
            title: "Bidirectional Ratings Sync (Plex ↔ Navidrome)",
            subtitle: "Seamless non-destructive ratings and favorites synchronization via Subsonic & Plex REST APIs.",
            icon: "arrow.triangle.swap",
            accentColor: .indigo,
            actions: {
                HStack(spacing: 8) {
                    HelpSheetButton(state: state, topic: .ratingsSync)
                    Button(action: {
                        state.syncRatingsNow(dryRun: true)
                    }) {
                        Text("Preview Changes")
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(state.isSyncingRatings)

                    Button(action: {
                        state.syncRatingsNow(dryRun: false)
                    }) {
                        HStack(spacing: 4) {
                            if state.isSyncingRatings {
                                ProgressView().controlSize(.mini)
                            } else {
                                Image(systemName: "bolt.fill")
                            }
                            Text(state.isSyncingRatings ? "Syncing..." : "Sync Ratings Now")
                        }
                    }
                    .buttonStyle(.borderedProminent)
                    .tint(.indigo)
                    .controlSize(.small)
                    .disabled(state.isSyncingRatings)
                }
            }
        ) {
            VStack(alignment: .leading, spacing: 12) {
                Toggle(isOn: Binding(
                    get: { state.ratingsSyncStatus.syncEnabled },
                    set: { state.setEnableRatingsSync($0) }
                )) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Enable Bidirectional Ratings Sync")
                            .font(.subheadline)
                            .fontWeight(.semibold)
                        Text("Follows a non-destructive 'fill-missing' policy. Only missing ratings are populated; existing ratings in both systems are never overwritten.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                    }
                }

                Divider().opacity(0.5)

                HStack(spacing: 24) {
                    HStack(spacing: 6) {
                        Image(systemName: "server.rack")
                            .foregroundColor(.orange)
                        VStack(alignment: .leading, spacing: 1) {
                            Text("Plex Rated Tracks")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                            Text("\(state.ratingsSyncStatus.plexRatedCount > 0 ? state.ratingsSyncStatus.plexRatedCount.formatted() : state.libraryStats.ratedTracks.formatted()) ★")
                                .font(.cadenceSystem(size: 13, weight: .bold))
                        }
                    }

                    Image(systemName: "arrow.left.and.right")
                        .foregroundColor(.cadenceSecondaryText)
                        .font(.cadenceSystem(size: 12))

                    HStack(spacing: 6) {
                        Image(systemName: "wave.3.forward.circle")
                            .foregroundColor(.cyan)
                        VStack(alignment: .leading, spacing: 1) {
                            Text("Navidrome Rated")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                            Text("\(state.ratingsSyncStatus.navidromeRatedCount > 0 ? state.ratingsSyncStatus.navidromeRatedCount.formatted() : state.navidromeStats.ratedTracks.formatted()) ★")
                                .font(.cadenceSystem(size: 13, weight: .bold))
                        }
                    }

                    HStack(spacing: 6) {
                        Image(systemName: "heart.fill")
                            .foregroundColor(.pink)
                        VStack(alignment: .leading, spacing: 1) {
                            Text("Navidrome Starred")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                            Text("\(state.ratingsSyncStatus.navidromeStarredCount > 0 ? state.ratingsSyncStatus.navidromeStarredCount.formatted() : state.navidromeStats.starredTracks.formatted()) ♥")
                                .font(.cadenceSystem(size: 13, weight: .bold))
                        }
                    }

                    Spacer()
                }

                if !state.ratingsSyncStatus.lastSyncSummary.isEmpty {
                    HStack(spacing: 4) {
                        Image(systemName: "checkmark.circle.fill")
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(.green)
                        Text("Last sync: \(state.ratingsSyncStatus.lastSyncSummary)")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                            .help(state.ratingsSyncStatus.lastSyncSummary)
                    }
                    .padding(.top, 1)
                }

                RatingsSyncPreviewPanel(state: state)
            }
        }
    }
}
