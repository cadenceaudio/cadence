import SwiftUI

/// "Cohesion" strength for every AI curation (CURATION_COHESION): how tightly the playlist sticks together.
/// One global setting, shown wherever bridges are set so it is easy to find.
struct CohesionPicker: View {
    static let key = "CURATION_COHESION"
    static let explanation = "Cohesion sets how closely neighbouring songs sound alike. Tight keeps every movement very similar with little surprise, Balanced is the default, and Loose gives the AI more room to wander and surprise you. Deep Cuts and Discovery always add extra surprise. Applies to every AI-curated playlist: manual, Flow and Fit."
    static let valid: Set<String> = ["loose", "balanced", "tight"]

    var width: CGFloat
    @State private var level: String

    init(width: CGFloat = 200) {
        self.width = width
        _level = State(initialValue: Self.stored())
    }

    private static func stored() -> String {
        let value = (StorageManager.shared.getEnvValue(for: key) ?? "balanced").lowercased()
        return valid.contains(value) ? value : "balanced"
    }

    var body: some View {
        Picker("", selection: $level) {
            Text("Loose (More Surprise)").tag("loose")
            Text("Balanced (Default)").tag("balanced")
            Text("Tight (Most Cohesive)").tag("tight")
        }
        .labelsHidden()
        .pickerStyle(.menu)
        .frame(width: width, alignment: .leading)
        .help(Self.explanation)
        .onAppear { level = Self.stored() }
        .onChange(of: level) { value in
            StorageManager.shared.setEnvValue(key: Self.key, value: value)
        }
    }
}
