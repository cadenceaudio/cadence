import SwiftUI
import AppKit

/// Settings card for athlete name, location, and circadian sleep/wake baselines.
/// Placed at the top of Fitness & Biometrics in Smart Setup.
public struct AthleteProfileCard: View {
    @ObservedObject var state: AppStateManager
    @Binding var userLocation: String

    @State private var athleteName: String = ""
    @State private var baselineWakeTime: String = "07:00"
    @State private var baselineBedtime: String = "23:00"
    @State private var baselineWorkoutTime: String = "flexible"
    @State private var baselineEnergyVibe: String = "balanced"
    @State private var isSavedFeedback: Bool = false
    @State private var isAutoDetecting: Bool = false
    @State private var locationFeedback: String? = nil
    @State private var locationPermissionDenied: Bool = false

    public init(state: AppStateManager, userLocation: Binding<String>) {
        self.state = state
        self._userLocation = userLocation
    }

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

    public var body: some View {
        SettingsBubbleCard(
            title: "Athlete Profile & Diurnal Baselines",
            subtitle: "Personal baseline anchors for circadian rhythm, weather location, and playlist personalization.",
            icon: "person.crop.circle.fill",
            accentColor: .indigo
        ) {
            VStack(alignment: .leading, spacing: 14) {
                profileFormGrid
                Divider().opacity(0.4)
                footerActions
            }
            .onAppear { loadProfileSettings() }
        }
    }

    // MARK: - Grid Rows

    private var profileFormGrid: some View {
        Grid(alignment: .leading, horizontalSpacing: 16, verticalSpacing: 12) {
            nameGridRow
            locationGridRow
            sleepWakeGridRow
            workoutWindowGridRow
            energyVibeGridRow
        }
    }

