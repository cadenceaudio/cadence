import SwiftUI

/// Listening-aware Personal Mixes view embedded inside the Picks Studio tab,
/// aligned 1:1 with Genre Picks' responsive master-detail split pane.
public struct PersonalMixesView: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject var cache = PicksCacheStore.shared
    @ObservedObject var jobCenter = BackgroundJobCenter.shared
    @Environment(\.cadenceStudioSpacing) var spacing

    @State var statusMessage: String?
    @State var removeTarget: PersonalMixRemoveTarget?
    @State private var showSchedulePopover: Bool = false

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            VStack(alignment: .leading, spacing: spacing.innerSpacing) {
                toolbarRow
                if let note = cache.mixNote {
                    Text(note).font(.caption).foregroundColor(.cadenceSecondaryText)
                }
                if let statusMessage {
                    Text(statusMessage).font(.caption).foregroundColor(state.currentTheme.readableAccent)
                }
            }
            .padding(.horizontal, spacing.outerPadding)
            .padding(.bottom, max(8, spacing.innerSpacing))

            if cache.isLoadingMixes && cache.mixes.isEmpty {
                ProgressView("Building Personal Mixes…")
                    .frame(maxWidth: .infinity, maxHeight: .infinity)
                    .padding(spacing.outerPadding)
            } else {
                mixesContent
            }
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .onAppear { loadMixes(force: false) }
        .alert(
            removeTarget.map { "Remove \($0.mixTitle) from \($0.serverLabel)?" } ?? "",
            isPresented: Binding(
                get: { removeTarget != nil },
                set: { if !$0 { removeTarget = nil } }
            ),
            presenting: removeTarget
        ) { target in
            Button("Remove", role: .destructive) {
                removeMix(target.mixId, from: target.serverIds, label: target.serverLabel)
            }
            Button("Cancel", role: .cancel) {}
        } message: { target in
            Text("Deletes this Personal Mix playlist from \(target.serverLabel). This cannot be undone.")
        }
    }

    @ViewBuilder
    private var mixesContent: some View {
        let selectedMix = cache.selectedMixId.flatMap { id in
            cache.mixes.first(where: { $0.id == id })
        } ?? cache.mixes.first

        GeometryReader { geo in
            if geo.size.width >= 900 && state.textScale != .extraLarge {
                HStack(alignment: .top, spacing: spacing.sectionGap) {
                    ScrollView {
                        VStack(alignment: .leading, spacing: spacing.innerSpacing) {
                            pushedMixesStrip
                            mixRailList
                        }
                        .padding(.bottom, spacing.outerPadding)
                    }
                    .frame(width: state.textScale.scaledDimension(272, incrementPerStep: 14))

                    ScrollView {
                        if let mix = selectedMix {
                            mixDetail(mix)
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
                            pushedMixesStrip
                            mixGrid
                        }
                        if let mix = selectedMix {
                            mixDetail(mix)
                        }
                    }
                    .padding(.horizontal, spacing.outerPadding)
                    .padding(.top, 4)
                    .padding(.bottom, spacing.outerPadding)
                }
            }
        }
    }

    private var toolbarRow: some View {
        ViewThatFits(in: .horizontal) {
            HStack(spacing: 10) {
                signalChips
                Spacer(minLength: 8)
                toolbarActions
            }
            VStack(alignment: .leading, spacing: 6) {
                signalChips
                HStack {
                    Spacer()
                    toolbarActions
                }
            }
        }
    }

    private var signalChips: some View {
        FlowLayout(horizontalSpacing: 6, verticalSpacing: 4) {
            if !cache.historySources.isEmpty {
                ForEach(cache.historySources, id: \.self) { src in
                    Text(src)
                        .font(.caption2).padding(.horizontal, 8).padding(.vertical, 3)
                        .background(Color.secondary.opacity(0.12)).cornerRadius(10)
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
            } else {
                let serverSubtitle = state.activeMusicServers.isEmpty
                    ? "Enable a music server in Settings to publish."
                    : "Updates in place on \(state.enabledServersSummary)."
                Text(serverSubtitle)
                    .font(.caption).foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
            }
        }
    }

    private var toolbarActions: some View {
        HStack(spacing: 8) {
            schedulePopoverButton

            if cache.mixServerStatus.values.contains(where: { !$0.isEmpty }) {
                Button("Update pushed") { refreshPushedMixesNow() }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .lineLimit(1)
                    .help("Rebuilds and updates all existing Personal Mix playlists on your servers in place")
            }
            if cache.isLoadingMixes && !cache.mixes.isEmpty {
                ProgressView().controlSize(.small)
            }
            Button("Rotate Daily Mix") {
                cache.dailyMixOffset += 1
                loadMixes(force: true)
            }
            .buttonStyle(.bordered).controlSize(.small).lineLimit(1)
            .disabled(cache.isLoadingMixes)

            Button("Refresh") { loadMixes(force: true) }
                .buttonStyle(.bordered).controlSize(.small).lineLimit(1)
                .disabled(cache.isLoadingMixes)
                .help("Refresh preview mixes only (does not modify playlists on your servers)")
        }
        .fixedSize()
    }

    private var schedulePopoverButton: some View {
        let modeLabel = cache.refreshPushedMixesMode == "off" ? "Off" : cache.refreshPushedMixesMode.capitalized
        return Button(action: { showSchedulePopover.toggle() }) {
            HStack(spacing: 4) {
                Image(systemName: "calendar.badge.clock")
                    .font(.cadenceSystem(size: 10))
                Text("Schedule: \(modeLabel)")
                    .lineLimit(1)
            }
        }
        .buttonStyle(.bordered)
        .tint(cache.refreshPushedMixesMode != "off" ? state.currentTheme.readableAccent : state.currentTheme.buttonBorderTint)
        .controlSize(.small)
        .fixedSize()
        .help("Configure automatic refresh cadence for pushed Personal Mixes")
        .popover(isPresented: $showSchedulePopover, arrowEdge: .bottom) {
            VStack(alignment: .leading, spacing: 10) {
                HStack(spacing: 8) {
                    Text("Refresh pushed:")
                        .font(.cadenceSystem(size: 11, weight: .medium))
                        .foregroundColor(.cadenceSecondaryText)
                    Picker("", selection: Binding(
                        get: { cache.refreshPushedMixesMode },
                        set: { val in
                            cache.refreshPushedMixesMode = val
                            if cache.mixSettingsLoaded { saveSetting("PERSONAL_MIX_REFRESH_PUSHED", val) }
                        }
                    )) {
                        Text("Off").tag("off")
                        Text("Weekly").tag("weekly")
                        Text("Daily").tag("daily")
                    }
                    .labelsHidden()
                    .frame(width: 104)
                }

                Text("Sets the cadence for auto-published mixes (defaults to Weekly when Off) and refreshes other pushed Personal Mixes in place after your morning schedule time.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(12)
            .frame(width: 260, alignment: .leading)
        }
    }

    private func mixDetail(_ mix: PersonalMixItem) -> some View {
        VStack(alignment: .leading, spacing: spacing.innerSpacing) {
            detailHeader(mix)
            placementRow(mix)
            if !mix.badges.isEmpty {
                FlowLayout(horizontalSpacing: 6, verticalSpacing: 4) {
                    ForEach(mix.badges, id: \.self) { badge in
                        Text(badge).font(.caption2).padding(.horizontal, 7).padding(.vertical, 2)
                            .background(Color.secondary.opacity(0.12)).cornerRadius(8)
                    }
                }
            }
            ForEach(Array(mix.tracks.enumerated()), id: \.element.id) { idx, track in
                PickMixTrackRow(track: track, index: idx, repoPath: state.repoPath)
                Divider().opacity(0.3)
            }
        }
        .padding(spacing.cardPadding)
        .artTintedSurface(
            artist: mix.tracks.first?.artist,
            album: mix.tracks.first?.album,
            ratingKey: mix.tracks.first?.ratingKey,
            state: state,
            baseColor: state.currentTheme.cardSurface
        )
        .clipShape(state.currentTheme.shape(for: .card))
        .overlay(
            state.currentTheme.shape(for: .card)
                .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
        )
    }

    private func detailHeader(_ mix: PersonalMixItem) -> some View {
        let active = activeMixServers.map { ServerSendRemoveActions.ServerRef(id: $0.id, label: $0.label) }
        let present = activeMixServers.compactMap { sv -> ServerSendRemoveActions.ServerRef? in
            let has = (cache.mixServerStatus[sv.id] ?? []).contains { $0.mixId == mix.id }
            return has ? ServerSendRemoveActions.ServerRef(id: sv.id, label: sv.label) : nil
        }
        let autoCadence = (mix.id == "daily_mix" || cache.refreshPushedMixesMode != "daily") ? "Weekly" : "Daily"
        let autoBinding = Binding<Bool>(
            get: { cache.autoFlags[mix.id] ?? false },
            set: { setAutoFlag(mix.id, enabled: $0) }
        )
        return ViewThatFits(in: .horizontal) {
            HStack(alignment: .top, spacing: 10) {
                detailTitleBlock(mix)
                Spacer(minLength: 8)
                HStack(spacing: 8) {
                    Toggle("Auto-publish (\(autoCadence))", isOn: autoBinding)
                        .toggleStyle(.switch).controlSize(.small)
                        .font(.caption)
                        .lineLimit(1)
                        .help("Automatically updates \(mix.title) on active servers (\(autoCadence.lowercased()), after your morning schedule time)")
                    ServerSendRemoveActions(
                        activeServers: active,
                        presentServers: present,
                        canSend: mix.ready,
                        isBusy: isMixBusy(mix.id),
                        sendHelp: "Updates \(mix.title) in place on that server",
                        onSend: { publishMix(mix.id, to: $0) },
                        onRemove: { ids, label in
                            removeTarget = PersonalMixRemoveTarget(
                                id: "\(mix.id)-\(ids.joined(separator: ","))",
                                mixId: mix.id,
                                mixTitle: mix.label,
                                serverIds: ids,
                                serverLabel: label
                            )
                        }
                    )
                }
                .fixedSize()
            }
            VStack(alignment: .leading, spacing: 8) {
                detailTitleBlock(mix)
                FlowLayout(horizontalSpacing: 8, verticalSpacing: 6) {
                    Toggle("Auto-publish (\(autoCadence))", isOn: autoBinding)
                        .toggleStyle(.switch).controlSize(.small)
                        .font(.caption)
                        .lineLimit(1)
                        .help("Automatically updates \(mix.title) on active servers (\(autoCadence.lowercased()), after your morning schedule time)")
                    ServerSendRemoveActions(
                        activeServers: active,
                        presentServers: present,
                        canSend: mix.ready,
                        isBusy: isMixBusy(mix.id),
                        sendHelp: "Updates \(mix.title) in place on that server",
                        onSend: { publishMix(mix.id, to: $0) },
                        onRemove: { ids, label in
                            removeTarget = PersonalMixRemoveTarget(
                                id: "\(mix.id)-\(ids.joined(separator: ","))",
                                mixId: mix.id,
                                mixTitle: mix.label,
                                serverIds: ids,
                                serverLabel: label
                            )
                        }
                    )
                }
            }
        }
    }

    private func detailTitleBlock(_ mix: PersonalMixItem) -> some View {
        VStack(alignment: .leading, spacing: 2) {
            Text(mix.label).font(.cadenceSystem(size: 14, weight: .bold))
                .help(mix.title)
            Text("\(mix.trackCount) tracks • \(mix.subtitle)")
                .font(.caption).foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func placementRow(_ mix: PersonalMixItem) -> some View {
        FlowLayout(horizontalSpacing: 8, verticalSpacing: 6) {
            ForEach(activeMixServers, id: \.id) { sv in
                let match = (cache.mixServerStatus[sv.id] ?? []).first { $0.mixId == mix.id }
                let labelText: String = {
                    guard let match else { return "Not on \(sv.label)" }
                    if let d = PicksMixDateFormatter.shortLabel(epoch: match.pushedAt) {
                        return "On \(sv.label) • Updated \(d)"
                    }
                    return "On \(sv.label)"
                }()
                let tooltipText: String = {
                    guard let match else { return "\(mix.title) is not on \(sv.label)" }
                    if let full = PicksMixDateFormatter.fullTooltip(epoch: match.pushedAt) {
                        return "\(mix.title) — last updated on \(sv.label): \(full)"
                    }
                    return "\(mix.title) is on \(sv.label)"
                }()
                PicksMixStatusPill(
                    text: labelText,
                    isPresent: match != nil,
                    accent: state.currentTheme.readableAccent,
                    tooltip: tooltipText
                )
            }
        }
    }
}
