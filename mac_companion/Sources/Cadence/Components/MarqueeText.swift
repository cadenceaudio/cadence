import SwiftUI

private struct MarqueeTextWidthKey: PreferenceKey {
    static var defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}

private struct MarqueeContainerWidthKey: PreferenceKey {
    static var defaultValue: CGFloat = 0
    static func reduce(value: inout CGFloat, nextValue: () -> CGFloat) {
        value = max(value, nextValue())
    }
}

/// Single-line text that never overflows its parent and gently scrolls horizontally only when clipped.
struct MarqueeText: View {
    let text: String
    let font: Font
    let color: Color
    var speed: Double = 24.0
    var initialPause: Double = 2.5
    var repeatPause: Double = 12.0

    @State private var textWidth: CGFloat = 0
    @State private var containerWidth: CGFloat = 0
    @State private var offset: CGFloat = 0

    private var overflow: CGFloat {
        max(0, textWidth - containerWidth)
    }

    private var isScrolling: Bool {
        overflow > 1.5 && containerWidth > 0
    }

    var body: some View {
        Text("Mg")
            .font(font)
            .lineLimit(1)
            .opacity(0)
            .frame(minWidth: 0, maxWidth: .infinity, alignment: .leading)
            .background(
                GeometryReader { geo in
                    Color.clear.preference(key: MarqueeContainerWidthKey.self, value: geo.size.width)
                }
            )
            .overlay(alignment: .leading) {
                Text(text)
                    .font(font)
                    .foregroundColor(color)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
                    .background(
                        GeometryReader { geo in
                            Color.clear.preference(key: MarqueeTextWidthKey.self, value: geo.size.width)
                        }
                    )
                    .offset(x: isScrolling ? offset : 0)
            }
            .clipped()
            .mask(edgeFadeMask)
            .onPreferenceChange(MarqueeTextWidthKey.self) { textWidth = $0 }
            .onPreferenceChange(MarqueeContainerWidthKey.self) { containerWidth = $0 }
            .task(id: "\(text)|\(Int(overflow.rounded()))") {
                offset = 0
                guard overflow > 1.5, containerWidth > 0 else { return }
                let scrollDist = overflow + 6.0
                let duration = max(1.0, Double(scrollDist) / speed)
                var isFirstPass = true
                while !Task.isCancelled {
                    let wait = isFirstPass ? initialPause : repeatPause
                    isFirstPass = false
                    try? await Task.sleep(nanoseconds: UInt64(wait * 1_000_000_000))
                    if Task.isCancelled { break }
                    await MainActor.run {
                        withAnimation(.linear(duration: duration)) {
                            offset = -scrollDist
                        }
                    }
                    try? await Task.sleep(nanoseconds: UInt64((duration + 2.0) * 1_000_000_000))
                    if Task.isCancelled { break }
                    await MainActor.run {
                        withAnimation(.easeInOut(duration: 0.45)) {
                            offset = 0
                        }
                    }
                    try? await Task.sleep(nanoseconds: 500_000_000)
                }
            }
            .help(text)
    }

    @ViewBuilder
    private var edgeFadeMask: some View {
        if isScrolling {
            LinearGradient(
                stops: [
                    .init(color: offset < -1 ? .clear : .black, location: 0.0),
                    .init(color: .black, location: 0.05),
                    .init(color: .black, location: 0.94),
                    .init(color: .clear, location: 1.0),
                ],
                startPoint: .leading,
                endPoint: .trailing
            )
        } else {
            Color.black
        }
    }
}
