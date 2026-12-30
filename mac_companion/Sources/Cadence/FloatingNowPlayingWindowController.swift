import AppKit
import Combine
import SwiftUI

private final class NonActivatingFloatingPanel: NSPanel {
    var allowsKeyFocus: Bool = false
    override var canBecomeKey: Bool { allowsKeyFocus }
    override var canBecomeMain: Bool { false }

    override func sendEvent(_ event: NSEvent) {
        if event.type == .leftMouseDown, allowsKeyFocus, !isKeyWindow {
            makeKey()
        }
        super.sendEvent(event)
    }
}

private struct FloatingAnchor: Codable, Equatable {
    var anchorX: CGFloat
    var anchorY: CGFloat
    var rightAnchored: Bool
    var topAnchored: Bool
}

/// Manages the optional non-activating floating mini-player & unrated-track nudge panel.
public final class FloatingNowPlayingWindowController: NSObject, NSWindowDelegate {
    public static let shared = FloatingNowPlayingWindowController()
    private static let anchorKey = "cadence_floating_player_anchor_v2"

    private var panel: NonActivatingFloatingPanel?
    private var hostingView: NSHostingView<FloatingNowPlayingView>?
    private weak var stateManager: AppStateManager?
    private var statusItemProvider: (() -> NSStatusItem?)?
    private var isPopoverOpenProvider: (() -> Bool)?

    private var cancellables = Set<AnyCancellable>()
    private var isObservingNowPlaying = false
    private var dismissWorkItem: DispatchWorkItem?
    private var isHoveringNudge = false
    private var isProgrammaticFrameUpdate = false
    private var currentAnchor: FloatingAnchor?

    private override init() {
        super.init()
        if let data = UserDefaults.standard.data(forKey: Self.anchorKey),
           let decoded = try? JSONDecoder().decode(FloatingAnchor.self, from: data) {
            self.currentAnchor = decoded
        }
    }

    public func configure(
        state: AppStateManager,
        statusItemProvider: @escaping () -> NSStatusItem?,
        isPopoverOpen: @escaping () -> Bool
    ) {
        self.stateManager = state
        self.statusItemProvider = statusItemProvider
        self.isPopoverOpenProvider = isPopoverOpen

        cancellables.removeAll()

        FloatingPlayerSettings.shared.objectWillChange
            .receive(on: DispatchQueue.main)
            .sink { [weak self] _ in
                DispatchQueue.main.async { self?.reconcile() }
            }
            .store(in: &cancellables)

        NowPlayingStore.shared.$activeTracks
            .receive(on: DispatchQueue.main)
            .sink { [weak self] _ in
                self?.reconcile()
            }
            .store(in: &cancellables)

        NowPlayingStore.shared.$pendingUnratedNudge
            .receive(on: DispatchQueue.main)
            .sink { [weak self] _ in
                self?.reconcile()
            }
            .store(in: &cancellables)

        NotificationCenter.default.publisher(for: Notification.Name("CadenceAppearanceChanged"))
            .receive(on: DispatchQueue.main)
            .sink { [weak self] notif in
                let mode = (notif.object as? AppAppearanceMode) ?? self?.stateManager?.appAppearanceMode
                self?.panel?.appearance = mode?.nsAppearance
            }
            .store(in: &cancellables)

        reconcile()
    }

    public func setHovering(_ hovering: Bool) {
        isHoveringNudge = hovering
        guard FloatingPlayerSettings.shared.mode == .unratedNudge else { return }
        if hovering {
            dismissWorkItem?.cancel()
            dismissWorkItem = nil
        } else if NowPlayingStore.shared.pendingUnratedNudge != nil {
            scheduleNudgeAutoDismiss(delay: 6.0)
        }
    }

    public func dismissNudge(after delay: TimeInterval = 0) {
        dismissWorkItem?.cancel()
        dismissWorkItem = nil
        if delay <= 0 {
            NowPlayingStore.shared.dismissUnratedNudge()
            panel?.orderOut(nil)
            return
        }
        let work = DispatchWorkItem { [weak self] in
            NowPlayingStore.shared.dismissUnratedNudge()
            self?.panel?.orderOut(nil)
        }
        dismissWorkItem = work
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
    }

    /// Commits the current panel frame as the user's new quadrant anchor after an explicit drag.
    public func commitUserDraggedFrame() {
        guard FloatingPlayerSettings.shared.mode == .alwaysFloating,
              let panel else { return }
        let frame = panel.frame
        let screen = panel.screen ?? NSScreen.screens.first(where: { $0.frame.intersects(frame) }) ?? NSScreen.main
        let visible = screen?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let rightAnchored = frame.midX >= visible.midX
        let topAnchored = frame.midY >= visible.midY
        let anchor = FloatingAnchor(
            anchorX: rightAnchored ? frame.maxX : frame.minX,
            anchorY: topAnchored ? frame.maxY : frame.minY,
            rightAnchored: rightAnchored,
            topAnchored: topAnchored
        )
        saveAnchor(anchor)
    }

