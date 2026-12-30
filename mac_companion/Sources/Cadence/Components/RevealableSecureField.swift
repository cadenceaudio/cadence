import SwiftUI

/// Reusable secure field with show/hide password visibility toggle.
public struct RevealableSecureField: View {
    public let placeholder: String
    @Binding public var text: String
    @State private var isRevealed: Bool = false

    public init(placeholder: String, text: Binding<String>) {
        self.placeholder = placeholder
        self._text = text
    }

    public var body: some View {
        HStack(spacing: 4) {
            Group {
                if isRevealed {
                    TextField(placeholder, text: $text)
                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                } else {
                    SecureField(placeholder, text: $text)
                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                }
            }

            Button(action: {
                isRevealed.toggle()
            }) {
                Image(systemName: isRevealed ? "eye.slash" : "eye")
                    .font(.system(size: 12))
                    .foregroundColor(.cadenceSecondaryText)
                    .frame(width: 22, height: 22)
                    .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help(isRevealed ? "Hide plain text" : "Show plain text")
        }
    }
}
