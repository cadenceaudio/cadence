import SwiftUI

/// Collapsible exercise and set structure preview for a Hevy routine in Fit.
struct HevyRoutineExercisePreviewView: View {
    @ObservedObject var state: AppStateManager
    let routine: HevyRoutineItem
    @State private var isExpanded = false

    var body: some View {
        VStack(alignment: .leading, spacing: 6) {
            headerBar

            if isExpanded {
                if !routine.exerciseDetails.isEmpty {
                    expandedExerciseList
                } else if !routine.exercises.isEmpty {
                    Text(routine.exercises.joined(separator: ", "))
                        .font(.cadenceSystem(size: 9.5))
                        .foregroundColor(.cadenceSecondaryText)
                        .padding(.leading, 4)
                }
            }
        }
        .padding(.top, 2)
    }

    private var headerBar: some View {
        HStack(spacing: 6) {
            Button(action: {
                withAnimation(.easeInOut(duration: 0.18)) {
                    isExpanded.toggle()
                }
            }) {
                HStack(spacing: 4) {
                    Image(systemName: isExpanded ? "chevron.down" : "chevron.right")
                        .font(.cadenceSystem(size: 7.5, weight: .bold))
                    Text(isExpanded ? "Hide Exercises" : (routine.exercises.isEmpty ? "Exercises" : "Exercises (\(routine.exercises.count))"))
                        .font(.cadenceSystem(size: 9, weight: .semibold))
                }
                .foregroundColor(state.currentTheme.actionTint)
            }
            .buttonStyle(.plain)
            .help(isExpanded ? "Collapse exercise list" : "Expand detailed exercise, superset, and set structure")

            if !isExpanded && !routine.exercises.isEmpty {
                Text("• " + routine.exercises.joined(separator: ", "))
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(.secondary.opacity(0.8))
                    .lineLimit(1)
            }
            Spacer()
        }
    }

    private var expandedExerciseList: some View {
        VStack(alignment: .leading, spacing: 8) {
            ForEach(routine.exerciseDetails) { ex in
                VStack(alignment: .leading, spacing: 3) {
                    HStack(spacing: 6) {
                        Text("\(ex.index + 1).")
                            .font(.cadenceSystem(size: 10, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)
                        Text(ex.title)
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                            .foregroundColor(.primary)

                        if let sup = ex.supersetId {
                            let char = Character(UnicodeScalar(65 + (sup % 26))!)
                            Text("Superset \(String(char))")
                                .font(.cadenceSystem(size: 8.5, weight: .bold))
                                .padding(.horizontal, 4.5)
                                .padding(.vertical, 1.5)
                                .background(Color.purple.opacity(0.18))
                                .foregroundColor(.purple)
                                .cornerRadius(3.5)
                        }

                        if ex.restSeconds > 0 {
                            Text("\(ex.restSeconds)s rest")
                                .font(.cadenceCaption2)
                                .foregroundColor(.cadenceSecondaryText)
                        }
                    }

                    if !ex.notes.isEmpty {
                        Text(ex.notes)
                            .font(.cadenceSystem(size: 9))
                            .foregroundColor(.secondary.opacity(0.8))
                            .lineLimit(2)
                            .padding(.leading, 14)
                    }

                    if !ex.sets.isEmpty {
                        ScrollView(.horizontal, showsIndicators: false) {
                            HStack(spacing: 5) {
                                ForEach(ex.sets) { s in
                                    setChip(s)
                                }
                            }
                            .padding(.leading, 14)
                            .padding(.vertical, 1)
                        }
                    }
                }
            }
        }
        .padding(.vertical, 4)
        .padding(.horizontal, 6)
        .background(RoundedRectangle(cornerRadius: 6).fill(Color.primary.opacity(0.03)))
        .overlay(RoundedRectangle(cornerRadius: 6).stroke(Color.primary.opacity(0.06), lineWidth: 1))
    }

    private func setChip(_ s: HevySetDetail) -> some View {
        HStack(spacing: 3) {
            Text("S\(s.index + 1):")
                .font(.cadenceSystem(size: 8.5, weight: .semibold))
                .foregroundColor(.cadenceSecondaryText)

            if s.type != "normal" {
                Text(s.type.prefix(1).uppercased())
                    .font(.cadenceSystem(size: 7.5, weight: .bold))
                    .foregroundColor(.orange)
            }

            if let lbs = s.weightLbs {
                Text("\(String(format: "%.1f", lbs)) lb")
                    .font(.cadenceSystem(size: 9, weight: .medium))
            }

            if let reps = s.reps {
                Text("× \(reps)")
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(.cadenceSecondaryText)
            } else if let dur = s.durationSeconds {
                Text("\(dur)s")
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(.cadenceSecondaryText)
            }
        }
        .padding(.horizontal, 4.5)
        .padding(.vertical, 2)
        .background(Color.primary.opacity(0.04))
        .cornerRadius(3.5)
    }
}
