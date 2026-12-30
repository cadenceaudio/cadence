import SwiftUI

/// Compact monospaced badge rendering track BPM and Camelot harmonic key (when analyzed).
struct TrackTempoBadge: View {
    let bpm: Double?
    let camelotKey: String?

    private var label: String? {
        guard let b = bpm, b > 0 else { return nil }
        let rounded = Int(b.rounded())
        if let key = camelotKey, !key.isEmpty {
            return "\(rounded) BPM · \(key)"
        }
        return "\(rounded) BPM"
    }

    var body: some View {
        if let text = label {
            Text(text)
                .font(.cadenceSystem(size: 7.5, weight: .medium, design: .monospaced))
                .lineLimit(1)
                .fixedSize()
                .padding(.horizontal, 4)
                .padding(.vertical, 1)
                .background(Color.teal.opacity(0.14))
                .foregroundColor(.teal)
                .cornerRadius(3.5)
                .help("Analyzed track tempo and Camelot harmonic key")
        }
    }
}
