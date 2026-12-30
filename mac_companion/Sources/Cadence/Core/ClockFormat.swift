import Foundation

/// App-wide 12h/24h clock preference. Stored in UserDefaults (default: 12-hour) and read at
/// render time; the Time Format card nudges `AppStateManager.objectWillChange` so views redraw.
public enum ClockFormat {
    public static let defaultsKey = "CadenceUse24HourTime"

    public static var use24h: Bool {
        get { UserDefaults.standard.bool(forKey: defaultsKey) }
        set {
            UserDefaults.standard.set(newValue, forKey: defaultsKey)
            if CadenceHostRoleStore.shared.isClientMode {
                HostCompanionService.shared.syncActiveThemeToHost()
            }
        }
    }

    /// "13:30" -> "1:30 PM" (12h) or "13:30" (24h). Unparseable input is returned unchanged.
    public static func display(_ hhmm: String, use24h: Bool = ClockFormat.use24h) -> String {
        let parts = hhmm.split(separator: ":").compactMap { Int($0) }
        guard parts.count >= 2, (0..<24).contains(parts[0]), (0..<60).contains(parts[1]) else { return hhmm }
        if use24h { return String(format: "%02d:%02d", parts[0], parts[1]) }
        let h12 = parts[0] % 12 == 0 ? 12 : parts[0] % 12
        return String(format: "%d:%02d %@", h12, parts[1], parts[0] < 12 ? "AM" : "PM")
    }

    /// Rewrites every 24h "HH:MM" token inside a string, e.g. "05:00 - 07:00" -> "5:00 AM - 7:00 AM".
    public static func convertTimes(in text: String, use24h: Bool = ClockFormat.use24h) -> String {
        guard !use24h,
              let regex = try? NSRegularExpression(pattern: "\\b([01]?\\d|2[0-3]):[0-5]\\d\\b") else { return text }
        var result = text
        for match in regex.matches(in: text, range: NSRange(text.startIndex..., in: text)).reversed() {
            guard let range = Range(match.range, in: result) else { continue }
            result.replaceSubrange(range, with: display(String(result[range]), use24h: false))
        }
        return result
    }

    /// "2026-11-05T14:28:10" -> "11-05 2:28 PM" (12h) or "11-05 14:28" (24h). Date-only input
    /// returns its first 10 characters; anything else is returned unchanged.
    public static func displayISO(_ raw: String, use24h: Bool = ClockFormat.use24h) -> String {
        guard !raw.isEmpty else { return "" }
        guard raw.contains("T") else { return String(raw.prefix(10)) }
        if let local = localDisplay(raw, use24h: use24h) { return local }
        let parts = raw.split(separator: "T", maxSplits: 1)
        guard parts.count == 2, parts[0].count >= 5 else { return String(raw.prefix(10)) }
        return "\(parts[0].suffix(5)) \(display(String(parts[1].prefix(5)), use24h: use24h))"
    }

    /// Timestamps that carry an offset ("...+00:00" or "Z") are instants: show them in local time.
    private static func localDisplay(_ raw: String, use24h: Bool) -> String? {
        guard raw.range(of: "(Z|[+-][0-9]{2}:?[0-9]{2})$", options: .regularExpression) != nil else { return nil }
        let noFraction = raw.replacingOccurrences(of: "\\.[0-9]+", with: "", options: .regularExpression)
        guard let date = ISO8601DateFormatter().date(from: noFraction) else { return nil }
        let cal = Calendar.current
        let c = cal.dateComponents([.month, .day, .hour, .minute], from: date)
        let hhmm = String(format: "%02d:%02d", c.hour ?? 0, c.minute ?? 0)
        return String(format: "%02d-%02d %@", c.month ?? 0, c.day ?? 0, display(hhmm, use24h: use24h))
    }

    /// Half-hour schedule choices 5:00–23:30 as (value "HH:MM", label in the active format).
    public static func scheduleChoices(use24h: Bool = ClockFormat.use24h) -> [(value: String, label: String)] {
        (5...23).flatMap { h in
            [0, 30].map { m in
                let value = String(format: "%02d:%02d", h, m)
                return (value: value, label: display(value, use24h: use24h))
            }
        }
    }

    /// Date format for "Last sync" style stamps, e.g. "Nov 4 at 8:00 AM" / "Nov 4 at 08:00".
    public static var syncStampFormat: String {
        use24h ? "MMM d 'at' HH:mm" : "MMM d 'at' h:mm a"
    }
}
