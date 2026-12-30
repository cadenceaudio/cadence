import SwiftUI

private struct PushedMixSummary: Identifiable {
    let id: String
    let label: String
    let latestPushedAt: Int?
    let serverEntries: [(id: String, label: String, entry: PersonalMixServerEntry)]
}

extension PersonalMixesView {
    private var pushedMixSummaries: [PushedMixSummary] {
        var grouped: [String: (label: String, entries: [(id: String, label: String, entry: PersonalMixServerEntry)])] = [:]
        for sv in activeMixServers {
            for entry in (cache.mixServerStatus[sv.id] ?? []) {
                let mixLabel = cache.mixes.first(where: { $0.id == entry.mixId })?.label ?? entry.title
                if var existing = grouped[entry.mixId] {
                    existing.entries.append((sv.id, sv.label, entry))
                    grouped[entry.mixId] = existing
                } else {
                    grouped[entry.mixId] = (mixLabel, [(sv.id, sv.label, entry)])
                }
            }
        }
        return grouped.map { mixId, value in
            let latest = value.entries.compactMap(\.entry.pushedAt).filter { $0 > 0 }.max()
            return PushedMixSummary(id: mixId, label: value.label, latestPushedAt: latest, serverEntries: value.entries)
        }
        .sorted { lhs, rhs in
            let lts = lhs.latestPushedAt ?? 0
            let rts = rhs.latestPushedAt ?? 0
            if lts != rts { return lts > rts }
            return lhs.label.localizedCaseInsensitiveCompare(rhs.label) == .orderedAscending
        }
    }

