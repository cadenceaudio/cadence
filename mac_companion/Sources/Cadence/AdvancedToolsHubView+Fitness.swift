import SwiftUI

// Section 3: Fitness & Biometrics (moved out of AdvancedToolsWindowController.swift).
extension AdvancedToolsHubView {
    // MARK: - Section 3: Fitness & Biometrics

    var fitnessAndBiometricsSectionView: some View {
        ScrollView(.vertical) {
            VStack(spacing: 16) {
                AthleteProfileCard(state: state, userLocation: $userLocation)
                fitnessSavedFeedback
                fitnessProvidersCard
                fitnessSecondaryCard
                fitnessTertiaryCard
            }
            .padding(20)
            .frame(maxWidth: .infinity)
        }
        .frame(minWidth: 0, maxWidth: .infinity)
    }

    @ViewBuilder
    var fitnessDraftSafetyBar: some View {
        // Provider Draft Safety Bar (Never wipes uncommitted inputs on toggle)
        if hasUncommittedProviderChanges {
            UnsavedChangesBanner(
                state: state,
                title: "Unsaved Provider Changes",
                message: "Toggling providers alters draft state only. Click 'Save Provider Settings' to commit, or 'Revert Changes' to cancel.",
                saveTitle: "Save Provider Settings",
                revertHelp: "Discard unsaved provider edits",
                saveHelp: "Save provider changes",
                onRevert: {
                    draftEnabledProviders = initialProviderState
                    draftProviderInputs = initialProviderInputs
                },
                onSave: { commitProviderChanges() }
            )
        }
    }

    @ViewBuilder
    var fitnessSavedFeedback: some View {
        if providerSavedFeedback {
            HStack(spacing: 6) {
                Image(systemName: "checkmark.circle.fill")
                    .foregroundColor(.green)
                Text("Provider settings committed successfully!")
                    .font(.cadenceSystem(size: 11, weight: .semibold))
                    .foregroundColor(.green)
                Spacer()
            }
            .padding(8)
            .background(Color.green.opacity(0.12))
            .cornerRadius(6)
        }
    }

