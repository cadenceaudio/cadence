import SwiftUI

public struct RelativeAgeLabel: View {
    public let epoch: Int?
    public let prefix: String?
    public let fallbackText: String

    private static let relativeFormatter: RelativeDateTimeFormatter = {
        let formatter = RelativeDateTimeFormatter()
        formatter.unitsStyle = .abbreviated
        return formatter
    }()

    private static let absoluteFormatter: DateFormatter = {
        let formatter = DateFormatter()
        formatter.dateStyle = .medium
        formatter.timeStyle = .short
        return formatter
    }()

    public init(epoch: Int?, prefix: String? = "Updated", fallbackText: String = "") {
        self.epoch = epoch
        self.prefix = prefix
        self.fallbackText = fallbackText
    }

    public var body: some View {
        if let epoch = epoch, epoch > 0 {
            let date = Date(timeIntervalSince1970: TimeInterval(epoch))
            let ageSec = max(0, Date().timeIntervalSince(date))
            let relativeText: String = {
                if ageSec < 60 {
                    return "just now"
                }
                return Self.relativeFormatter.localizedString(for: date, relativeTo: Date())
            }()
            let displayText: String = {
                if let prefix = prefix, !prefix.isEmpty {
                    return "\(prefix) \(relativeText)"
                }
                return relativeText
            }()

            Text(displayText)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .help("Last refreshed: \(Self.absoluteFormatter.string(from: date))")
        } else if !fallbackText.isEmpty {
            Text(fallbackText)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
        }
    }
}
