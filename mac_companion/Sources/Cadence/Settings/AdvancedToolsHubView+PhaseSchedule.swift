import SwiftUI

extension AdvancedToolsHubView {
    /// Picker tag meaning "this Living Pulse shift is switched off" (ENABLE_PULSE_<PHASE>=false).
    static let phaseDisabledTag = "disabled"

    /// Maps a shift's time + enable flag onto one Picker selection: "disabled" or an "HH:MM" time.
    /// Choosing a time re-enables the shift while keeping the last chosen time when disabled.
    func phaseTimeBinding(_ time: Binding<String>, enabled: Binding<Bool>) -> Binding<String> {
        Binding(
            get: { enabled.wrappedValue ? time.wrappedValue : Self.phaseDisabledTag },
            set: { newValue in
                if newValue == Self.phaseDisabledTag {
                    enabled.wrappedValue = false
                } else {
                    enabled.wrappedValue = true
                    time.wrappedValue = newValue
                }
            }
        )
    }
}