    @ViewBuilder
    var fitnessSecondaryCard: some View {
        SettingsBubbleCard(
            title: "Fit — Routine Curation & Sonic Transitions",
            subtitle: "Configure autonomous duration scaling and acoustic bridge smoothing for workouts.",
            icon: "flame.fill",
            accentColor: .orange
        ) {
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 12) {
                // Sonic Bridges
                GridRow {
                    Text("Sonic Bridges:")
                        .lineLimit(1)
                        .frame(width: 140, alignment: .leading)
                    VStack(alignment: .leading, spacing: 4) {
                        Picker("", selection: Binding(
                            get: { state.cadenceFitBridgeMode },
                            set: { state.setCadenceFitBridgeMode($0) }
                        )) {
                            Text("Off").tag("off")
                            Text("Subtle (Max 2)").tag("subtle")
                            Text("Balanced (Max 3)").tag("balanced")
                            Text("Expressive (Max 6)").tag("expressive")
                            Text("Flow Reorder + Bridge").tag("acoustic_flow")
                        }
                        .labelsHidden()
                        .pickerStyle(.menu)
                        .frame(width: 250, alignment: .leading)
                        Text("Acoustic harmonic transitions tailored for training momentum. Defaults to Subtle (Max 2) to maintain high drive.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .gridColumnAlignment(.leading)
                }

                // Bridge Method
                GridRow {
                    Text("Bridge Method:")
                        .lineLimit(1)
                        .frame(width: 140, alignment: .leading)
                    VStack(alignment: .leading, spacing: 4) {
                        SonicBridgeMethodPicker(key: "CADENCE_FIT_BRIDGE_METHOD", width: 250)
                        Text(SonicBridgeMethodPicker.explanation)
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .gridColumnAlignment(.leading)
                }

                // Cohesion
                GridRow {
                    Text("Cohesion:")
                        .lineLimit(1)
                        .frame(width: 140, alignment: .leading)
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(spacing: 12) {
                            CohesionPicker(width: 250)
                            SonicMapToggle()
                        }
                        Text(CohesionPicker.explanation + "\n\n" + SonicMapToggle.explanation)
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .gridColumnAlignment(.leading)
                }

                // Fit Method
                GridRow {
                    Text("Fit Method:")
                        .lineLimit(1)
                        .frame(width: 140, alignment: .leading)
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(spacing: 6) {
                            CurationMethodPicker(domain: .fit, width: 250)
                            CurationMethodInfoButton(domain: .fit, state: state)
                        }
                        Text(CurationMethodPicker.Domain.fit.explanation)
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .gridColumnAlignment(.leading)
                }

                // Push Target
                GridRow {
                    Text("Push Target:")
                        .lineLimit(1)
                        .frame(width: 140, alignment: .leading)
                    VStack(alignment: .leading, spacing: 4) {
                        CadenceFitTargetPicker(state: state, width: 250)
                        Text(CadenceFitTargetPicker.explanation)
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .gridColumnAlignment(.leading)
                }

                // Tempo & Key Alignment
                GridRow {
                    Text("Tempo & Key:")
                        .lineLimit(1)
                        .frame(width: 140, alignment: .leading)
                    VStack(alignment: .leading, spacing: 4) {
                        HStack(spacing: 8) {
                            TempoAlignmentPicker(width: 155)
                            BpmTargetPresetPicker(width: 205)
                        }
                        Text(TempoAlignmentPicker.explanation)
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .gridColumnAlignment(.leading)
                }

                // Time Padding
                GridRow {
                    Text("Time Padding:")
                        .lineLimit(1)
                        .frame(width: 140, alignment: .leading)
                    VStack(alignment: .leading, spacing: 4) {
                        HevyPaddingPicker(state: state, showsLabel: false)
                        Text("Workout buffer added to planned lifting time to cover warm-up and breathing cooldown.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .multilineTextAlignment(.leading)
                            .fixedSize(horizontal: false, vertical: true)
                            .frame(maxWidth: .infinity, alignment: .leading)
                    }
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .gridColumnAlignment(.leading)
                }
            }
            .frame(maxWidth: .infinity, alignment: .leading)
        }
    }

    @ViewBuilder
    var fitnessTertiaryCard: some View {
        SettingsBubbleCard(
            title: "Apple Health & Equilibrium Biometric Readiness",
            subtitle: "Automatically adapts workout and Flow intensity to your living HRV, Resting Heart Rate, and Oura Ring scores.",
            icon: "waveform.path.ecg",
            accentColor: .green,
            actions: { HelpSheetButton(state: state, topic: .biometrics) }
        ) {
            VStack(alignment: .leading, spacing: 12) {
                Toggle(isOn: $state.syncEquilibrium) {
                    VStack(alignment: .leading, spacing: 2) {
                        Text("Equilibrium Autonomic Readiness Sync")
                            .font(.subheadline)
                            .fontWeight(.medium)
                        Text("Tunes tempo and sonic abrasion to today's recovery tier (HIGH, NORMAL, or RECOVERY).")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                    }
                }

                if state.equilibriumAvailable {
                    Divider().opacity(0.4)

                    // Health Data Provenance & Source Details Well
                    VStack(alignment: .leading, spacing: 8) {
                        HStack(spacing: 8) {
                            HStack(spacing: 4) {
                                Circle()
                                    .fill(state.equilibriumSourceAgeHours < 24 ? Color.green : Color.orange)
                                    .frame(width: 6.5, height: 6.5)
                                Text(state.equilibriumSourceTier.isEmpty ? "Local Storage" : state.equilibriumSourceTier)
                                    .font(.cadenceSystem(size: 10, weight: .bold))
                            }
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2.5)
                            .background(Color.green.opacity(0.12))
                            .foregroundColor(.green)
                            .cornerRadius(5)

                            if !state.equilibriumContributors.isEmpty {
                                HStack(spacing: 4) {
                                    ForEach(state.equilibriumContributors, id: \.self) { c in
                                        Text(c)
                                            .font(.cadenceSystem(size: 9.5, weight: .medium))
                                            .padding(.horizontal, 5)
                                            .padding(.vertical, 2)
                                            .background(Color.secondary.opacity(0.12))
                                            .cornerRadius(4)
                                    }
                                }
                            }

                            Spacer()

                            if state.equilibriumSourceAgeHours > 0 {
                                Text(state.equilibriumSourceAgeHours < 1
                                     ? "Updated recently"
                                     : (state.equilibriumSourceAgeHours < 24
                                        ? "Updated \(Int(state.equilibriumSourceAgeHours))h ago"
                                        : "Cached (\(Int(state.equilibriumSourceAgeHours / 24))d old)"))
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                            }

                            if !state.equilibriumSourcePath.isEmpty {
                                Button(action: {
                                    let url = URL(fileURLWithPath: state.equilibriumSourcePath)
                                    NSWorkspace.shared.activateFileViewerSelecting([url])
                                }) {
                                    Label("Reveal in Finder", systemImage: "folder")
                                        .font(.caption2)
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.mini)
                            }
                        }

                        if !state.equilibriumSourcePath.isEmpty {
                            Text(state.equilibriumSourcePath)
                                .font(.cadenceSystem(size: 9.5, design: .monospaced))
                                .foregroundColor(.cadenceSecondaryText)
                                .lineLimit(1)
                                .truncationMode(.middle)
                        }

                        // Metrics Readout Pill Grid
                        HStack(spacing: 8) {
                            HStack(spacing: 3) {
                                Image(systemName: "heart.fill")
                                    .font(.cadenceSystem(size: 8))
                                    .foregroundColor(.red)
                                Text(state.equilibriumSummary.isEmpty ? "Vitals Active" : state.equilibriumSummary)
                                    .font(.cadenceSystem(size: 10.5, weight: .semibold))
                            }
                            .padding(.horizontal, 8)
                            .padding(.vertical, 4)
                            .background(RoundedRectangle(cornerRadius: 6).fill(Color.primary.opacity(0.06)))

                            if let oSleep = state.ouraSleepScore {
                                HStack(spacing: 3) {
                                    Image(systemName: "bed.double.fill")
                                        .font(.cadenceSystem(size: 8))
                                        .foregroundColor(.indigo)
                                    let durStr = state.ouraTotalSleepHours.map { String(format: " • %.1fh", $0) } ?? ""
                                    Text("Sleep \(oSleep)\(durStr)")
                                        .font(.cadenceSystem(size: 10.5, weight: .semibold))
                                }
                                .padding(.horizontal, 8)
                                .padding(.vertical, 4)
                                .background(RoundedRectangle(cornerRadius: 6).fill(Color.indigo.opacity(0.12)))
                                .foregroundColor(.indigo)
                            }

                            if let oTemp = state.ouraTempDeviationC, abs(oTemp) >= 0.1 {
                                HStack(spacing: 2) {
                                    Image(systemName: "thermometer.medium")
                                        .font(.cadenceSystem(size: 8))
                                    Text(String(format: "%+.1f°C", oTemp))
                                        .font(.cadenceSystem(size: 10, weight: .semibold))
                                }
                                .padding(.horizontal, 6)
                                .padding(.vertical, 4)
                                .background(RoundedRectangle(cornerRadius: 6).fill(oTemp > 0.3 ? Color.orange.opacity(0.15) : Color.blue.opacity(0.12)))
                                .foregroundColor(oTemp > 0.3 ? .orange : .blue)
                            }
                        }
                    }
                    .padding(10)
                    .background(RoundedRectangle(cornerRadius: 8).fill(Color.cadenceInsetWell(darkAlpha: 0.15)))
                } else {
                    HStack(spacing: 6) {
                        Circle().fill(Color.secondary).frame(width: 7, height: 7)
                        Text("Equilibrium data folder not detected on this Mac. Continuum is running 100% standalone with standard weather and tempo heuristics.")
                            .font(.caption)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
    }
}
