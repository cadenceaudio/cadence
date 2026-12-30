import SwiftUI

/// Compact relative/short date formatting for pushed Picks & Personal Mixes timestamps.
enum PicksMixDateFormatter {
    private static let monthDayFormatter: DateFormatter = {
        let f = DateFormatter()
        f.setLocalizedDateFormatFromTemplate("MMMd")
        return f
    }()

    private static let monthDayYearFormatter: DateFormatter = {
        let f = DateFormatter()
        f.setLocalizedDateFormatFromTemplate("MMMd yyyy")
        return f
    }()

    private static let fullTooltipFormatter: DateFormatter = {
        let f = DateFormatter()
        f.dateStyle = .medium
        f.timeStyle = .short
        return f
    }()

    static func shortLabel(epoch: Int?) -> String? {
        guard let epoch, epoch > 0 else { return nil }
        let date = Date(timeIntervalSince1970: TimeInterval(epoch))
        let cal = Calendar.current
        if cal.isDateInToday(date) { return "Today" }
        if cal.isDateInYesterday(date) { return "Yesterday" }
        let sameYear = cal.component(.year, from: date) == cal.component(.year, from: Date())
        return sameYear ? monthDayFormatter.string(from: date) : monthDayYearFormatter.string(from: date)
    }

    static func fullTooltip(epoch: Int?) -> String? {
        guard let epoch, epoch > 0 else { return nil }
        return fullTooltipFormatter.string(from: Date(timeIntervalSince1970: TimeInterval(epoch)))
    }

    static func tileFooterText(trackText: String, epochs: [Int?], fallbackDate: Date? = nil) -> String {
        if let latest = epochs.compactMap({ $0 }).filter({ $0 > 0 }).max(),
           let label = shortLabel(epoch: latest) {
            return "\(trackText) • \(label)"
        }
        if !epochs.isEmpty {
            return "\(trackText) • On server"
        }
        if let fallbackDate,
           let label = shortLabel(epoch: Int(fallbackDate.timeIntervalSince1970)) {
            return "\(trackText) • \(label)"
        }
        return trackText
    }
}

/// Shared track row used by both Genre Picks and Personal Mixes detail views.
struct PickMixTrackRow: View {
    let track: CadencePickTrack
    let index: Int
    let repoPath: String

    var body: some View {
        let durS = (track.durationMs ?? 0) / 1000
        let subtitle = [track.artist, track.album].compactMap { $0 }.filter { !$0.isEmpty }.joined(separator: " • ")
        HStack(spacing: 8) {
            Text("\(index + 1)")
                .font(.cadenceSystem(size: 10.5, weight: .bold))
                .foregroundColor(.cadenceSecondaryText)
                .frame(width: 22, alignment: .leading)

            TrackArtworkThumbnail(artist: track.artist, album: track.album, ratingKey: track.ratingKey,
                                  repoPath: repoPath, size: 32)

            VStack(alignment: .leading, spacing: 2) {
                HStack(spacing: 6) {
                    Text(track.title ?? "Untitled")
                        .font(.cadenceSystem(size: 11.5, weight: .semibold))
                        .lineLimit(1)

                    if let r = track.userRating, r > 0 {
                        HStack(spacing: 2) {
                            Image(systemName: "star.fill")
                                .font(.cadenceSystem(size: 7))
                                .foregroundColor(.yellow)
                            Text(String(format: "%.1f", r / 2.0))
                                .font(.cadenceSystem(size: 8, weight: .semibold))
                        }
                    }
                }

                if !subtitle.isEmpty {
                    Text(subtitle)
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                }
            }

            Spacer()

            if durS > 0 {
                Text(String(format: "%d:%02d", durS / 60, durS % 60))
                    .font(.caption2.monospacedDigit())
                    .foregroundColor(.cadenceSecondaryText)
            }
        }
    }
}

/// Unified server status pill for Genre Picks and Personal Mixes.
struct PicksMixStatusPill: View {
    let text: String
    let isPresent: Bool
    let accent: Color
    let tooltip: String

    var body: some View {
        Text(text)
            .font(.caption2)
            .lineLimit(1)
            .padding(.horizontal, 7)
            .padding(.vertical, 3)
            .background((isPresent ? accent : Color.secondary).opacity(isPresent ? 0.14 : 0.12))
            .cornerRadius(8)
            .help(tooltip)
    }
}

/// Shared Send + conditional Remove action bar placed in the detail header.
struct ServerSendRemoveActions: View {
    struct ServerRef: Identifiable {
        let id: String
        let label: String
    }

    struct ExtraRemoveItem: Identifiable {
        let id: String
        let title: String
        let action: () -> Void
    }

    let activeServers: [ServerRef]
    let presentServers: [ServerRef]
    var extraRemoveItems: [ExtraRemoveItem] = []
    var canSend: Bool = true
    var isBusy: Bool = false
    let sendHelp: String
    let onSend: ([String]) -> Void
    let onRemove: ([String], String) -> Void

    var body: some View {
        let presentIds = Set(presentServers.map(\.id))
        let onAllActive = !activeServers.isEmpty && activeServers.allSatisfy { presentIds.contains($0.id) }
        let effectiveHelp = onAllActive
            ? "Rebuilds and updates this playlist in place on your server(s)"
            : sendHelp
        HStack(spacing: 6) {
            if canSend && !activeServers.isEmpty {
                if activeServers.count > 1 {
                    let multiLabel = onAllActive
                        ? (activeServers.count == 2 ? "Update both" : "Update all")
                        : (activeServers.count == 2 ? "Send to both" : "Send to all")
                    Button(multiLabel) {
                        onSend(activeServers.map(\.id))
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.small)
                    .disabled(isBusy)
                }
                ForEach(activeServers) { server in
                    if activeServers.count > 1 {
                        Button(server.label) { onSend([server.id]) }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                            .disabled(isBusy)
                    } else {
                        let singleLabel = onAllActive ? "Update on \(server.label)" : "Send to \(server.label)"
                        Button(singleLabel) { onSend([server.id]) }
                            .buttonStyle(.borderedProminent)
                            .controlSize(.small)
                            .disabled(isBusy)
                    }
                }
            }

            if !presentServers.isEmpty {
                if presentServers.count == 1 && extraRemoveItems.isEmpty, let only = presentServers.first {
                    Button("Remove", role: .destructive) {
                        onRemove([only.id], only.label)
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(isBusy)
                    .help("Remove from \(only.label)")
                } else {
                    Menu("Remove") {
                        ForEach(presentServers) { server in
                            Button("Remove from \(server.label)", role: .destructive) {
                                onRemove([server.id], server.label)
                            }
                        }
                        if presentServers.count > 1 {
                            Button("Remove from all", role: .destructive) {
                                onRemove(presentServers.map(\.id), "all servers")
                            }
                        }
                        if !extraRemoveItems.isEmpty {
                            Divider()
                            ForEach(extraRemoveItems) { item in
                                Button(item.title, role: .destructive, action: item.action)
                            }
                        }
                    }
                    .controlSize(.small)
                    .fixedSize()
                    .disabled(isBusy)
                    .help("Remove this playlist from your server(s)")
                }
            }
        }
        .help(effectiveHelp)
    }
}
