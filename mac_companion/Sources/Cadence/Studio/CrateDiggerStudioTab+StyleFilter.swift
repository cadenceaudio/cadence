import SwiftUI

/// Style-tag filtering, merged lens counts, and clickable card style chips for Crate Digger.
extension CrateDiggerStudioTab {
    var availableResultStyles: [(style: String, count: Int)] {
        var counts: [String: (display: String, total: Int)] = [:]
        let allStyleLists: [[String]?] = unownedArtists.map(\.styles) + dormantArtists.map(\.styles)
        for list in allStyleLists {
            guard let list else { continue }
            var seenInCard: Set<String> = []
            for raw in list {
                let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
                let key = trimmed.lowercased()
                guard !trimmed.isEmpty, seenInCard.insert(key).inserted else { continue }
                let prev = counts[key]
                counts[key] = (prev?.display ?? trimmed, (prev?.total ?? 0) + 1)
            }
        }
        return counts.values
            .map { (style: $0.display, count: $0.total) }
            .sorted { $0.count != $1.count ? $0.count > $1.count : $0.style.localizedCaseInsensitiveCompare($1.style) == .orderedAscending }
    }

    @ViewBuilder
    var filterStyleMenu: some View {
        if !availableResultStyles.isEmpty && selectedLens != .wishlist {
            let styles = availableResultStyles
            let total = unownedArtists.count + dormantArtists.count
            Menu {
                Button("All Styles (\(total))") {
                    selectedFilterStyle = "All"
                }
                Divider()
                ForEach(styles, id: \.style) { item in
                    Button("\(item.style) (\(item.count))") {
                        selectedFilterStyle = item.style
                    }
                }
            } label: {
                HStack(spacing: 5) {
                    Image(systemName: "tag")
                        .font(.cadenceSystem(size: 10))
                        .foregroundColor(selectedFilterStyle == "All" ? .cadenceSecondaryText : state.currentTheme.readableAccent)
                    Text(selectedFilterStyle == "All" ? "Style: All" : "Style: \(selectedFilterStyle)")
                        .font(.cadenceSystem(size: 11, weight: selectedFilterStyle == "All" ? .medium : .bold))
                        .lineLimit(1)
                }
                .padding(.horizontal, 9)
                .padding(.vertical, 4.5)
                .background(selectedFilterStyle == "All" ? state.currentTheme.chipSurface : state.currentTheme.actionTint.opacity(0.18))
                .foregroundColor(selectedFilterStyle == "All" ? .cadenceSecondaryText : state.currentTheme.readableAccent)
                .cornerRadius(6)
                .overlay(
                    RoundedRectangle(cornerRadius: 6)
                        .stroke(selectedFilterStyle == "All" ? state.currentTheme.cardBorder(isSelected: false) : state.currentTheme.actionTint.opacity(0.4), lineWidth: 1)
                )
            }
            .menuStyle(.borderlessButton)
            .fixedSize()
            .help("Filter discovered artists by musical style")
        }
    }

    @ViewBuilder
    var appendDiscoveriesTogglePill: some View {
        if !unownedArtists.isEmpty || !dormantArtists.isEmpty {
            Button(action: { appendDiscoveries.toggle() }) {
                HStack(spacing: 4) {
                    Image(systemName: appendDiscoveries ? "plus.circle.fill" : "plus.circle")
                        .font(.cadenceSystem(size: 10.5))
                        .foregroundColor(appendDiscoveries ? state.currentTheme.readableAccent : .cadenceSecondaryText)
                    Text("Add to View")
                        .font(.cadenceSystem(size: 11, weight: appendDiscoveries ? .semibold : .medium))
                        .foregroundColor(appendDiscoveries ? state.currentTheme.readableAccent : .primary)
                        .lineLimit(1)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(appendDiscoveries ? state.currentTheme.actionTint.opacity(0.16) : state.currentTheme.chipSurface)
                .cornerRadius(6)
                .overlay(
                    RoundedRectangle(cornerRadius: 6)
                        .stroke(appendDiscoveries ? state.currentTheme.actionTint.opacity(0.45) : state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                )
            }
            .buttonStyle(.plain)
            .fixedSize()
            .help("Merge new discoveries into the current view instead of replacing them (great for adding one style onto All Preferred).")
        }
    }

    @ViewBuilder
    func styleBadgesRow(_ styles: [String]?) -> some View {
        if let styles, !styles.isEmpty {
            HStack(spacing: 5) {
                Text("Styles:")
                    .font(.cadenceSystem(size: 9, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                ForEach(Array(styles.prefix(3)), id: \.self) { tag in
                    let active = selectedFilterStyle.caseInsensitiveCompare(tag) == .orderedSame
                    Button(action: {
                        selectedFilterStyle = active ? "All" : tag
                    }) {
                        Text(tag)
                            .font(.cadenceSystem(size: 8.5, weight: .semibold))
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1.5)
                            .background(active ? state.currentTheme.actionTint.opacity(0.22) : state.currentTheme.chipSurface)
                            .foregroundColor(active ? state.currentTheme.readableAccent : .cadenceSecondaryText)
                            .cornerRadius(3)
                            .lineLimit(1)
                    }
                    .buttonStyle(.plain)
                    .help(active ? "Clear '\(tag)' filter" : "Filter results by '\(tag)'")
                }
            }
        }
    }

    func matchesSelectedStyle(_ styles: [String]?) -> Bool {
        guard selectedFilterStyle != "All" else { return true }
        guard let styles, !styles.isEmpty else { return false }
        return styles.contains { $0.caseInsensitiveCompare(selectedFilterStyle) == .orderedSame }
    }

    var shouldShowUnowned: Bool {
        selectedLens == .all || selectedLens == .unowned || selectedLens == .roots || selectedLens == .peers || selectedLens == .scions
    }

    var shouldShowDormant: Bool {
        selectedLens == .all || selectedLens == .dormant
    }

    func getFilteredUnowned() -> [UnownedArtistDiscovery] {
        let styleMatched = unownedArtists.filter { matchesSelectedStyle($0.styles) }
        switch selectedLens {
        case .roots: return styleMatched.filter { $0.lineageCategory == "influencer_roots" }
        case .peers: return styleMatched.filter { $0.lineageCategory == "lateral_peer" }
        case .scions: return styleMatched.filter { $0.lineageCategory == "modern_scion" }
        default: return styleMatched
        }
    }

    func getFilteredDormant() -> [DormantArtistRevisit] {
        dormantArtists.filter { matchesSelectedStyle($0.styles) }
    }

    func countForLens(_ lens: DiscoveryLens) -> Int {
        let u = unownedArtists.filter { matchesSelectedStyle($0.styles) }
        let d = dormantArtists.filter { matchesSelectedStyle($0.styles) }
        switch lens {
        case .all: return u.count + d.count
        case .unowned: return u.count
        case .dormant: return d.count
        case .roots: return u.filter { $0.lineageCategory == "influencer_roots" }.count
        case .peers: return u.filter { $0.lineageCategory == "lateral_peer" }.count
        case .scions: return u.filter { $0.lineageCategory == "modern_scion" }.count
        case .wishlist: return wishlistItems.count
        }
    }
}
