import SwiftUI
import Combine

/// High-craft animated progress view displayed in the AI Playlist Preview window
/// while manual curation, Flow synthesis, or A/B Shootouts are running.
public struct CurationSynthesisProgressView: View {
    @ObservedObject var state: AppStateManager
    
    @State private var startTime = Date()
    @State private var elapsedSeconds: Int = 0
    @State private var simulatedProgress: Double = 0.08
    @State private var activeStageIndex: Int = 0
    
    private let timer = Timer.publish(every: 0.25, on: .main, in: .common).autoconnect()
    
    public struct SynthesisStage: Identifiable {
        public let id: Int
        public let title: String
        public let subtitle: String
        public let icon: String
    }
    
    public init(state: AppStateManager) {
        self.state = state
    }
    
    private var stages: [SynthesisStage] {
        let isShootout = state.activeCurationIsDual
        let targetMins = currentTargetMinutes
        let modeName = state.dailyPulseCurationMode.displayName
        let singleProvider = LLMProvider.label(state.aiProvider, empty: "AI", unknown: state.aiProvider.capitalized)
        let shootoutPair = LLMProvider.shootoutLabel(
            defaultTag: state.aiProvider,
            partnerTag: StorageManager.shared.getEnvValue(for: "AI_SHOOTOUT_PARTNER") ?? "",
            enabledNames: state.configuredLLMNames
        )
        return [
            SynthesisStage(
                id: 0,
                title: "Atmospheric & Biometric Context",
                subtitle: "Aligning circadian phase, weather telemetry, and autonomic vitals",
                icon: "sparkles.tv"
            ),
            SynthesisStage(
                id: 1,
                title: "Library Catalog & Sonic Bridge Scan",
                subtitle: "Filtering rated catalog, \(ArtistCooldownSummary.configuredDays)-day artist cooldowns, and AudioMuse embeddings",
                icon: "waveform.badge.magnifyingglass"
            ),
            SynthesisStage(
                id: 2,
                title: isShootout ? "Dual-Model A/B Shootout Synthesis" : "\(singleProvider) Narrative Synthesis",
                subtitle: isShootout
                    ? "Running parallel \(shootoutPair) curation for \(targetMins)m \(modeName) arc"
                    : "Sequencing \(targetMins)m \(modeName) narrative arc with \(singleProvider)",
                icon: isShootout ? "arrow.triangle.branch" : "cpu"
            ),
            SynthesisStage(
                id: 3,
                title: "Provenance & Acoustic Mastering",
                subtitle: "Normalizing track volume jumps (Δ ≤ 1.8 dB) and locking provenance",
                icon: "checkmark.shield.fill"
            )
        ]
    }
    
    private var currentTargetMinutes: Int {
        if state.isGeneratingDailyPulse {
            return state.dailyPulseDuration
        }
        if state.isGenerating {
            return state.activeCurationDuration > 0 ? state.activeCurationDuration : state.targetDurationMinutes
        }
        return state.pendingPlaylist?.targetDurationMinutes ?? (state.activeCurationDuration > 0 ? state.activeCurationDuration : state.targetDurationMinutes)
    }
    
    private var formattedTime: String {
        let mins = elapsedSeconds / 60
        let secs = elapsedSeconds % 60
        return String(format: "%02d:%02ds", mins, secs)
    }
    
    public var body: some View {
        VStack(spacing: 24) {
            Spacer(minLength: 16)
            
            WaveformSynthesizerOrb(theme: state.currentTheme)
                .frame(width: 88, height: 88)
            
            headerSection
            
            stepperCardSection
            
            progressBarSection
            
            Spacer(minLength: 20)
        }
        .frame(maxWidth: .infinity, maxHeight: .infinity)
        .onReceive(timer) { now in
            let seconds = Int(now.timeIntervalSince(startTime))
            self.elapsedSeconds = seconds
            
            // Realistic asymptotic progress curve
            if seconds < 2 {
                simulatedProgress = 0.12 + (Double(seconds) * 0.10)
                activeStageIndex = 0
            } else if seconds < 5 {
                simulatedProgress = 0.32 + (Double(seconds - 2) * 0.08)
                activeStageIndex = 1
            } else if seconds < 16 {
                simulatedProgress = 0.56 + (Double(seconds - 5) * 0.026)
                activeStageIndex = 2
            } else {
                simulatedProgress = min(0.94, 0.85 + (Double(seconds - 16) * 0.008))
                activeStageIndex = 3
            }
        }
        .onAppear {
            self.startTime = Date()
            self.elapsedSeconds = 0
            self.simulatedProgress = 0.08
            self.activeStageIndex = 0
        }
    }

