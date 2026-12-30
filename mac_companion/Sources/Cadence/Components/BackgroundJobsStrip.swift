import SwiftUI

/// Shows pipeline jobs still running in the background (from any Studio tab) with elapsed time.
/// Clicking a job jumps back to the tab that owns it. Hidden when nothing is running.
public struct BackgroundJobsStrip: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var jobs = BackgroundJobCenter.shared

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        let hostAct = visibleHostActivity
        if !jobs.running.isEmpty || hostAct != nil {
            TimelineView(.periodic(from: .now, by: 1)) { context in
                HStack(spacing: 12) {
                    ForEach(jobs.running) { job in
                        jobButton(job, now: context.date)
                    }
                    if let hostAct {
                        hostActivityButton(hostAct, now: context.date)
                    }
                    Spacer()
                }
                .padding(.horizontal, 16)
                .padding(.bottom, 6)
            }
        }
    }

    private var visibleHostActivity: HostLLMActivity? {
        guard let act = jobs.activeHostActivity, act.active else { return nil }
        if act.kind == "discovery" && jobs.isRunning("crate-digger") { return nil }
        return act
    }

    private func hostActivityButton(_ act: HostLLMActivity, now: Date) -> some View {
        Button(action: { state.activeStudioTab = act.targetTab }) {
            HStack(spacing: 6) {
                ProgressView().controlSize(.mini)
                Text(act.pillTitle(elapsed: Self.elapsed(from: act.startedDate, to: now)))
                    .font(.cadenceSystem(size: 11, weight: .medium))
                    .lineLimit(1)
                    .truncationMode(.tail)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(state.currentTheme.chipSurface)
            .cornerRadius(6)
        }
        .buttonStyle(.plain)
        .help(act.tooltipText)
    }

    private func jobButton(_ job: BackgroundJobCenter.Job, now: Date) -> some View {
        Button(action: { if let tab = job.tab { state.activeStudioTab = tab } }) {
            HStack(spacing: 6) {
                ProgressView().controlSize(.mini)
                Text(pillLabel(for: job, now: now))
                    .font(.cadenceSystem(size: 11, weight: .medium))
                    .lineLimit(1)
                    .truncationMode(.tail)
            }
            .padding(.horizontal, 8)
            .padding(.vertical, 3)
            .background(state.currentTheme.chipSurface)
            .cornerRadius(6)
        }
        .buttonStyle(.plain)
        .help(job.progress?.tooltipSummary ?? "Running in the background. Click to open its tab.")
    }

    private func pillLabel(for job: BackgroundJobCenter.Job, now: Date) -> String {
        let elapsed = Self.elapsed(from: job.startedAt, to: now)
        if let summary = job.progress?.compactSummary, !summary.isEmpty {
            return "\(job.title) — \(summary) · \(elapsed)"
        }
        return "\(job.title) · \(elapsed)"
    }

    static func elapsed(from start: Date, to now: Date) -> String {
        let s = max(0, Int(now.timeIntervalSince(start)))
        return String(format: "%d:%02d", s / 60, s % 60)
    }
}
