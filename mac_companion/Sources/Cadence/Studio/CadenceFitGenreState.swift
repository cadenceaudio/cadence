import SwiftUI

/// Data models for Fit Genre Steering, Variety Guard, and Routine Memory.
public struct CadenceFitGenreState: Equatable {
    public static let defaultGlobalGenres: [String] = [
        "90s Boom Bap",
        "Alt / Post-Punk",
        "Dance / Electronic",
        "Drum & Bass",
        "Heavy Rock / Metal",
        "Hip-Hop / Rap",
        "House / EDM",
        "Indie Rock",
        "Industrial / Dark Electro",
        "Melodic Techno",
        "Nu-Disco / Funk",
        "R&B / Soul",
        "Synthwave / Outrun",
        "🎲 Surprise / Deep Cuts",
    ]

    public var selectedGlobalGenres: [String] = []
    public var excludedGlobalGenres: [String] = []
    public var cooldownRecentGenres: Bool = true
    public var stickyRoutineGenres: Bool = true
    public var routineGenreOverrides: [String: [String]] = [:]
    public var availableGlobalGenres: [String] = []
    public var cooldownRecentGenresList: [String] = []
    public var cooldownRecentArtistsList: [String] = []

    public init() {}
}

public struct FitRoutineSuggestions: Equatable {
    public var routineId: String = ""
    public var routineTitle: String = ""
    public var underplayedGenres: [String] = []
    public var vibeSuggestions: [String] = []
    public var stickyGenre: String = ""
    public var stickyEnabled: Bool = true
    public var availableGlobalGenres: [String] = []
    public var selectedGlobalGenres: [String] = []
    public var excludedGlobalGenres: [String] = []

    public init(
        routineId: String = "",
        routineTitle: String = "",
        underplayedGenres: [String] = [],
        vibeSuggestions: [String] = [],
        stickyGenre: String = "",
        stickyEnabled: Bool = true,
        availableGlobalGenres: [String] = [],
        selectedGlobalGenres: [String] = [],
        excludedGlobalGenres: [String] = []
    ) {
        self.routineId = routineId
        self.routineTitle = routineTitle
        self.underplayedGenres = underplayedGenres
        self.vibeSuggestions = vibeSuggestions
        self.stickyGenre = stickyGenre
        self.stickyEnabled = stickyEnabled
        self.availableGlobalGenres = availableGlobalGenres
        self.selectedGlobalGenres = selectedGlobalGenres
        self.excludedGlobalGenres = excludedGlobalGenres
    }
}
