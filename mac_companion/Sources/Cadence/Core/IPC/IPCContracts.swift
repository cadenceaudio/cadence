//
//  IPCContracts.swift
//  Cadence
//
//  Phase 4 (Project Argon): Strongly-typed Swift Codable IPC Contracts
//  matching Python src/state/models.py and cli_actions.py JSON schemas.
//  Zero external dependencies. Native Apple SF Symbols only.
//

import Foundation

// MARK: - Generic IPC Wire Envelope

public struct IPCEnvelope<Payload: Codable & Sendable>: Codable, Sendable {
    public let success: Bool
    public let command: String?
    public let data: Payload?
    public let error: String?

    enum CodingKeys: String, CodingKey {
        case success
        case command
        case data
        case error
    }

    public init(success: Bool, command: String? = nil, data: Payload? = nil, error: String? = nil) {
        self.success = success
        self.command = command
        self.data = data
        self.error = error
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.success = try container.decodeIfPresent(Bool.self, forKey: .success) ?? false
        self.command = try container.decodeIfPresent(String.self, forKey: .command)
        self.data = try container.decodeIfPresent(Payload.self, forKey: .data)
        self.error = try container.decodeIfPresent(String.self, forKey: .error)
    }
}

// MARK: - Staged Track DTO

public struct ProvenanceMetricDTO: Codable, Hashable, Sendable {
    public let label: String
    public let value: String

    public init(label: String, value: String) {
        self.label = label
        self.value = value
    }
}

public struct CurationModuleProvenanceDTO: Codable, Identifiable, Hashable, Sendable {
    public var id: String { moduleId }
    public let moduleId: String
    public let displayName: String
    public let category: String
    public let status: String
    public let latencyMs: Int?
    public let inputSummary: String
    public let outputSummary: String
    public let dataReturned: String
    public let metrics: [ProvenanceMetricDTO]
    public let sampleItems: [String]

    enum CodingKeys: String, CodingKey {
        case moduleId = "module_id"
        case displayName = "display_name"
        case category
        case status
        case latencyMs = "latency_ms"
        case inputSummary = "input_summary"
        case outputSummary = "output_summary"
        case dataReturned = "data_returned"
        case metrics
        case sampleItems = "sample_items"
    }

    public init(
        moduleId: String,
        displayName: String,
        category: String,
        status: String = "active",
        latencyMs: Int? = nil,
        inputSummary: String = "",
        outputSummary: String = "",
        dataReturned: String = "",
        metrics: [ProvenanceMetricDTO] = [],
        sampleItems: [String] = []
    ) {
        self.moduleId = moduleId
        self.displayName = displayName
        self.category = category
        self.status = status
        self.latencyMs = latencyMs
        self.inputSummary = inputSummary
        self.outputSummary = outputSummary
        self.dataReturned = dataReturned
        self.metrics = metrics
        self.sampleItems = sampleItems
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.moduleId = try container.decodeIfPresent(String.self, forKey: .moduleId) ?? UUID().uuidString
        self.displayName = try container.decodeIfPresent(String.self, forKey: .displayName) ?? "Module"
        self.category = try container.decodeIfPresent(String.self, forKey: .category) ?? "general"
        self.status = try container.decodeIfPresent(String.self, forKey: .status) ?? "active"
        self.latencyMs = try container.decodeIfPresent(Int.self, forKey: .latencyMs)
        self.inputSummary = try container.decodeIfPresent(String.self, forKey: .inputSummary) ?? ""
        self.outputSummary = try container.decodeIfPresent(String.self, forKey: .outputSummary) ?? ""
        self.dataReturned = try container.decodeIfPresent(String.self, forKey: .dataReturned) ?? ""
        self.metrics = try container.decodeIfPresent([ProvenanceMetricDTO].self, forKey: .metrics) ?? []
        self.sampleItems = try container.decodeIfPresent([String].self, forKey: .sampleItems) ?? []
    }
}

public struct CurationProvenanceDTO: Codable, Hashable, Sendable {
    public let sonicEngine: String
    public let sonicLabel: String
    public let sonicStatus: String
    public let sonicSummary: String
    public let bridgesCount: Int
    public let audiomuseBridges: Int
    public let plexBridges: Int
    public let volumeMatched: Bool
    public let volumeLabel: String
    public let volumeSummary: String
    public let maxLoudnessDeltaDb: Double
    public let skipProtectionLabel: String
    public let skipSummary: String
    public let benchedSkipsCount: Int
    public let biometricLabel: String
    public let biometricSummary: String
    public let weatherSummary: String
    public let trigger: String?
    public let triggerLabel: String?
    public let modules: [CurationModuleProvenanceDTO]
    public let totalPromptTokens: Int
    public let totalCompletionTokens: Int
    public let totalTokens: Int
    public let estimatedCostUsd: Double

    enum CodingKeys: String, CodingKey {
        case sonicEngine = "sonic_engine"
        case sonicLabel = "sonic_label"
        case sonicStatus = "sonic_status"
        case sonicSummary = "sonic_summary"
        case bridgesCount = "bridges_count"
        case audiomuseBridges = "audiomuse_bridges"
        case plexBridges = "plex_bridges"
        case volumeMatched = "volume_matched"
        case volumeLabel = "volume_label"
        case volumeSummary = "volume_summary"
        case maxLoudnessDeltaDb = "max_loudness_delta_db"
        case skipProtectionLabel = "skip_protection_label"
        case skipSummary = "skip_summary"
        case benchedSkipsCount = "benched_skips_count"
        case biometricLabel = "biometric_label"
        case biometricSummary = "biometric_summary"
        case weatherSummary = "weather_summary"
        case trigger
        case triggerLabel = "trigger_label"
        case modules
        case totalPromptTokens = "total_prompt_tokens"
        case totalCompletionTokens = "total_completion_tokens"
        case totalTokens = "total_tokens"
        case estimatedCostUsd = "estimated_cost_usd"
    }

