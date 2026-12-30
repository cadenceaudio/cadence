import Foundation

/// Structured set detail for an exercise in a Hevy workout routine.
public struct HevySetDetail: Identifiable, Hashable {
    public var id: String { "\(index)_\(type)_\(weightLbs ?? 0)_\(reps ?? 0)" }
    public let index: Int
    public let type: String
    public let weightKg: Double?
    public let weightLbs: Double?
    public let reps: Int?
    public let durationSeconds: Int?
    public let distanceMeters: Double?

    public init(
        index: Int,
        type: String = "normal",
        weightKg: Double? = nil,
        weightLbs: Double? = nil,
        reps: Int? = nil,
        durationSeconds: Int? = nil,
        distanceMeters: Double? = nil
    ) {
        self.index = index
        self.type = type
        self.weightKg = weightKg
        self.weightLbs = weightLbs
        self.reps = reps
        self.durationSeconds = durationSeconds
        self.distanceMeters = distanceMeters
    }
}

/// Structured exercise detail including rest intervals, notes, supersets, and sets.
public struct HevyExerciseDetail: Identifiable, Hashable {
    public var id: String { "\(index)_\(title)" }
    public let index: Int
    public let title: String
    public let notes: String
    public let supersetId: Int?
    public let restSeconds: Int
    public let sets: [HevySetDetail]

    public init(
        index: Int,
        title: String,
        notes: String = "",
        supersetId: Int? = nil,
        restSeconds: Int = 0,
        sets: [HevySetDetail] = []
    ) {
        self.index = index
        self.title = title
        self.notes = notes
        self.supersetId = supersetId
        self.restSeconds = restSeconds
        self.sets = sets
    }
}
