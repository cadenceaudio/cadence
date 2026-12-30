import SwiftUI
import AppKit

/// High-performance draggable vertical split divider handle.
/// Employs a decoupled "Ghost Bar Position Indicator" architecture to prevent
/// synchronous view hierarchy layout thrashing during mouse drag gestures.
/// Only commits the final split width to parent state / AppStorage on drag release (.onEnded).
public struct SmoothSplitDivider: View {
    @Binding var committedWidth: Double
    let minWidth: Double
    let maxWidth: Double
    let defaultWidth: Double

    @State private var isHovering: Bool = false
    @State private var isDragging: Bool = false
    @State private var dragOffset: CGFloat = 0.0
    @State private var initialWidthOnDragStart: Double = 0.0

    public init(
        committedWidth: Binding<Double>,
        minWidth: Double = 260.0,
        maxWidth: Double = 650.0,
        defaultWidth: Double = 360.0
    ) {
        self._committedWidth = committedWidth
        self.minWidth = minWidth
        self.maxWidth = maxWidth
        self.defaultWidth = defaultWidth
    }

    public var body: some View {
        ZStack(alignment: .leading) {
            // Resting divider hairline
            Rectangle()
                .fill(isHovering || isDragging ? Color.accentColor.opacity(0.8) : Color.black.opacity(0.14))
                .frame(width: 1.5)

            // Dynamic Ghost Indicator Bar (Renders exclusively while dragging at 120 FPS via GPU offset)
            if isDragging {
                Rectangle()
                    .fill(Color.accentColor)
                    .frame(width: 2.5)
                    .shadow(color: Color.accentColor.opacity(0.4), radius: 3, x: 0, y: 0)
                    .offset(x: clampedGhostOffset)
                    .allowsHitTesting(false)
            }
        }
        // Expanded 10px invisible grab zone for effortless cursor grip
        .frame(width: 10)
        .contentShape(Rectangle())
        .onHover { inside in
            isHovering = inside
            if inside {
                NSCursor.resizeLeftRight.push()
            } else {
                NSCursor.pop()
            }
        }
        .gesture(
            DragGesture(minimumDistance: 1, coordinateSpace: .global)
                .onChanged { gesture in
                    if !isDragging {
                        isDragging = true
                        initialWidthOnDragStart = max(minWidth, min(committedWidth, maxWidth))
                    }
                    dragOffset = gesture.translation.width
                }
                .onEnded { gesture in
                    let rawTarget = initialWidthOnDragStart + Double(gesture.translation.width)
                    let clamped = max(minWidth, min(rawTarget, maxWidth))
                    withAnimation(.easeOut(duration: 0.15)) {
                        committedWidth = clamped
                    }
                    isDragging = false
                    dragOffset = 0.0
                }
        )
        // Double-click to instantly snap back to default width
        .simultaneousGesture(
            TapGesture(count: 2).onEnded {
                withAnimation(.spring(response: 0.25, dampingFraction: 0.8)) {
                    committedWidth = defaultWidth
                }
            }
        )
        .zIndex(isDragging ? 100 : 1)
    }

    /// Clamps the ghost bar's visual translation so it respects minWidth and maxWidth
    private var clampedGhostOffset: CGFloat {
        let hypotheticalTarget = initialWidthOnDragStart + Double(dragOffset)
        let clamped = max(minWidth, min(hypotheticalTarget, maxWidth))
        return CGFloat(clamped - initialWidthOnDragStart)
    }
}