    public init(
        sonicEngine: String = "local_library",
        sonicLabel: String = "Plex Library Ratings & Tempo",
        sonicStatus: String = "local",
        sonicSummary: String = "Curated using your library's tempo, genres, and favorite tracks.",
        bridgesCount: Int = 0,
        audiomuseBridges: Int = 0,
        plexBridges: Int = 0,
        volumeMatched: Bool = false,
        volumeLabel: String = "Volume Matching (Not Measured)",
        volumeSummary: String = "Loudness telemetry not analyzed in media library.",
        maxLoudnessDeltaDb: Double = 0.0,
        skipProtectionLabel: String = "Standard Library Safeguards",
        skipSummary: String = "Fresh tracks selected with artist cooldown safeguards.",
        benchedSkipsCount: Int = 0,
        biometricLabel: String = "Balanced Rhythm",
        biometricSummary: String = "Curated for today's flow",
        weatherSummary: String = "",
        trigger: String? = nil,
        triggerLabel: String? = nil,
        modules: [CurationModuleProvenanceDTO] = [],
        totalPromptTokens: Int = 0,
        totalCompletionTokens: Int = 0,
        totalTokens: Int = 0,
        estimatedCostUsd: Double = 0.0
    ) {
        self.sonicEngine = sonicEngine
        self.sonicLabel = sonicLabel
        self.sonicStatus = sonicStatus
        self.sonicSummary = sonicSummary
        self.bridgesCount = bridgesCount
        self.audiomuseBridges = audiomuseBridges
        self.plexBridges = plexBridges
        self.volumeMatched = volumeMatched
        self.volumeLabel = volumeLabel
        self.volumeSummary = volumeSummary
        self.maxLoudnessDeltaDb = maxLoudnessDeltaDb
        self.skipProtectionLabel = skipProtectionLabel
        self.skipSummary = skipSummary
        self.benchedSkipsCount = benchedSkipsCount
        self.biometricLabel = biometricLabel
        self.biometricSummary = biometricSummary
        self.weatherSummary = weatherSummary
        self.trigger = trigger
        self.triggerLabel = triggerLabel
        self.modules = modules
        self.totalPromptTokens = totalPromptTokens
        self.totalCompletionTokens = totalCompletionTokens
        self.totalTokens = totalTokens
        self.estimatedCostUsd = estimatedCostUsd
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.sonicEngine = try container.decodeIfPresent(String.self, forKey: .sonicEngine) ?? "local_library"
        self.sonicLabel = try container.decodeIfPresent(String.self, forKey: .sonicLabel) ?? "Plex Library Ratings & Tempo"
        self.sonicStatus = try container.decodeIfPresent(String.self, forKey: .sonicStatus) ?? "local"
        self.sonicSummary = try container.decodeIfPresent(String.self, forKey: .sonicSummary) ?? "Curated using your library's tempo, genres, and favorite tracks."
        self.bridgesCount = try container.decodeIfPresent(Int.self, forKey: .bridgesCount) ?? 0
        self.audiomuseBridges = try container.decodeIfPresent(Int.self, forKey: .audiomuseBridges) ?? 0
        self.plexBridges = try container.decodeIfPresent(Int.self, forKey: .plexBridges) ?? 0
        self.volumeMatched = try container.decodeIfPresent(Bool.self, forKey: .volumeMatched) ?? false
        self.volumeLabel = try container.decodeIfPresent(String.self, forKey: .volumeLabel) ?? "Volume Matching (Not Measured)"
        self.volumeSummary = try container.decodeIfPresent(String.self, forKey: .volumeSummary) ?? "Loudness telemetry not analyzed in media library."
        self.maxLoudnessDeltaDb = try container.decodeIfPresent(Double.self, forKey: .maxLoudnessDeltaDb) ?? 0.0
        self.skipProtectionLabel = try container.decodeIfPresent(String.self, forKey: .skipProtectionLabel) ?? "Standard Library Safeguards"
        self.skipSummary = try container.decodeIfPresent(String.self, forKey: .skipSummary) ?? "Fresh tracks selected with artist cooldown safeguards."
        self.benchedSkipsCount = try container.decodeIfPresent(Int.self, forKey: .benchedSkipsCount) ?? 0
        self.biometricLabel = try container.decodeIfPresent(String.self, forKey: .biometricLabel) ?? "Balanced Rhythm"
        self.biometricSummary = try container.decodeIfPresent(String.self, forKey: .biometricSummary) ?? "Curated for today's flow"
        self.weatherSummary = try container.decodeIfPresent(String.self, forKey: .weatherSummary) ?? ""
        self.trigger = try container.decodeIfPresent(String.self, forKey: .trigger)
        self.triggerLabel = try container.decodeIfPresent(String.self, forKey: .triggerLabel)
        self.modules = try container.decodeIfPresent([CurationModuleProvenanceDTO].self, forKey: .modules) ?? []
        self.totalPromptTokens = try container.decodeIfPresent(Int.self, forKey: .totalPromptTokens) ?? 0
        self.totalCompletionTokens = try container.decodeIfPresent(Int.self, forKey: .totalCompletionTokens) ?? 0
        self.totalTokens = try container.decodeIfPresent(Int.self, forKey: .totalTokens) ?? 0
        self.estimatedCostUsd = try container.decodeIfPresent(Double.self, forKey: .estimatedCostUsd) ?? 0.0
    }
}

public struct StagedTrackDTO: Codable, Identifiable, Hashable, Sendable {
    public let ratingKey: Int
    public let title: String
    public let artist: String
    public let album: String
    public let durationMs: Int
    public let phase: String
    public let reason: String
    public let isSonicBridge: Bool
    public let score: Double
    public let userRating: Double
    public let sonicProvider: String?
    public let sonicAnchorTitle: String?
    public let loudnessLufs: Double?
    public let loudnessDeltaDb: Double?
    public let bpm: Double?; public let camelotKey: String?

    public var id: Int { ratingKey }

    enum CodingKeys: String, CodingKey {
        case ratingKey = "rating_key"
        case title
        case artist
        case album
        case durationMs = "duration_ms"
        case phase
        case reason
        case isSonicBridge = "is_sonic_bridge"
        case score
        case userRating = "user_rating"
        case sonicProvider = "sonic_provider"
        case sonicAnchorTitle = "sonic_anchor_title"
        case loudnessLufs = "loudness_lufs"
        case loudnessDeltaDb = "loudness_delta_db"
        case bpm; case camelotKey = "camelot_key"
    }

