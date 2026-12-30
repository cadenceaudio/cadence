import SwiftUI

/// Local-calendar date/time formatting and same-day disambiguation for Hevy routines.
enum HevyRoutineDateFormatting {
    private static let months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]

    private static let isoFractional: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        return f
    }()

    private static let isoStandard: ISO8601DateFormatter = {
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime]
        return f
    }()

    private static let naiveDateTimeFormatter: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = Calendar.current.timeZone
        f.dateFormat = "yyyy-MM-dd'T'HH:mm:ss"
        return f
    }()

    private static let dateOnlyFormatter: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = Calendar.current.timeZone
        f.dateFormat = "yyyy-MM-dd"
        return f
    }()

    private static let tooltipDateFormatter: DateFormatter = {
        let f = DateFormatter()
        f.locale = Locale(identifier: "en_US_POSIX")
        f.timeZone = Calendar.current.timeZone
        f.dateFormat = "MMM d, yyyy"
        return f
    }()

    static func parse(_ raw: String) -> (date: Date, hasTime: Bool)? {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        if trimmed.contains("T") {
            if let d = isoFractional.date(from: trimmed) ?? isoStandard.date(from: trimmed) {
                return (d, true)
            }
            let noFraction = trimmed.replacingOccurrences(of: "\\.[0-9]+", with: "", options: .regularExpression)
            if let d = naiveDateTimeFormatter.date(from: String(noFraction.prefix(19))) {
                return (d, true)
            }
        }
        if trimmed.count >= 10, let d = dateOnlyFormatter.date(from: String(trimmed.prefix(10))) {
            return (d, false)
        }
        return nil
    }

    static func isDistinctEdit(createdRaw: String, updatedRaw: String) -> Bool {
        let uTrim = updatedRaw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !uTrim.isEmpty else { return false }
        let cTrim = createdRaw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !cTrim.isEmpty else { return true }
        if let c = parse(cTrim)?.date, let u = parse(uTrim)?.date {
            return abs(u.timeIntervalSince(c)) >= 60
        }
        return cTrim != uTrim
    }

    static func isSameLocalDay(_ a: String, _ b: String) -> Bool {
        guard let dA = parse(a)?.date, let dB = parse(b)?.date else { return false }
        return Calendar.current.isDate(dA, inSameDayAs: dB)
    }

    static func shortLabel(
        _ raw: String,
        includeTime: Bool = false,
        now: Date = Date(),
        use24h: Bool = ClockFormat.use24h
    ) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return "" }
        guard let parsed = parse(trimmed) else { return trimmed }

        let cal = Calendar.current
        let c = cal.dateComponents([.year, .month, .day, .hour, .minute], from: parsed.date)
        guard let y = c.year, let m = c.month, (1...12).contains(m), let d = c.day else {
            return trimmed
        }
        let currentYear = cal.component(.year, from: now)
        let dateStr = y != currentYear
            ? "\(months[m - 1]) \(d), '\(String(y).suffix(2))"
            : "\(months[m - 1]) \(d)"

        if parsed.hasTime && (includeTime || cal.isDate(parsed.date, inSameDayAs: now)) {
            let hhmm = String(format: "%02d:%02d", c.hour ?? 0, c.minute ?? 0)
            return "\(dateStr), \(ClockFormat.display(hhmm, use24h: use24h))"
        }
        return dateStr
    }

    static func fullTooltip(_ raw: String, use24h: Bool = ClockFormat.use24h) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return "" }
        guard let parsed = parse(trimmed) else { return trimmed }
        let dateStr = tooltipDateFormatter.string(from: parsed.date)
        guard parsed.hasTime else { return dateStr }
        let c = Calendar.current.dateComponents([.hour, .minute], from: parsed.date)
        let hhmm = String(format: "%02d:%02d", c.hour ?? 0, c.minute ?? 0)
        return "\(dateStr) at \(ClockFormat.display(hhmm, use24h: use24h))"
    }

    static func isSameLocalDay(epoch: Double, isoRaw: String) -> Bool {
        guard epoch > 0, let dIso = parse(isoRaw)?.date else { return false }
        return Calendar.current.isDate(Date(timeIntervalSince1970: epoch), inSameDayAs: dIso)
    }

    static func shortLabel(
        epoch: Double,
        includeTime: Bool = false,
        now: Date = Date(),
        use24h: Bool = ClockFormat.use24h
    ) -> String {
        guard epoch > 0 else { return "" }
        let date = Date(timeIntervalSince1970: epoch)
        let cal = Calendar.current
        let c = cal.dateComponents([.year, .month, .day, .hour, .minute], from: date)
        guard let y = c.year, let m = c.month, (1...12).contains(m), let d = c.day else {
            return ""
        }
        let currentYear = cal.component(.year, from: now)
        let dateStr = y != currentYear
            ? "\(months[m - 1]) \(d), '\(String(y).suffix(2))"
            : "\(months[m - 1]) \(d)"
        if includeTime || cal.isDate(date, inSameDayAs: now) {
            let hhmm = String(format: "%02d:%02d", c.hour ?? 0, c.minute ?? 0)
            return "\(dateStr), \(ClockFormat.display(hhmm, use24h: use24h))"
        }
        return dateStr
    }

    static func fullTooltip(epoch: Double, use24h: Bool = ClockFormat.use24h) -> String {
        guard epoch > 0 else { return "" }
        let date = Date(timeIntervalSince1970: epoch)
        let dateStr = tooltipDateFormatter.string(from: date)
        let c = Calendar.current.dateComponents([.hour, .minute], from: date)
        let hhmm = String(format: "%02d:%02d", c.hour ?? 0, c.minute ?? 0)
        return "\(dateStr) at \(ClockFormat.display(hhmm, use24h: use24h))"
    }
}

