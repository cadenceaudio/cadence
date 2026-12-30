import SwiftUI

/// Composable Tempo & Harmonic Key alignment picker (`TEMPO_ALIGN_MODE`: off / auto / strict).
struct TempoAlignmentPicker: View {
    static let key = "TEMPO_ALIGN_MODE"
    static let explanation = "Aligns adjacent tracks by BPM and Camelot harmonic key alongside Sonic similarity. Auto activates on Electronic, Pop, Dance, and Workout mixes when >=30% of tracks have BPM (falls back cleanly to Sonic & Energy flow if coverage is lower)."

    var width: CGFloat = 175
    @State private var mode: String

    init(width: CGFloat = 175) {
        self.width = width
        _mode = State(initialValue: Self.stored())
    }

    private static func stored() -> String {
        let raw = (StorageManager.shared.getEnvValue(for: key) ?? "auto").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return ["off", "auto", "strict"].contains(raw) ? raw : "auto"
    }

    var body: some View {
        Picker("", selection: $mode) {
            Text("Off").tag("off")
            Text("Auto (Beat & Fit)").tag("auto")
            Text("Strict DJ Lock").tag("strict")
        }
        .labelsHidden()
        .pickerStyle(.menu)
        .frame(width: width, alignment: .leading)
        .help(Self.explanation)
        .onAppear { mode = Self.stored() }
        .onChange(of: mode) { value in
            StorageManager.shared.setEnvValue(key: Self.key, value: value)
        }
    }
}

/// Composable BPM Corridor Preset picker (`BPM_TARGET_PRESET`).
struct BpmTargetPresetPicker: View {
    static let key = "BPM_TARGET_PRESET"
    static let explanation = "Target BPM corridor for Beatmatch and Tempo-Aligned mixes. Auto picks a corridor from your prompt or workout routine."

    static let options: [(id: String, label: String)] = [
        ("auto", "Auto Corridor"),
        ("velvet_90_105", "Velvet & Head-Nod (90–105)"),
        ("boogie_108_118", "Mid-Tempo Boogie (108–118)"),
        ("club_120_128", "Club & Synth Pocket (120–128)"),
        ("high_voltage_132_145", "High-Voltage Drive (132–145)"),
        ("sprint_155_175", "Sprint & Cadence (155–175)"),
        ("progressive_ramp", "Progressive Ramp (108→138)")
    ]

    var width: CGFloat = 205
    @State private var preset: String

    init(width: CGFloat = 205) {
        self.width = width
        _preset = State(initialValue: Self.stored())
    }

    private static func stored() -> String {
        let raw = (StorageManager.shared.getEnvValue(for: key) ?? "auto").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        return options.contains(where: { $0.id == raw }) ? raw : "auto"
    }

    var body: some View {
        Picker("", selection: $preset) {
            ForEach(Self.options, id: \.id) { opt in
                Text(opt.label).tag(opt.id)
            }
        }
        .labelsHidden()
        .pickerStyle(.menu)
        .frame(width: width, alignment: .leading)
        .help(Self.explanation)
        .onAppear { preset = Self.stored() }
        .onChange(of: preset) { value in
            StorageManager.shared.setEnvValue(key: Self.key, value: value)
        }
    }
}
