import Combine
import SwiftUI

/// Compact rolling banner displayed in studio tabs and the menu bar popover
/// while AI DJ curation, Flow synthesis, or A/B shootouts are running.
public struct CurationSynthesisBannerView: View {
    @ObservedObject var state: AppStateManager
    var onInspect: (() -> Void)? = nil
    
    @State private var startTime = Date()
    @State private var elapsedSeconds: Int = 0
    @State private var progressPct: Double = 0.10
    @State private var activeStageIndex: Int = 0
    @State private var isAnimatingWaveform: Bool = false
    @State private var isPollingRemoteProgress: Bool = false
    @State private var liveMessage: String? = nil
    
    private let timer = Timer.publish(every: 0.5, on: .main, in: .common).autoconnect()
    
    public init(state: AppStateManager, onInspect: (() -> Void)? = nil) {
        self.state = state
        self.onInspect = onInspect
    }
    
    private var stageTitles: [(icon: String, title: String)] {
        let isShootout = state.activeCurationIsDual
        let targetMins = currentTargetMinutes
        let singleProvider = state.aiProvider.isEmpty ? "AI" : state.aiProvider.capitalized
        return [
            ("sparkles.tv", "Context & Biometrics"),
            ("waveform.badge.magnifyingglass", "Library & Sonic Bridges"),
            (isShootout ? "arrow.triangle.branch" : "cpu", isShootout ? "Dual-Model Shootout" : "\(singleProvider) Curation Arc (\(targetMins)m)"),
            ("checkmark.shield.fill", "Acoustic Mastering")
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
        let currentStage = stageTitles[min(activeStageIndex, stageTitles.count - 1)]
        let takingLonger = elapsedSeconds >= 120
        
        VStack(spacing: 0) {
            HStack(spacing: 10) {
                // Mini 3-bar animated frequency waveform
                HStack(spacing: 2.5) {
                    ForEach(0..<3) { idx in
                        RoundedRectangle(cornerRadius: 1.5)
                            .fill(idx == 1 ? state.currentTheme.waveformColor : state.currentTheme.secondaryActionTint)
                            .frame(width: 3, height: isAnimatingWaveform ? (idx == 1 ? 16 : 9) : (idx == 1 ? 8 : 15))
                            .animation(
                                .easeInOut(duration: 0.5 + Double(idx) * 0.15)
                                    .repeatForever(autoreverses: true)
                                    .delay(Double(idx) * 0.1),
                                value: isAnimatingWaveform
                            )
                    }
                }
                .frame(width: 16, height: 18)
                
                // Stage indicator & live status
                VStack(alignment: .leading, spacing: 1.5) {
                    HStack(spacing: 5) {
                        Image(systemName: currentStage.icon)
                            .font(.cadenceSystem(size: 9.5, weight: .bold))
                            .foregroundColor(state.currentTheme.actionTint)
                        
                        Text("Stage \(activeStageIndex + 1)/4: \(currentStage.title)")
                            .font(.cadenceSystem(size: 11, weight: .bold))
                            .foregroundColor(.primary)
                        
                        if takingLonger {
                            Text("Taking longer than usual...")
                                .font(.cadenceSystem(size: 9.5, weight: .semibold))
                                .foregroundColor(.orange)
                                .transition(.opacity)
                        }
                    }
                    
                    Text(liveMessage ?? (state.statusMessage.isEmpty ? "Synthesizing tailored soundtrack..." : state.statusMessage))
                        .font(.cadenceSystem(size: 10))
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                }
                
                Spacer()
                
                // Context Pill, Timer & Actions
                HStack(spacing: 6) {
                    HStack(spacing: 3.5) {
                        Image(systemName: "hourglass")
                            .font(.cadenceSystem(size: 8.5))
                            .foregroundColor(state.currentTheme.actionTint)
                        Text("\(state.formatDurationLabel(currentTargetMinutes))")
                            .font(.cadenceSystem(size: 9.5, weight: .semibold, design: .monospaced))
                            .foregroundColor(.primary)
                    }
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2.5)
                    .background(state.currentTheme.actionTint.opacity(0.12))
                    .cornerRadius(4)
                    
                    Text(formattedTime)
                        .font(.cadenceSystem(size: 10.5, weight: .bold, design: .monospaced))
                        .foregroundColor(takingLonger ? .orange : state.currentTheme.actionTint)
                    
                    if let onInspect = onInspect {
                        Button(action: onInspect) {
                            HStack(spacing: 3) {
                                Image(systemName: "arrow.up.forward.app")
                                    .font(.cadenceSystem(size: 8.5))
                                Text("Inspect")
                                    .font(.cadenceSystem(size: 9.5, weight: .medium))
                            }
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2.5)
                            .background(Color.primary.opacity(0.08))
                            .cornerRadius(4)
                        }
                        .buttonStyle(.plain)
                        .help("Open AI DJ Curation Review window")
                    }
                    
                    // Cancel generation button
                    Button(action: {
                        state.cancelGeneration()
                    }) {
                        HStack(spacing: 3) {
                            Image(systemName: "xmark.circle.fill")
                                .font(.cadenceSystem(size: 8.5))
                            Text("Cancel")
                                .font(.cadenceSystem(size: 9.5, weight: .medium))
                        }
                        .foregroundColor(.red.opacity(0.85))
                        .padding(.horizontal, 6)
                        .padding(.vertical, 2.5)
                        .background(Color.red.opacity(0.10))
                        .cornerRadius(4)
                    }
                    .buttonStyle(.plain)
                    .help("Cancel the running playlist generation")
                }
            }
            .padding(.horizontal, 12)
            .padding(.vertical, 8)
            
            // Bottom edge gradient progress line
            GeometryReader { geo in
                ZStack(alignment: .leading) {
                    Rectangle()
                        .fill(Color.primary.opacity(0.06))
                        .frame(height: 2.5)
                    
                    Rectangle()
                        .fill(
                            LinearGradient(
                                colors: state.currentTheme.progressGradientColors,
                                startPoint: .leading,
                                endPoint: .trailing
                            )
                        )
                        .frame(width: max(8, geo.size.width * CGFloat(progressPct)), height: 2.5)
                        .animation(.easeInOut(duration: 0.35), value: progressPct)
                }
            }
            .frame(height: 2.5)
        }
        .background(
            RoundedRectangle(cornerRadius: 8)
                .fill(state.currentTheme.cardSurface)
                .overlay(
                    RoundedRectangle(cornerRadius: 8)
                        .strokeBorder(takingLonger ? Color.orange.opacity(0.4) : state.currentTheme.actionTint.opacity(0.3), lineWidth: 1)
                )
        )
        .onReceive(timer) { now in
            let seconds = Int(now.timeIntervalSince(startTime))
            self.elapsedSeconds = seconds
            self.pollRealProgress(seconds: seconds)
        }
        .onAppear {
            self.startTime = Date()
            self.elapsedSeconds = 0
            self.progressPct = 0.10
            self.activeStageIndex = 0
            self.isAnimatingWaveform = true
            self.liveMessage = nil
        }
    }
    
    private func pollRealProgress(seconds: Int) {
        if CadenceHostRoleStore.shared.isClientMode {
            if !isPollingRemoteProgress {
                isPollingRemoteProgress = true
                DispatchQueue.global(qos: .utility).async {
                    let data = RemoteTransportClient.shared.fetchRemoteProgress(kind: "generation")
                    DispatchQueue.main.async {
                        self.isPollingRemoteProgress = false
                        if let data = data,
                           let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
                           json["active"] as? Bool == true {
                            if let idx = json["stage_index"] as? Int {
                                self.activeStageIndex = min(3, max(0, idx))
                            }
                            if let pct = json["progress_pct"] as? Double {
                                self.progressPct = max(0.05, min(0.98, pct / 100.0))
                            }
                            if let msg = json["message"] as? String, !msg.isEmpty {
                                self.liveMessage = msg
                            }
                        }
                    }
                }
            }
            if liveMessage != nil { return }
        } else {
            let stateUrl = StorageManager.shared.appSupportDir.appendingPathComponent("state/generation_progress.json")
            if let data = try? Data(contentsOf: stateUrl),
               let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
               json["active"] as? Bool == true {
                if let idx = json["stage_index"] as? Int {
                    self.activeStageIndex = min(3, max(0, idx))
                }
                if let pct = json["progress_pct"] as? Double {
                    self.progressPct = max(0.05, min(0.98, pct / 100.0))
                }
                if let msg = json["message"] as? String, !msg.isEmpty {
                    self.liveMessage = msg
                }
                return
            }
        }
        
        // Graceful fallback simulation
        if seconds < 3 {
            progressPct = 0.12 + (Double(seconds) * 0.08)
            activeStageIndex = 0
        } else if seconds < 8 {
            progressPct = 0.35 + (Double(seconds - 3) * 0.05)
            activeStageIndex = 1
        } else if seconds < 25 {
            progressPct = 0.60 + (Double(seconds - 8) * 0.015)
            activeStageIndex = 2
        } else {
            progressPct = min(0.95, 0.85 + (Double(seconds - 25) * 0.003))
            activeStageIndex = 3
        }
    }
}
