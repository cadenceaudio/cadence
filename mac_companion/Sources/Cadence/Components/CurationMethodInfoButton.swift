import SwiftUI

/// Interactive info popover explaining what each curation method in a domain means,
/// with a direct button to open the full "Curation Methods & Strategies" section in Help.
struct CurationMethodInfoButton: View {
    struct MethodDetail: Identifiable {
        let id: String
        let title: String
        let summary: String
    }

    let domain: CurationMethodPicker.Domain
    var state: AppStateManager? = nil

    @State private var showPopover = false
    @State private var showHelpSheet = false
    @State private var activeMethodId: String = ""

    private var heading: String {
        switch domain {
        case .ai: return "AI DJ Curation Methods"
        case .daily: return "Flow Methods"
        case .fit: return "Fit Workout Methods"
        }
    }

    private var orthogonalHint: String {
        switch domain {
        case .ai:
            return "Chooses how Continuum finds tracks and shapes your playlist. Familiarity (Balanced / Crowd Pleasers / Deep Cuts) and Cohesion still work normally."
        case .daily:
            return "Chooses what inspires your daily mixes. Sleep/recovery, weather, and time of day still tune the track order."
        case .fit:
            return "Chooses how workout energy moves across your session based on your routine and how recovered you are."
        }
    }

    private var details: [MethodDetail] {
        switch domain {
        case .ai:
            return [
                MethodDetail(id: "adaptive", title: "Adaptive (Default)", summary: "The all-rounder. Blends your favorites, listening history, and prompt mood for a balanced mix."),
                MethodDetail(id: "sonic_chain", title: "Sonic Chain (AudioMuse + Plex)", summary: "Starts with a few great songs and chains sound-alike tracks one by one for smooth, radio-style flow."),
                MethodDetail(id: "hyperbolic", title: "Deep Dynamics (LRA + Deep Cuts)", summary: "Connects songs you already love to overlooked gems in your library with a similar feel and rich sound."),
                MethodDetail(id: "album_vault", title: "Album Vault (Critics + Lossless)", summary: "Skips greatest-hits compilations to spotlight full album cuts and critic-acclaimed records."),
                MethodDetail(id: "flow_instrumental", title: "Instrumental Flow (Zero Lyrics)", summary: "Favors instrumental and vocal-free tracks with an open, relaxed sound—great for focus or reading."),
                MethodDetail(id: "external_radar", title: "External Radar (LB + Circadian)", summary: "Brings in ListenBrainz picks, artist connections, and what you usually enjoy playing at this hour."),
                MethodDetail(id: "bass_showcase", title: "Bass Showcase (Sub + Punch)", summary: "Builds a headphone-ready low-end showcase across sub-bass extension, mid-bass punch, bass texture, and wide dynamic headroom."),
                MethodDetail(id: "rotate", title: "AI Rotate", summary: "Rotates through AI curation methods from playlist to playlist without repeating back-to-back.")
            ]
        case .daily:
            return [
                MethodDetail(id: "context_archetype", title: "Context Archetype (Default)", summary: "Matches the music to your sleep and recovery, local weather, workouts, and day of the week."),
                MethodDetail(id: "circadian_mirror", title: "Circadian Mirror (My History)", summary: "Mirrors the artists and moods you naturally play around this hour (falls back cleanly if history is thin)."),
                MethodDetail(id: "picks_hybrid", title: "Picks Hybrid (Taste + Biometrics)", summary: "Starts with your top Continuum Pick genre for today and adjusts energy to how recovered you feel."),
                MethodDetail(id: "sonic_drift", title: "Sonic Drift (Seamless Pool)", summary: "Picks a recent favorite song and drifts smoothly into similar-sounding tracks."),
                MethodDetail(id: "bass_showcase", title: "Bass Showcase (Low-End Dynamics)", summary: "Showcases sub-bass rumble, punchy transients, bass articulation, and dynamic headroom tuned to time of day."),
                MethodDetail(id: "rotate", title: "Daily Rotate", summary: "Switches between methods from day to day so your daily mixes stay varied.")
            ]
        case .fit:
            return [
                MethodDetail(id: "auto_routine", title: "Auto Routine (Default)", summary: "Automatically picks the best pacing from your Hevy workout, today's activity, and your recovery score."),
                MethodDetail(id: "plateau", title: "Plateau (Steady Zone)", summary: "Keeps a steady, locked-in tempo from warm-up to the final set—no sudden slowdowns."),
                MethodDetail(id: "interval_wave", title: "Interval Wave (HIIT)", summary: "Alternates high-energy bursts with active-recovery grooves—great for circuits, HIIT, and cardio."),
                MethodDetail(id: "pyramid_ramp", title: "Pyramid Ramp", summary: "Starts easy, builds steadily toward your hardest sets, and eases back down at the end."),
                MethodDetail(id: "deload_flow", title: "Deload Flow (Recovery)", summary: "Keeps energy smooth and easy on the ears for mobility work or recovery days."),
                MethodDetail(id: "fast_relay", title: "Fast Relay (Zero-LLM)", summary: "Builds an instant workout mix straight from your library without waiting on a cloud AI."),
                MethodDetail(id: "rotate", title: "Auto Rotate", summary: "Cycles Plateau, Interval Wave, and Pyramid Ramp across sessions—and switches to Deload Flow if you need rest.")
            ]
        }
    }

