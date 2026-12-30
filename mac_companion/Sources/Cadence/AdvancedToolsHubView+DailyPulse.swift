import SwiftUI

// Section 2: Daily Pulse & Guardrails (moved out of AdvancedToolsWindowController.swift).
extension AdvancedToolsHubView {
    // MARK: - Section 2: Daily Pulse & Guardrails

    var dailyPulseAndGuardrailsSectionView: some View {
        ScrollView {
            VStack(spacing: 16) {
                SettingsBubbleCard(
                    title: "Flow Auto-Soundtrack & Circadian Schedule",
                    subtitle: "Curates an evergreen [Cadence] soundtrack that evolves throughout the day with sleep & offline catch-up.",
                    icon: "sun.haze.fill",
                    accentColor: .orange,
                    actions: { HelpSheetButton(state: state, topic: .dailyPulse) }
                ) {
                    VStack(alignment: .leading, spacing: 12) {
                        Toggle(isOn: $enableDailyPulse) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Enable Automated Flow Curation & Push")
                                    .font(.subheadline)
                                    .fontWeight(.semibold)
                                Text("If your Mac is asleep or offline at the scheduled time, Continuum automatically catches up and pushes as soon as your Mac wakes or reconnects.")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                        }

                        Divider().opacity(0.5)

                        Toggle(isOn: $enableLivingPulse) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Enable All-Day Circadian Evolution (Morning ➔ Afternoon ➔ Evening)")
                                    .font(.subheadline)
                                    .fontWeight(.semibold)
                                Text("When enabled, automatically evolves [Continuum] 3x/day matching your diurnal flow. When disabled, curates once daily at your morning scheduled time.")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                        }
                        .disabled(!enableDailyPulse)

                        if enableLivingPulse {
                            HStack(spacing: 16) {
                                VStack(alignment: .leading, spacing: 4) {
                                    HStack(spacing: 4) {
                                        Image(systemName: "sunrise.fill")
                                            .foregroundColor(.orange)
                                            .font(.caption)
                                        Text("Morning:")
                                            .font(.caption)
                                            .fontWeight(.medium)
                                    }
                                    Picker("", selection: $dailyPulseTime) {
                                        ForEach(dailyPulseScheduleChoices, id: \.value) { opt in
                                            Text(opt.label).tag(opt.value)
                                        }
                                    }
                                    .labelsHidden()
                                    .pickerStyle(.menu)
                                    .frame(width: 110)
                                }

                                VStack(alignment: .leading, spacing: 4) {
                                    HStack(spacing: 4) {
                                        Image(systemName: "sun.max.fill")
                                            .foregroundColor(.yellow)
                                            .font(.caption)
                                        Text("Afternoon:")
                                            .font(.caption)
                                            .fontWeight(.medium)
                                    }
                                    Picker("", selection: phaseTimeBinding($pulseAfternoonTime, enabled: $pulseAfternoonEnabled)) {
                                        Text("Disabled").tag(Self.phaseDisabledTag)
                                        Divider()
                                        ForEach(dailyPulseScheduleChoices, id: \.value) { opt in
                                            Text(opt.label).tag(opt.value)
                                        }
                                    }
                                    .labelsHidden()
                                    .pickerStyle(.menu)
                                    .frame(width: 110)
                                }

                                VStack(alignment: .leading, spacing: 4) {
                                    HStack(spacing: 4) {
                                        Image(systemName: "moon.stars.fill")
                                            .foregroundColor(.indigo)
                                            .font(.caption)
                                        Text("Evening:")
                                            .font(.caption)
                                            .fontWeight(.medium)
                                    }
                                    Picker("", selection: phaseTimeBinding($pulseEveningTime, enabled: $pulseEveningEnabled)) {
                                        Text("Disabled").tag(Self.phaseDisabledTag)
                                        Divider()
                                        ForEach(dailyPulseScheduleChoices, id: \.value) { opt in
                                            Text(opt.label).tag(opt.value)
                                        }
                                    }
                                    .labelsHidden()
                                    .pickerStyle(.menu)
                                    .frame(width: 110)
                                }

                                Spacer()
                            }
                            .padding(.leading, 8)
                            .disabled(!enableDailyPulse)
                        } else {
                            HStack(spacing: 20) {
                                HStack {
                                    Text("Scheduled Time:")
                                        .frame(width: 140, alignment: .leading)
                                    Picker("", selection: $dailyPulseTime) {
                                        ForEach(dailyPulseScheduleChoices, id: \.value) { opt in
                                            Text(opt.label).tag(opt.value)
                                        }
                                    }
                                    .labelsHidden()
                                    .pickerStyle(.menu)
                                    .frame(width: 130, alignment: .leading)
                                    .disabled(!enableDailyPulse)
                                }
                                Text("Curates once daily when Mac wakes or at scheduled morning hour.")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                        }

                        Divider().opacity(0.5)

                        DailyCadenceScheduleSettingsView(
                            state: state,
                            dailyPulseDuration: $dailyPulseDuration,
                            dailyPulseModel: $dailyPulseModel,
                            dailyPulseCurationMode: $dailyPulseCurationMode,
                            cadenceLifecycleModel: $cadenceLifecycleModel,
                            dailyPulseWindow: $dailyPulseWindow,
                            showCleanDailyConfirm: $showCleanDailyConfirm,
                            isCleaningDailyPlaylists: isCleaningDailyPlaylists,
                            cleanDailyPlaylistsMessage: cleanDailyPlaylistsMessage,
                            onCleanDailyPlaylists: { keepCurrent in
                                cleanLegacyDailyPlaylists(keepCurrent: keepCurrent)
                            }
                        )

                        Toggle(isOn: $enablePlaybackGuard) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Active Playback Guard (Plex & Plexamp)")
                                    .font(.subheadline)
                                    .fontWeight(.medium)
                                Text("Defers in-place playlist mutation if tracks from [Continuum] are actively playing on your Plex server.")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                        }

                        Divider().opacity(0.5)

                        Toggle(isOn: $enableDailyPulseBiometrics) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Modulate Flow with Living Biometrics (HRV, Sleep & Oura)")
                                    .font(.subheadline)
                                    .fontWeight(.medium)
                                Text("When enabled, Flow harmonizes acoustic density, tempo, and restfulness with today's recovery state. When disabled, curates purely from weekday vibes and local weather.")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                        }
                        .disabled(!state.equilibriumAvailable)

                        Toggle(isOn: $enableStressAwareCuration) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Stress-Aware Curation (Oura)")
                                    .font(.subheadline)
                                    .fontWeight(.medium)
                                Text("After a stressful day, softens the next Flow toward calming textures, but only when sleep was not already restorative. Needs Oura stress data.")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .disabled(!enableDailyPulseBiometrics || !state.equilibriumAvailable)
                    }
                }