    public init(
        ratingKey: Int,
        title: String,
        artist: String,
        album: String = "",
        durationMs: Int = 0,
        phase: String = "flow",
        reason: String = "",
        isSonicBridge: Bool = false,
        score: Double = 0.0,
        userRating: Double = 0.0,
        sonicProvider: String? = nil,
        sonicAnchorTitle: String? = nil,
        loudnessLufs: Double? = nil, loudnessDeltaDb: Double? = nil, bpm: Double? = nil, camelotKey: String? = nil
    ) {
        self.ratingKey = ratingKey
        self.title = title
        self.artist = artist
        self.album = album
        self.durationMs = durationMs
        self.phase = phase
        self.reason = reason
        self.isSonicBridge = isSonicBridge
        self.score = score
        self.userRating = userRating
        self.sonicProvider = sonicProvider
        self.sonicAnchorTitle = sonicAnchorTitle
        self.loudnessLufs = loudnessLufs
        self.loudnessDeltaDb = loudnessDeltaDb
        self.bpm = bpm; self.camelotKey = camelotKey
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        if let intKey = try? container.decode(Int.self, forKey: .ratingKey) {
            self.ratingKey = intKey
        } else if let strKey = try? container.decode(String.self, forKey: .ratingKey), let parsed = Int(strKey) {
            self.ratingKey = parsed
        } else {
            self.ratingKey = 0
        }
        self.title = try container.decodeIfPresent(String.self, forKey: .title) ?? "Unknown Track"
        self.artist = try container.decodeIfPresent(String.self, forKey: .artist) ?? "Unknown Artist"
        self.album = try container.decodeIfPresent(String.self, forKey: .album) ?? ""
        self.durationMs = try container.decodeIfPresent(Int.self, forKey: .durationMs) ?? 0
        self.phase = try container.decodeIfPresent(String.self, forKey: .phase) ?? "flow"
        self.reason = try container.decodeIfPresent(String.self, forKey: .reason) ?? ""
        self.isSonicBridge = try container.decodeIfPresent(Bool.self, forKey: .isSonicBridge) ?? false
        self.score = try container.decodeIfPresent(Double.self, forKey: .score) ?? 0.0
        self.userRating = try container.decodeIfPresent(Double.self, forKey: .userRating) ?? 0.0
        self.sonicProvider = try container.decodeIfPresent(String.self, forKey: .sonicProvider)
        self.sonicAnchorTitle = try container.decodeIfPresent(String.self, forKey: .sonicAnchorTitle)
        self.loudnessLufs = try container.decodeIfPresent(Double.self, forKey: .loudnessLufs)
        self.loudnessDeltaDb = try container.decodeIfPresent(Double.self, forKey: .loudnessDeltaDb)
        self.bpm = try container.decodeIfPresent(Double.self, forKey: .bpm)
        self.camelotKey = try container.decodeIfPresent(String.self, forKey: .camelotKey)
    }

    public var formattedRating: String? {
        guard userRating > 0 else { return nil }
        return String(format: "%.1f", userRating / 2.0)
    }

    public var formattedDuration: String {
        let totalSeconds = max(0, durationMs / 1000)
        let m = totalSeconds / 60
        let s = totalSeconds % 60
        return String(format: "%d:%02d", m, s)
    }

    public var phaseSFSymbol: String {
        if isSonicBridge {
            return "waveform.badge.magnifyingglass"
        }
        switch phase.lowercased() {
        case "warmup", "ignition", "intro":
            return "flame"
        case "peak", "working":
            return "bolt.fill"
        case "cooldown", "outro":
            return "leaf"
        case "discovery":
            return "sparkles"
        default:
            return "music.note"
        }
    }
}

// MARK: - Model Candidate DTO

public struct ModelCandidateDTO: Codable, Hashable, Sendable {
    public let modelId: String
    public let provider: String
    public let playlistTitle: String
    public let rationale: String
    public let tracks: [StagedTrackDTO]
    public let trackCount: Int
    public let durationMinutes: Double
    public let latencyMs: Int
    public let estimatedCostUsd: Double

    enum CodingKeys: String, CodingKey {
        case modelId = "model_id"
        case model
        case provider
        case playlistTitle = "playlist_title"
        case title
        case rationale
        case tracks
        case trackCount = "track_count"
        case durationMinutes = "duration_minutes"
        case latencyMs = "latency_ms"
        case estimatedCostUsd = "estimated_cost_usd"
    }

    public init(
        modelId: String,
        provider: String,
        playlistTitle: String,
        rationale: String,
        tracks: [StagedTrackDTO] = [],
        trackCount: Int = 0,
        durationMinutes: Double = 0.0,
        latencyMs: Int = 0,
        estimatedCostUsd: Double = 0.0
    ) {
        self.modelId = modelId
        self.provider = provider
        self.playlistTitle = playlistTitle
        self.rationale = rationale
        self.tracks = tracks
        self.trackCount = trackCount == 0 ? tracks.count : trackCount
        self.durationMinutes = durationMinutes
        self.latencyMs = latencyMs
        self.estimatedCostUsd = estimatedCostUsd
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        let mId = (try? container.decode(String.self, forKey: .modelId)) ?? (try? container.decode(String.self, forKey: .model)) ?? "unknown"
        self.modelId = mId
        self.provider = try container.decodeIfPresent(String.self, forKey: .provider) ?? "gemini"
        let pTitle = (try? container.decode(String.self, forKey: .playlistTitle)) ?? (try? container.decode(String.self, forKey: .title)) ?? "Curated Mix"
        self.playlistTitle = pTitle
        self.rationale = try container.decodeIfPresent(String.self, forKey: .rationale) ?? ""
        self.tracks = try container.decodeIfPresent([StagedTrackDTO].self, forKey: .tracks) ?? []
        let parsedCount = try container.decodeIfPresent(Int.self, forKey: .trackCount) ?? self.tracks.count
        self.trackCount = parsedCount
        self.durationMinutes = try container.decodeIfPresent(Double.self, forKey: .durationMinutes) ?? 0.0
        self.latencyMs = try container.decodeIfPresent(Int.self, forKey: .latencyMs) ?? 0
        self.estimatedCostUsd = try container.decodeIfPresent(Double.self, forKey: .estimatedCostUsd) ?? 0.0
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(modelId, forKey: .modelId)
        try container.encode(provider, forKey: .provider)
        try container.encode(playlistTitle, forKey: .playlistTitle)
        try container.encode(rationale, forKey: .rationale)
        try container.encode(tracks, forKey: .tracks)
        try container.encode(trackCount, forKey: .trackCount)
        try container.encode(durationMinutes, forKey: .durationMinutes)
        try container.encode(latencyMs, forKey: .latencyMs)
        try container.encode(estimatedCostUsd, forKey: .estimatedCostUsd)
    }

    public var providerSFSymbol: String {
        switch provider.lowercased() {
        case "gemini":
            return "sparkles"
        case "openai":
            return "brain.head.profile"
        case "smart_local":
            return "internaldrive"
        default:
            return "cpu"
        }
    }
}