    @ViewBuilder
    private var headerSection: some View {
        VStack(spacing: 8) {
            Text(state.isGeneratingDailyPulse ? "Synthesizing Flow" : "Synthesizing AI Mix")
                .font(.cadenceSystem(size: 17, weight: .bold))
                .foregroundColor(.primary)
            
            Text("Curating a tailored soundtrack from your active music library")
                .font(.caption)
                .foregroundColor(.cadenceSecondaryText)
            
            HStack(spacing: 6) {
                TelemetryPill(
                    icon: "hourglass",
                    text: "\(state.formatDurationLabel(currentTargetMinutes)) (\(currentTargetMinutes)m)",
                    color: state.currentTheme.actionTint
                )
                
                TelemetryPill(
                    icon: state.dailyPulseCurationMode.iconName,
                    text: state.dailyPulseCurationMode.displayName,
                    color: state.currentTheme.secondaryActionTint
                )
                
                if state.activeCurationIsDual {
                    TelemetryPill(
                        icon: "arrow.triangle.branch",
                        text: "Dual A/B Shootout",
                        color: state.currentTheme.secondaryActionTint
                    )
                } else {
                    let singleProvider = state.aiProvider.isEmpty ? "Gemini" : state.aiProvider.capitalized
                    TelemetryPill(
                        icon: "waveform",
                        text: "\(singleProvider) Single Curation",
                        color: state.currentTheme.actionTint
                    )
                }
                
                if !state.weatherSummary.isEmpty {
                    let shortWeather = state.weatherSummary.components(separatedBy: "•").first?.trimmingCharacters(in: .whitespaces) ?? state.weatherSummary
                    TelemetryPill(
                        icon: "cloud.sun.fill",
                        text: shortWeather,
                        color: state.currentTheme.secondaryActionTint
                    )
                }
            }
            .padding(.top, 4)
        }
    }

    @ViewBuilder
    private var stepperCardSection: some View {
        VStack(spacing: 0) {
            ForEach(stages) { stage in
                SynthesisStageRow(
                    stage: stage,
                    state: rowState(for: stage.id),
                    theme: state.currentTheme
                )
                if stage.id < stages.count - 1 {
                    Divider()
                        .opacity(0.3)
                        .padding(.leading, 46)
                }
            }
        }
        .background(
            RoundedRectangle(cornerRadius: 10)
                .fill(state.currentTheme.cardSurface)
                .overlay(
                    RoundedRectangle(cornerRadius: 10)
                        .strokeBorder(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                )
        )
        .padding(.horizontal, 28)
    }

    @ViewBuilder
    private var progressBarSection: some View {
        VStack(spacing: 6) {
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Capsule()
                        .fill(Color.primary.opacity(0.08))
                        .frame(height: 5)
                    
                    Capsule()
                        .fill(
                            LinearGradient(
                                colors: state.currentTheme.progressGradientColors,
                                startPoint: .leading,
                                endPoint: .trailing
                            )
                        )
                        .frame(width: max(12, geo.size.width * CGFloat(simulatedProgress)), height: 5)
                        .animation(.easeInOut(duration: 0.35), value: simulatedProgress)
                }
            }
            .frame(height: 5)
            .padding(.horizontal, 28)
            
            HStack {
                Text(state.statusMessage.isEmpty ? "Synthesizing tracks and harmonic flow..." : state.statusMessage)
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                
                Spacer()
                
                Text(formattedTime)
                    .font(.cadenceSystem(size: 11, weight: .semibold, design: .monospaced))
                    .foregroundColor(.cadenceSecondaryText)
            }
            .padding(.horizontal, 28)
        }
    }
    
    private func rowState(for stageId: Int) -> SynthesisStageRow.RowState {
        if stageId < activeStageIndex {
            return .completed
        } else if stageId == activeStageIndex {
            return .active
        } else {
            return .pending
        }
    }
}

// MARK: - Waveform Synthesizer Hero Graphic
private struct WaveformSynthesizerOrb: View {
    let theme: ThemePalette
    @State private var isAnimating: Bool = false
    