    private var nameGridRow: some View {
        GridRow {
            Text("Athlete Name:")
                .font(.system(size: 11.5, weight: .semibold))
                .lineLimit(1)
                .frame(width: 155, alignment: .leading)
            VStack(alignment: .leading, spacing: 2) {
                TextField("e.g. Chris", text: $athleteName)
                    .textFieldStyle(NeutralRoundedTextFieldStyle())
                    .frame(maxWidth: 240)
                Text("Personalizes Flow greetings, playlist descriptions, and curation notes.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var locationGridRow: some View {
        let isTravel = (state.weatherDetails?["device_location_active"] as? Bool) == true
        let travelCity = (state.weatherDetails?["city"] as? String) ?? ""
        return GridRow {
            Text("Home Location:")
                .font(.system(size: 11.5, weight: .semibold))
                .lineLimit(1)
                .frame(width: 155, alignment: .leading)
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 8) {
                    TextField("e.g. New York, NY or London", text: $userLocation)
                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                        .frame(maxWidth: 240)
                    Button(action: autoDetectLocation) {
                        HStack(spacing: 4) {
                            if isAutoDetecting {
                                ProgressView().controlSize(.small)
                            } else {
                                Image(systemName: "location.fill")
                            }
                            Text("Use My Location")
                        }
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                    .disabled(isAutoDetecting)
                    if isTravel {
                        Button("Reset to Home", action: resetTravelLocation)
                            .buttonStyle(.bordered)
                            .controlSize(.small)
                            .disabled(isAutoDetecting)
                    }
                }
                if isTravel && !travelCity.isEmpty {
                    Text("Travel override active: \(travelCity) (expires in 24h)")
                        .font(.caption2)
                        .foregroundColor(.orange)
                }
                if let msg = locationFeedback {
                    HStack(spacing: 6) {
                        Text(msg)
                            .font(.caption2)
                            .foregroundColor(locationPermissionDenied ? .orange : .cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                        if locationPermissionDenied {
                            Button("Open Location Settings") {
                                LocationService.openLocationPrivacySettings()
                            }
                            .buttonStyle(.link)
                            .font(.caption2)
                        }
                    }
                }
                Text("Home fallback for Open-Meteo weather. 'Use My Location' sets a 24-hour travel override from this Mac.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var sleepWakeGridRow: some View {
        GridRow {
            Text("Diurnal Baselines:")
                .font(.system(size: 11.5, weight: .semibold))
                .lineLimit(1)
                .frame(width: 155, alignment: .leading)
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 16) {
                    HStack(spacing: 6) {
                        Image(systemName: "sunrise.fill")
                            .foregroundColor(.orange)
                            .font(.caption)
                        Text("Regular Wake:")
                            .font(.system(size: 11))
                            .foregroundColor(.cadenceSecondaryText)
                        Picker("", selection: $baselineWakeTime) {
                            ForEach(wakeChoices, id: \.value) { opt in
                                Text(opt.label).tag(opt.value)
                            }
                        }
                        .labelsHidden()
                        .pickerStyle(.menu)
                        .frame(width: 110)
                    }

                    HStack(spacing: 6) {
                        Image(systemName: "moon.stars.fill")
                            .foregroundColor(.indigo)
                            .font(.caption)
                        Text("Regular Bedtime:")
                            .font(.system(size: 11))
                            .foregroundColor(.cadenceSecondaryText)
                        Picker("", selection: $baselineBedtime) {
                            ForEach(bedtimeChoices, id: \.value) { opt in
                                Text(opt.label).tag(opt.value)
                            }
                        }
                        .labelsHidden()
                        .pickerStyle(.menu)
                        .frame(width: 110)
                    }
                }
                Text("Fallback anchors when wearable wake/sleep telemetry is unrecorded today.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var workoutWindowGridRow: some View {
        GridRow {
            Text("Workout Window:")
                .font(.system(size: 11.5, weight: .semibold))
                .lineLimit(1)
                .frame(width: 155, alignment: .leading)
            VStack(alignment: .leading, spacing: 2) {
                Picker("", selection: $baselineWorkoutTime) {
                    Text("Flexible / Unscheduled").tag("flexible")
                    Text("Morning (7:00 – 9:00 AM)").tag("morning")
                    Text("Midday (12:00 – 2:00 PM)").tag("midday")
                    Text("Evening (5:00 – 7:00 PM)").tag("evening")
                    Text("Night (8:00 PM+)").tag("night")
                }
                .labelsHidden()
                .pickerStyle(.menu)
                .frame(width: 220, alignment: .leading)
                Text("Anticipates workout momentum when no live Hevy/routine session is logged.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var energyVibeGridRow: some View {
        GridRow {
            Text("Baseline Energy Vibe:")
                .font(.system(size: 11.5, weight: .semibold))
                .lineLimit(1)
                .frame(width: 155, alignment: .leading)
            VStack(alignment: .leading, spacing: 2) {
                Picker("", selection: $baselineEnergyVibe) {
                    Text("Balanced (Dynamic diurnal flow)").tag("balanced")
                    Text("Relaxed / Chill (Lower tempo focus)").tag("relaxed")
                    Text("High Drive (Upbeat baseline tempo)").tag("high_drive")
                }
                .labelsHidden()
                .pickerStyle(.menu)
                .frame(width: 240, alignment: .leading)
                Text("Default acoustic energy curve on normal recovery days.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    // MARK: - Footer Actions

    private var footerActions: some View {
        HStack {
            if isSavedFeedback {
                HStack(spacing: 4) {
                    Image(systemName: "checkmark.circle.fill")
                        .foregroundColor(.green)
                    Text("Profile & Baselines Saved!")
                        .font(.system(size: 11, weight: .semibold))
                        .foregroundColor(.green)
                }
            }
            Spacer()
            Button(action: saveProfileSettings) {
                HStack(spacing: 4) {
                    Image(systemName: "checkmark")
                    Text("Save Profile & Baselines")
                }
                .font(.system(size: 11, weight: .semibold))
            }
            .buttonStyle(.borderedProminent)
            .tint(state.currentTheme.actionTint)
            .controlSize(.small)
        }
    }

    // MARK: - Persistence & Actions

    private func loadProfileSettings() {
        let storage = StorageManager.shared
        let savedName = storage.getEnvValue(for: "ATHLETE_NAME") ?? ""
        athleteName = savedName.isEmpty ? (state.currentUserName == "Plex User" ? "" : state.currentUserName) : savedName
        baselineWakeTime = storage.getEnvValue(for: "BASELINE_WAKE_TIME") ?? "07:00"
        baselineBedtime = storage.getEnvValue(for: "BASELINE_BEDTIME") ?? "23:00"
        baselineWorkoutTime = storage.getEnvValue(for: "BASELINE_WORKOUT_TIME") ?? "flexible"
        baselineEnergyVibe = storage.getEnvValue(for: "BASELINE_ENERGY_VIBE") ?? "balanced"
    }

    private func saveProfileSettings() {
        let storage = StorageManager.shared
        storage.setEnvValue(key: "ATHLETE_NAME", value: athleteName.trimmingCharacters(in: .whitespaces))
        storage.setEnvValue(key: "USER_LOCATION", value: userLocation.trimmingCharacters(in: .whitespaces))
        storage.setEnvValue(key: "BASELINE_WAKE_TIME", value: baselineWakeTime.trimmingCharacters(in: .whitespaces))
        storage.setEnvValue(key: "BASELINE_BEDTIME", value: baselineBedtime.trimmingCharacters(in: .whitespaces))
        storage.setEnvValue(key: "BASELINE_WORKOUT_TIME", value: baselineWorkoutTime.trimmingCharacters(in: .whitespaces))
        storage.setEnvValue(key: "BASELINE_ENERGY_VIBE", value: baselineEnergyVibe.trimmingCharacters(in: .whitespaces))
        state.refreshStatus()
        withAnimation(.easeInOut(duration: 0.2)) {
            isSavedFeedback = true
        }
        DispatchQueue.main.asyncAfter(deadline: .now() + 3.0) {
            withAnimation(.easeInOut(duration: 0.2)) {
                isSavedFeedback = false
            }
        }
    }

    private func autoDetectLocation() {
        isAutoDetecting = true
        locationFeedback = nil
        locationPermissionDenied = false
        LocationService.shared.pushCurrentLocationToBackend(state: state) { result in
            self.isAutoDetecting = false
            switch result {
            case .success(let city):
                self.locationFeedback = "Updated travel location to \(city) (24h)."
            case .failure(let err):
                self.locationFeedback = err.localizedDescription
                if case .permissionDenied = err { self.locationPermissionDenied = true }
            }
        }
    }

    private func resetTravelLocation() {
        isAutoDetecting = true
        locationFeedback = nil
        locationPermissionDenied = false
        LocationService.shared.clearDeviceLocationOnBackend(state: state) { result in
            self.isAutoDetecting = false
            switch result {
            case .success:
                self.locationFeedback = "Reset to Home location."
            case .failure(let err):
                self.locationFeedback = err.localizedDescription
            }
        }
    }
}