// MARK: - Judge Evaluation DTO

public struct JudgeEvaluationDTO: Codable, Hashable, Sendable {
    public let judgeModel: String
    public let judgeRationale: String
    public let routineDeltaSummary: String?
    public let scoreA: Int?
    public let scoreB: Int?

    enum CodingKeys: String, CodingKey {
        case judgeModel = "judge_model"
        case judgeRationale = "judge_rationale"
        case comparisonSummary = "comparison_summary"
        case routineDeltaSummary = "routine_delta_summary"
        case scoreA = "score_a"
        case scoreB = "score_b"
    }

    public init(
        judgeModel: String = "gemini",
        judgeRationale: String,
        routineDeltaSummary: String? = nil,
        scoreA: Int? = nil,
        scoreB: Int? = nil
    ) {
        self.judgeModel = judgeModel
        self.judgeRationale = judgeRationale
        self.routineDeltaSummary = routineDeltaSummary
        self.scoreA = scoreA
        self.scoreB = scoreB
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.judgeModel = try container.decodeIfPresent(String.self, forKey: .judgeModel) ?? "gemini"
        let rat = (try? container.decode(String.self, forKey: .judgeRationale)) ?? (try? container.decode(String.self, forKey: .comparisonSummary)) ?? ""
        self.judgeRationale = rat
        self.routineDeltaSummary = try container.decodeIfPresent(String.self, forKey: .routineDeltaSummary)
        self.scoreA = try container.decodeIfPresent(Int.self, forKey: .scoreA)
        self.scoreB = try container.decodeIfPresent(Int.self, forKey: .scoreB)
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(judgeModel, forKey: .judgeModel)
        try container.encode(judgeRationale, forKey: .judgeRationale)
        try container.encodeIfPresent(routineDeltaSummary, forKey: .routineDeltaSummary)
        try container.encodeIfPresent(scoreA, forKey: .scoreA)
        try container.encodeIfPresent(scoreB, forKey: .scoreB)
    }

    public var verdictSFSymbol: String {
        "text.badge.checkmark"
    }
}

// MARK: - Staged Playlist Envelope DTO

public struct StagedPlaylistEnvelopeDTO: Codable, Hashable, Sendable {
    public let schemaVersion: Int
    public let createdAtIso: String
    public let origin: String
    public let promptUsed: String
    public let routineTitle: String?
    public let targetDurationMinutes: Int
    public let curationMode: String
    public let activeSlot: String

    // Canonical candidates
    public let candidateA: ModelCandidateDTO
    public let candidateB: ModelCandidateDTO?
    public let judgeEvaluation: JudgeEvaluationDTO?

    // Top-level wire projection fields
    public let title: String
    public let rationale: String
    public let model: String
    public let provider: String
    public let trackCount: Int
    public let durationMinutes: Double
    public let tracks: [StagedTrackDTO]
    public let comparisonSummary: String?
    public let alternative: ModelCandidateDTO?
    public let curationProvenance: CurationProvenanceDTO?

    enum CodingKeys: String, CodingKey {
        case schemaVersion = "schema_version"
        case createdAtIso = "created_at_iso"
        case origin
        case promptUsed = "prompt_used"
        case prompt
        case routineTitle = "routine_title"
        case targetDurationMinutes = "target_duration_minutes"
        case curationMode = "curation_mode"
        case activeSlot = "active_slot"
        case candidateA = "candidate_a"
        case candidateB = "candidate_b"
        case judgeEvaluation = "judge_evaluation"
        case title
        case rationale
        case model
        case provider
        case trackCount = "track_count"
        case durationMinutes = "duration_minutes"
        case tracks
        case comparisonSummary = "comparison_summary"
        case alternative
        case curationProvenance = "curation_provenance"
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.schemaVersion = try container.decodeIfPresent(Int.self, forKey: .schemaVersion) ?? 2
        self.createdAtIso = try container.decodeIfPresent(String.self, forKey: .createdAtIso) ?? ""
        self.origin = try container.decodeIfPresent(String.self, forKey: .origin) ?? "manual_dj"
        let p = (try? container.decode(String.self, forKey: .promptUsed)) ?? (try? container.decode(String.self, forKey: .prompt)) ?? ""
        self.promptUsed = p
        self.routineTitle = try container.decodeIfPresent(String.self, forKey: .routineTitle)
        self.targetDurationMinutes = try container.decodeIfPresent(Int.self, forKey: .targetDurationMinutes) ?? 45
        self.curationMode = try container.decodeIfPresent(String.self, forKey: .curationMode) ?? "balanced"
        self.activeSlot = try container.decodeIfPresent(String.self, forKey: .activeSlot) ?? "A"

        self.title = try container.decodeIfPresent(String.self, forKey: .title) ?? "Curated Mix"
        self.rationale = try container.decodeIfPresent(String.self, forKey: .rationale) ?? ""
        self.model = try container.decodeIfPresent(String.self, forKey: .model) ?? "unknown"
        self.provider = try container.decodeIfPresent(String.self, forKey: .provider) ?? "gemini"
        self.durationMinutes = try container.decodeIfPresent(Double.self, forKey: .durationMinutes) ?? 0.0
        let topTracks = try container.decodeIfPresent([StagedTrackDTO].self, forKey: .tracks) ?? []
        self.tracks = topTracks
        self.trackCount = try container.decodeIfPresent(Int.self, forKey: .trackCount) ?? topTracks.count
        self.comparisonSummary = try container.decodeIfPresent(String.self, forKey: .comparisonSummary)
        self.alternative = try container.decodeIfPresent(ModelCandidateDTO.self, forKey: .alternative)
        self.curationProvenance = try container.decodeIfPresent(CurationProvenanceDTO.self, forKey: .curationProvenance)

        // Resilient candidate hydration
        if let directCandA = try container.decodeIfPresent(ModelCandidateDTO.self, forKey: .candidateA) {
            self.candidateA = directCandA
        } else {
            // Reconstruct from top-level projection
            self.candidateA = ModelCandidateDTO(
                modelId: self.model,
                provider: self.provider,
                playlistTitle: self.title,
                rationale: self.rationale,
                tracks: self.tracks,
                trackCount: self.trackCount,
                durationMinutes: self.durationMinutes
            )
        }

        if let directCandB = try container.decodeIfPresent(ModelCandidateDTO.self, forKey: .candidateB) {
            self.candidateB = directCandB
        } else if let alt = self.alternative {
            self.candidateB = alt
        } else {
            self.candidateB = nil
        }