    @ViewBuilder
    var pushedMixesStrip: some View {
        let summaries = pushedMixSummaries
        if !summaries.isEmpty {
            FlowLayout(horizontalSpacing: 6, verticalSpacing: 6) {
                Text("On server:")
                    .font(.caption2.weight(.semibold))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .padding(.vertical, 3)

                ForEach(summaries) { item in
                    let dateLabel = PicksMixDateFormatter.shortLabel(epoch: item.latestPushedAt)
                    let pillText = dateLabel != nil ? "\(item.label) • \(dateLabel!)" : item.label
                    let tooltip = "Last updated on server:\n" + item.serverEntries.map {
                        let when = PicksMixDateFormatter.fullTooltip(epoch: $0.entry.pushedAt) ?? "date unknown"
                        return "\($0.label): \(when)"
                    }.joined(separator: "\n")

                    Button(action: { cache.selectedMixId = item.id }) {
                        HStack(spacing: 4) {
                            Image(systemName: "checkmark.circle.fill")
                                .font(.cadenceSystem(size: 9))
                            Text(pillText)
                                .font(.caption2.weight(.medium))
                                .lineLimit(1)
                                .fixedSize(horizontal: true, vertical: false)
                        }
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3)
                        .background(state.currentTheme.readableAccent.opacity(0.12))
                        .foregroundColor(state.currentTheme.readableAccent)
                        .clipShape(Capsule())
                    }
                    .buttonStyle(.plain)
                    .help("\(tooltip)\n\nClick to select mix")
                }
            }
        }
    }

    var mixRailList: some View {
        VStack(alignment: .leading, spacing: max(5, spacing.innerSpacing - 2)) {
            ForEach(cache.mixes) { mix in
                mixRailRow(mix)
            }
        }
    }

    var mixGrid: some View {
        LazyVGrid(columns: [GridItem(.adaptive(minimum: 155), spacing: spacing.innerSpacing)], spacing: spacing.innerSpacing) {
            ForEach(cache.mixes) { mix in
                mixTile(mix)
            }
        }
    }

    private func matchingServerEntries(for mix: PersonalMixItem) -> [(label: String, entry: PersonalMixServerEntry)] {
        activeMixServers.compactMap { sv -> (label: String, entry: PersonalMixServerEntry)? in
            guard let entry = (cache.mixServerStatus[sv.id] ?? []).first(where: { $0.mixId == mix.id }) else {
                return nil
            }
            return (sv.label, entry)
        }
    }

    private func matchingHelpSuffix(_ matchingEntries: [(label: String, entry: PersonalMixServerEntry)]) -> String {
        guard !matchingEntries.isEmpty else { return "" }
        return "\n" + matchingEntries.map { item in
            let when = PicksMixDateFormatter.fullTooltip(epoch: item.entry.pushedAt) ?? "pushed"
            return "Last updated on \(item.label): \(when)"
        }.joined(separator: " • ")
    }

    private func mixRailRow(_ mix: PersonalMixItem) -> some View {
        let isSelected = mix.id == (cache.selectedMixId ?? cache.mixes.first?.id)
        let matchingEntries = matchingServerEntries(for: mix)
        let baseFooter = mix.ready ? "\(mix.trackCount) tracks" : "Low"
        let footerText = PicksMixDateFormatter.tileFooterText(
            trackText: baseFooter,
            epochs: matchingEntries.map(\.entry.pushedAt),
            fallbackDate: cache.mixesLoadedAt ?? Date()
        )
        let helpSuffix = matchingHelpSuffix(matchingEntries)
        return Button(action: { cache.selectedMixId = mix.id }) {
            HStack(alignment: .center, spacing: 8) {
                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 4) {
                        Text(mix.label)
                            .font(.cadenceSystem(size: 12.5, weight: .semibold))
                            .lineLimit(1)
                        if cache.autoFlags[mix.id] == true {
                            Image(systemName: "arrow.triangle.2.circlepath")
                                .font(.caption2)
                                .foregroundColor(state.currentTheme.readableAccent)
                                .help("Auto-publish enabled")
                        }
                    }
                    Text(mix.subtitle)
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                }
                Spacer(minLength: 4)
                Text(footerText)
                    .font(.caption2.monospacedDigit())
                    .foregroundColor(matchingEntries.isEmpty ? .cadenceSecondaryText : state.currentTheme.readableAccent)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }
            .padding(.horizontal, spacing.compactCardPadding)
            .padding(.vertical, max(6, spacing.compactCardPadding - 2))
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(
                state.currentTheme.shape(for: .nested)
                    .fill(isSelected ? state.currentTheme.readableAccent.opacity(0.14) : state.currentTheme.cardSurface)
            )
            .overlay(
                state.currentTheme.shape(for: .nested)
                    .stroke(state.currentTheme.cardBorder(isSelected: isSelected), lineWidth: isSelected ? 1.5 : 1)
            )
        }
        .buttonStyle(.plain)
        .help("\(mix.title): \(mix.subtitle)\(helpSuffix)")
    }

    private func mixTile(_ mix: PersonalMixItem) -> some View {
        let isSelected = mix.id == (cache.selectedMixId ?? cache.mixes.first?.id)
        let matchingEntries = matchingServerEntries(for: mix)
        let baseFooter = mix.ready ? "\(mix.trackCount) tracks" : "Too few tracks"
        let footerText = PicksMixDateFormatter.tileFooterText(
            trackText: baseFooter,
            epochs: matchingEntries.map(\.entry.pushedAt),
            fallbackDate: cache.mixesLoadedAt ?? Date()
        )
        let helpSuffix = matchingHelpSuffix(matchingEntries)
        return Button(action: { cache.selectedMixId = mix.id }) {
            VStack(alignment: .leading, spacing: 2) {
                HStack {
                    Text(mix.label).font(.cadenceSystem(size: 13, weight: .semibold)).lineLimit(1)
                    Spacer()
                    if cache.autoFlags[mix.id] == true {
                        Image(systemName: "arrow.triangle.2.circlepath")
                            .font(.caption2).foregroundColor(state.currentTheme.readableAccent)
                            .help("Auto-publish enabled")
                    }
                }
                Text(mix.subtitle).font(.caption2).foregroundColor(.cadenceSecondaryText).lineLimit(2)
                Spacer(minLength: 4)
                Text(footerText)
                    .font(.caption2)
                    .foregroundColor(matchingEntries.isEmpty ? .cadenceSecondaryText : state.currentTheme.readableAccent)
                    .lineLimit(1)
            }
            .padding(spacing.compactCardPadding)
            .frame(maxWidth: .infinity, minHeight: 60, alignment: .topLeading)
            .background(
                state.currentTheme.shape(for: .nested)
                    .fill(isSelected ? state.currentTheme.readableAccent.opacity(0.14) : state.currentTheme.cardSurface)
            )
            .overlay(
                state.currentTheme.shape(for: .nested)
                    .stroke(state.currentTheme.cardBorder(isSelected: isSelected), lineWidth: isSelected ? 1.5 : 1)
            )
        }
        .buttonStyle(.plain)
        .help("\(mix.title): \(mix.subtitle)\(helpSuffix)")
    }
}