    public func snapToCorner(_ corner: FloatingPlayerCorner, animated: Bool = true) {
        let size = hostingView.map { fittedSize(for: $0) } ?? (panel?.frame.size ?? NSSize(width: 250, height: 56))
        let screen = panel?.screen ?? NSScreen.main
        let visible = screen?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let anchor: FloatingAnchor
        switch corner {
        case .topLeft:
            anchor = FloatingAnchor(anchorX: visible.minX + 20, anchorY: visible.maxY - 20, rightAnchored: false, topAnchored: true)
        case .topRight:
            anchor = FloatingAnchor(anchorX: visible.maxX - 20, anchorY: visible.maxY - 20, rightAnchored: true, topAnchored: true)
        case .bottomLeft:
            anchor = FloatingAnchor(anchorX: visible.minX + 20, anchorY: visible.minY + 20, rightAnchored: false, topAnchored: false)
        case .bottomRight:
            anchor = FloatingAnchor(anchorX: visible.maxX - 20, anchorY: visible.minY + 20, rightAnchored: true, topAnchored: false)
        }
        saveAnchor(anchor)
        guard let panel, panel.isVisible else { return }
        let targetFrame = anchoredFrame(for: size)
        applyPanelFrame(panel, targetFrame: targetFrame, animated: animated)
    }

    public func resizeToFit(animated: Bool = false) {
        guard let panel, let hostingView, panel.isVisible else { return }
        let oldFrame = panel.frame
        let size = fittedSize(for: hostingView)
        let targetFrame: NSRect
        if FloatingPlayerSettings.shared.mode == .unratedNudge {
            targetFrame = NSRect(origin: nudgeOrigin(for: size), size: size)
        } else {
            targetFrame = anchoredFrame(for: size)
        }
        if framesNearlyEqual(targetFrame, oldFrame) { return }
        applyPanelFrame(panel, targetFrame: targetFrame, animated: animated)
    }

    public func windowDidMove(_ notification: Notification) {
        guard !isProgrammaticFrameUpdate,
              (NSEvent.pressedMouseButtons & 1) != 0,
              FloatingPlayerSettings.shared.mode == .alwaysFloating else { return }
        commitUserDraggedFrame()
    }

    private func applyPanelFrame(_ panel: NonActivatingFloatingPanel, targetFrame: NSRect, animated: Bool) {
        isProgrammaticFrameUpdate = true
        if animated {
            NSAnimationContext.runAnimationGroup({ ctx in
                ctx.duration = 0.20
                ctx.timingFunction = CAMediaTimingFunction(name: .easeInEaseOut)
                panel.animator().setFrame(targetFrame, display: true)
            }, completionHandler: { [weak self] in
                DispatchQueue.main.async {
                    self?.isProgrammaticFrameUpdate = false
                }
            })
        } else {
            panel.setFrame(targetFrame, display: true, animate: false)
            isProgrammaticFrameUpdate = false
        }
    }

    // MARK: - Reconciliation

    public func reconcile() {
        guard let state = stateManager else { return }
        let settings = FloatingPlayerSettings.shared
        let store = NowPlayingStore.shared

        switch settings.mode {
        case .off:
            dismissWorkItem?.cancel()
            dismissWorkItem = nil
            panel?.orderOut(nil)
            setObserving(false, repoPath: state.repoPath)

        case .alwaysFloating:
            dismissWorkItem?.cancel()
            dismissWorkItem = nil
            setObserving(true, repoPath: state.repoPath)
            if settings.autoHideWhenIdle && store.activeTracks.isEmpty {
                panel?.orderOut(nil)
            } else {
                showAlwaysFloatingPanel(state: state, settings: settings)
            }

        case .unratedNudge:
            setObserving(true, repoPath: state.repoPath)
            let suppress = (isPopoverOpenProvider?() == true) || AdvancedToolsWindowController.shared.isOpen
            if let _ = store.pendingUnratedNudge, !suppress {
                showUnratedNudgePanel(state: state)
            } else {
                dismissWorkItem?.cancel()
                dismissWorkItem = nil
                panel?.orderOut(nil)
            }
        }
    }

    private func setObserving(_ shouldObserve: Bool, repoPath: String) {
        if shouldObserve && !isObservingNowPlaying {
            isObservingNowPlaying = true
            NowPlayingStore.shared.beginObserving(repoPath: repoPath, background: true)
        } else if !shouldObserve && isObservingNowPlaying {
            isObservingNowPlaying = false
            NowPlayingStore.shared.endObserving(background: true)
        }
    }

    private func ensurePanel(state: AppStateManager) -> (NonActivatingFloatingPanel, NSHostingView<FloatingNowPlayingView>) {
        if let panel, let hostingView {
            panel.appearance = state.appAppearanceMode.nsAppearance
            return (panel, hostingView)
        }
        let hv = NSHostingView(rootView: FloatingNowPlayingView(state: state))
        let p = NonActivatingFloatingPanel(
            contentRect: NSRect(x: 0, y: 0, width: 400, height: 100),
            styleMask: [.borderless, .nonactivatingPanel],
            backing: .buffered,
            defer: false
        )
        p.level = .floating
        p.becomesKeyOnlyIfNeeded = true
        p.isOpaque = false
        p.backgroundColor = .clear
        p.hasShadow = true
        p.hidesOnDeactivate = false
        p.isReleasedWhenClosed = false
        p.appearance = state.appAppearanceMode.nsAppearance
        p.contentView = hv
        p.delegate = self
        self.panel = p
        self.hostingView = hv
        return (p, hv)
    }