    var body: some View {
        ZStack {
            // Breathing Outer Halo
            Circle()
                .fill(
                    RadialGradient(
                        colors: [
                            theme.actionTint.opacity(isAnimating ? 0.30 : 0.12),
                            theme.secondaryActionTint.opacity(isAnimating ? 0.15 : 0.04),
                            Color.clear
                        ],
                        center: .center,
                        startRadius: 8,
                        endRadius: 44
                    )
                )
                .scaleEffect(isAnimating ? 1.08 : 0.94)
                .animation(.easeInOut(duration: 1.8).repeatForever(autoreverses: true), value: isAnimating)
            
            // Inner Core Circle
            Circle()
                .fill(theme.cardSurface)
                .overlay(Circle().strokeBorder(theme.actionTint.opacity(0.35), lineWidth: 1.5))
                .shadow(color: theme.actionTint.opacity(0.25), radius: 6, x: 0, y: 2)
            
            // 5 Animated Frequency Waveform Bars
            HStack(spacing: 3.5) {
                ForEach(0..<5) { index in
                    WaveformBar(
                        index: index,
                        color: theme.waveformBarColor(at: index),
                        isAnimating: isAnimating
                    )
                }
            }
        }
        .onAppear {
            isAnimating = true
        }
    }
}

private struct WaveformBar: View {
    let index: Int
    let color: Color
    let isAnimating: Bool
    
    private var baseHeight: CGFloat {
        switch index {
        case 0: return 12
        case 1: return 22
        case 2: return 32
        case 3: return 20
        default: return 14
        }
    }
    
    private var targetHeight: CGFloat {
        switch index {
        case 0: return 24
        case 1: return 14
        case 2: return 18
        case 3: return 30
        default: return 26
        }
    }
    
    var body: some View {
        RoundedRectangle(cornerRadius: 2)
            .fill(color)
            .frame(width: 3.5, height: isAnimating ? targetHeight : baseHeight)
            .animation(
                .easeInOut(duration: 0.6 + Double(index) * 0.12)
                    .repeatForever(autoreverses: true)
                    .delay(Double(index) * 0.08),
                value: isAnimating
            )
    }
}

// MARK: - Synthesis Stage Row
private struct SynthesisStageRow: View {
    enum RowState {
        case completed, active, pending
    }
    
    let stage: CurationSynthesisProgressView.SynthesisStage
    let state: RowState
    let theme: ThemePalette
    
    var body: some View {
        HStack(spacing: 12) {
            ZStack {
                switch state {
                case .completed:
                    Image(systemName: "checkmark.circle.fill")
                        .font(.system(size: 14, weight: .semibold))
                        .foregroundColor(.green)
                case .active:
                    ProgressView()
                        .controlSize(.small)
                        .scaleEffect(0.85)
                case .pending:
                    Image(systemName: stage.icon)
                        .font(.system(size: 12))
                        .foregroundColor(.secondary.opacity(0.4))
                }
            }
            .frame(width: 22, height: 22)
            
            VStack(alignment: .leading, spacing: 2) {
                Text(stage.title)
                    .font(.cadenceSystem(size: 11.5, weight: state == .active ? .bold : .medium))
                    .foregroundColor(
                        state == .pending ? .secondary.opacity(0.5) :
                        (state == .active ? theme.actionTint : .primary)
                    )
                
                Text(stage.subtitle)
                    .font(.cadenceSystem(size: 10))
                    .foregroundColor(state == .active ? .secondary : .secondary.opacity(0.6))
                    .lineLimit(1)
            }
            
            Spacer()
        }
        .padding(.horizontal, 14)
        .padding(.vertical, 8)
        .background(
            state == .active ? theme.actionTint.opacity(0.06) : Color.clear
        )
    }
}

// MARK: - Telemetry Pill
private struct TelemetryPill: View {
    let icon: String
    let text: String
    let color: Color
    
    var body: some View {
        HStack(spacing: 4) {
            Image(systemName: icon)
                .font(.cadenceSystem(size: 9, weight: .semibold))
                .foregroundColor(color)
            Text(text)
                .font(.cadenceSystem(size: 10, weight: .medium))
                .foregroundColor(.primary.opacity(0.9))
        }
        .padding(.horizontal, 7)
        .padding(.vertical, 3)
        .background(
            Capsule()
                .fill(color.opacity(0.12))
                .overlay(
                    Capsule()
                        .strokeBorder(color.opacity(0.25), lineWidth: 0.8)
                )
        )
    }
}
