import SwiftUI

public struct RatingsSyncPreviewPanel: View {
    @ObservedObject var state: AppStateManager

    @State private var showConflicts = true
    @State private var showAmbiguous = false

    public var body: some View {
        let preview = state.ratingsSyncDetails.preview
        let conflicts = preview?.conflicts ?? state.ratingsSyncDetails.lastConflicts
        let ambiguous = preview?.ambiguousItems ?? state.ratingsSyncDetails.lastAmbiguous
        let counts = preview?.counts ?? state.ratingsSyncDetails.lastCounts
        let hasPendingConflictFlag = (state.ratingsSyncStatus.status == "conflicts" || counts.conflicts > 0)

        VStack(alignment: .leading, spacing: 10) {
            if let preview {
                previewCard(preview)
            }

            if !conflicts.isEmpty {
                conflictsDisclosure(conflicts)
            } else if hasPendingConflictFlag {
                missingConflictsBanner
            }

            if !ambiguous.isEmpty {
                ambiguousDisclosure(ambiguous)
            }

            if counts.clearsBlocked > 0 || counts.unmatched > 0 {
                countsFooter(counts)
            }
        }
        .onAppear {
            if conflicts.isEmpty && hasPendingConflictFlag && !state.isSyncingRatings {
                state.syncRatingsNow(dryRun: true)
            }
        }
    }

    private var missingConflictsBanner: some View {
        HStack(spacing: 10) {
            Image(systemName: "exclamationmark.triangle.fill")
                .foregroundColor(.orange)
            Text("Ratings sync conflicts were detected between Plex and Navidrome.")
                .font(.caption)
                .foregroundColor(.primary)
                .fixedSize(horizontal: false, vertical: true)
            Spacer()
            Button("Load Conflict Tracks") {
                state.syncRatingsNow(dryRun: true)
            }
            .buttonStyle(.borderedProminent)
            .tint(.orange)
            .controlSize(.small)
            .disabled(state.isSyncingRatings)
        }
        .padding(10)
        .background(Color.orange.opacity(0.12))
        .cornerRadius(8)
    }

    private func previewCard(_ preview: RatingsSyncPreviewResult) -> some View {
        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 8) {
                Label("Preview (Nothing Written Yet)", systemImage: "eye")
                    .font(.caption.weight(.semibold))
                    .foregroundColor(state.currentTheme.readableAccent)
                    .lineLimit(1)
                Spacer()
                Button("Dismiss") { state.dismissRatingsSyncPreview() }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                Button("Apply Changes") { state.syncRatingsNow(dryRun: false) }
                    .buttonStyle(.borderedProminent)
                    .tint(.indigo)
                    .controlSize(.small)
                    .disabled(state.isSyncingRatings || (preview.plexToNavidromeCount == 0 && preview.navidromeToPlexCount == 0))
            }

            Text(preview.summary)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)

            if preview.changes.isEmpty {
                Text("No pending rating writes — both libraries agree.")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
            } else {
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 5) {
                        ForEach(preview.changes) { change in
                            HStack(spacing: 8) {
                                Text(change.directionLabel)
                                    .font(.caption2.weight(.semibold))
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 2)
                                    .background(state.currentTheme.readableAccent.opacity(0.14))
                                    .cornerRadius(4)
                                    .fixedSize()
                                Text(change.artist.isEmpty ? change.title : "\(change.artist) — \(change.title)")
                                    .font(.caption)
                                    .lineLimit(1)
                                    .help(change.artist.isEmpty ? change.title : "\(change.artist) — \(change.title)")
                                Spacer()
                                Text(change.ratingLabel)
                                    .font(.caption.monospacedDigit().weight(.semibold))
                                    .foregroundColor(change.stars <= 0 ? .orange : .primary)
                                    .fixedSize()
                            }
                        }
                    }
                }
                .frame(maxHeight: 165)
            }
        }
        .padding(10)
        .background(state.currentTheme.readableAccent.opacity(0.06))
        .cornerRadius(8)
    }

    private func conflictsDisclosure(_ conflicts: [RatingsSyncConflictItem]) -> some View {
        DisclosureGroup("Conflicts (\(conflicts.count))", isExpanded: $showConflicts) {
            VStack(alignment: .leading, spacing: 6) {
                Text("Both Plex and Navidrome have different star ratings for these tracks. Click Keep Plex or Keep Nav on each row to apply that server's rating to both libraries.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 5) {
                        ForEach(conflicts) { item in
                            HStack(spacing: 8) {
                                Text(item.artist.isEmpty ? item.title : "\(item.artist) — \(item.title)")
                                    .font(.caption)
                                    .lineLimit(1)
                                    .help(item.artist.isEmpty ? item.title : "\(item.artist) — \(item.title)")
                                Spacer()
                                Text("Plex \(item.plexStarsLabel) · Nav \(item.navidromeStars)★")
                                    .font(.caption2.monospacedDigit())
                                    .foregroundColor(.orange)
                                    .fixedSize()
                                Button("Keep Plex") {
                                    state.resolveRatingsConflict(item, winner: "plex")
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.mini)
                                .disabled(state.isSyncingRatings)
                                .help("Apply Plex's \(item.plexStarsLabel) rating to Navidrome")
                                Button("Keep Nav") {
                                    state.resolveRatingsConflict(item, winner: "navidrome")
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.mini)
                                .disabled(state.isSyncingRatings)
                                .help("Apply Navidrome's \(item.navidromeStars)★ rating to Plex")
                            }
                        }
                    }
                }
                .frame(maxHeight: 130)
            }
            .padding(.top, 4)
        }
        .font(.caption.weight(.semibold))
    }

    private func ambiguousDisclosure(_ items: [RatingsSyncAmbiguousItem]) -> some View {
        DisclosureGroup("Skipped — No Exact Match (\(items.count))", isExpanded: $showAmbiguous) {
            VStack(alignment: .leading, spacing: 6) {
                Text("Navidrome-only rated tracks skipped because the Plex search result did not match title, artist, album, or duration.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
                ScrollView {
                    LazyVStack(alignment: .leading, spacing: 5) {
                        ForEach(items) { item in
                            VStack(alignment: .leading, spacing: 1) {
                                HStack {
                                    Text(item.artist.isEmpty ? item.title : "\(item.artist) — \(item.title)")
                                        .font(.caption)
                                        .lineLimit(1)
                                    Spacer()
                                    Text("\(item.navidromeStars)★")
                                        .font(.caption2.monospacedDigit())
                                        .foregroundColor(.cadenceSecondaryText)
                                }
                                if !item.plexTitle.isEmpty {
                                    Text("Closest Plex hit: \(item.plexArtist.isEmpty ? item.plexTitle : "\(item.plexArtist) — \(item.plexTitle)")")
                                        .font(.caption2)
                                        .foregroundColor(.cadenceSecondaryText)
                                        .lineLimit(1)
                                }
                            }
                        }
                    }
                }
                .frame(maxHeight: 130)
            }
            .padding(.top, 4)
        }
        .font(.caption.weight(.semibold))
    }

    private func countsFooter(_ counts: RatingsSyncCounts) -> some View {
        var parts: [String] = []
        if counts.unmatched > 0 { parts.append("\(counts.unmatched) unmatched") }
        if counts.clearsBlocked > 0 { parts.append("\(counts.clearsBlocked) clears held back by safety guard") }
        return Text(parts.joined(separator: " · "))
            .font(.caption2)
            .foregroundColor(.cadenceSecondaryText)
            .fixedSize(horizontal: false, vertical: true)
    }
}
