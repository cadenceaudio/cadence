import SwiftUI

/// Compact inline controls for "Bridges:", "Bridge Method:", and "Method:",
/// designed to flow inside a parent `FlowLayout` without a redundant master toggle.
struct SonicBridgeModeControls: View {
    @ObservedObject var state: AppStateManager

    @ViewBuilder
    var body: some View {
        bridgesControl
        bridgeMethodControl
        curationMethodControl
    }

    var bridgesControl: some View {
        HStack(spacing: 5) {
            rowLabel("Bridges:")
            Picker("", selection: Binding(
                get: { state.sonicBridgeMode },
                set: { state.setSonicBridgeMode($0) }
            )) {
                Text("Off").tag("off")
                Text("Subtle (Max 2)").tag("subtle")
                Text("Balanced (Max 3)").tag("balanced")
                Text("Expressive (Max 6)").tag("expressive")
                Text("Flow Reorder + Bridge").tag("acoustic_flow")
            }
            .pickerStyle(.menu)
            .labelsHidden()
            .frame(width: 175, alignment: .leading)
            .help("Sonic Bridge Mode controls smooth acoustic transitions between LLM selections.\n• Off: Strict LLM-only playlist without added bridges.\n• Subtle (Max 2): Bridges up to 2 widest energy gaps.\n• Balanced (Max 3): Up to 3 bilateral harmonic bridges.\n• Expressive (Max 6): Up to 6 bridge tracks across energy blocks.\n• Flow Reorder + Bridge: Acoustically resequences LLM tracks along the smoothest harmonic path, then adds bridges only where gaps remain.\n\nFallback Cascade: If AudioMuse-AI is unavailable, smoothly falls back across Plex Sonic ➔ Navidrome ➔ ListenBrainz / Last.fm ➔ Local DB Acoustic Metadata.")
        }
        .fixedSize()
    }

    var bridgeMethodControl: some View {
        HStack(spacing: 5) {
            rowLabel("Bridge Source:")
            SonicBridgeMethodPicker(width: 215)
        }
        .fixedSize()
    }

    var curationMethodControl: some View {
        HStack(spacing: 5) {
            rowLabel("Method:")
            CurationMethodPicker(domain: .ai, width: 245)
            CurationMethodInfoButton(domain: .ai, state: state)
        }
        .fixedSize()
    }

    private func rowLabel(_ text: String) -> some View {
        Text(text)
            .font(.cadenceSystem(size: 11, weight: .medium))
            .foregroundColor(.cadenceSecondaryText)
            .lineLimit(1)
            .fixedSize(horizontal: true, vertical: false)
    }
}
