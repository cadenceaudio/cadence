import SwiftUI

/// Playback progress bar with elapsed time, position dot, time remaining, and optional click/drag scrubbing.
struct NowPlayingProgressBar: View {
    let offsetMs: Int
    let durationMs: Int
    let isPaused: Bool
    let syncedAt: Date
    let accent: Color
    var onSeek: ((Int) -> Void)? = nil

    @State private var dragProgress: Double? = nil
    @State private var hoverProgress: Double? = nil
    @State private var isHoveringBar = false

    var body: some View {
        Group {
            if isPaused || durationMs <= 0 || dragProgress != nil {
                barContent(at: syncedAt)
            } else {
                TimelineView(.periodic(from: syncedAt, by: 1.0)) { context in
                    barContent(at: context.date)
                }
            }
        }
        .allowsHitTesting(onSeek != nil && durationMs > 0)
    }

    private func barContent(at date: Date) -> some View {
        let extraMs = isPaused ? 0 : Int(max(0, date.timeIntervalSince(syncedAt)) * 1000.0)
        let liveElapsedMs = min(max(0, durationMs), max(0, offsetMs + extraMs))
        let displayElapsedMs: Int
        let progress: Double
        if let drag = dragProgress, durationMs > 0 {
            progress = min(1.0, max(0.0, drag))
            displayElapsedMs = Int((progress * Double(durationMs)).rounded())
        } else {
            displayElapsedMs = liveElapsedMs
            progress = durationMs > 0 ? min(1.0, max(0.0, Double(liveElapsedMs) / Double(durationMs))) : 0.0
        }
        let remainingMs = max(0, durationMs - displayElapsedMs)
        let dotDiameter: CGFloat = (onSeek != nil && (isHoveringBar || dragProgress != nil)) ? 9 : 7

        return HStack(spacing: 8) {
            Text(formatTime(ms: displayElapsedMs))
                .font(.cadenceSystem(size: 10, weight: .medium).monospacedDigit())
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: true, vertical: false)

            GeometryReader { geo in
                let width = max(1, geo.size.width)
                let fillWidth = max(3, width * progress)
                let radius = dotDiameter / 2.0
                let dotX = min(max(radius, width * progress), width - radius)
                let previewProgress = dragProgress ?? (isHoveringBar ? hoverProgress : nil)
                let previewMs: Int? = (onSeek != nil && durationMs > 0)
                    ? previewProgress.map { Int((min(1.0, max(0.0, $0)) * Double(durationMs)).rounded()) }
                    : nil
                let previewX = previewProgress.map { min(max(18, width * $0), max(18, width - 18)) }

                ZStack(alignment: .leading) {
                    Capsule()
                        .fill(Color.primary.opacity(0.14))
                        .frame(height: (onSeek != nil && isHoveringBar) ? 4 : 3)
                    Capsule()
                        .fill(accent.opacity(0.85))
                        .frame(width: fillWidth, height: (onSeek != nil && isHoveringBar) ? 4 : 3)
                    if dragProgress == nil, let hp = hoverProgress, isHoveringBar, onSeek != nil {
                        Capsule()
                            .fill(Color.primary.opacity(0.35))
                            .frame(width: 2, height: 8)
                            .offset(x: min(max(1, width * hp), max(1, width - 2)))
                    }
                    Circle()
                        .fill(accent)
                        .frame(width: dotDiameter, height: dotDiameter)
                        .offset(x: dotX - radius)
                }
                .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .center)
                .overlay(alignment: .topLeading) {
                    if let pMs = previewMs, let px = previewX {
                        Text(formatTime(ms: pMs))
                            .font(.cadenceSystem(size: 9.5, weight: .semibold).monospacedDigit())
                            .foregroundColor(.primary)
                            .padding(.horizontal, 5)
                            .padding(.vertical, 1.5)
                            .background(
                                Capsule()
                                    .fill(Color(nsColor: .windowBackgroundColor).opacity(0.92))
                                    .shadow(color: .black.opacity(0.22), radius: 3, y: 1)
                            )
                            .overlay(
                                Capsule()
                                    .stroke(Color.primary.opacity(0.15), lineWidth: 0.5)
                            )
                            .fixedSize()
                            .position(x: px, y: -8)
                            .allowsHitTesting(false)
                    }
                }
                .contentShape(Rectangle())
                .onContinuousHover { phase in
                    guard onSeek != nil else { return }
                    switch phase {
                    case .active(let loc):
                        isHoveringBar = true
                        hoverProgress = min(1.0, max(0.0, loc.x / width))
                    case .ended:
                        isHoveringBar = false
                        hoverProgress = nil
                    }
                }
                .gesture(
                    DragGesture(minimumDistance: 0)
                        .onChanged { value in
                            guard onSeek != nil, durationMs > 0 else { return }
                            dragProgress = min(1.0, max(0.0, value.location.x / width))
                        }
                        .onEnded { value in
                            guard let onSeek, durationMs > 0 else {
                                dragProgress = nil
                                return
                            }
                            let ratio = min(1.0, max(0.0, value.location.x / width))
                            let targetMs = Int((ratio * Double(durationMs)).rounded())
                            dragProgress = nil
                            onSeek(targetMs)
                        }
                )
            }
            .frame(height: 16)

            Text("-\(formatTime(ms: remainingMs))")
                .font(.cadenceSystem(size: 10, weight: .medium).monospacedDigit())
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: true, vertical: false)
        }
    }

    private func formatTime(ms: Int) -> String {
        let totalSeconds = max(0, ms / 1000)
        let hours = totalSeconds / 3600
        let minutes = (totalSeconds % 3600) / 60
        let seconds = totalSeconds % 60
        if hours > 0 {
            return String(format: "%d:%02d:%02d", hours, minutes, seconds)
        }
        return String(format: "%d:%02d", minutes, seconds)
    }
}
