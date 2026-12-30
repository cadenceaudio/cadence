import AppKit

/// Local keyboard shortcuts for active playback & quick 1–5★ rating while a Cadence
/// window (Menu Bar Popover, Floating Mini Player, or Studio) is focused.
/// Never intercepts typing inside text fields or web views and needs no Accessibility permissions.
public final class NowPlayingKeyboardMonitor {
    public static let shared = NowPlayingKeyboardMonitor()

    private var monitor: Any?
    private weak var state: AppStateManager?

    private init() {}

    public func start(state: AppStateManager) {
        self.state = state
        guard monitor == nil else { return }
        monitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            self?.handleKeyDown(event) ?? event
        }
    }

    public func stop() {
        if let monitor {
            NSEvent.removeMonitor(monitor)
            self.monitor = nil
        }
    }

    private func handleKeyDown(_ event: NSEvent) -> NSEvent? {
        guard let state,
              let track = NowPlayingStore.shared.primaryTrack else {
            return event
        }
        if isTextInputFocused(in: event.window) {
            return event
        }

        let mods = event.modifierFlags.intersection([.command, .option, .control, .shift])
        if mods.contains(.option) || mods.contains(.control) || mods.contains(.shift) {
            return event
        }

        let compactWindow = isCompactPlayerWindow(event.window)

        if mods.isEmpty {
            // Space: Play / Pause toggle
            if event.keyCode == 49 {
                guard track.canControl else { return event }
                NowPlayingStore.shared.sendPlaybackCommand("toggle", for: track, state: state)
                return nil
            }

            // 1–5: Rate track (pressing current star clears), 0: Clear rating
            if let chars = event.charactersIgnoringModifiers, chars.count == 1,
               let ch = chars.first, let digit = Int(String(ch)), (0...5).contains(digit) {
                let nextStars = (digit == 0 || digit == track.effectiveStars) ? 0 : digit
                NowPlayingStore.shared.rateTrack(track, stars: nextStars, state: state)
                return nil
            }

            // Plain Left / Right arrows in Popover or Floating Mini Player: Previous / Next
            if compactWindow && track.canControl {
                if event.keyCode == 123 {
                    NowPlayingStore.shared.sendPlaybackCommand("previous", for: track, state: state)
                    return nil
                }
                if event.keyCode == 124 {
                    NowPlayingStore.shared.sendPlaybackCommand("next", for: track, state: state)
                    return nil
                }
            }
        } else if mods == [.command] && track.canControl {
            // ⌘← / ⌘→ works in Studio as well as compact windows without clashing with list navigation
            if event.keyCode == 123 {
                NowPlayingStore.shared.sendPlaybackCommand("previous", for: track, state: state)
                return nil
            }
            if event.keyCode == 124 {
                NowPlayingStore.shared.sendPlaybackCommand("next", for: track, state: state)
                return nil
            }
        }

        return event
    }

    private func isTextInputFocused(in window: NSWindow?) -> Bool {
        guard let responder = window?.firstResponder else { return false }
        if responder is NSText || responder is NSTextView || responder is NSTextField {
            return true
        }
        let name = String(describing: type(of: responder))
        return name.contains("TextField")
            || name.contains("TextView")
            || name.contains("SearchField")
            || name.contains("WebView")
            || name.contains("Editor")
    }

    private func isCompactPlayerWindow(_ window: NSWindow?) -> Bool {
        guard let window else { return false }
        if window is NSPanel { return true }
        let name = String(describing: type(of: window))
        return name.contains("Popover")
    }
}