        if let directJudge = try container.decodeIfPresent(JudgeEvaluationDTO.self, forKey: .judgeEvaluation) {
            self.judgeEvaluation = directJudge
        } else if let comp = self.comparisonSummary, !comp.isEmpty {
            self.judgeEvaluation = JudgeEvaluationDTO(judgeModel: "gemini", judgeRationale: comp)
        } else {
            self.judgeEvaluation = nil
        }
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(schemaVersion, forKey: .schemaVersion)
        try container.encode(createdAtIso, forKey: .createdAtIso)
        try container.encode(origin, forKey: .origin)
        try container.encode(promptUsed, forKey: .promptUsed)
        try container.encodeIfPresent(routineTitle, forKey: .routineTitle)
        try container.encode(targetDurationMinutes, forKey: .targetDurationMinutes)
        try container.encode(curationMode, forKey: .curationMode)
        try container.encode(activeSlot, forKey: .activeSlot)
        try container.encode(candidateA, forKey: .candidateA)
        try container.encodeIfPresent(candidateB, forKey: .candidateB)
        try container.encodeIfPresent(judgeEvaluation, forKey: .judgeEvaluation)
        try container.encode(title, forKey: .title)
        try container.encode(rationale, forKey: .rationale)
        try container.encode(model, forKey: .model)
        try container.encode(provider, forKey: .provider)
        try container.encode(trackCount, forKey: .trackCount)
        try container.encode(durationMinutes, forKey: .durationMinutes)
        try container.encode(tracks, forKey: .tracks)
        try container.encodeIfPresent(comparisonSummary, forKey: .comparisonSummary)
        try container.encodeIfPresent(alternative, forKey: .alternative)
        try container.encodeIfPresent(curationProvenance, forKey: .curationProvenance)
    }

    public var activeCandidate: ModelCandidateDTO {
        if activeSlot == "B", let b = candidateB {
            return b
        }
        return candidateA
    }

    public var alternateCandidate: ModelCandidateDTO? {
        if candidateB == nil { return nil }
        return activeSlot == "B" ? candidateA : candidateB
    }

    public var hasAlternative: Bool {
        candidateB != nil
    }
}

// MARK: - Daily Pulse Telemetry DTO

public struct DailyPulseStatusDTO: Codable, Hashable, Sendable {
    public let enabled: Bool
    public let durationMinutes: Int
    public let scheduleTime: String
    public let model: String
    public let windowDays: Int
    public let completedToday: Bool
    public let lastCompletedDate: String
    public let lastCompletedTitle: String
    public let lastCompletedAt: String
    public let pendingOfflinePush: Bool
    public let lastStatus: String
    public let livingModeEnabled: Bool
    public let activeCircadianPhase: String
    public let phasesCompleted: [String]
    public let lastPhase: String

    enum CodingKeys: String, CodingKey {
        case enabled
        case durationMinutes = "duration_minutes"
        case scheduleTime = "schedule_time"
        case model
        case windowDays = "window_days"
        case completedToday = "completed_today"
        case lastCompletedDate = "last_completed_date"
        case lastCompletedTitle = "last_completed_title"
        case lastCompletedAt = "last_completed_at"
        case pendingOfflinePush = "pending_offline_push"
        case lastStatus = "last_status"
        case livingModeEnabled = "living_mode_enabled"
        case activeCircadianPhase = "active_circadian_phase"
        case phasesCompleted = "phases_completed"
        case lastPhase = "last_phase"
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.enabled = try container.decodeIfPresent(Bool.self, forKey: .enabled) ?? false
        self.durationMinutes = try container.decodeIfPresent(Int.self, forKey: .durationMinutes) ?? 60
        self.scheduleTime = try container.decodeIfPresent(String.self, forKey: .scheduleTime) ?? "07:00"
        self.model = try container.decodeIfPresent(String.self, forKey: .model) ?? "default"
        self.windowDays = try container.decodeIfPresent(Int.self, forKey: .windowDays) ?? 5
        self.completedToday = try container.decodeIfPresent(Bool.self, forKey: .completedToday) ?? false
        self.lastCompletedDate = try container.decodeIfPresent(String.self, forKey: .lastCompletedDate) ?? ""
        self.lastCompletedTitle = try container.decodeIfPresent(String.self, forKey: .lastCompletedTitle) ?? ""
        self.lastCompletedAt = try container.decodeIfPresent(String.self, forKey: .lastCompletedAt) ?? ""
        self.pendingOfflinePush = try container.decodeIfPresent(Bool.self, forKey: .pendingOfflinePush) ?? false
        self.lastStatus = try container.decodeIfPresent(String.self, forKey: .lastStatus) ?? "idle"
        self.livingModeEnabled = try container.decodeIfPresent(Bool.self, forKey: .livingModeEnabled) ?? true
        self.activeCircadianPhase = try container.decodeIfPresent(String.self, forKey: .activeCircadianPhase) ?? "morning"
        self.phasesCompleted = try container.decodeIfPresent([String].self, forKey: .phasesCompleted) ?? []
        self.lastPhase = try container.decodeIfPresent(String.self, forKey: .lastPhase) ?? "morning"
    }

    public var statusSFSymbol: String {
        switch lastStatus.lowercased() {
        case "pushed":
            return "checkmark.circle.fill"
        case "staged":
            return "tray.full.fill"
        case "queued_offline_push":
            return "arrow.triangle.2.circlepath.circle.fill"
        case "generation_failed":
            return "exclamationmark.triangle.fill"
        default:
            return "clock"
        }
    }
}

// MARK: - AI Usage & Rate Limit DTOs

public struct AIModelUsageDTO: Codable, Hashable, Sendable {
    public let model: String
    public let provider: String
    public let requests: Int
    public let promptTokens: Int
    public let completionTokens: Int
    public let totalTokens: Int
    public let estimatedCostUsd: Double
    public let lastUsedAt: String
    public let lastStatus: String

    enum CodingKeys: String, CodingKey {
        case model
        case provider
        case requests
        case promptTokens = "prompt_tokens"
        case completionTokens = "completion_tokens"
        case totalTokens = "total_tokens"
        case estimatedCostUsd = "estimated_cost_usd"
        case lastUsedAt = "last_used_at"
        case lastStatus = "last_status"
    }
}

