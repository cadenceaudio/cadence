import SwiftUI

/// Model representing one artist entry returned by `--get-cooldown-artists`.
struct CooldownArtistItem: Identifiable, Equatable {
    let artist: String
    let lastUsed: String
    let daysRemaining: Int
    var bypassed: Bool

    var id: String { artist.lowercased() }
}

/// Shared formatting helpers for cooldown days and bypass summaries in preview/story cards.
enum ArtistCooldownSummary {
    static var configuredDays: Int {
        let raw = StorageManager.shared.getEnvValue(for: "ARTIST_COOLDOWN_DAYS") ?? "21"
        return max(1, min(90, Int(raw.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 21))
    }

    static var configuredBypassList: [String] {
        let raw = StorageManager.shared.getEnvValue(for: "COOLDOWN_BYPASS_ARTISTS") ?? ""
        return raw
            .split(separator: ",")
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines) }
            .filter { !$0.isEmpty }
    }

    static func defaultSkipSummary() -> String {
        let base = "Fresh tracks selected with \(configuredDays)-day artist cooldown safeguards."
        return formattedSkipSummary(base)
    }

    static func formattedSkipSummary(_ summary: String) -> String {
        let bypass = configuredBypassList
        guard !bypass.isEmpty, !summary.localizedCaseInsensitiveContains("bypassed:") else {
            return summary
        }
        return "\(summary) Bypassed: \(bypass.joined(separator: ", "))."
    }
}

/// Settings view for Artist Cooldown toggle, Cooldown Days stepper, and Artists in Cooldown disclosure.
struct ArtistCooldownView: View {
    @ObservedObject var state: AppStateManager
    @Binding var enableCooldownHistory: Bool
    @Binding var artistCooldownDays: Int
    @Binding var cooldownBypassArtistsStr: String

    @State private var isExpanded: Bool = false
    @State private var isLoading: Bool = false
    @State private var artists: [CooldownArtistItem] = []
    @State private var searchQuery: String = ""

    private let labelWidth: CGFloat = 140

    private var filteredArtists: [CooldownArtistItem] {
        let q = searchQuery.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        guard !q.isEmpty else { return artists }
        return artists.filter { $0.artist.lowercased().contains(q) || $0.lastUsed.lowercased().contains(q) }
    }

