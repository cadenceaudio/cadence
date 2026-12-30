import SwiftUI
import Combine

extension AppStateManager {
    /// Padded mix length for a routine at the *currently selected* padding, so labels update
    /// the moment the picker changes. Mirrors `hevy_bridge.calculate_padded_workout_duration`.
    public func hevyPaddedMinutes(for routine: HevyRoutineItem) -> Int {
        let base = max(10, routine.durationMinutes)
        let pct = hevyDurationPaddingPct
        if pct <= 0 { return min(120, base) }
        let scaled = Int((Double(base) * (1.0 + Double(pct) / 100.0)).rounded())
        return min(120, max(scaled, base + 6))
    }
}

/// Time Padding menu for the Hevy routines header.
struct HevyPaddingPicker: View {
    @ObservedObject var state: AppStateManager
    var showsLabel: Bool = true

    /// Display-only snap for legacy values (mirrors `config.snap_hevy_padding_pct`).
    static func nearestChoice(_ pct: Int) -> Int {
        if pct <= 7 { return 0 }
        if pct <= 22 { return 15 }
        if pct <= 40 { return 30 }
        if pct <= 62 { return 50 }
        return 75
    }

    var body: some View {
        HStack(spacing: 6) {
            if showsLabel {
                Text("Time Padding:")
                    .font(.cadenceSystem(size: 11, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }
            Picker("", selection: Binding(
                get: { Self.nearestChoice(state.hevyDurationPaddingPct) },
                set: { state.setHevyDurationPaddingPct($0) }
            )) {
                Text("0% (Exact Match)").tag(0)
                Text("15% (Light Buffer)").tag(15)
                Text("30% (Standard Rest)").tag(30)
                Text("50% (Heavy Rest)").tag(50)
                Text("75% (Extended / Marathon)").tag(75)
            }
            .labelsHidden()
            .pickerStyle(.menu)
            .frame(width: 195, alignment: .leading)
            .controlSize(.small)
        }
    }
}

/// Slim progress strip shown under a Hevy routine while its mix is being curated:
/// stage label, elapsed time vs. the target mix length, and a gradient progress line
/// (same look as `CurationSynthesisBannerView`).
struct RoutineCurationProgressStrip: View {
    @ObservedObject var state: AppStateManager
    let targetMinutes: Int

    @State private var startTime = Date()
    @State private var elapsed = 0
    private let timer = Timer.publish(every: 0.5, on: .main, in: .common).autoconnect()

    private var stage: (index: Int, title: String, progress: Double) {
        switch elapsed {
        case ..<3: return (1, "Context & Biometrics", 0.12 + Double(elapsed) * 0.08)
        case ..<7: return (2, "Library & Sonic Bridges", 0.36 + Double(elapsed - 3) * 0.05)
        case ..<30: return (3, "Curation Arc (\(targetMinutes)m)", 0.56 + Double(elapsed - 7) * 0.012)
        default: return (4, "Acoustic Mastering", min(0.94, 0.84 + Double(elapsed - 30) * 0.004))
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 6) {
                Text("Stage \(stage.index)/4: \(stage.title)")
                    .font(.cadenceSystem(size: 9.5, weight: .semibold))
                    .lineLimit(1)
                Spacer(minLength: 8)
                Text(String(format: "%02d:%02d", elapsed / 60, elapsed % 60))
                    .font(.cadenceSystem(size: 9.5, weight: .bold, design: .monospaced))
                    .foregroundColor(state.currentTheme.actionTint)
            }
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Capsule().fill(Color.primary.opacity(0.08))
                    Capsule()
                        .fill(LinearGradient(colors: state.currentTheme.progressGradientColors,
                                             startPoint: .leading, endPoint: .trailing))
                        .frame(width: max(8, geo.size.width * CGFloat(stage.progress)))
                        .animation(.easeInOut(duration: 0.35), value: stage.progress)
                }
            }
            .frame(height: 3)
        }
        .onReceive(timer) { now in elapsed = Int(now.timeIntervalSince(startTime)) }
        .onAppear { startTime = Date(); elapsed = 0 }
    }
}
