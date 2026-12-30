import SwiftUI

/// 3-state Thumbs Up / OK / Thumbs Down mix rating buttons using native SF Symbols (no emojis).
struct MixRatingButtons: View {
    @ObservedObject var state: AppStateManager
    let selected: String?
    var compact: Bool = false
    var isMethodLinked: Bool = true
    let onSelect: (String?) -> Void

    private var iconSize: CGFloat { compact ? 9.5 : 11 }
    private var okFontSize: CGFloat { compact ? 8.5 : 9.5 }
    private var minHeight: CGFloat { compact ? 22 : 24 }

    var body: some View {
        HStack(spacing: 3) {
            ratingButton(
                value: "up",
                isSelected: selected == "up",
                tint: .green,
                tooltip: isMethodLinked ? "Loved this mix — favor this method" : "Loved this playlist"
            ) {
                Image(systemName: selected == "up" ? "hand.thumbsup.fill" : "hand.thumbsup")
                    .font(.cadenceSystem(size: iconSize, weight: .semibold))
            }
            ratingButton(
                value: "ok",
                isSelected: selected == "ok",
                tint: state.currentTheme.readableAccent,
                tooltip: isMethodLinked ? "OK — solid mix, keep in rotation" : "OK — solid playlist"
            ) {
                Text("OK")
                    .font(.cadenceSystem(size: okFontSize, weight: .bold))
            }
            ratingButton(
                value: "down",
                isSelected: selected == "down",
                tint: .orange,
                tooltip: isMethodLinked ? "Not a fit — lower weight in rotation" : "Not a fit"
            ) {
                Image(systemName: selected == "down" ? "hand.thumbsdown.fill" : "hand.thumbsdown")
                    .font(.cadenceSystem(size: iconSize, weight: .semibold))
            }
        }
        .fixedSize(horizontal: true, vertical: false)
    }

    @ViewBuilder
    private func ratingButton<Content: View>(
        value: String,
        isSelected: Bool,
        tint: Color,
        tooltip: String,
        @ViewBuilder label: () -> Content
    ) -> some View {
        Button(action: { onSelect(isSelected ? nil : value) }) {
            label()
                .padding(.horizontal, compact ? 5 : 7)
                .frame(minHeight: minHeight)
                .background(
                    RoundedRectangle(cornerRadius: 5)
                        .fill(isSelected ? tint.opacity(0.18) : state.currentTheme.insetFill)
                )
                .overlay(
                    RoundedRectangle(cornerRadius: 5)
                        .stroke(isSelected ? tint.opacity(0.55) : Color.clear, lineWidth: 1)
                )
                .foregroundColor(isSelected ? tint : .cadenceSecondaryText)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .help(tooltip)
    }
}

/// Option A Header Pill: subtly highlights when any of today's Flow mixes are unrated;
/// opens a quick-rate popover so the user can rate today's continuous or 3-shift mixes without leaving their tab.
struct RateTodayHeaderButton: View {
    @ObservedObject var state: AppStateManager
    @State private var showPopover = false

    private var todayMixes: [DailyPulseHistoryEntry] { state.todayDailyPulseEntries }
    private var unratedCount: Int { state.unratedTodayDailyPulseCount }
    private var hasUnrated: Bool { unratedCount > 0 }

    private var pillLabel: String {
        if hasUnrated {
            return unratedCount > 1 ? "Rate Today · \(unratedCount)" : "Rate Today"
        }
        return "Rated"
    }

    private var accentColor: Color {
        state.currentTheme.isMonochrome ? .primary : state.currentTheme.actionTint
    }

    var body: some View {
        if !todayMixes.isEmpty {
            Button(action: { showPopover.toggle() }) {
                HStack(spacing: 5) {
                    if hasUnrated {
                        Circle()
                            .fill(accentColor)
                            .frame(width: 5, height: 5)
                    }
                    Image(systemName: hasUnrated ? "hand.thumbsup" : "checkmark.circle")
                        .font(.cadenceSystem(size: 11, weight: hasUnrated ? .semibold : .regular))
                    Text(pillLabel)
                        .font(.cadenceSystem(size: 11, weight: .medium))
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .frame(minHeight: 24)
                .background(
                    state.currentTheme.shape(for: .control).fill(
                        hasUnrated
                            ? (state.currentTheme.isMonochrome ? Color.primary.opacity(0.12) : state.currentTheme.actionTint.opacity(0.15))
                            : state.currentTheme.cardSurface
                    )
                )
                .overlay(
                    state.currentTheme.shape(for: .control).stroke(
                        hasUnrated
                            ? (state.currentTheme.isMonochrome ? Color.primary.opacity(0.32) : state.currentTheme.actionTint.opacity(0.38))
                            : state.currentTheme.cardBorder(isSelected: false),
                        lineWidth: 1
                    )
                )
                .foregroundColor(hasUnrated ? accentColor : .secondary)
            }
            .buttonStyle(.plain)
            .help(hasUnrated ? "Rate today's Flow mix to guide Daily Rotate" : "All mixes generated today are rated — click to review or update")
            .popover(isPresented: $showPopover, arrowEdge: .bottom) {
                popoverContent
            }
        }
    }

    private var popoverContent: some View {
        VStack(alignment: .leading, spacing: 10) {
            VStack(alignment: .leading, spacing: 2) {
                Text("Rate Today's Mixes")
                    .font(.headline)
                Text("Occasional ratings tune Daily Rotate toward the methods you prefer at each time of day.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }

            Divider().opacity(0.4)

            ForEach(todayMixes) { entry in
                HStack(spacing: 10) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text(entry.title.isEmpty ? entry.archetype : entry.title)
                            .font(.callout.weight(.semibold))
                            .lineLimit(1)
                            .help(entry.title)
                        HStack(spacing: 6) {
                            if !entry.pulseMethodDisplayLabel.isEmpty {
                                Text(entry.pulseMethodConfigured == "rotate"
                                     ? "\(entry.pulseMethodDisplayLabel) (Daily Rotate)"
                                     : entry.pulseMethodDisplayLabel)
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                                    .lineLimit(1)
                            } else {
                                Text(entry.archetype)
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                                    .lineLimit(1)
                            }
                            if !entry.daypart.isEmpty {
                                Text("· \(entry.daypart.capitalized)")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                        }
                    }
                    Spacer(minLength: 4)
                    MixRatingButtons(state: state, selected: entry.userRating, compact: false) { rating in
                        state.rateDailyPulseMix(entryId: entry.id, rating: rating)
                    }
                }
                .padding(8)
                .background(state.currentTheme.insetFill)
                .themeCorner(.nested, theme: state.currentTheme)
            }

            HStack {
                Spacer()
                Button("Open Flow") {
                    showPopover = false
                    withAnimation { state.activeStudioTab = 1 }
                }
                .buttonStyle(.bordered)
                .tint(state.currentTheme.buttonBorderTint)
                .controlSize(.small)
            }
        }
        .padding(14)
        .frame(width: 380)
        .background(state.currentTheme.canvasSurface)
    }
}
