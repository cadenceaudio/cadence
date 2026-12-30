import SwiftUI

/// Step 1 for FirstRunOnboardingSheet: Display Name, Location, Baseline Sleep/Wake, and Session Defaults.
struct FirstRunProfileStepView: View {
    @Binding var athleteName: String
    @Binding var userLocation: String
    @Binding var baselineWakeTime: String
    @Binding var baselineBedtime: String
    @Binding var preferredDuration: Int
    @Binding var selectedCurationMode: CurationMode
    var onAutoDetectLocation: () -> Void

    private var wakeChoices: [(value: String, label: String)] {
        (5...11).flatMap { h in
            [0, 15, 30, 45].map { m in
                let val = String(format: "%02d:%02d", h, m)
                return (val, ClockFormat.display(val))
            }
        }
    }

    private var bedtimeChoices: [(value: String, label: String)] {
        let hours = [20, 21, 22, 23, 0, 1, 2]
        return hours.flatMap { h in
            [0, 15, 30, 45].map { m in
                let val = String(format: "%02d:%02d", h, m)
                return (val, ClockFormat.display(val))
            }
        }
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            VStack(alignment: .leading, spacing: 4) {
                Text("Your Profile & Daily Rhythm")
                    .font(.system(size: 14, weight: .bold))
                Text("Continuum personalizes daily soundtracks, energy curves, and session length for your everyday routine.")
                    .font(.system(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
            }

            VStack(alignment: .leading, spacing: 12) {
                // Athlete Name & Location
                HStack(spacing: 12) {
                    VStack(alignment: .leading, spacing: 4) {
                        Text("Display Name:")
                            .font(.system(size: 11, weight: .medium))
                            .foregroundColor(.cadenceSecondaryText)
                        TextField("e.g. Alex", text: $athleteName)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                    }

                    VStack(alignment: .leading, spacing: 4) {
                        HStack {
                            Text("Location (City / ZIP):")
                                .font(.system(size: 11, weight: .medium))
                                .foregroundColor(.cadenceSecondaryText)
                            Spacer()
                            Button("Auto-Detect") {
                                onAutoDetectLocation()
                            }
                            .buttonStyle(.borderless)
                            .font(.system(size: 10, weight: .semibold))
                        }
                        TextField("e.g. New York, NY", text: $userLocation)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                    }
                }

                Divider().opacity(0.4)

                // Baseline Sleep & Wake
                VStack(alignment: .leading, spacing: 4) {
                    Text("Diurnal Schedule Baselines")
                        .font(.system(size: 11, weight: .semibold))
                    Text("Anchors your morning, afternoon, and evening soundtrack phases when no wearable data is logged today.")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                }

                HStack(spacing: 16) {
                    HStack(spacing: 6) {
                        Image(systemName: "sunrise.fill")
                            .foregroundColor(.orange)
                            .font(.caption)
                        Text("Regular Wake:")
                            .font(.system(size: 11, weight: .medium))
                            .foregroundColor(.cadenceSecondaryText)
                        Picker("", selection: $baselineWakeTime) {
                            ForEach(wakeChoices, id: \.value) { opt in
                                Text(opt.label).tag(opt.value)
                            }
                        }
                        .labelsHidden()
                        .pickerStyle(.menu)
                        .frame(width: 105)
                    }

                    HStack(spacing: 6) {
                        Image(systemName: "moon.stars.fill")
                            .foregroundColor(.indigo)
                            .font(.caption)
                        Text("Regular Bedtime:")
                            .font(.system(size: 11, weight: .medium))
                            .foregroundColor(.cadenceSecondaryText)
                        Picker("", selection: $baselineBedtime) {
                            ForEach(bedtimeChoices, id: \.value) { opt in
                                Text(opt.label).tag(opt.value)
                            }
                        }
                        .labelsHidden()
                        .pickerStyle(.menu)
                        .frame(width: 105)
                    }
                }

                Divider().opacity(0.4)

                // Duration & Strategy
                Text("Default Session Duration:")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)
                Picker("", selection: $preferredDuration) {
                    Text("30 minutes").tag(30)
                    Text("45 minutes (Standard)").tag(45)
                    Text("60 minutes (Extended)").tag(60)
                    Text("90 minutes (Endurance)").tag(90)
                }
                .pickerStyle(.segmented)

                Text("Curation Strategy:")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)
                Picker("", selection: $selectedCurationMode) {
                    ForEach(CurationMode.allCases) { mode in
                        Text(mode.displayName).tag(mode)
                    }
                }
                .pickerStyle(.segmented)
            }
        }
    }
}
