import SwiftUI

/// Selects the primary curation methodology for AI DJ (`CURATION_METHOD`),
/// Flow (`DAILY_PULSE_METHOD`), or Fit (`CADENCE_FIT_METHOD`).
/// Persists immediately via `StorageManager.shared` and provides contextual `.help` tooltips.
struct CurationMethodPicker: View {
    enum Domain {
        case ai
        case daily
        case fit

        var key: String {
            switch self {
            case .ai: return "CURATION_METHOD"
            case .daily: return "DAILY_PULSE_METHOD"
            case .fit: return "CADENCE_FIT_METHOD"
            }
        }

        var labelText: String {
            switch self {
            case .ai: return "Method:"
            case .daily: return "Daily Method:"
            case .fit: return "Fit Method:"
            }
        }

        var defaultValue: String {
            switch self {
            case .ai: return "adaptive"
            case .daily: return "context_archetype"
            case .fit: return "auto_routine"
            }
        }

        var options: [(id: String, label: String)] {
            switch self {
            case .ai:
                return [
                    ("adaptive", "Adaptive (Default)"),
                    ("sonic_chain", "Sonic Chain (AudioMuse + Plex)"),
                    ("hyperbolic", "Deep Dynamics (LRA + Deep Cuts)"),
                    ("album_vault", "Album Vault (Critics + Lossless)"),
                    ("flow_instrumental", "Instrumental Flow (Zero Lyrics)"),
                    ("external_radar", "External Radar (LB + Circadian)"),
                    ("bass_showcase", "Bass Showcase (Sub + Punch)"),
                    ("beatmatch_local", "DJ Beatmatch (Zero-LLM)"),
                    ("rotate", "AI Rotate")
                ]
            case .daily:
                return [
                    ("context_archetype", "Context Archetype (Default)"),
                    ("circadian_mirror", "Circadian Mirror (My History)"),
                    ("picks_hybrid", "Picks Hybrid (Taste + Biometrics)"),
                    ("sonic_drift", "Sonic Drift (Seamless Pool)"),
                    ("bass_showcase", "Bass Showcase (Low-End Dynamics)"),
                    ("rotate", "Daily Rotate")
                ]
            case .fit:
                return [
                    ("auto_routine", "Auto Routine (Default)"),
                    ("plateau", "Plateau (Steady Zone)"),
                    ("interval_wave", "Interval Wave (HIIT)"),
                    ("pyramid_ramp", "Pyramid Ramp"),
                    ("deload_flow", "Deload Flow (Recovery)"),
                    ("fast_relay", "Fast Relay (Zero-LLM)"),
                    ("beatmatch_relay", "DJ Beatmatch (Zero-LLM)"),
                    ("rotate", "Auto Rotate")
                ]
            }
        }

        var explanation: String {
            switch self {
            case .ai:
                return "Picks how Continuum builds your playlist:\n• Adaptive: The all-rounder using your favorites, history, and prompt mood.\n• Sonic Chain: Chains sound-alike songs together for smooth radio flow.\n• Deep Dynamics: Connects favorites to overlooked library gems with rich sound.\n• Album Vault: Spotlights full studio album cuts and critic-acclaimed records.\n• Instrumental Flow: Favors vocal-free, relaxed tracks for focus or reading.\n• External Radar: Uses ListenBrainz picks and what you usually play at this hour.\n• Bass Showcase: Spotlights sub-bass extension, mid-bass punch, bass texture, and dynamic headroom.\n• DJ Beatmatch: Instant offline BPM corridor & Camelot harmonic flow with zero LLM latency.\n• AI Rotate: Cycles through AI curation methods from mix to mix using learned ratings."
            case .daily:
                return "Picks what inspires your daily mixes:\n• Context Archetype: Matches music to your sleep/recovery, weather, workouts, and weekday.\n• Circadian Mirror: Mirrors what you naturally play around this hour (auto-falls back if history is thin).\n• Picks Hybrid: Anchors on your top Continuum Pick genre for today.\n• Sonic Drift: Starts from a recent favorite and drifts into sound-alike songs.\n• Bass Showcase: Curates a dynamic low-end test across sub-bass, punch, bass texture, and warm grooves.\n• Daily Rotate: Switches between methods day by day so mixes stay fresh."
            case .fit:
                return "Picks how workout energy moves across your session:\n• Auto Routine: Picks the best pacing from your Hevy routine, today's activity, and recovery.\n• Plateau: Steady, locked-in energy from start to finish.\n• Interval Wave: Alternates intense bursts with recovery grooves (great for HIIT/cardio).\n• Pyramid Ramp: Starts easy, peaks during heavy sets, and eases back down.\n• Deload Flow: Smooth, relaxed pacing for mobility or recovery days.\n• Fast Relay: Instant mix from your library without waiting on cloud AI.\n• DJ Beatmatch: Instant offline BPM & Camelot beatmatched workout set.\n• Auto Rotate: Cycles Plateau, Interval Wave, and Pyramid (uses Deload if you need rest)."
            }
        }
    }

    let domain: Domain
    var width: CGFloat = 225
    @State private var method: String

    init(domain: Domain, width: CGFloat = 225) {
        self.domain = domain
        self.width = width
        _method = State(initialValue: Self.stored(domain))
    }

    static func stored(_ domain: Domain) -> String {
        let raw = (StorageManager.shared.getEnvValue(for: domain.key) ?? domain.defaultValue).trimmingCharacters(in: .whitespacesAndNewlines)
        return domain.options.contains(where: { $0.id == raw }) ? raw : domain.defaultValue
    }

    var body: some View {
        Picker("", selection: $method) {
            ForEach(domain.options, id: \.id) { opt in
                Text(opt.label).tag(opt.id)
            }
        }
        .labelsHidden()
        .pickerStyle(.menu)
        .frame(width: width, alignment: .leading)
        .help(domain.explanation)
        .onAppear { method = Self.stored(domain) }
        .onChange(of: method) { value in
            StorageManager.shared.setEnvValue(key: domain.key, value: value)
        }
    }
}
