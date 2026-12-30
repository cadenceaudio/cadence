import AppKit
import SwiftUI

/// Bridges the Studio window's unsaved Smart Setup state to window-level exits (Done, close button,
/// leaving the Smart Setup tab). The hub view keeps `hasUnsaved`, `save` and `revert` current.
final class UnsavedSetupGuard {
    static let shared = UnsavedSetupGuard()

    var hasUnsaved = false
    var save: (() -> Void)?
    var revert: (() -> Void)?

    /// Runs `proceed` immediately when nothing is unsaved; otherwise asks Save / Discard / Cancel first.
    func confirmLeave(proceed: @escaping () -> Void) {
        guard hasUnsaved else { proceed(); return }
        let alert = NSAlert()
        alert.messageText = "You Have Unsaved Setup Changes"
        alert.informativeText = "Save them before leaving, or discard them and keep the previously saved settings."
        alert.addButton(withTitle: "Save Changes")
        alert.addButton(withTitle: "Discard Changes")
        alert.addButton(withTitle: "Cancel")
        switch alert.runModal() {
        case .alertFirstButtonReturn:
            save?()
            proceed()
        case .alertSecondButtonReturn:
            revert?()
            proceed()
        default:
            break
        }
    }
}

extension UnsavedSetupGuard {
    /// A tab binding that asks before leaving `protecting` while setup edits are unsaved.
    func guarded(_ tab: Binding<Int>, protecting: Int) -> Binding<Int> {
        Binding(
            get: { tab.wrappedValue },
            set: { newTab in
                guard tab.wrappedValue == protecting, newTab != protecting else { tab.wrappedValue = newTab; return }
                self.confirmLeave { tab.wrappedValue = newTab }
            }
        )
    }
}

extension View {
    /// Keeps the shared guard in sync with this view's dirty state and save/revert actions.
    func trackUnsavedSetup(dirty: Bool, save: @escaping () -> Void, revert: @escaping () -> Void) -> some View {
        self
            .onChange(of: dirty) { UnsavedSetupGuard.shared.hasUnsaved = $0 }
            .onAppear {
                UnsavedSetupGuard.shared.save = save
                UnsavedSetupGuard.shared.revert = revert
            }
            .onDisappear {
                UnsavedSetupGuard.shared.hasUnsaved = false
                UnsavedSetupGuard.shared.save = nil
                UnsavedSetupGuard.shared.revert = nil
            }
    }
}
