import SwiftUI
import AppKit

struct ResizeHandleView: View {
    @ObservedObject var state: AppStateManager
    @State private var dragStartSize: CGSize = .zero
    @State private var dragStartMouse: CGPoint?
    @State private var isHovered: Bool = false

    var body: some View {
        ZStack(alignment: .bottomTrailing) {
            Path { path in
                // Diagonal grip lines
                path.move(to: CGPoint(x: 10, y: 3))
                path.addLine(to: CGPoint(x: 3, y: 10))

                path.move(to: CGPoint(x: 10, y: 6.5))
                path.addLine(to: CGPoint(x: 6.5, y: 10))

                path.move(to: CGPoint(x: 10, y: 10))
                path.addLine(to: CGPoint(x: 10, y: 10))
            }
            .stroke(
                isHovered ? state.currentTheme.actionTint : Color.secondary.opacity(0.45),
                style: StrokeStyle(lineWidth: 1.5, lineCap: .round)
            )
            .frame(width: 11, height: 11)
        }
        .frame(width: 14, height: 14)
        .contentShape(Rectangle())
        .gesture(
            // Screen-space tracking: the popover re-anchors under the status item while it
            // resizes, so view-relative translation feeds back and makes content jump.
            DragGesture(minimumDistance: 0, coordinateSpace: .global)
                .onChanged { _ in
                    let mouse = NSEvent.mouseLocation
                    if dragStartMouse == nil {
                        dragStartMouse = mouse
                        dragStartSize = CGSize(width: state.popoverWidth, height: state.popoverHeight)
                    }
                    guard let start = dragStartMouse else { return }
                    // Width grows symmetrically around the status-item anchor (2x); height grows
                    // downward from a fixed top edge (screen y is flipped).
                    let newW = dragStartSize.width + 2 * (mouse.x - start.x)
                    let newH = dragStartSize.height - (mouse.y - start.y)
                    state.updateSize(width: newW, height: newH)
                }
                .onEnded { _ in
                    dragStartMouse = nil
                    state.saveSize()
                    AppLayoutConfig.shared.setPopoverSize(width: state.popoverWidth, height: state.popoverHeight, notifyApp: false)
                }
        )
        .simultaneousGesture(
            TapGesture(count: 2).onEnded {
                withAnimation(.spring(response: 0.25, dampingFraction: 0.8)) {
                    let defW = AppLayoutConfig.defaultWidth
                    let defH = AppLayoutConfig.defaultHeight
                    state.updateSize(width: defW, height: defH)
                    state.saveSize()
                    AppLayoutConfig.shared.setPopoverSize(width: defW, height: defH, notifyApp: false)
                }
            }
        )
        .contextMenu {
            Button("Standard Size (400 × 600 pt)") {
                withAnimation {
                    state.updateSize(width: AppLayoutConfig.defaultWidth, height: AppLayoutConfig.defaultHeight)
                    state.saveSize()
                    AppLayoutConfig.shared.setPopoverSize(width: AppLayoutConfig.defaultWidth, height: AppLayoutConfig.defaultHeight, notifyApp: false)
                }
            }
            Button("Wide View (500 × 660 pt)") {
                withAnimation {
                    state.updateSize(width: AppLayoutConfig.wideWidth, height: 660)
                    state.saveSize()
                    AppLayoutConfig.shared.setPopoverSize(width: AppLayoutConfig.wideWidth, height: 660, notifyApp: false)
                }
            }
            Button("Studio View (620 × 720 pt)") {
                withAnimation {
                    state.updateSize(width: AppLayoutConfig.studioWidth, height: AppLayoutConfig.tallHeight)
                    state.saveSize()
                    AppLayoutConfig.shared.setPopoverSize(width: AppLayoutConfig.studioWidth, height: AppLayoutConfig.tallHeight, notifyApp: false)
                }
            }
            Button("Compact Size (360 × 480 pt)") {
                withAnimation {
                    state.updateSize(width: AppLayoutConfig.minWidth, height: AppLayoutConfig.compactHeight)
                    state.saveSize()
                    AppLayoutConfig.shared.setPopoverSize(width: AppLayoutConfig.minWidth, height: AppLayoutConfig.compactHeight, notifyApp: false)
                }
            }
            Divider()
            Button("Customize Layout & Dimensions...") {
                LayoutCustomizeWindowController.shared.show()
            }
        }
        .onHover { inside in
            isHovered = inside
            if inside {
                NSCursor.crosshair.push()
            } else {
                NSCursor.pop()
            }
        }
        .help("Drag corner to resize width & height (Double-click to reset to 400×600)")
    }
}