public struct AIUsageSummaryDTO: Codable, Hashable, Sendable {
    public let todayRequests: Int
    public let todayTokens: Int
    public let todayCostUsd: Double
    public let today429Hits: Int
    public let days30Requests: Int
    public let days30Tokens: Int
    public let days30CostUsd: Double
    public let days30429Hits: Int
    public let dailyLimit: Int
    public let limitReached: Bool
    public let models: [AIModelUsageDTO]

    enum CodingKeys: String, CodingKey {
        case todayRequests = "today_requests"
        case todayTokens = "today_tokens"
        case todayCostUsd = "today_cost_usd"
        case today429Hits = "today_429_hits"
        case days30Requests = "days30_requests"
        case days30Tokens = "days30_tokens"
        case days30CostUsd = "days30_cost_usd"
        case days30429Hits = "days30_429_hits"
        case dailyLimit = "daily_limit"
        case limitReached = "limit_reached"
        case models
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.todayRequests = try container.decodeIfPresent(Int.self, forKey: .todayRequests) ?? 0
        self.todayTokens = try container.decodeIfPresent(Int.self, forKey: .todayTokens) ?? 0
        self.todayCostUsd = try container.decodeIfPresent(Double.self, forKey: .todayCostUsd) ?? 0.0
        self.today429Hits = try container.decodeIfPresent(Int.self, forKey: .today429Hits) ?? 0
        self.days30Requests = try container.decodeIfPresent(Int.self, forKey: .days30Requests) ?? 0
        self.days30Tokens = try container.decodeIfPresent(Int.self, forKey: .days30Tokens) ?? 0
        self.days30CostUsd = try container.decodeIfPresent(Double.self, forKey: .days30CostUsd) ?? 0.0
        self.days30429Hits = try container.decodeIfPresent(Int.self, forKey: .days30429Hits) ?? 0
        self.dailyLimit = try container.decodeIfPresent(Int.self, forKey: .dailyLimit) ?? 250
        self.limitReached = try container.decodeIfPresent(Bool.self, forKey: .limitReached) ?? false
        self.models = try container.decodeIfPresent([AIModelUsageDTO].self, forKey: .models) ?? []
    }
}

// MARK: - Library Stats DTO

public struct LibraryStatsDTO: Codable, Hashable, Sendable {
    public let totalTracks: Int
    public let totalArtists: Int
    public let totalAlbums: Int
    public let sonicTracks: Int
    public let sonicCoveragePct: Double
    public let genreTracks: Int
    public let genreCoveragePct: Double
    public let trackGenreCoveragePct: Double
    public let genreAlbums: Int
    public let albumGenreCoveragePct: Double
    public let moodTracks: Int
    public let moodCoveragePct: Double
    public let loudnessTracks: Int
    public let loudnessCoveragePct: Double
    public let bpmTracks: Int; public let bpmCoveragePct: Double
    public let skippedTracks: Int
    public let ratedTracks: Int
    public let totalHours: Double

    enum CodingKeys: String, CodingKey {
        case totalTracks = "total_tracks"
        case totalArtists = "total_artists"
        case totalAlbums = "total_albums"
        case sonicTracks = "sonic_tracks"
        case sonicCoveragePct = "sonic_coverage_pct"
        case genreTracks = "genre_tracks"
        case genreCoveragePct = "genre_coverage_pct"
        case trackGenreCoveragePct = "track_genre_coverage_pct"
        case genreAlbums = "genre_albums"
        case albumGenreCoveragePct = "album_genre_coverage_pct"
        case moodTracks = "mood_tracks"
        case moodCoveragePct = "mood_coverage_pct"
        case loudnessTracks = "loudness_tracks"
        case loudnessCoveragePct = "loudness_coverage_pct"
        case bpmTracks = "bpm_tracks"; case bpmCoveragePct = "bpm_coverage_pct"
        case skippedTracks = "skipped_tracks"
        case ratedTracks = "rated_tracks"
        case totalHours = "total_hours"
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.totalTracks = try container.decodeIfPresent(Int.self, forKey: .totalTracks) ?? 0
        self.totalArtists = try container.decodeIfPresent(Int.self, forKey: .totalArtists) ?? 0
        self.totalAlbums = try container.decodeIfPresent(Int.self, forKey: .totalAlbums) ?? 0
        self.sonicTracks = try container.decodeIfPresent(Int.self, forKey: .sonicTracks) ?? 0
        self.sonicCoveragePct = try container.decodeIfPresent(Double.self, forKey: .sonicCoveragePct) ?? 0.0
        self.genreTracks = try container.decodeIfPresent(Int.self, forKey: .genreTracks) ?? 0
        self.genreCoveragePct = try container.decodeIfPresent(Double.self, forKey: .genreCoveragePct) ?? 0.0
        self.trackGenreCoveragePct = try container.decodeIfPresent(Double.self, forKey: .trackGenreCoveragePct) ?? self.genreCoveragePct
        self.genreAlbums = try container.decodeIfPresent(Int.self, forKey: .genreAlbums) ?? 0
        self.albumGenreCoveragePct = try container.decodeIfPresent(Double.self, forKey: .albumGenreCoveragePct) ?? 0.0
        self.moodTracks = try container.decodeIfPresent(Int.self, forKey: .moodTracks) ?? 0
        self.moodCoveragePct = try container.decodeIfPresent(Double.self, forKey: .moodCoveragePct) ?? 0.0
        self.loudnessTracks = try container.decodeIfPresent(Int.self, forKey: .loudnessTracks) ?? 0
        self.loudnessCoveragePct = try container.decodeIfPresent(Double.self, forKey: .loudnessCoveragePct) ?? 0.0
        self.bpmTracks = try container.decodeIfPresent(Int.self, forKey: .bpmTracks) ?? 0
        self.bpmCoveragePct = try container.decodeIfPresent(Double.self, forKey: .bpmCoveragePct) ?? 0.0
        self.skippedTracks = try container.decodeIfPresent(Int.self, forKey: .skippedTracks) ?? 0
        self.ratedTracks = try container.decodeIfPresent(Int.self, forKey: .ratedTracks) ?? 0
        self.totalHours = try container.decodeIfPresent(Double.self, forKey: .totalHours) ?? 0.0
    }
}

// MARK: - Navidrome Stats DTO

public struct NavidromeStatsDTO: Codable, Hashable, Sendable {
    public let connected: Bool
    public let totalTracks: Int
    public let totalFolders: Int
    public let starredTracks: Int
    public let ratedTracks: Int
    public let serverVersion: String
    public let openSubsonic: Bool
    public let lastScan: String
    public let isScanning: Bool
    public let latencyMs: Int

