import SwiftUI

public final class AdvancedToolsWindowController: NSObject, NSWindowDelegate {
    public static let shared = AdvancedToolsWindowController()

    private var window: NSWindow?
    private var stateManager: AppStateManager?
    private var keyMonitor: Any?

    public var isOpen: Bool {
        window != nil && window?.isVisible == true
    }

    public var activeWindow: NSWindow? {
        window
    }

    public func show(
        state: AppStateManager,
        initialTab: Int? = nil,
        initialSection: StudioSection? = nil,
        initialMusicSubTab: MusicSourceSubTab? = nil,
        initialHelpTopic: HelpTopic? = nil
    ) {
        self.stateManager = state

        if let tab = initialTab {
            state.activeStudioTab = tab
        } else if initialSection != nil || initialMusicSubTab != nil || initialHelpTopic != nil {
            state.activeStudioTab = 5
        }

        if let existing = window {
            if let topic = initialHelpTopic {
                NotificationCenter.default.post(name: Notification.Name("CadenceSelectHelpTopic"), object: topic)
            } else if let sec = initialSection {
                NotificationCenter.default.post(name: Notification.Name("CadenceSelectStudioSection"), object: sec)
            } else if let tab = initialTab {
                state.activeStudioTab = tab
            }
            if let subTab = initialMusicSubTab {
                NotificationCenter.default.post(name: Notification.Name("CadenceSelectMusicSubTab"), object: subTab)
            }
            NSApp.activate(ignoringOtherApps: true)
            existing.titlebarAppearsTransparent = true
            existing.backgroundColor = NSColor(state.currentTheme.windowSurface)
            existing.level = state.isPinned ? .floating : .normal
            existing.makeKeyAndOrderFront(nil)
            return
        }

        let resolvedSection = initialHelpTopic != nil ? .help : (initialSection ?? .sources)
        let hubView = AdvancedToolsHubView(
            state: state,
            initialSection: resolvedSection,
            initialMusicSubTab: initialMusicSubTab ?? .servers,
            initialHelpTopic: initialHelpTopic
        ) { [weak self] in
            self?.close()
        }

        let hostingController = NSHostingController(rootView: hubView)
        let win = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 1120, height: 780),
            styleMask: [.titled, .closable, .resizable, .miniaturizable],
            backing: .buffered,
            defer: false
        )
        win.title = "Continuum — Studio & Telemetry Hub"
        win.titlebarAppearsTransparent = true
        win.backgroundColor = NSColor(state.currentTheme.windowSurface)
        win.appearance = state.appAppearanceMode.nsAppearance
        win.contentViewController = hostingController
        win.contentMinSize = NSSize(width: 1020, height: 720)
        win.delegate = self
        win.setFrameAutosaveName("CadenceStudioToolsWindow")
        if !win.setFrameUsingName("CadenceStudioToolsWindow") {
            win.setContentSize(NSSize(width: 1120, height: 780))
            win.center()
        } else {
            let cSize = win.contentRect(forFrameRect: win.frame).size
            if cSize.width < 1020 || cSize.height < 720 {
                win.setContentSize(NSSize(width: max(cSize.width, 1120), height: max(cSize.height, 780)))
            }
        }
        win.level = state.isPinned ? .floating : .normal
        win.isReleasedWhenClosed = false
        win.hidesOnDeactivate = false
        win.collectionBehavior.insert([.participatesInCycle, .managed])

        NotificationCenter.default.addObserver(
            forName: Notification.Name("CadenceAppearanceChanged"),
            object: nil,
            queue: .main
        ) { [weak self] notif in
            let mode = (notif.object as? AppAppearanceMode) ?? self?.stateManager?.appAppearanceMode
            self?.window?.appearance = mode?.nsAppearance
            if let theme = self?.stateManager?.currentTheme {
                self?.window?.backgroundColor = NSColor(theme.windowSurface)
            }
        }

        self.window = win
        installKeyMonitor()
        stateManager?.applyActivationPolicy(isStudioOpen: true)
        NSApp.activate(ignoringOtherApps: true)
        win.makeKeyAndOrderFront(nil)
    }

    private func installKeyMonitor() {
        removeKeyMonitor()
        keyMonitor = NSEvent.addLocalMonitorForEvents(matching: .keyDown) { [weak self] event in
            guard let self,
                  let win = self.window,
                  let state = self.stateManager,
                  event.window === win,
                  win.attachedSheet == nil,
                  event.modifierFlags.intersection(.deviceIndependentFlagsMask) == .command,
                  let raw = event.charactersIgnoringModifiers,
                  let digit = Int(raw),
                  digit >= 1 else {
                return event
            }
            let visibleTabs: [Int] = state.isFitnessEnabled ? [0, 1, 2, 6, 3, 4, 5] : [0, 1, 6, 3, 4, 5]
            guard digit <= visibleTabs.count else { return event }
            let target = visibleTabs[digit - 1]
            if state.activeStudioTab != target {
                if state.activeStudioTab == 5 && UnsavedSetupGuard.shared.hasUnsaved {
                    UnsavedSetupGuard.shared.confirmLeave { state.activeStudioTab = target }
                } else {
                    state.activeStudioTab = target
                }
            }
            return nil
        }
    }

    private func removeKeyMonitor() {
        if let monitor = keyMonitor {
            NSEvent.removeMonitor(monitor)
            keyMonitor = nil
        }
    }

    public func updatePinState(_ isPinned: Bool) {
        window?.level = isPinned ? .floating : .normal
    }

    public func close() {
        removeKeyMonitor()
        window?.orderOut(nil)
        window = nil
        stateManager?.applyActivationPolicy(isStudioOpen: false)
    }

    public func windowShouldClose(_ sender: NSWindow) -> Bool {
        if UnsavedSetupGuard.shared.hasUnsaved { UnsavedSetupGuard.shared.confirmLeave { [weak self] in self?.close() } }
        return !UnsavedSetupGuard.shared.hasUnsaved
    }

    public func windowWillClose(_ notification: Notification) {
        removeKeyMonitor()
        window = nil
        stateManager?.applyActivationPolicy(isStudioOpen: false)
    }
}
