import SwiftUI
import AppKit
import Combine

@main
struct CadenceApp {
    static func main() {
        BundleIdentifierMigration.migrateLegacyDefaultsIfNeeded()
        let app = NSApplication.shared
        let delegate = AppDelegate()
        app.delegate = delegate
        app.run()
    }
}

final class AppDelegate: NSObject, NSApplicationDelegate {
    public static weak var shared: AppDelegate?

    private var statusItem: NSStatusItem!
    private var popover: NSPopover!
    private var stateManager = AppStateManager()
    private var cancellables = Set<AnyCancellable>()
    private var lastIconSignature: String = ""
    private var lastToolTip: String = ""

    func applicationWillTerminate(_ notification: Notification) {
        shutdownHostOrClientLifecycle()
        NowPlayingKeyboardMonitor.shared.stop()
        PythonIPCWorker.shared.stop()
        WebRemoteService.shared.stop()
    }

    func applicationDidFinishLaunching(_ notification: Notification) {
        if CadenceEdition.isPublic {
            setenv("CADENCE_PUBLIC_EDITION", "1", 1)
        }
        AppDelegate.shared = self
        stateManager.applyAppearance()
        stateManager.applyActivationPolicy()
        NowPlayingKeyboardMonitor.shared.start(state: stateManager)
        WebRemoteService.shared.startIfEnabled()
        bootstrapHostOrClientLifecycle(stateManager: stateManager)
        NotificationService.shared.start { [weak self] target in
            self?.handleNotificationTarget(target)
        }
        WebAlertsService.shared.start()
        setupMainMenu()

        let popover = NSPopover()
        popover.appearance = stateManager.appAppearanceMode.nsAppearance ?? NSApp.effectiveAppearance
        popover.behavior = stateManager.isPinned ? .applicationDefined : .transient
        popover.animates = false
        popover.contentSize = NSSize(width: stateManager.popoverWidth, height: stateManager.popoverHeight)

        let hostingController = NSHostingController(
            rootView: ContentView()
                .environmentObject(stateManager)
        )
        hostingController.preferredContentSize = NSSize(width: stateManager.popoverWidth, height: stateManager.popoverHeight)
        popover.contentViewController = hostingController
        self.popover = popover

        // Observe Dynamic Appearance (Dark / Light / Follow System)
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleAppearanceChanged(_:)),
            name: Notification.Name("CadenceAppearanceChanged"),
            object: nil
        )

        // Observe Pin toggle changes to immediately switch popover behavior
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handlePinChanged(_:)),
            name: Notification.Name("CadencePinChanged"),
            object: nil
        )

        // Observe dynamic resizing from drag handle
        NotificationCenter.default.addObserver(
            self,
            selector: #selector(handleResizeChanged(_:)),
            name: Notification.Name("CadenceResizePopover"),
            object: nil
        )

        statusItem = NSStatusBar.system.statusItem(withLength: NSStatusItem.variableLength)
        if let button = statusItem.button {
            button.image = currentStatusItemIcon()
            button.toolTip = currentStatusToolTip()
            button.target = self
            button.action = #selector(statusBarButtonClicked(_:))
            button.sendAction(on: [.leftMouseUp, .rightMouseUp])
        }

        // Reactively update status item icon & tooltip when staged mixes, server reachability, host status, or alerts change
        Publishers.Merge3(
            stateManager.objectWillChange.map { _ in () },
            WebAlertsService.shared.objectWillChange.map { _ in () },
            CadenceHostRoleStore.shared.objectWillChange.map { _ in () }
        )
        .debounce(for: .milliseconds(50), scheduler: DispatchQueue.main)
        .sink { [weak self] _ in
            self?.refreshStatusItemIcon()
        }
        .store(in: &cancellables)

        DispatchQueue.main.asyncAfter(deadline: .now() + 4.0) { [weak self] in
            guard let repoPath = self?.stateManager.repoPath, !repoPath.isEmpty else { return }
            PicksCacheStore.shared.prewarmIfNeeded(repoPath: repoPath)
        }

        FloatingNowPlayingWindowController.shared.configure(
            state: stateManager,
            statusItemProvider: { [weak self] in self?.statusItem },
            isPopoverOpen: { [weak self] in self?.popover?.isShown == true }
        )
    }

    @objc private func handleAppearanceChanged(_ notification: Notification) {
        let mode = (notification.object as? AppAppearanceMode) ?? stateManager.appAppearanceMode
        popover.appearance = mode.nsAppearance
        if let window = popover.contentViewController?.view.window {
            window.appearance = mode.nsAppearance
        }
    }

    @objc private func handlePinChanged(_ notification: Notification) {
        guard let isPinned = notification.object as? Bool else { return }
        popover.behavior = isPinned ? .applicationDefined : .transient
        if let window = popover.contentViewController?.view.window {
            window.hidesOnDeactivate = false
            window.level = isPinned ? .floating : .popUpMenu
        }
        AdvancedToolsWindowController.shared.updatePinState(isPinned)
    }

    @objc private func handleResizeChanged(_ notification: Notification) {
        guard let size = notification.object as? NSSize else { return }
        if abs(stateManager.popoverWidth - size.width) >= 0.5 {
            stateManager.popoverWidth = size.width
        }
        if abs(stateManager.popoverHeight - size.height) >= 0.5 {
            stateManager.popoverHeight = size.height
        }
        popover.contentSize = size
        popover.contentViewController?.preferredContentSize = size
    }

    private func setupMainMenu() {
        let mainMenu = NSMenu()

        // 1. App Menu
        let appMenuItem = NSMenuItem()
        mainMenu.addItem(appMenuItem)
        let appMenu = NSMenu()
        appMenu.addItem(withTitle: "About Continuum", action: #selector(openAbout), keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "Settings...", action: #selector(openStudioSettings), keyEquivalent: ",")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "Hide Continuum", action: #selector(NSApplication.hide(_:)), keyEquivalent: "h")
        appMenu.addItem(withTitle: "Hide Others", action: #selector(NSApplication.hideOtherApplications(_:)), keyEquivalent: "h").keyEquivalentModifierMask = [.command, .option]
        appMenu.addItem(withTitle: "Show All", action: #selector(NSApplication.unhideAllApplications(_:)), keyEquivalent: "")
        appMenu.addItem(NSMenuItem.separator())
        appMenu.addItem(withTitle: "Quit Continuum", action: #selector(NSApplication.terminate(_:)), keyEquivalent: "q")
        appMenuItem.submenu = appMenu

        // File Menu (Cmd+W closes the front window, or dismisses the menu bar popover)
        let fileMenuItem = NSMenuItem()
        mainMenu.addItem(fileMenuItem)
        let fileMenu = NSMenu(title: "File")
        fileMenu.addItem(withTitle: "Close Window", action: #selector(closeFrontWindow(_:)), keyEquivalent: "w")
        fileMenuItem.submenu = fileMenu

        // 2. Edit Menu (Enables Cmd+A, Cmd+C, Cmd+V, Cmd+X, Cmd+Z in TextFields & TextEditors)
        let editMenuItem = NSMenuItem()
        mainMenu.addItem(editMenuItem)
        let editMenu = NSMenu(title: "Edit")

        editMenu.addItem(withTitle: "Undo", action: Selector(("undo:")), keyEquivalent: "z")
        editMenu.addItem(withTitle: "Redo", action: Selector(("redo:")), keyEquivalent: "Z")
        editMenu.addItem(NSMenuItem.separator())
        editMenu.addItem(withTitle: "Cut", action: #selector(NSText.cut(_:)), keyEquivalent: "x")
        editMenu.addItem(withTitle: "Copy", action: #selector(NSText.copy(_:)), keyEquivalent: "c")
        editMenu.addItem(withTitle: "Paste", action: #selector(NSText.paste(_:)), keyEquivalent: "v")
        editMenu.addItem(withTitle: "Select All", action: #selector(NSText.selectAll(_:)), keyEquivalent: "a")
        editMenuItem.submenu = editMenu

        // 3. View Menu
        let viewMenuItem = NSMenuItem()
        mainMenu.addItem(viewMenuItem)
        let viewMenu = NSMenu(title: "View")
        viewMenu.addItem(withTitle: "Toggle Menu Bar Popover", action: #selector(togglePopoverShortcut), keyEquivalent: "0")
        let openStudioItem = NSMenuItem(title: "Open Studio Workstation", action: #selector(openStudioShortcut), keyEquivalent: "1")
        openStudioItem.keyEquivalentModifierMask = [.command, .shift]
        viewMenu.addItem(openStudioItem)
        let cycleMiniItem = NSMenuItem(title: "Cycle Mini Player Mode", action: #selector(cycleFloatingPlayerMode), keyEquivalent: "m")
        cycleMiniItem.keyEquivalentModifierMask = [.command, .shift]
        viewMenu.addItem(cycleMiniItem)
        viewMenuItem.submenu = viewMenu

        // 4. Window Menu (Enables Cmd+` Window Cycling and Cmd+M Minimizing)
        let windowMenuItem = NSMenuItem()
        mainMenu.addItem(windowMenuItem)
        let windowMenu = NSMenu(title: "Window")
        NSApp.windowsMenu = windowMenu

        let cycleItem = NSMenuItem(title: "Cycle Through Windows", action: #selector(cycleAppWindows(_:)), keyEquivalent: "`")
        windowMenu.addItem(cycleItem)
        windowMenu.addItem(withTitle: "Minimize", action: #selector(NSWindow.performMiniaturize(_:)), keyEquivalent: "m")
        windowMenu.addItem(withTitle: "Zoom", action: #selector(NSWindow.performZoom(_:)), keyEquivalent: "")
        windowMenu.addItem(NSMenuItem.separator())
        windowMenu.addItem(withTitle: "Bring All to Front", action: #selector(NSApplication.arrangeInFront(_:)), keyEquivalent: "")

        windowMenuItem.submenu = windowMenu

        NSApp.mainMenu = mainMenu
    }

    /// Cmd+W: close the key window if it is closable; otherwise dismiss the menu bar popover.
    @objc private func closeFrontWindow(_ sender: Any?) {
        if let win = NSApp.keyWindow, win.styleMask.contains(.closable) {
            win.performClose(nil)
        } else if popover.isShown {
            popover.performClose(nil)
        }
    }

    // MARK: - Reopen & Window Management
    func applicationShouldHandleReopen(_ sender: NSApplication, hasVisibleWindows flag: Bool) -> Bool {
        if AdvancedToolsWindowController.shared.isOpen {
            AdvancedToolsWindowController.shared.activeWindow?.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
        } else if let button = statusItem?.button {
            if !popover.isShown {
                stateManager.refreshStatus()
                popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
                popover.contentViewController?.view.window?.makeKey()
            }
            NSApp.activate(ignoringOtherApps: true)
        }
        return true
    }

    func applicationDidBecomeActive(_ notification: Notification) {
        stateManager.applyActivationPolicy()
    }

    @objc private func openAbout() {
        AboutWindowController.shared.show()
    }

    @objc private func openStudioSettings() {
        AdvancedToolsWindowController.shared.show(state: stateManager, initialSection: .sources)
    }

    private func handleNotificationTarget(_ target: String) {
        switch target {
        case "playlists": AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 4)
        case "daily_pulse": AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 1)
        case "cadence_fit": AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 2)
        case "remote_web": AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 5, initialSection: .remoteWeb)
        case "notifications": AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 5, initialSection: .notifications)
        default: AdvancedToolsWindowController.shared.show(state: stateManager)
        }
    }

    @objc private func openStudioShortcut() {
        AdvancedToolsWindowController.shared.show(state: stateManager)
    }

    @objc private func togglePopoverShortcut() {
        if let button = statusItem?.button {
            togglePopover(button)
        }
    }

    @objc private func cycleFloatingPlayerMode() {
        FloatingPlayerSettings.shared.cycleMode()
    }

    @objc private func cycleAppWindows(_ sender: Any?) {
        // Collect visible candidate windows
        var candidates: [NSWindow] = []

        if let studioWin = AdvancedToolsWindowController.shared.activeWindow, studioWin.isVisible {
            candidates.append(studioWin)
        }

        if popover.isShown, let popoverWin = popover.contentViewController?.view.window, popoverWin.isVisible {
            candidates.append(popoverWin)
        }

        for win in NSApp.windows where win.isVisible && !candidates.contains(win) && win.canBecomeKey {
            // Ignore system status item windows
            let winClass = String(describing: type(of: win))
            if !winClass.contains("StatusBar") && !winClass.contains("NSPanel") {
                candidates.append(win)
            }
        }

        guard !candidates.isEmpty else {
            if let button = statusItem?.button {
                togglePopover(button)
            }
            return
        }

        if candidates.count == 1 {
            let win = candidates[0]
            win.makeKeyAndOrderFront(nil)
            NSApp.activate(ignoringOtherApps: true)
            return
        }

        // Find the index of the currently key/main window and cycle to the next
        let currentKey = NSApp.keyWindow
        let currentIndex = currentKey.flatMap { candidates.firstIndex(of: $0) } ?? -1
        let nextIndex = (currentIndex + 1) % candidates.count
        let targetWindow = candidates[nextIndex]

        targetWindow.makeKeyAndOrderFront(nil)
        NSApp.activate(ignoringOtherApps: true)
    }

    private func currentStatusItemIcon() -> NSImage {
        let snap = CadenceStatusItemHelper.statusItemSnapshot(state: stateManager)
        return CadenceStatusItemHelper.makeStatusItemIcon(hasNotification: snap.hasPending, alertRank: snap.alertRank)
    }

    private func currentStatusToolTip() -> String {
        CadenceStatusItemHelper.statusToolTip(state: stateManager)
    }

    private func refreshStatusItemIcon() {
        guard let button = statusItem?.button else { return }
        let snap = CadenceStatusItemHelper.statusItemSnapshot(state: stateManager)
        if snap.signature != lastIconSignature {
            lastIconSignature = snap.signature
            button.image = CadenceStatusItemHelper.makeStatusItemIcon(hasNotification: snap.hasPending, alertRank: snap.alertRank)
        }
        if snap.toolTip != lastToolTip {
            lastToolTip = snap.toolTip
            button.toolTip = snap.toolTip
        }
    }

    @objc private func statusBarButtonClicked(_ sender: NSStatusBarButton) {
        guard let event = NSApp.currentEvent else { return }
        if event.type == .rightMouseUp {
            showContextMenu(button: sender)
            return
        }
        togglePopover(sender)
    }

    private func togglePopover(_ sender: NSStatusBarButton) {
        if popover.isShown {
            popover.performClose(sender)
        } else {
            stateManager.refreshStatusIfStale(minInterval: 20.0)
            popover.show(relativeTo: sender.bounds, of: sender, preferredEdge: .minY)
            popover.contentViewController?.view.window?.makeKey()
        }
    }

    private func showContextMenu(button: NSStatusBarButton) {
        if stateManager.statusKind == .error || (CadenceHostRoleStore.shared.isClientMode && !CadenceHostRoleStore.shared.connectionStatus.isConnected) {
            stateManager.refreshStatusIfStale(minInterval: 5.0)
        }
        let menu = NSMenu()
        addStatusMenuItems(to: menu)
        menu.addItem(NSMenuItem(title: "Open Continuum", action: #selector(openPopoverFromMenu), keyEquivalent: "o"))
        menu.addItem(NSMenuItem(title: "Sync Library Now", action: #selector(quickSync), keyEquivalent: "s"))
        let miniItem = NSMenuItem(title: "Mini Player & Nudge", action: nil, keyEquivalent: "")
        let miniSubmenu = NSMenu()
        for mode in FloatingPlayerMode.allCases {
            let item = NSMenuItem(title: mode.displayName, action: #selector(selectFloatingModeFromMenu(_:)), keyEquivalent: "")
            item.target = self
            item.representedObject = mode.rawValue
            item.state = (FloatingPlayerSettings.shared.mode == mode) ? .on : .off
            miniSubmenu.addItem(item)
        }
        miniItem.submenu = miniSubmenu
        menu.addItem(miniItem)
        menu.addItem(NSMenuItem.separator())
        menu.addItem(NSMenuItem(title: "Quit Continuum", action: #selector(quitApp), keyEquivalent: "q"))

        statusItem.menu = menu
        button.performClick(nil)
        statusItem.menu = nil
    }

    private func addStatusMenuItems(to menu: NSMenu) {
        let alerts = CadenceStatusItemHelper.activeAlerts(state: stateManager)
        let pending = stateManager.pendingPlaylist
        let roleSummary = alerts.isEmpty ? CadenceStatusItemHelper.healthyRoleMenuSummary() : nil
        guard !alerts.isEmpty || roleSummary != nil || pending != nil else { return }

        if let summary = roleSummary {
            let item = NSMenuItem(
                title: summary.title,
                action: #selector(alertMenuItemClicked(_:)),
                keyEquivalent: ""
            )
            item.target = self
            item.toolTip = summary.toolTip
            item.representedObject = "open_remote_web"
            menu.addItem(item)
        }

        for alert in alerts {
            let marker = alert.rank >= 2 ? "🔴" : "🟠"
            let item = NSMenuItem(
                title: "\(marker) \(alert.title)",
                action: #selector(alertMenuItemClicked(_:)),
                keyEquivalent: ""
            )
            item.target = self
            item.toolTip = alert.detail
            item.representedObject = alert.action
            menu.addItem(item)
        }

        if let pending = pending {
            let title = pending.title.isEmpty ? "New AI Playlist" : pending.title
            let item = NSMenuItem(
                title: "🟢 Staged Mix Ready: \(title)",
                action: #selector(openStagedPreviewFromMenu),
                keyEquivalent: ""
            )
            item.target = self
            item.toolTip = "Open AI DJ Curation Review to inspect or push this mix."
            menu.addItem(item)
        }

        menu.addItem(NSMenuItem.separator())
    }

    @objc private func alertMenuItemClicked(_ sender: NSMenuItem) {
        performAlertAction(sender.representedObject as? String)
    }

    @objc private func openStagedPreviewFromMenu() {
        PlaylistPreviewWindowController.shared.show(state: stateManager)
    }

    private func performAlertAction(_ action: String?) {
        switch action {
        case "open_sources":
            AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 5, initialSection: .sources)
        case "open_graphs":
            AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 5, initialSection: .sources, initialMusicSubTab: .graphs)
        case "open_ratings_sync":
            AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 5, initialSection: .sources, initialMusicSubTab: .routing)
            if stateManager.ratingsSyncDetails.lastConflicts.isEmpty && stateManager.ratingsSyncDetails.preview == nil {
                stateManager.syncRatingsNow(dryRun: true)
            }
        case "open_ai_curators":
            AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 5, initialSection: .aiCurators)
        case "open_daily_pulse":
            AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 1)
        case "open_diagnostics":
            AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 5, initialSection: .diagnostics)
        case "open_remote_web":
            AdvancedToolsWindowController.shared.show(state: stateManager, initialTab: 5, initialSection: .remoteWeb)
        default:
            openPopoverFromMenu()
        }
    }

    @objc private func openPopoverFromMenu() {
        if let button = statusItem.button, !popover.isShown {
            stateManager.refreshStatus()
            popover.show(relativeTo: button.bounds, of: button, preferredEdge: .minY)
            popover.contentViewController?.view.window?.makeKey()
        }
    }

    @objc private func quickSync() {
        stateManager.syncPlexLibrary()
    }

    @objc private func selectFloatingModeFromMenu(_ sender: NSMenuItem) {
        if let raw = sender.representedObject as? String,
           let mode = FloatingPlayerMode(rawValue: raw) {
            FloatingPlayerSettings.shared.mode = mode
        }
    }

    @objc private func quitApp() {
        NSApplication.shared.terminate(nil)
    }
}