/// Compact metadata row for a Hevy routine card: estimated workout time, last logged, Created/Edited stamps, muscles, and pinned genre.
struct HevyRoutineMetadataRow: View {
    @ObservedObject var state: AppStateManager
    let routine: HevyRoutineItem

    private var showCreated: Bool {
        !routine.createdAt.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
    }

    private var showEdited: Bool {
        HevyRoutineDateFormatting.isDistinctEdit(createdRaw: routine.createdAt, updatedRaw: routine.updatedAt)
    }

    private var sameDayPair: Bool {
        showCreated && showEdited && HevyRoutineDateFormatting.isSameLocalDay(routine.createdAt, routine.updatedAt)
    }

    var body: some View {
        HStack(spacing: 5) {
            durationBadge
            dotSeparator
            lastTakenLabel

            if showCreated {
                dotSeparator
                Text("Created \(HevyRoutineDateFormatting.shortLabel(routine.createdAt, includeTime: sameDayPair))")
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
                    .help("Created in Hevy: \(HevyRoutineDateFormatting.fullTooltip(routine.createdAt))")
            }

            if showEdited {
                dotSeparator
                Text("Edited \(HevyRoutineDateFormatting.shortLabel(routine.updatedAt, includeTime: sameDayPair))")
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
                    .help("Edited in Hevy: \(HevyRoutineDateFormatting.fullTooltip(routine.updatedAt))")
            }

            if !routine.muscleSummary.isEmpty {
                dotSeparator
                Text(routine.muscleSummary)
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .truncationMode(.tail)
                    .layoutPriority(-1)
                    .help(routine.muscleSummary)
            }

            if let pin = state.fitRoutineGenre(for: routine.id), !pin.isEmpty {
                dotSeparator
                pinnedGenreBadge(pin)
            }
        }
    }

    @ViewBuilder
    private var durationBadge: some View {
        let padded = state.hevyPaddedMinutes(for: routine)
        if padded > routine.durationMinutes {
            Text("\(routine.durationMinutes)m est. → \(padded)m mix")
                .font(.cadenceSystem(size: 9.5, weight: .medium))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
                .help("Estimated workout duration (\(routine.durationMinutes)m incl. sets, rest timers & station transitions) + \(state.hevyDurationPaddingPct)% buffer → \(padded)m mix")
        } else {
            Text("\(routine.durationMinutes)m est.")
                .font(.cadenceSystem(size: 9.5, weight: .medium))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
                .help("Estimated workout duration (incl. sets, rest timers & station transitions)")
        }
    }

    @ViewBuilder
    private var lastTakenLabel: some View {
        if !routine.lastPerformedAt.isEmpty {
            Text("Last taken \(HevyRoutineDateFormatting.shortLabel(routine.lastPerformedAt))")
                .font(.cadenceSystem(size: 9, weight: .semibold))
                .foregroundColor(state.currentTheme.actionTint)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
                .help("Last logged in Hevy: \(HevyRoutineDateFormatting.fullTooltip(routine.lastPerformedAt))\(routine.timesCompleted > 0 ? " • \(routine.timesCompleted) logged" : "")")
        } else {
            Text("Never logged")
                .font(.cadenceSystem(size: 9))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .fixedSize(horizontal: true, vertical: false)
                .help("Never logged in Hevy")
        }
    }

    private func pinnedGenreBadge(_ pin: String) -> some View {
        HStack(spacing: 3) {
            Image(systemName: "music.note")
                .font(.cadenceSystem(size: 7))
            Text(pin)
                .font(.cadenceSystem(size: 8.5, weight: .semibold))
                .lineLimit(1)
            Button(action: {
                withAnimation { state.clearRoutineGenre(routineId: routine.id) }
            }) {
                Image(systemName: "xmark")
                    .font(.cadenceSystem(size: 6.5, weight: .bold))
            }
            .buttonStyle(.plain)
            .help("Clear pinned genre tag")
        }
        .padding(.horizontal, 4)
        .padding(.vertical, 1.5)
        .background(Color.orange.opacity(0.12))
        .foregroundColor(.orange)
        .cornerRadius(3)
        .fixedSize(horizontal: true, vertical: false)
    }

    private var dotSeparator: some View {
        Text("·")
            .font(.cadenceSystem(size: 8))
            .foregroundColor(.secondary.opacity(0.5))
    }
}
