import SwiftUI

/// Theme-aware segmented tab bar replacing the system-blue native `.pickerStyle(.segmented)` bar.
public struct StudioThemedSegmentedBar: View {
    public struct Item: Identifiable {
        public let tag: Int
        public let title: String
        public var id: Int { tag }
        public init(tag: Int, title: String) {
            self.tag = tag
            self.title = title
        }
    }

    public let items: [Item]
    @Binding public var selection: Int
    public let theme: ThemePalette

    public init(items: [Item], selection: Binding<Int>, theme: ThemePalette) {
        self.items = items
        self._selection = selection
        self.theme = theme
    }

    public var body: some View {
        HStack(spacing: 3) {
            ForEach(items) { item in
                let isSelected = selection == item.tag
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.14)) {
                        selection = item.tag
                    }
                }) {
                    Text(item.title)
                        .font(.cadenceSystem(size: 11.5, weight: isSelected ? .semibold : .medium))
                        .lineLimit(1)
                        .fixedSize(horizontal: true, vertical: false)
                        .padding(.horizontal, 12)
                        .frame(minHeight: 24)
                        .foregroundColor(isSelected ? theme.segmentedSelectedForeground : theme.secondaryText)
                        .background(
                            theme.shape(for: .control).fill(
                                isSelected ? theme.segmentedSelectedBackground : Color.clear
                            )
                        )
                        .contentShape(theme.shape(for: .control))
                }
                .buttonStyle(.plain)
            }
        }
        .padding(3)
        .background(
            theme.shape(for: .control).fill(theme.insetFill)
        )
        .overlay(
            theme.shape(for: .control).stroke(theme.hairline, lineWidth: 1)
        )
    }
}