    var body: some View {
        Button {
            activeMethodId = CurationMethodPicker.stored(domain)
            showPopover.toggle()
        } label: {
            Image(systemName: "info.circle")
                .font(.cadenceSystem(size: 13))
                .frame(minWidth: 24, minHeight: 24)
                .contentShape(Rectangle())
        }
        .buttonStyle(.plain)
        .foregroundColor(.cadenceSecondaryText)
        .help("Explain what each curation method does and open Help")
        .accessibilityLabel("Explain \(heading)")
        .popover(isPresented: $showPopover, arrowEdge: .trailing) {
            popoverContent
        }
        .sheet(isPresented: $showHelpSheet) {
            if let st = state {
                HelpGuideSheet(state: st, topic: .curationMethods) {
                    showHelpSheet = false
                }
            }
        }
    }

    private var popoverContent: some View {
        VStack(alignment: .leading, spacing: 10) {
            HStack {
                Image(systemName: "slider.horizontal.3")
                    .foregroundColor(.accentColor)
                Text(heading)
                    .font(.cadenceSystem(size: 13, weight: .bold))
                Spacer()
                Button {
                    showPopover = false
                } label: {
                    Image(systemName: "xmark.circle.fill")
                        .foregroundColor(.cadenceSecondaryText)
                }
                .buttonStyle(.plain)
            }

            Text(orthogonalHint)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)

            Divider()

            ScrollView {
                VStack(alignment: .leading, spacing: 8) {
                    ForEach(details) { item in
                        let isActive = item.id == activeMethodId
                        VStack(alignment: .leading, spacing: 2) {
                            HStack(spacing: 6) {
                                Text(item.title)
                                    .font(.cadenceSystem(size: 11.5, weight: .semibold))
                                if isActive {
                                    Text("Active")
                                        .font(.cadenceSystem(size: 9.5, weight: .bold))
                                        .padding(.horizontal, 6)
                                        .padding(.vertical, 1)
                                        .background(Capsule().fill(Color.accentColor.opacity(0.18)))
                                        .foregroundColor(.accentColor)
                                }
                            }
                            Text(item.summary)
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        .padding(6)
                        .frame(maxWidth: .infinity, alignment: .leading)
                        .background(
                            RoundedRectangle(cornerRadius: 6)
                                .fill(isActive ? Color.accentColor.opacity(0.08) : Color.clear)
                        )
                    }
                }
            }
            .frame(maxHeight: 440)

            if state != nil {
                Divider()
                HStack {
                    Spacer()
                    Button {
                        showPopover = false
                        showHelpSheet = true
                    } label: {
                        HStack(spacing: 5) {
                            Image(systemName: "questionmark.circle")
                            Text("Open Full Guide in Help")
                        }
                        .font(.cadenceSystem(size: 11.5, weight: .semibold))
                    }
                    .buttonStyle(.borderedProminent)
                    .controlSize(.small)
                }
            }
        }
        .padding(14)
        .frame(width: 420)
    }
}