    private func showAlwaysFloatingPanel(state: AppStateManager, settings: FloatingPlayerSettings) {
        let (panel, hv) = ensurePanel(state: state)
        panel.allowsKeyFocus = true
        panel.becomesKeyOnlyIfNeeded = false
        panel.isMovableByWindowBackground = true
        panel.collectionBehavior = settings.showOnAllSpaces
            ? [.canJoinAllSpaces, .fullScreenAuxiliary]
            : [.fullScreenAuxiliary]

        let size = fittedSize(for: hv)
        let targetFrame = anchoredFrame(for: size)
        if !panel.isVisible {
            applyPanelFrame(panel, targetFrame: targetFrame, animated: false)
            panel.orderFrontRegardless()
        } else if !framesNearlyEqual(targetFrame, panel.frame) {
            applyPanelFrame(panel, targetFrame: targetFrame, animated: false)
        }
    }

    private func showUnratedNudgePanel(state: AppStateManager) {
        let (panel, hv) = ensurePanel(state: state)
        panel.allowsKeyFocus = false
        panel.becomesKeyOnlyIfNeeded = true
        panel.isMovableByWindowBackground = false
        panel.collectionBehavior = [.canJoinAllSpaces, .fullScreenAuxiliary]

        let size = fittedSize(for: hv)
        let targetFrame = NSRect(origin: nudgeOrigin(for: size), size: size)
        applyPanelFrame(panel, targetFrame: targetFrame, animated: false)
        panel.orderFrontRegardless()

        if !isHoveringNudge && dismissWorkItem == nil {
            scheduleNudgeAutoDismiss(delay: 10.0)
        }
    }

    private func scheduleNudgeAutoDismiss(delay: TimeInterval) {
        dismissWorkItem?.cancel()
        let work = DispatchWorkItem { [weak self] in
            NowPlayingStore.shared.dismissUnratedNudge()
            self?.panel?.orderOut(nil)
            self?.dismissWorkItem = nil
        }
        dismissWorkItem = work
        DispatchQueue.main.asyncAfter(deadline: .now() + delay, execute: work)
    }

    private func fittedSize(for hostingView: NSHostingView<FloatingNowPlayingView>) -> NSSize {
        hostingView.layoutSubtreeIfNeeded()
        let fit = hostingView.fittingSize
        return NSSize(width: max(220, fit.width), height: max(48, fit.height))
    }

    private func defaultAnchor() -> FloatingAnchor {
        let visible = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        return FloatingAnchor(
            anchorX: visible.maxX - 20,
            anchorY: visible.minY + 20,
            rightAnchored: true,
            topAnchored: false
        )
    }

    private func saveAnchor(_ anchor: FloatingAnchor) {
        currentAnchor = anchor
        if let data = try? JSONEncoder().encode(anchor) {
            UserDefaults.standard.set(data, forKey: Self.anchorKey)
        }
    }

    private func anchoredFrame(for size: NSSize) -> NSRect {
        let anchor = currentAnchor ?? defaultAnchor()
        let x = anchor.rightAnchored ? (anchor.anchorX - size.width) : anchor.anchorX
        let y = anchor.topAnchored ? (anchor.anchorY - size.height) : anchor.anchorY
        return NSRect(origin: clampOrigin(NSPoint(x: x, y: y), size: size), size: size)
    }

    private func framesNearlyEqual(_ a: NSRect, _ b: NSRect) -> Bool {
        abs(a.origin.x - b.origin.x) < 0.5
            && abs(a.origin.y - b.origin.y) < 0.5
            && abs(a.size.width - b.size.width) < 0.5
            && abs(a.size.height - b.size.height) < 0.5
    }

    private func nudgeOrigin(for size: NSSize) -> NSPoint {
        if let button = statusItemProvider?()?.button, let btnWin = button.window {
            let btnFrame = btnWin.frame
            let x = btnFrame.midX - (size.width / 2.0)
            let y = btnFrame.minY - size.height - 6.0
            return clampOrigin(NSPoint(x: x, y: y), size: size)
        }
        let visible = NSScreen.main?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        return NSPoint(x: visible.maxX - size.width - 20, y: visible.maxY - size.height - 12)
    }

    private func clampOrigin(_ origin: NSPoint, size: NSSize) -> NSPoint {
        let screen = NSScreen.screens.first(where: { $0.frame.contains(origin) }) ?? NSScreen.main
        let visible = screen?.visibleFrame ?? NSRect(x: 0, y: 0, width: 1440, height: 900)
        let x = max(visible.minX + 8, min(origin.x, visible.maxX - size.width - 8))
        let y = max(visible.minY + 8, min(origin.y, visible.maxY - size.height - 8))
        return NSPoint(x: x, y: y)
    }
}
