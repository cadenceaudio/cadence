import SwiftUI

/// "Picks": a few genres chosen for right now from the library, browse/preview only.
/// Nothing is written to a server until the user sends a pick. Mirrors `views/genres.js` in the web UI.
public struct CadencePicksStudioTab: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject var cache = PicksCacheStore.shared
    @Environment(\.cadenceStudioSpacing) var spacing

    @State var statusMessage: String?
    @State var removeConfirmTarget: CadencePicksRemoveTarget?
    @State private var subTab: Int = 0
    @State private var showSchedulePopover: Bool = false

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: spacing.innerSpacing) {
                headerRow
                if subTab == 0 {
                    genrePicksToolbar
                    if let note = cache.picksNote {
                        Text(note).font(.caption).foregroundColor(.cadenceSecondaryText)
                    }
                    if let statusMessage {
                        Text(statusMessage).font(.caption).foregroundColor(state.currentTheme.readableAccent)
                    }
                }
            }
            .padding(.horizontal, spacing.outerPadding)
            .padding(.top, spacing.outerPadding)
            .padding(.bottom, max(8, spacing.innerSpacing))

            if subTab == 1 {
                PersonalMixesView(state: state)
            } else if cache.isLoadingPicks && cache.picks.isEmpty {
                ProgressView("Choosing picks for right now…")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .padding(spacing.outerPadding)
            } else {
                genrePicksContent
                    .alert(
                        removeConfirmTarget.map { t in
                            t.genre.map { "Remove \($0) from \(t.label)?" }
                                ?? "Remove all Picks from \(t.label)?"
                        } ?? "",
                        isPresented: Binding(
                            get: { removeConfirmTarget != nil },
                            set: { if !$0 { removeConfirmTarget = nil } }
                        ),
                        presenting: removeConfirmTarget
                    ) { target in
                        Button("Remove", role: .destructive) {
                            removePick(from: target.serverIds, label: target.label, genre: target.genre)
                        }
                        Button("Cancel", role: .cancel) {}
                    } message: { target in
                        Text(target.genre.map {
                            "Deletes the \($0) Picks playlist from \(target.label). This cannot be undone."
                        } ?? "Deletes every Picks playlist from \(target.label). This cannot be undone.")
                    }
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .onAppear { loadPicks(refresh: false) }
    }

    private var headerRow: some View {
        HStack(alignment: .top) {
            VStack(alignment: .leading, spacing: 2) {
                Text(subTab == 0 ? "Picks" : "Personal Mixes").font(.headline).fontWeight(.bold)
                Text(subTab == 0
                     ? "Genres chosen for right now from your library. Nothing is added to your server unless you send one."
                     : "Listening-aware mixes built from your library and play history.")
                    .font(.caption).foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer()
            Picker("", selection: $subTab) {
                Text("Genre Picks").tag(0)
                Text("Personal Mixes").tag(1)
            }
            .pickerStyle(.segmented)
            .labelsHidden()
            .frame(width: 210)
        }
    }

    @ViewBuilder
    private var genrePicksContent: some View {
        let selectedPick = cache.selectedGenre.flatMap { genre in
            cache.picks.first(where: { $0.genre == genre })
        } ?? cache.picks.first

        GeometryReader { geo in
            if geo.size.width >= 900 && state.textScale != .extraLarge {
                HStack(alignment: .top, spacing: spacing.sectionGap) {
                    ScrollView {
                        VStack(alignment: .leading, spacing: spacing.innerSpacing) {
                            pushedPicksStrip
                            picksRailList
                            allGenresDisclosure
                        }
                        .padding(.bottom, spacing.outerPadding)
                    }
                    .frame(width: state.textScale.scaledDimension(272, incrementPerStep: 14))

                    ScrollView {
                        if let pick = selectedPick {
                            pickDetail(pick)
                                .padding(.bottom, spacing.outerPadding)
                        }
                    }
                    .frame(maxWidth: .infinity, alignment: .topLeading)
                }
                .padding(.horizontal, spacing.outerPadding)
                .padding(.top, 4)
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: spacing.sectionGap) {
                        VStack(alignment: .leading, spacing: spacing.innerSpacing) {
                            pushedPicksStrip
                            picksGrid
                        }
                        if let pick = selectedPick {
                            pickDetail(pick)
                        }
                        allGenresDisclosure
                    }
                    .padding(.horizontal, spacing.outerPadding)
                    .padding(.top, 4)
                    .padding(.bottom, spacing.outerPadding)
                }
            }
        }
    }

    private var genrePicksToolbar: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 10) {
                contextChips
                Spacer(minLength: 8)
                toolbarActions
            }
            VStack(alignment: .leading, spacing: 6) {
                contextChips
                HStack {
                    Spacer()
                    toolbarActions
                }
            }
        }
    }

    private var toolbarActions: some View {
        HStack(spacing: 8) {
            schedulePopoverButton

            if cache.picksServerStatus.values.contains(where: { !$0.isEmpty }) {
                Button("Update pushed") { refreshPushedPicksNow() }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .lineLimit(1)
                    .help("Rebuilds and updates all existing Picks playlists on your servers in place")
            }
            if cache.isLoadingPicks && !cache.picks.isEmpty {
                ProgressView().controlSize(.small)
            }
            Button("Refresh") { loadPicks(refresh: true) }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .lineLimit(1)
                .disabled(cache.isLoadingPicks)
                .help("Refresh preview picks only (does not modify playlists on your servers)")
        }
        .fixedSize()
    }

    private var schedulePopoverButton: some View {
        let modeLabel = cache.refreshPushedPicksMode == "off" ? "Off" : cache.refreshPushedPicksMode.capitalized
        return Button(action: { showSchedulePopover.toggle() }) {
            HStack(spacing: 4) {
                Image(systemName: "calendar.badge.clock")
                    .font(.cadenceSystem(size: 10))
                Text(cache.autoPublishDaily ? "Schedule: Daily · \(modeLabel)" : "Schedule: \(modeLabel)")
                    .lineLimit(1)
            }
        }
        .buttonStyle(.bordered)
        .tint(cache.autoPublishDaily ? state.currentTheme.readableAccent : state.currentTheme.buttonBorderTint)
        .controlSize(.small)
        .fixedSize()
        .help("Configure Auto-publish daily and automatic refresh cadence for pushed Picks")
        .popover(isPresented: $showSchedulePopover, arrowEdge: .bottom) {
            VStack(alignment: .leading, spacing: 10) {
                Toggle("Auto-publish daily", isOn: Binding(
                    get: { cache.autoPublishDaily },
                    set: { val in
                        cache.autoPublishDaily = val
                        if cache.picksSettingsLoaded { savePicksAutoSetting("ENABLE_PICKS_AUTOPUBLISH", val) }
                    }
                ))
                .toggleStyle(.switch)
                .controlSize(.small)
                .font(.cadenceSystem(size: 11.5, weight: .medium))

                Text("Once a day after your morning schedule time, sends today's #1 rotating genre pick to your active server(s) and keeps the newest N per your Keep setting.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)

                Divider()

                HStack(spacing: 8) {
                    Text("Refresh pushed:")
                        .font(.cadenceSystem(size: 11, weight: .medium))
                        .foregroundColor(.cadenceSecondaryText)
                    Picker("", selection: Binding(
                        get: { cache.refreshPushedPicksMode },
                        set: { val in
                            cache.refreshPushedPicksMode = val
                            if cache.picksSettingsLoaded { savePicksAutoSetting("PICKS_REFRESH_PUSHED", val) }
                        }
                    )) {
                        Text("Off").tag("off")
                        Text("Weekly").tag("weekly")
                        Text("Daily").tag("daily")
                    }
                    .labelsHidden()
                    .frame(width: 104)
                }

                Text("Automatically updates existing [Continuum] - Picks playlists in place.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)

                Divider()

                Button(action: {
                    showSchedulePopover = false
                    NotificationCenter.default.post(name: Notification.Name("CadenceSelectStudioSection"), object: StudioSection.sources)
                    NotificationCenter.default.post(name: Notification.Name("CadenceSelectMusicSubTab"), object: MusicSourceSubTab.routing)
                }) {
                    HStack(spacing: 5) {
                        Image(systemName: "slider.horizontal.3")
                        Text("Picks Keep & Track Settings…")
                        Spacer()
                        Image(systemName: "arrow.up.right")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                    }
                }
                .buttonStyle(.plain)
                .font(.caption.weight(.medium))
                .foregroundColor(state.currentTheme.actionTint)
            }
            .padding(12)
            .frame(width: 280, alignment: .leading)
        }
    }

    private var contextChips: some View {
        FlowLayout(horizontalSpacing: 6, verticalSpacing: 4) {
            ForEach(contextChipLabels, id: \.self) { label in
                Text(label)
                    .font(.caption2).padding(.horizontal, 8).padding(.vertical, 3)
                    .background(Color.secondary.opacity(0.12)).cornerRadius(10)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }
        }
    }

    private var contextChipLabels: [String] {
        guard let context = cache.context else { return [] }
        return [context.daypart, context.season, context.condition, context.readiness.map { "\($0) readiness" }]
            .compactMap { $0 }.filter { !$0.isEmpty }
    }

    private var allGenresDisclosure: some View {
        DisclosureGroup("All genres (\(cache.allGenres.count))") {
            CadencePicksAllGenresFlow(entries: cache.allGenres)
        }
        .font(.caption).foregroundColor(.cadenceSecondaryText).padding(.top, 4)
    }
}
