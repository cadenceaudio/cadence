import AppKit
import SwiftUI

/// AppKit drag-and-tap surface so the entire borderless floating pill acts as a smooth grab handle.
struct FloatingWindowDragArea: NSViewRepresentable {
    var onTap: (() -> Void)? = nil
    var onDragFinished: (() -> Void)? = nil

    func makeNSView(context: Context) -> DragNSView {
        let view = DragNSView()
        view.onTap = onTap
        view.onDragFinished = onDragFinished
        return view
    }

    func updateNSView(_ nsView: DragNSView, context: Context) {
        nsView.onTap = onTap
        nsView.onDragFinished = onDragFinished
    }

    final class DragNSView: NSView {
        var onTap: (() -> Void)?
        var onDragFinished: (() -> Void)?

        override var mouseDownCanMoveWindow: Bool { true }

        override func acceptsFirstMouse(for event: NSEvent?) -> Bool { true }

        override func mouseDown(with event: NSEvent) {
            if let win = window, win.canBecomeKey, !win.isKeyWindow {
                win.makeKey()
            }
            let start = NSEvent.mouseLocation
            let initialFrame = window?.frame
            window?.performDrag(with: event)
            let end = NSEvent.mouseLocation
            if hypot(end.x - start.x, end.y - start.y) < 3.0 {
                if let initialFrame, let win = window, win.frame != initialFrame {
                    win.setFrame(initialFrame, display: false)
                }
                onTap?()
            } else {
                onDragFinished?()
            }
        }
    }
}
