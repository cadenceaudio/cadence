import SwiftUI

/// Compact borderless capsule in the menu bar popover to view and switch Flow's curation method.
struct MenuBarMethodChip: View {
    @ObservedObject var state: AppStateManager
    @State private var methodId: String = CurationMethodPicker.stored(.daily)

    private var activeOption: (id: String, label: String) {
        CurationMethodPicker.Domain.daily.options.first(where: { $0.id == methodId })
            ?? ("context_archetype", "Context Archetype (Default)")
    }

    private var shortLabel: String {
        activeOption.label
            .replacingOccurrences(of: " (Default)", with: "")
            .replacingOccurrences(of: " (My History)", with: "")
            .replacingOccurrences(of: " (Taste + Biometrics)", with: "")
            .replacingOccurrences(of: " (Seamless Pool)", with: "")
            .replacingOccurrences(of: " (Low-End Dynamics)", with: "")
    }

    var body: some View {
        Menu {
            Picker("Daily Curation Method", selection: Binding(
                get: { methodId },
                set: { newVal in
                    methodId = newVal
                    StorageManager.shared.setEnvValue(key: CurationMethodPicker.Domain.daily.key, value: newVal)
                }
            )) {
                ForEach(CurationMethodPicker.Domain.daily.options, id: \.id) { opt in
                    Text(opt.label).tag(opt.id)
                }
            }
            .pickerStyle(.inline)
            .labelsHidden()
        } label: {
            HStack(spacing: 3) {
                Image(systemName: "slider.horizontal.3")
                    .font(.cadenceSystem(size: 7.5, weight: .semibold))
                Text(shortLabel)
                    .font(.cadenceSystem(size: 8.5, weight: .medium))
                    .lineLimit(1)
            }
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(Capsule().fill(state.currentTheme.chipSurface))
            .foregroundColor(.cadenceSecondaryText)
        }
        .menuStyle(.borderlessButton)
        .menuIndicator(.hidden)
        .fixedSize()
        .onAppear { methodId = CurationMethodPicker.stored(.daily) }
        .onChange(of: state.dailyPulseCurationMode) { _ in
            methodId = CurationMethodPicker.stored(.daily)
        }
        .help("Daily Curation Method: \(activeOption.label)\n\(CurationMethodPicker.Domain.daily.explanation)")
    }
}
