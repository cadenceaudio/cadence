import SwiftUI

/// Clickable weather pill in the menu-bar popover with a 1-click travel location override popover.
public struct WeatherLocationPill: View {
    @ObservedObject var state: AppStateManager
    @State private var showPopover: Bool = false

    public var body: some View {
        let isTravel = (state.weatherDetails?["device_location_active"] as? Bool) == true
        if !state.weatherSummary.isEmpty {
            Button(action: { showPopover.toggle() }) {
                HStack(spacing: 4) {
                    Image(systemName: isTravel ? "location.fill" : "cloud.sun.fill")
                        .font(.cadenceSystem(size: 10))
                        .foregroundColor(isTravel ? .orange : .cyan)
                    Text(state.weatherSummary)
                        .font(.cadenceSystem(size: 9.5, weight: .medium))
                        .foregroundColor(.primary)
                        .lineLimit(1)
                }
                .contentShape(Rectangle())
            }
            .buttonStyle(.plain)
            .help("Click to update weather location or reset to Home")
            .popover(isPresented: $showPopover, arrowEdge: .bottom) {
                WeatherLocationPopoverContent(state: state)
            }
        }
    }
}

/// Shared popover UI for updating travel location or resetting to Home.
public struct WeatherLocationPopoverContent: View {
    @ObservedObject var state: AppStateManager
    @State private var isUpdating: Bool = false
    @State private var statusMessage: String? = nil
    @State private var isPermissionError: Bool = false

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        let details = state.weatherDetails ?? [:]
        let city = (details["city"] as? String) ?? "Unknown"
        let source = (details["location_source"] as? String) ?? "ip"
        let isTravel = (details["device_location_active"] as? Bool) == true
        let sourceLabel = isTravel ? "Travel Override (24h)" : (source == "home" ? "Home Location" : "IP Auto-Lookup")

        VStack(alignment: .leading, spacing: 10) {
            HStack(spacing: 6) {
                Image(systemName: isTravel ? "location.fill" : "cloud.sun.fill")
                    .foregroundColor(isTravel ? .orange : .cyan)
                VStack(alignment: .leading, spacing: 1) {
                    Text(city)
                        .font(.system(size: 12, weight: .semibold))
                    Text(sourceLabel)
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                }
            }

            HStack(spacing: 8) {
                Button(action: detectLocation) {
                    HStack(spacing: 4) {
                        if isUpdating {
                            ProgressView().controlSize(.small)
                        } else {
                            Image(systemName: "location.fill")
                        }
                        Text("Use My Location")
                    }
                }
                .buttonStyle(.borderedProminent)
                .tint(state.currentTheme.actionTint)
                .controlSize(.small)
                .disabled(isUpdating)

                if isTravel {
                    Button("Reset to Home", action: resetLocation)
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                        .disabled(isUpdating)
                }
            }

            if let msg = statusMessage {
                Text(msg)
                    .font(.caption2)
                    .foregroundColor(isPermissionError ? .orange : .cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
            if isPermissionError {
                Button("Open Location Settings") {
                    LocationService.openLocationPrivacySettings()
                }
                .buttonStyle(.link)
                .font(.caption2)
            }
        }
        .padding(12)
        .frame(width: 260)
    }

    private func detectLocation() {
        isUpdating = true
        statusMessage = nil
        isPermissionError = false
        LocationService.shared.pushCurrentLocationToBackend(state: state) { result in
            isUpdating = false
            switch result {
            case .success(let city):
                statusMessage = "Updated to \(city) for 24h."
            case .failure(let err):
                statusMessage = err.localizedDescription
                if case .permissionDenied = err { isPermissionError = true }
            }
        }
    }

    private func resetLocation() {
        isUpdating = true
        statusMessage = nil
        isPermissionError = false
        LocationService.shared.clearDeviceLocationOnBackend(state: state) { result in
            isUpdating = false
            switch result {
            case .success:
                statusMessage = "Reset to Home location."
            case .failure(let err):
                statusMessage = err.localizedDescription
            }
        }
    }
}
