import SwiftUI

/// Text that turns http(s) URLs into clickable links and allows selecting/copying.
/// Use for API error and status messages that may contain billing/docs URLs.
struct LinkifiedText: View {
    let message: String

    init(_ message: String) { self.message = message }

    var body: some View {
        Text(Self.attributed(message))
            .textSelection(.enabled)
            .fixedSize(horizontal: false, vertical: true)
    }

    static func attributed(_ message: String) -> AttributedString {
        var result = AttributedString(message)
        guard let detector = try? NSDataDetector(types: NSTextCheckingResult.CheckingType.link.rawValue) else {
            return result
        }
        let ns = message as NSString
        for match in detector.matches(in: message, range: NSRange(location: 0, length: ns.length)) {
            guard var url = match.url,
                  let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https",
                  let swiftRange = Range(match.range, in: message),
                  let attrRange = Range(swiftRange, in: result) else { continue }
            // Strip trailing sentence punctuation the detector may have swallowed.
            if let trimmed = URL(string: url.absoluteString.trimmingCharacters(in: CharacterSet(charactersIn: ".,;:)"))) {
                url = trimmed
            }
            result[attrRange].link = url
            result[attrRange].underlineStyle = .single
        }
        return result
    }
}
