import Foundation

/// Unified formatting utilities for durations, timestamps, and relative time across Cadence
public enum TimeFormattingUtils {
    /// Formats milliseconds into human-readable duration, e.g. "~45m", "1h 15m"
    public static func formatDuration(ms: Int) -> String {
        guard ms > 0 else { return "0m" }
        let totalSeconds = ms / 1000
        let minutes = totalSeconds / 60
        let hours = minutes / 60
        let remainingMinutes = minutes % 60

        if hours > 0 {
            if remainingMinutes == 0 {
                return "~\(hours)h"
            }
            return "~\(hours)h \(remainingMinutes)m"
        }
        return "~\(max(1, minutes))m"
    }

    /// Formats minutes into human-readable duration, e.g. "~36m duration"
    public static func formatDurationMinutes(_ minutes: Int) -> String {
        guard minutes > 0 else { return "0m duration" }
        let hours = minutes / 60
        let remaining = minutes % 60
        if hours > 0 {
            if remaining == 0 {
                return "~\(hours)h duration"
            }
            return "~\(hours)h \(remaining)m duration"
        }
        return "~\(minutes)m duration"
    }

    /// Formats an ISO8601 string or epoch into a clean local short date (YYYY-MM-DD or Month Day)
    public static func formatShortDate(_ raw: String) -> String {
        let trimmed = raw.trimmingCharacters(in: .whitespacesAndNewlines)
        if trimmed.isEmpty { return "" }

        // If it starts with YYYY-MM-DD
        if trimmed.count >= 10 && trimmed[trimmed.index(trimmed.startIndex, offsetBy: 4)] == "-" {
            return String(trimmed.prefix(10))
        }

        let isoFormatter = ISO8601DateFormatter()
        isoFormatter.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let date = isoFormatter.date(from: trimmed) {
            let outFormatter = DateFormatter()
            outFormatter.dateFormat = "yyyy-MM-dd"
            return outFormatter.string(from: date)
        }
        return trimmed
    }

    /// Returns current day-of-week string (e.g. "Monday", "Tuesday")
    public static func currentDayOfWeek() -> String {
        let formatter = DateFormatter()
        formatter.dateFormat = "EEEE"
        return formatter.string(from: Date())
    }
}
