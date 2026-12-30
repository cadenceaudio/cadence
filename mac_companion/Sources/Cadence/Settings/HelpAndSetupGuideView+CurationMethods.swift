import SwiftUI

extension HelpAndSetupGuideView {
    // MARK: - Curation Methods & Strategies Guide
    var curationMethodsCard: some View {
        SettingsBubbleCard(
            title: "Curation Methods & Strategies",
            subtitle: "Choose how AI DJ, Flow, and Fit mine signals and shape playlist flow.",
            icon: "slider.horizontal.below.square.and.square.filled",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(alignment: .leading, spacing: 12) {
                VStack(alignment: .leading, spacing: 4) {
                    Text("Method vs. Familiarity vs. Cohesion")
                        .font(.cadenceSystem(size: 11.5, weight: .bold))
                    Text("Think of Curation Method as the recipe for your playlist—it chooses what kind of songs to look for and how the energy moves. Familiarity (Balanced / Crowd Pleasers / Deep Cuts) still controls how well-known the songs are, and Cohesion controls how closely neighboring songs match.")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(10)
                .background(RoundedRectangle(cornerRadius: 8).fill(state.currentTheme.actionTint.opacity(0.10)))

                helpStepRow(
                    number: "AI",
                    title: "AI DJ Curation Methods",
                    detail: "• Adaptive (Default): The all-rounder—blends your favorites, listening history, and prompt mood.\n• Sonic Chain: Starts with a few great songs and chains sound-alike tracks one by one for radio-style flow.\n• Deep Dynamics: Connects favorites to overlooked gems in your library that share a similar feel and rich sound.\n• Album Vault: Skips greatest-hits compilations to spotlight full album cuts and critic-acclaimed records.\n• Instrumental Flow: Favors vocal-free, relaxed tracks—ideal for deep focus, reading, or studying.\n• External Radar: Brings in ListenBrainz picks, artist connections, and what you usually play at this hour.\n• Bass Showcase: Spotlights sub-bass extension, mid-bass punch, bass texture, and wide dynamic headroom.\n• DJ Beatmatch: Instant offline BPM corridor and Camelot harmonic flow without cloud AI latency.\n• AI Rotate: Automatically cycles through AI curation methods from mix to mix without repeating back-to-back."
                )

                helpStepRow(
                    number: "DC",
                    title: "Flow Methods",
                    detail: "• Context Archetype (Default): Matches music to your sleep and recovery, local weather, workouts, and weekday.\n• Circadian Mirror: Mirrors the artists and moods you naturally play around this hour (falls back cleanly if history is thin).\n• Picks Hybrid: Starts with your top Continuum Pick genre for today and adjusts energy to how recovered you feel.\n• Sonic Drift: Starts from a recent favorite song and drifts smoothly into similar-sounding tracks.\n• Bass Showcase: Curates a low-end headphone showcase across sub-bass, punch, bass texture, and warm grooves.\n• Daily Rotate: Automatically switches between methods day by day so daily mixes never feel repetitive."
                )

                helpStepRow(
                    number: "CF",
                    title: "Fit Workout Methods",
                    detail: "• Auto Routine (Default): Automatically picks the best pacing from your Hevy routine, today's activity, and your recovery score.\n• Plateau: Keeps a steady, locked-in tempo from warm-up through the final set.\n• Interval Wave: Alternates intense bursts with active-recovery grooves—great for circuits, HIIT, and cardio.\n• Pyramid Ramp: Starts easy, builds steadily toward your hardest sets, and eases back down at the end.\n• Deload Flow: Keeps energy smooth and easy on the ears for mobility work or recovery days.\n• Fast Relay: Builds an instant workout mix straight from your library without waiting on cloud AI.\n• DJ Beatmatch: Instant offline BPM corridor and Camelot harmonic flow without cloud AI latency.\n• Auto Rotate: Cycles Plateau, Interval Wave, and Pyramid Ramp across sessions (switches to Deload Flow if you need rest)."
                )

                helpStepRow(
                    number: "PM",
                    title: "Personal Mixes (Inside Picks)",
                    detail: "• Rediscover: Loved or frequent tracks you haven't played in months, automatically relaxing the age window if your library is newer.\n• Daily Mix: An anchor artist plus two closest neighbors, rotating weekly across your top 20 artists.\n• On Repeat: Your true 30-day play velocity instead of lifetime play counts.\n• Fresh Arrivals: Recent library additions or new releases, sorting unheard tracks first.\n• All Personal Mixes update in place on Plex, Navidrome, and Jellyfin, with optional per-mix auto-publish."
                )
            }
        }
    }
}