    enum CodingKeys: String, CodingKey {
        case connected
        case totalTracks = "total_tracks"
        case totalFolders = "total_folders"
        case starredTracks = "starred_tracks"
        case ratedTracks = "rated_tracks"
        case serverVersion = "server_version"
        case openSubsonic = "open_subsonic"
        case lastScan = "last_scan"
        case isScanning = "is_scanning"
        case latencyMs = "latency_ms"
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.connected = try container.decodeIfPresent(Bool.self, forKey: .connected) ?? false
        self.totalTracks = try container.decodeIfPresent(Int.self, forKey: .totalTracks) ?? 0
        self.totalFolders = try container.decodeIfPresent(Int.self, forKey: .totalFolders) ?? 0
        self.starredTracks = try container.decodeIfPresent(Int.self, forKey: .starredTracks) ?? 0
        self.ratedTracks = try container.decodeIfPresent(Int.self, forKey: .ratedTracks) ?? 0
        self.serverVersion = try container.decodeIfPresent(String.self, forKey: .serverVersion) ?? ""
        self.openSubsonic = try container.decodeIfPresent(Bool.self, forKey: .openSubsonic) ?? false
        self.lastScan = try container.decodeIfPresent(String.self, forKey: .lastScan) ?? ""
        self.isScanning = try container.decodeIfPresent(Bool.self, forKey: .isScanning) ?? false
        self.latencyMs = try container.decodeIfPresent(Int.self, forKey: .latencyMs) ?? 0
    }
}

// MARK: - Ratings Sync Status DTO

public struct RatingsSyncStatusDTO: Codable, Hashable, Sendable {
    public let syncEnabled: Bool
    public let status: String
    public let lastSyncTimestamp: String
    public let lastSyncSummary: String
    public let plexRatedCount: Int
    public let navidromeRatedCount: Int
    public let navidromeStarredCount: Int

    enum CodingKeys: String, CodingKey {
        case syncEnabled = "sync_enabled"
        case status
        case lastSyncTimestamp = "last_sync_timestamp"
        case lastSyncSummary = "last_sync_summary"
        case plexRatedCount = "plex_rated_count"
        case navidromeRatedCount = "navidrome_rated_count"
        case navidromeStarredCount = "navidrome_starred_count"
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.syncEnabled = try container.decodeIfPresent(Bool.self, forKey: .syncEnabled) ?? true
        self.status = try container.decodeIfPresent(String.self, forKey: .status) ?? "in_sync"
        self.lastSyncTimestamp = try container.decodeIfPresent(String.self, forKey: .lastSyncTimestamp) ?? ""
        self.lastSyncSummary = try container.decodeIfPresent(String.self, forKey: .lastSyncSummary) ?? ""
        self.plexRatedCount = try container.decodeIfPresent(Int.self, forKey: .plexRatedCount) ?? 0
        self.navidromeRatedCount = try container.decodeIfPresent(Int.self, forKey: .navidromeRatedCount) ?? 0
        self.navidromeStarredCount = try container.decodeIfPresent(Int.self, forKey: .navidromeStarredCount) ?? 0
    }
}

// MARK: - CLI Status Response DTO

public struct CLIStatusResponseDTO: Codable, Hashable, Sendable {
    public let success: Bool
    public let enablePlex: Bool
    public let librarySource: String
    public let plexConfigured: Bool
    public let aiConfigured: Bool
    public let aiProvider: String
    public let geminiConfigured: Bool
    public let openaiConfigured: Bool
    public let enableGemini: Bool
    public let enableOpenai: Bool
    public let geminiKeyPresent: Bool
    public let openaiKeyPresent: Bool
    public let serverName: String
    public let serverUrl: String?
    public let machineIdentifier: String?
    public let hasPendingPlaylist: Bool
    public let defaultDualCompare: Bool
    public let libraryStats: LibraryStatsDTO?
    public let navidromeStats: NavidromeStatsDTO?
    public let ratingsSyncStatus: RatingsSyncStatusDTO?
    public let dailyPulseStatus: DailyPulseStatusDTO?
    public let aiUsage: AIUsageSummaryDTO?
    public let pushToPlex: Bool?
    public let pushToNavidrome: Bool?
    public let dailyPulseWindow: Int?
    public let capabilities: CapabilitiesEnvelopeDTO?
    public let syncProgress: SyncProgressDTO?
    public let audiomuseStatus: AudioMuseStatusDTO?
    public let sonicBridgeMode: String?
    public let dailyPulseBridgeMode: String?
    public let cadenceFitBridgeMode: String?
    public let cadenceFitModel: String?

    enum CodingKeys: String, CodingKey {
        case success
        case enablePlex = "enable_plex"
        case librarySource = "library_source"
        case plexConfigured = "plex_configured"
        case aiConfigured = "ai_configured"
        case aiProvider = "ai_provider"
        case geminiConfigured = "gemini_configured"
        case openaiConfigured = "openai_configured"
        case enableGemini = "enable_gemini"
        case enableOpenai = "enable_openai"
        case geminiKeyPresent = "gemini_key_present"
        case openaiKeyPresent = "openai_key_present"
        case serverName = "server_name"
        case serverUrl = "server_url"
        case machineIdentifier = "machine_identifier"
        case hasPendingPlaylist = "has_pending_playlist"
        case defaultDualCompare = "default_dual_compare"
        case libraryStats = "library_stats"
        case navidromeStats = "navidrome_stats"
        case ratingsSyncStatus = "ratings_sync_status"
        case dailyPulseStatus = "daily_pulse_status"
        case aiUsage = "ai_usage"
        case pushToPlex = "push_to_plex"
        case pushToNavidrome = "push_to_navidrome"
        case dailyPulseWindow = "daily_pulse_window"
        case capabilities
        case musicProviders = "music_providers"
        case syncProgress = "sync_progress"
        case audiomuseStatus = "audiomuse_status"
        case sonicBridgeMode = "sonic_bridge_mode"
        case dailyPulseBridgeMode = "daily_pulse_bridge_mode"
        case cadenceFitBridgeMode = "cadence_fit_bridge_mode"
        case cadenceFitModel = "cadence_fit_model"
    }

