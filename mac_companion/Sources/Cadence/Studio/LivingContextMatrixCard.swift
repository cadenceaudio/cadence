import SwiftUI

public struct LivingContextMatrixCard: View {
    @ObservedObject var state: AppStateManager
    @Environment(\.cadenceStudioSpacing) private var spacing

    @State private var showLocationPopover: Bool = false

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: spacing.innerSpacing) {
            headerRow
            cardsRow
        }
        .padding(spacing.cardPadding)
        .themeCard(theme: state.currentTheme)
    }

    private var headerRow: some View {
        HStack(spacing: 8) {
            Image(systemName: "sun.haze.fill")
                .font(.cadenceSystem(size: 13, weight: .bold))
                .foregroundColor(.orange)
            Text("REAL-TIME LIVING CONTEXT MATRIX")
                .font(.cadenceSystem(size: 11, weight: .bold))
                .foregroundColor(.cadenceSecondaryText)
            Spacer()
            if let refreshEpoch = state.lastContextRefreshEpoch {
                RelativeAgeLabel(epoch: refreshEpoch, prefix: "Refreshed")
            }
            Button(action: {
                state.refreshStatus()
            }) {
                HStack(spacing: 4) {
                    Image(systemName: "arrow.clockwise")
                    Text("Refresh Context")
                }
                .font(.cadenceSystem(size: 10))
            }
            .buttonStyle(.plain)
        }
    }

    private var cardsRow: some View {
        HStack(spacing: spacing.innerSpacing) {
            weatherCard
            biometricsCard
            workoutCard
        }
    }

    private var weatherCard: some View {
        let details = state.weatherDetails ?? [:]
        let season = (details["astronomical_season"] as? String) ?? "Seasonal Alignment"
        let city = (details["city"] as? String) ?? ""
        let isTravel = (details["device_location_active"] as? Bool) == true
        let src = (details["location_source"] as? String) ?? ""
        let srcTag = isTravel ? "Travel" : (src == "home" ? "Home" : (src == "ip" ? "IP" : ""))
        let sub = [season, city.isEmpty ? nil : (srcTag.isEmpty ? city : "\(city) (\(srcTag))")].compactMap { $0 }.joined(separator: " • ")
        let fetchedAt = details["fetched_at"] as? Int
        return Button(action: { showLocationPopover.toggle() }) {
            contextInfoCard(
                title: "Local Weather",
                value: state.weatherSummary.isEmpty ? "Context Active" : state.weatherSummary,
                subtitle: sub,
                epoch: fetchedAt,
                dayLabel: nil,
                icon: isTravel ? "location.fill" : "cloud.sun.fill",
                tint: .orange,
                tooltip: "Click to update travel location or reset to Home"
            )
        }
        .buttonStyle(.plain)
        .popover(isPresented: $showLocationPopover, arrowEdge: .bottom) {
            WeatherLocationPopoverContent(state: state)
        }
    }

    private var biometricsCard: some View {
        let rScore = state.ouraReadinessScore ?? 0
        let sScore = state.ouraSleepScore ?? 0
        let hours = state.ouraTotalSleepHours ?? 0.0
        let hasBio = state.equilibriumAvailable && !state.equilibriumSummary.isEmpty && state.dailyPulseUseBiometrics

        let sleepVal: String = {
            if !state.dailyPulseUseBiometrics {
                return "Weather & Circadian"
            }
            if rScore > 0 {
                return state.readinessIsSynthetic ? "\(rScore) Eq Readiness" : "\(rScore) Readiness Score"
            }
            if sScore > 0 {
                return "\(sScore) Sleep Score"
            }
            if hasBio {
                return "\(state.equilibriumReadiness.uppercased()) Readiness"
            }
            return "Weather & Circadian"
        }()

        let sleepSub: String = {
            if !state.dailyPulseUseBiometrics || !hasBio {
                return "Env & time-of-day tuned"
            }
            if !state.readinessBasis.isEmpty {
                return state.readinessBasis
            }
            if hours > 0 && sScore > 0 {
                return "\(String(format: "%.1f", hours))h sleep (Score \(sScore))"
            }
            if hours > 0 {
                return "\(String(format: "%.1f", hours))h sleep · HRV ready"
            }
            return state.equilibriumSummary
        }()

        let dayLabel: String? = {
            guard hasBio, let days = state.equilibriumSourceAgeDays else { return nil }
            return days == 0 ? "Today" : (days == 1 ? "Yesterday" : "\(days)d ago")
        }()

        return contextInfoCard(
            title: hasBio ? "Biometrics & Sleep" : "Pacing Mode",
            value: sleepVal,
            subtitle: sleepSub,
            epoch: state.equilibriumSourceMtimeEpoch,
            dayLabel: dayLabel,
            icon: hasBio ? "heart.fill" : "sun.and.horizon.fill",
            tint: hasBio ? .red : .cyan,
            tooltip: state.readinessBasis.isEmpty ? nil : state.readinessBasis
        )
    }

    private var workoutCard: some View {
        let alignTint: Color = (state.workoutAlignmentTint == "green" ? .green : (state.workoutAlignmentTint == "teal" ? .teal : (state.workoutAlignmentTint == "purple" ? .purple : .secondary)))
        let dayLabel: String? = {
            guard let days = state.workoutDaysSinceTrained else { return nil }
            return days == 0 ? "Today" : (days == 1 ? "Yesterday" : "\(days)d ago")
        }()

        return contextInfoCard(
            title: "Workout Alignment",
            value: state.workoutAlignmentTitle,
            subtitle: state.workoutAlignmentSubtitle,
            epoch: state.workoutLastTrainedAt,
            dayLabel: dayLabel,
            icon: state.workoutAlignmentIcon,
            tint: alignTint,
            tooltip: nil
        )
    }

    private func contextInfoCard(
        title: String,
        value: String,
        subtitle: String,
        epoch: Int?,
        dayLabel: String?,
        icon: String,
        tint: Color,
        tooltip: String?
    ) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack(spacing: 4) {
                Image(systemName: icon)
                    .font(.cadenceSystem(size: 9))
                    .foregroundColor(tint)
                Text(title)
                    .font(.cadenceSystem(size: 9.5, weight: .bold))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                Spacer(minLength: 4)
                HStack(spacing: 3) {
                    if let dayLabel = dayLabel {
                        Text(dayLabel)
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .lineLimit(1)
                        if epoch != nil {
                            Text("·")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                        }
                    }
                    RelativeAgeLabel(epoch: epoch, prefix: "")
                }
                .fixedSize(horizontal: true, vertical: false)
            }
            Text(value)
                .font(.cadenceSystem(size: 13, weight: .bold))
                .foregroundColor(.primary)
                .lineLimit(1)
            Text(subtitle)
                .font(.cadenceSystem(size: 9))
                .foregroundColor(.cadenceSecondaryText)
                .lineLimit(1)
                .help(tooltip ?? subtitle)
        }
        .padding(spacing.compactCardPadding)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(
            ZStack {
                state.currentTheme.shape(for: .nested).fill(state.currentTheme.insetFill)
                state.currentTheme.shape(for: .nested).fill(tint.opacity(0.08))
            }
        )
        .overlay(state.currentTheme.shape(for: .nested).stroke(tint.opacity(0.22), lineWidth: 1))
    }
}