                SettingsBubbleCard(
                    title: "Environmental Weather & Season Context",
                    subtitle: "Zero-token Open-Meteo weather intelligence harmonizes daily mixes with local temperature and conditions.",
                    icon: "cloud.sun.fill",
                    accentColor: .cyan
                ) {
                    VStack(alignment: .leading, spacing: 10) {
                        HStack {
                            Text("Location (City / ZIP):")
                                .frame(width: 140, alignment: .leading)
                            TextField("e.g. New York, NY or London (leave empty for IP auto-detect)", text: $userLocation)
                                .textFieldStyle(NeutralRoundedTextFieldStyle())

                            Button("Auto-Detect (IP)") {
                                autoDetectLocation()
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                        }

                        if !state.weatherSummary.isEmpty {
                            HStack(spacing: 6) {
                                Image(systemName: "cloud.sun.fill")
                                    .foregroundColor(.cyan)
                                Text("Current Weather: \(state.weatherSummary)")
                                    .font(.caption)
                                    .foregroundColor(.cadenceSecondaryText)
                            }
                        }
                    }
                }

                SettingsBubbleCard(
                    title: "Artist Diversity & Repetition Guardrails",
                    subtitle: "Control how frequently artists can repeat across sessions and adjust limits for long marathons.",
                    icon: "slider.horizontal.2.square",
                    accentColor: .indigo
                ) {
                    VStack(alignment: .leading, spacing: 12) {
                        HStack(spacing: 20) {
                            HStack {
                                Text("Artist Cap Policy:")
                                    .frame(width: 140, alignment: .leading)
                                Picker("", selection: $artistCapPolicy) {
                                    Text("Dynamic by Duration (Recommended)").tag("dynamic")
                                    Text("Strict (Max 1 per Artist)").tag("strict")
                                    Text("Relaxed (Up to 3 per Artist)").tag("relaxed")
                                    Text("Unrestricted (No Cap)").tag("unrestricted")
                                }
                                .labelsHidden()
                                .pickerStyle(.menu)
                                .frame(width: 250, alignment: .leading)
                            }
                            Text(artistPolicyExplanation)
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                        }

                        Divider().opacity(0.5)

                        ArtistCooldownView(
                            state: state,
                            enableCooldownHistory: $enableCooldownHistory,
                            artistCooldownDays: $artistCooldownDays,
                            cooldownBypassArtistsStr: $cooldownBypassArtistsStr
                        )

                        Divider().opacity(0.5)

                        HStack(spacing: 20) {
                            HStack {
                                Text("Minimum Track Spacing:")
                                    .frame(width: 140, alignment: .leading)
                                Picker("", selection: $minArtistSeparationTracks) {
                                    Text("3 tracks apart").tag(3)
                                    Text("5 tracks apart (Recommended)").tag(5)
                                    Text("8 tracks apart").tag(8)
                                    Text("10 tracks apart").tag(10)
                                }
                                .labelsHidden()
                                .pickerStyle(.menu)
                                .frame(width: 210, alignment: .leading)
                            }
                            Text("Guarantees repeat artists are spaced out across the session (never back-to-back).")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                        }
                    }
                }

                SettingsBubbleCard(
                    title: "Global Genre Exclusions & Roster Cap",
                    subtitle: "Strictly filter unwanted genres out of both the SQLite candidate pool and AI prompt instructions.",
                    icon: "nosign",
                    accentColor: .red
                ) {
                    VStack(alignment: .leading, spacing: 10) {
                        HStack(spacing: 6) {
                            genrePill("Country")
                            genrePill("Rap")
                            genrePill("Metal")
                            genrePill("Holiday")
                            genrePill("Classical")
                            genrePill("Instrumental")
                        }

                        HStack {
                            Text("Custom Exclusions:")
                                .frame(width: 140, alignment: .leading)
                            TextField("comma-separated e.g. indie, punk, gospel", text: $excludedGenresStr)
                                .textFieldStyle(NeutralRoundedTextFieldStyle())
                        }

                        Toggle(isOn: $excludeInstrumentalVersions) {
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Exclude (Instrumental) Versions")
                                    .font(.subheadline)
                                    .fontWeight(.semibold)
                                Text("Filters out karaoke and bonus-disc '(Instrumental)' title variants while keeping genuine instrumental tracks unless you also exclude the Instrumental genre.")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }

                        Divider().opacity(0.5)

                        HStack {
                            Text("Server Playlist Limit:")
                                .frame(width: 140, alignment: .leading)
                            Stepper(
                                value: Binding(
                                    get: { max(1, min(200, Int(maxPlaylists) ?? 8)) },
                                    set: {
                                        let clamped = max(1, min(200, $0))
                                        maxPlaylists = String(clamped)
                                        StorageManager.shared.setEnvValue(key: "MAX_AI_PLAYLISTS", value: String(clamped))
                                    }
                                ),
                                in: 1...200
                            ) {
                                Text(maxPlaylists).monospacedDigit()
                            }
                            .fixedSize()
                            Text("Managed playlists kept on Plex; oldest is replaced when exceeded. Continuous is exempt.")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                        }
                    }
                }
            }
            .padding(20)
        }
    }
}