    public init(from decoder: Decoder) throws {
        let container = try decoder.container(keyedBy: CodingKeys.self)
        self.success = try container.decodeIfPresent(Bool.self, forKey: .success) ?? false
        self.enablePlex = try container.decodeIfPresent(Bool.self, forKey: .enablePlex) ?? true
        self.librarySource = try container.decodeIfPresent(String.self, forKey: .librarySource) ?? "plex"
        self.plexConfigured = try container.decodeIfPresent(Bool.self, forKey: .plexConfigured) ?? false
        self.aiConfigured = try container.decodeIfPresent(Bool.self, forKey: .aiConfigured) ?? false
        self.aiProvider = try container.decodeIfPresent(String.self, forKey: .aiProvider) ?? "gemini"
        self.geminiConfigured = try container.decodeIfPresent(Bool.self, forKey: .geminiConfigured) ?? false
        self.openaiConfigured = try container.decodeIfPresent(Bool.self, forKey: .openaiConfigured) ?? false
        self.enableGemini = try container.decodeIfPresent(Bool.self, forKey: .enableGemini) ?? true
        self.enableOpenai = try container.decodeIfPresent(Bool.self, forKey: .enableOpenai) ?? true
        self.geminiKeyPresent = try container.decodeIfPresent(Bool.self, forKey: .geminiKeyPresent) ?? false
        self.openaiKeyPresent = try container.decodeIfPresent(Bool.self, forKey: .openaiKeyPresent) ?? false
        self.serverName = try container.decodeIfPresent(String.self, forKey: .serverName) ?? "Plex Media Server"
        self.serverUrl = try container.decodeIfPresent(String.self, forKey: .serverUrl)
        self.machineIdentifier = try container.decodeIfPresent(String.self, forKey: .machineIdentifier)
        self.hasPendingPlaylist = try container.decodeIfPresent(Bool.self, forKey: .hasPendingPlaylist) ?? false
        self.defaultDualCompare = try container.decodeIfPresent(Bool.self, forKey: .defaultDualCompare) ?? false
        self.libraryStats = try container.decodeIfPresent(LibraryStatsDTO.self, forKey: .libraryStats)
        self.navidromeStats = try container.decodeIfPresent(NavidromeStatsDTO.self, forKey: .navidromeStats)
        self.ratingsSyncStatus = try container.decodeIfPresent(RatingsSyncStatusDTO.self, forKey: .ratingsSyncStatus)
        self.dailyPulseStatus = try container.decodeIfPresent(DailyPulseStatusDTO.self, forKey: .dailyPulseStatus)
        self.aiUsage = try container.decodeIfPresent(AIUsageSummaryDTO.self, forKey: .aiUsage)
        self.pushToPlex = try container.decodeIfPresent(Bool.self, forKey: .pushToPlex)
        self.pushToNavidrome = try container.decodeIfPresent(Bool.self, forKey: .pushToNavidrome)
        self.dailyPulseWindow = try container.decodeIfPresent(Int.self, forKey: .dailyPulseWindow)
        self.capabilities = (try? container.decodeIfPresent(CapabilitiesEnvelopeDTO.self, forKey: .capabilities))
            ?? (try? container.decodeIfPresent(CapabilitiesEnvelopeDTO.self, forKey: .musicProviders))
        self.syncProgress = try container.decodeIfPresent(SyncProgressDTO.self, forKey: .syncProgress)
        self.audiomuseStatus = try container.decodeIfPresent(AudioMuseStatusDTO.self, forKey: .audiomuseStatus)
        self.sonicBridgeMode = try container.decodeIfPresent(String.self, forKey: .sonicBridgeMode)
        self.dailyPulseBridgeMode = try container.decodeIfPresent(String.self, forKey: .dailyPulseBridgeMode)
        self.cadenceFitBridgeMode = try container.decodeIfPresent(String.self, forKey: .cadenceFitBridgeMode)
        self.cadenceFitModel = try container.decodeIfPresent(String.self, forKey: .cadenceFitModel)
    }

    public func encode(to encoder: Encoder) throws {
        var container = encoder.container(keyedBy: CodingKeys.self)
        try container.encode(success, forKey: .success)
        try container.encode(enablePlex, forKey: .enablePlex)
        try container.encode(librarySource, forKey: .librarySource)
        try container.encode(plexConfigured, forKey: .plexConfigured)
        try container.encode(aiConfigured, forKey: .aiConfigured)
        try container.encode(aiProvider, forKey: .aiProvider)
        try container.encode(geminiConfigured, forKey: .geminiConfigured)
        try container.encode(openaiConfigured, forKey: .openaiConfigured)
        try container.encode(enableGemini, forKey: .enableGemini)
        try container.encode(enableOpenai, forKey: .enableOpenai)
        try container.encode(geminiKeyPresent, forKey: .geminiKeyPresent)
        try container.encode(openaiKeyPresent, forKey: .openaiKeyPresent)
        try container.encode(serverName, forKey: .serverName)
        try container.encodeIfPresent(serverUrl, forKey: .serverUrl)
        try container.encodeIfPresent(machineIdentifier, forKey: .machineIdentifier)
        try container.encode(hasPendingPlaylist, forKey: .hasPendingPlaylist)
        try container.encode(defaultDualCompare, forKey: .defaultDualCompare)
        try container.encodeIfPresent(libraryStats, forKey: .libraryStats)
        try container.encodeIfPresent(navidromeStats, forKey: .navidromeStats)
        try container.encodeIfPresent(ratingsSyncStatus, forKey: .ratingsSyncStatus)
        try container.encodeIfPresent(dailyPulseStatus, forKey: .dailyPulseStatus)
        try container.encodeIfPresent(aiUsage, forKey: .aiUsage)
        try container.encodeIfPresent(pushToPlex, forKey: .pushToPlex)
        try container.encodeIfPresent(pushToNavidrome, forKey: .pushToNavidrome)
        try container.encodeIfPresent(dailyPulseWindow, forKey: .dailyPulseWindow)
        try container.encodeIfPresent(capabilities, forKey: .capabilities)
        try container.encodeIfPresent(syncProgress, forKey: .syncProgress)
        try container.encodeIfPresent(audiomuseStatus, forKey: .audiomuseStatus)
        try container.encodeIfPresent(sonicBridgeMode, forKey: .sonicBridgeMode)
        try container.encodeIfPresent(dailyPulseBridgeMode, forKey: .dailyPulseBridgeMode)
        try container.encodeIfPresent(cadenceFitBridgeMode, forKey: .cadenceFitBridgeMode)
        try container.encodeIfPresent(cadenceFitModel, forKey: .cadenceFitModel)
    }
}
