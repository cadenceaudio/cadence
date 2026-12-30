import SwiftUI

/// "Sonic Bridges:", "Bridge Method:", "Cohesion:", and optional Curation Method laid out via FlowLayout,
/// with an on-demand "?" Guide popover instead of an inline multi-line prose block.
/// `methodKey` is the per-context setting (DAILY_PULSE_BRIDGE_METHOD, CADENCE_FIT_BRIDGE_METHOD).
struct BridgeSettingsRow: View {
    struct GuideItem {
        let title: String
        let detail: String
    }

    static let defaultGuideItems: [GuideItem] = [
        GuideItem(title: "Sonic Bridges", detail: "Sets how many bridge tracks are added to smooth wide gaps."),
        GuideItem(title: "Bridge Method", detail: "Picks which source finds them: Automatic, Plex Sonic Analysis, AudioMuse Song Path, or Plex and AudioMuse compared for each gap."),
        GuideItem(title: "Cohesion", detail: "Sets how closely neighbouring songs sound alike (Loose gives more surprise)."),
        GuideItem(title: "Sonic Map", detail: "Builds playlists from groups of tracks that really sound alike.")
    ]

    @Binding var mode: String
    let methodKey: String
    let modeHelp: String
    var curationMethodDomain: CurationMethodPicker.Domain? = nil
    var state: AppStateManager? = nil
    var guideItems: [GuideItem] = BridgeSettingsRow.defaultGuideItems

    @State private var showGuidePopover = false

    var body: some View {
        FlowLayout(horizontalSpacing: 12, verticalSpacing: 6, rowAlignment: .center) {
            if let domain = curationMethodDomain {
                curationControl(domain)
            }
            modeControl
            methodControl
            cohesionControl
            SonicMapToggle()
            guideButton
        }
        .controlSize(.small)
    }

    private var guideButton: some View {
        Button(action: { showGuidePopover.toggle() }) {
            HStack(spacing: 4) {
                Image(systemName: "questionmark.circle")
                    .font(.cadenceSystem(size: 10.5, weight: .semibold))
                Text("Guide")
                    .font(.cadenceSystem(size: 10.5, weight: .medium))
            }
        }
        .buttonStyle(.bordered)
        .controlSize(.small)
        .fixedSize()
        .help("Explain Sonic Bridges, Bridge Method, Cohesion, and Sonic Map")
        .popover(isPresented: $showGuidePopover, arrowEdge: .bottom) {
            VStack(alignment: .leading, spacing: 8) {
                Text("Audio Pipeline & Cohesion Guide")
                    .font(.cadenceSystem(size: 12, weight: .bold))
                ForEach(Array(guideItems.enumerated()), id: \.offset) { _, item in
                    HStack(alignment: .top, spacing: 6) {
                        Text("•")
                            .font(.cadenceSystem(size: 11, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                        (Text("\(item.title): ").fontWeight(.semibold) + Text(item.detail))
                            .font(.cadenceSystem(size: 11))
                            .foregroundColor(.primary)
                            .fixedSize(horizontal: false, vertical: true)
                            .multilineTextAlignment(.leading)
                    }
                }
            }
            .padding(14)
            .frame(width: 360, alignment: .leading)
        }
    }

    private var modeControl: some View {
        HStack(spacing: 6) {
            label("Sonic Bridges:")
            Picker("", selection: $mode) {
                Text("Off").tag("off")
                Text("Subtle (Max 2)").tag("subtle")
                Text("Balanced (Max 3)").tag("balanced")
                Text("Expressive (Max 6)").tag("expressive")
                Text("Flow Reorder + Bridge").tag("acoustic_flow")
            }
            .labelsHidden()
            .pickerStyle(.menu)
            .frame(width: 175, alignment: .leading)
            .help(modeHelp)
        }
        .fixedSize()
    }

    private var methodControl: some View {
        HStack(spacing: 6) {
            label("Bridge Method:")
            SonicBridgeMethodPicker(key: methodKey, width: 215)
        }
        .fixedSize()
    }

    private var cohesionControl: some View {
        HStack(spacing: 6) {
            label("Cohesion:")
            CohesionPicker(width: 175)
        }
        .fixedSize()
    }

    private func curationControl(_ domain: CurationMethodPicker.Domain) -> some View {
        HStack(spacing: 6) {
            label(domain.labelText)
            CurationMethodPicker(domain: domain, width: 220)
            CurationMethodInfoButton(domain: domain, state: state)
        }
        .fixedSize()
    }

    private func label(_ text: String) -> some View {
        Text(text)
            .font(.cadenceSystem(size: 11, weight: .medium))
            .foregroundColor(.cadenceSecondaryText)
            .lineLimit(1)
            .fixedSize(horizontal: true, vertical: false)
    }
}
