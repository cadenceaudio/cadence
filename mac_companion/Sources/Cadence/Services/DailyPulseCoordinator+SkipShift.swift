import SwiftUI
import AppKit

extension DailyPulseCoordinator {
    /// After a manual push, ask whether the next scheduled shift today should be skipped once.
    /// Default answer runs it as scheduled. Does nothing when no shift remains today.
    func promptSkipNextShift() {
        let path = repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let probe = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--skip-next-shift", "--dry-run"])
            let json = (try? JSONSerialization.jsonObject(with: probe.data) as? [String: Any]) ?? [:]
            guard let next = json["next_shift"] as? [String: Any],
                  let phase = next["phase"] as? String,
                  let time = next["time"] as? String else { return }
            let label = "\(phase.capitalized) (\(ClockFormat.display(time)))"
            DispatchQueue.main.async {
                let alert = NSAlert()
                alert.messageText = "Skip the next scheduled Flow shift?"
                alert.informativeText = "You just pushed a playlist manually. The next shift is \(label). Skip it once, or let it run as scheduled?"
                alert.addButton(withTitle: "Run \(phase.capitalized) as Scheduled")
                alert.addButton(withTitle: "Skip \(phase.capitalized) Shift")
                guard alert.runModal() == .alertSecondButtonReturn else { return }
                DispatchQueue.global(qos: .userInitiated).async {
                    let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--skip-next-shift"])
                    let out = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
                    if out["skipped"] as? Bool == true {
                        DispatchQueue.main.async { self.onStatusUpdate?("Skipping the \(label) shift") }
                    }
                }
            }
        }
    }
}