    private var bypassSetLower: Set<String> {
        Set(
            cooldownBypassArtistsStr
                .split(separator: ",")
                .map { $0.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() }
                .filter { !$0.isEmpty }
        )
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            cooldownToggleRow
            cooldownDaysGrid
            cooldownDisclosureSection
        }
        .onAppear {
            loadCooldownArtists()
        }
        .onChange(of: artistCooldownDays) { _ in
            if isExpanded { loadCooldownArtists() }
        }
    }

    // MARK: - Subviews

    private var cooldownToggleRow: some View {
        Toggle(isOn: $enableCooldownHistory) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Enforce \(artistCooldownDays)-Day Cooldown History")
                    .font(.subheadline)
                    .fontWeight(.medium)
                    .lineLimit(1)
                    .help("Enforce \(artistCooldownDays)-Day Cooldown History")
                Text("When enabled, tracks, versions, and artists played in recent sessions are placed on cooldown so playlists stay fresh. Disable to repeat favorites without restriction.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var cooldownDaysGrid: some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 6) {
            GridRow {
                Text("Cooldown Days:")
                    .lineLimit(1)
                    .frame(width: labelWidth, alignment: .leading)
                Stepper(value: $artistCooldownDays, in: 1...90) {
                    Text("\(artistCooldownDays) \(artistCooldownDays == 1 ? "day" : "days")")
                        .monospacedDigit()
                        .lineLimit(1)
                        .fixedSize()
                }
                .fixedSize()
                .disabled(!enableCooldownHistory)
                .gridColumnAlignment(.leading)
            }
            GridRow {
                Color.clear.frame(width: labelWidth, height: 0)
                Text("Number of days (1–90) an artist rests after appearing in a curated playlist before returning to the candidate pool.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .multilineTextAlignment(.leading)
                    .fixedSize(horizontal: false, vertical: true)
                    .frame(maxWidth: .infinity, alignment: .leading)
            }
        }
        .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var cooldownDisclosureSection: some View {
        DisclosureGroup(isExpanded: $isExpanded) {
            VStack(alignment: .leading, spacing: 8) {
                searchToolbar
                artistListContent
            }
            .padding(.top, 6)
        } label: {
            disclosureHeader
        }
        .onChange(of: isExpanded) { expanded in
            if expanded { loadCooldownArtists() }
        }
    }

    private var disclosureHeader: some View {
        HStack(spacing: 8) {
            Text("Artists in Cooldown")
                .font(.subheadline)
                .fontWeight(.medium)
                .lineLimit(1)
            Text("\(artists.count) active")
                .font(.caption2.monospacedDigit())
                .foregroundColor(.cadenceSecondaryText)
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(Capsule().fill(Color.primary.opacity(0.07)))
                .lineLimit(1)
                .fixedSize()
            if !bypassSetLower.isEmpty {
                Text("\(bypassSetLower.count) bypassed")
                    .font(.caption2.monospacedDigit())
                    .foregroundColor(.indigo)
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(Capsule().fill(Color.indigo.opacity(0.12)))
                    .lineLimit(1)
                    .fixedSize()
            }
        }
    }

    private var searchToolbar: some View {
        HStack(spacing: 8) {
            HStack(spacing: 6) {
                Image(systemName: "magnifyingglass")
                    .foregroundColor(.cadenceSecondaryText)
                    .font(.caption)
                TextField("Search artists in cooldown…", text: $searchQuery)
                    .textFieldStyle(.plain)
                    .font(.caption)
                if !searchQuery.isEmpty {
                    Button(action: { searchQuery = "" }) {
                        Image(systemName: "xmark.circle.fill")
                            .foregroundColor(.cadenceSecondaryText)
                            .font(.caption)
                    }
                    .buttonStyle(.plain)
                    .help("Clear search filter")
                }
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 5)
            .background(RoundedRectangle(cornerRadius: 6).fill(Color.primary.opacity(0.05)))

            Button(action: { loadCooldownArtists() }) {
                Image(systemName: "arrow.clockwise")
                    .font(.caption)
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(isLoading)
            .help("Refresh artists in cooldown")
        }
    }

    @ViewBuilder
    private var artistListContent: some View {
        if isLoading && artists.isEmpty {
            HStack(spacing: 8) {
                ProgressView().controlSize(.small)
                Text("Loading cooldown history…")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
            }
            .padding(.vertical, 8)
        } else if filteredArtists.isEmpty {
            Text(artists.isEmpty ? "No artists are currently in the cooldown window." : "No artists match '\(searchQuery)'.")
                .font(.caption)
                .foregroundColor(.cadenceSecondaryText)
                .padding(.vertical, 6)
        } else {
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 4) {
                    ForEach(filteredArtists) { item in
                        artistRow(item)
                    }
                }
            }
            .frame(maxHeight: 220)
        }
    }

    private func artistRow(_ item: CooldownArtistItem) -> some View {
        let isBypassed = bypassSetLower.contains(item.artist.lowercased()) || item.bypassed
        return HStack(spacing: 12) {
            Text(item.artist)
                .font(.caption)
                .fontWeight(.medium)
                .lineLimit(1)
                .frame(maxWidth: .infinity, alignment: .leading)
                .help(item.artist)

            Text("Last: \(item.lastUsed)")
                .font(.caption2.monospacedDigit())
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .fixedSize()
                .help("Last used on \(item.lastUsed)")

            Text("\(item.daysRemaining)d left")
                .font(.caption2.monospacedDigit())
                .foregroundColor(isBypassed ? .cadenceSecondaryText : .indigo)
                .padding(.horizontal, 6)
                .padding(.vertical, 2)
                .background(RoundedRectangle(cornerRadius: 4).fill((isBypassed ? Color.secondary : Color.indigo).opacity(0.12)))
                .lineLimit(1)
                .fixedSize()
                .help("\(item.daysRemaining) days remaining in cooldown")

            Toggle(
                "Bypass",
                isOn: Binding(
                    get: { isBypassed },
                    set: { newVal in setBypass(for: item.artist, bypassed: newVal) }
                )
            )
            .toggleStyle(.switch)
            .controlSize(.mini)
            .font(.caption2)
            .lineLimit(1)
            .fixedSize()
            .help("Exempt \(item.artist) from artist cooldown")
        }
        .padding(.horizontal, 8)
        .padding(.vertical, 4)
        .background(RoundedRectangle(cornerRadius: 6).fill(Color.primary.opacity(0.03)))
    }

    // MARK: - IPC Actions

    private func loadCooldownArtists() {
        isLoading = true
        let repoPath = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: repoPath,
                arguments: ["cli_actions.py", "--get-cooldown-artists"]
            )
            var parsed: [CooldownArtistItem] = []
            if res.exitCode == 0,
               let arr = try? JSONSerialization.jsonObject(with: res.data) as? [[String: Any]] {
                for entry in arr {
                    let name = (entry["artist"] as? String) ?? ""
                    guard !name.isEmpty else { continue }
                    let lastUsed = (entry["last_used"] as? String) ?? ""
                    let daysRem = (entry["days_remaining"] as? Int) ?? 1
                    let bypassed = (entry["bypassed"] as? Bool) ?? false
                    parsed.append(CooldownArtistItem(
                        artist: name,
                        lastUsed: lastUsed,
                        daysRemaining: daysRem,
                        bypassed: bypassed
                    ))
                }
            }
            DispatchQueue.main.async {
                self.artists = parsed
                self.isLoading = false
            }
        }
    }

    private func setBypass(for artist: String, bypassed: Bool) {
        let lowerTarget = artist.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        var current = cooldownBypassArtistsStr
            .split(separator: ",")
            .map { $0.trimmingCharacters(in: .whitespacesAndNewlines).lowercased() }
            .filter { !$0.isEmpty }
        current.removeAll { $0 == lowerTarget }
        if bypassed {
            current.append(lowerTarget)
        }
        let updatedStr = current.joined(separator: ", ")
        cooldownBypassArtistsStr = updatedStr
        if let idx = artists.firstIndex(where: { $0.artist.lowercased() == lowerTarget }) {
            artists[idx].bypassed = bypassed
        }
        let repoPath = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            if let data = try? JSONSerialization.data(withJSONObject: current),
               let jsonStr = String(data: data, encoding: .utf8) {
                _ = AppStateManager.runPythonSync(
                    repoPath: repoPath,
                    arguments: ["cli_actions.py", "--set-cooldown-bypass", jsonStr]
                )
            }
        }
    }
}
