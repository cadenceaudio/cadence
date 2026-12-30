import SwiftUI

/// One configured Living Pulse daypart from `daily_pulse_status.circadian_schedule`.
public struct CircadianPhaseSlot: Hashable, Identifiable {
    public let phase: String   // "morning" | "afternoon" | "evening"
    public let time: String    // "HH:MM" (24h)
    public let enabled: Bool
    public var id: String { phase }

    public static let defaults: [CircadianPhaseSlot] = [
        CircadianPhaseSlot(phase: "morning", time: "08:00", enabled: true),
        CircadianPhaseSlot(phase: "afternoon", time: "13:30", enabled: true),
        CircadianPhaseSlot(phase: "evening", time: "19:30", enabled: true),
    ]

    public var label: String {
        switch phase {
        case "morning": return "Morning Ignition"
        case "afternoon": return "Afternoon Shift"
        default: return "Evening Shift"
        }
    }

    public var icon: String {
        switch phase {
        case "morning": return "sunrise.fill"
        case "afternoon": return "sun.max.fill"
        default: return "sunset.fill"
        }
    }

    /// Time in the app-wide 12h/24h preference (see `ClockFormat`).
    public var displayTime: String { ClockFormat.display(time) }
}

public enum CircadianSlotState {
    case done, skipped, next, upcoming
}

/// Resolves each enabled slot's display state from today's completed phases and the active phase.
/// "next" is the first not-yet-pushed slot at or after the active phase (it may already be due).
public enum CircadianScheduleResolver {
    public static func resolve(
        slots: [CircadianPhaseSlot],
        completed: [String],
        activePhase: String
    ) -> [(slot: CircadianPhaseSlot, state: CircadianSlotState)] {
        let enabled = slots.filter { $0.enabled }
        let activeIdx = enabled.firstIndex { $0.phase == activePhase } ?? -1
        var nextAssigned = false
        return enabled.enumerated().map { idx, slot in
            if completed.contains(slot.phase) { return (slot, .done) }
            if idx < activeIdx { return (slot, .skipped) }
            if !nextAssigned {
                nextAssigned = true
                return (slot, .next)
            }
            return (slot, .upcoming)
        }
    }
}

/// Today's Living Pulse schedule: completed shifts greyed with a check, the next shift highlighted.
public struct CircadianScheduleRow: View {
    @ObservedObject var state: AppStateManager
    var compact: Bool = false

    public var body: some View {
        let rows = CircadianScheduleResolver.resolve(
            slots: state.circadianSchedule,
            completed: state.circadianPhasesCompleted,
            activePhase: state.activeCircadianPhase
        )
        HStack(spacing: compact ? 5 : 8) {
            ForEach(rows, id: \.slot.id) { row in
                pill(row.slot, row.state)
            }
            Spacer(minLength: 0)
        }
    }

    /// Header summary, e.g. "Next: Evening Shift · 19:30" or "All shifts done today".
    public static func summary(for state: AppStateManager) -> String {
        let rows = CircadianScheduleResolver.resolve(
            slots: state.circadianSchedule,
            completed: state.circadianPhasesCompleted,
            activePhase: state.activeCircadianPhase
        )
        guard let next = rows.first(where: { $0.state == .next })?.slot else {
            return "All shifts done today"
        }
        return "Next: \(next.label) · \(next.displayTime)"
    }

    private func pill(_ slot: CircadianPhaseSlot, _ slotState: CircadianSlotState) -> some View {
        let tint = state.currentTheme.actionTint
        let isNext = slotState == .next
        let iconName: String = {
            switch slotState {
            case .done: return "checkmark.circle.fill"
            case .skipped: return "minus.circle"
            case .next: return "play.circle.fill"
            case .upcoming: return slot.icon
            }
        }()
        return HStack(spacing: 4) {
            Image(systemName: iconName)
                .font(.cadenceSystem(size: compact ? 7.5 : 8.5))
                .foregroundColor(isNext ? tint : .secondary)
            if !compact {
                Text(slot.label)
                    .font(.cadenceSystem(size: 9, weight: isNext ? .bold : .medium))
                    .foregroundColor(isNext ? .primary : .secondary)
            }
            Text(compact ? slot.displayTime : "(\(slot.displayTime))")
                .font(.cadenceSystem(size: compact ? 8.5 : 8, weight: isNext ? .bold : .regular, design: .monospaced))
                .foregroundColor(isNext ? (compact ? tint : .secondary) : .secondary.opacity(0.8))
            if isNext && !compact {
                Text("NEXT")
                    .font(.cadenceSystem(size: 7.5, weight: .heavy))
                    .foregroundColor(tint)
            }
        }
        .fixedSize(horizontal: true, vertical: false)
        .padding(.horizontal, 6)
        .padding(.vertical, compact ? 2 : 3)
        .background(
            RoundedRectangle(cornerRadius: 4)
                .fill(isNext ? tint.opacity(0.14) : Color.primary.opacity(0.03))
        )
        .overlay(
            RoundedRectangle(cornerRadius: 4)
                .stroke(isNext ? tint.opacity(0.45) : Color.clear, lineWidth: 0.75)
        )
        .opacity(slotState == .done || slotState == .skipped ? 0.5 : 1)
        .help(helpText(slot, slotState))
    }

    private func helpText(_ slot: CircadianPhaseSlot, _ slotState: CircadianSlotState) -> String {
        switch slotState {
        case .done: return "\(slot.label) pushed today"
        case .skipped: return "\(slot.label) skipped today (Mac was asleep/offline; same-day catch-up only)"
        case .next: return "\(slot.label) — next in-place evolution at \(slot.displayTime)"
        case .upcoming: return "\(slot.label) at \(slot.displayTime)"
        }
    }
}
