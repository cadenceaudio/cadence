import SwiftUI

public final class CurationProvenanceWindowController: NSObject, NSWindowDelegate {
    public static let shared = CurationProvenanceWindowController()

    private var window: NSWindow?

    public func show(provenance: CurationProvenanceDTO, playlistTitle: String) {
        let title = playlistTitle.isEmpty ? "Curation Provenance Audit" : playlistTitle

        if let existing = window {
            let inspectorView = CurationProvenanceInspectorView(provenance: provenance, playlistTitle: title) { [weak self] in
                self?.close()
            }
            existing.contentView = NSHostingView(rootView: inspectorView)
            existing.title = "Continuum — Provenance Audit: \(title)"
            NSApp.activate(ignoringOtherApps: true)
            existing.makeKeyAndOrderFront(nil)
            return
        }

        let inspectorView = CurationProvenanceInspectorView(provenance: provenance, playlistTitle: title) { [weak self] in
            self?.close()
        }
        let hostingView = NSHostingView(rootView: inspectorView)
        let win = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 800, height: 640),
            styleMask: [.titled, .closable, .resizable, .miniaturizable],
            backing: .buffered,
            defer: false
        )
        win.title = "Continuum — Provenance Audit: \(title)"
        win.contentView = hostingView
        win.delegate = self
        win.center()
        win.isReleasedWhenClosed = false

        self.window = win
        NSApp.activate(ignoringOtherApps: true)
        win.makeKeyAndOrderFront(nil)
    }

    public func close() {
        window?.orderOut(nil)
        window = nil
    }

    public func windowWillClose(_ notification: Notification) {
        window = nil
    }
}
