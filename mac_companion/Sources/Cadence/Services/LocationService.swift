import Foundation
import CoreLocation
import AppKit

/// Single-shot CoreLocation helper that detects approximate device coordinates (rounded to 2 decimals)
/// and syncs them to the active Cadence backend (local or Remote Client via HTTPS).
public final class LocationService: NSObject, CLLocationManagerDelegate {
    public static let shared = LocationService()

    public struct DetectedLocation {
        public let lat: Double
        public let lon: Double
        public let timezone: String
    }

    public enum LocationError: LocalizedError {
        case servicesDisabled
        case permissionDenied
        case timeout
        case failed(String)

        public var errorDescription: String? {
            switch self {
            case .servicesDisabled:
                return "Location Services are disabled on this Mac."
            case .permissionDenied:
                return "Location permission denied. Enable Continuum in System Settings → Privacy & Security → Location Services."
            case .timeout:
                return "Location request timed out. Check Wi-Fi and try again."
            case .failed(let msg):
                return msg
            }
        }
    }

    private let manager = CLLocationManager()
    private var pendingCompletion: ((Result<DetectedLocation, LocationError>) -> Void)?
    private var timeoutWork: DispatchWorkItem?

    private override init() {
        super.init()
        manager.delegate = self
        manager.desiredAccuracy = kCLLocationAccuracyKilometer
    }

    public static func openLocationPrivacySettings() {
        if let url = URL(string: "x-apple.systempreferences:com.apple.preference.security?Privacy_LocationServices") {
            NSWorkspace.shared.open(url)
        }
    }

    public func requestCurrentLocation(completion: @escaping (Result<DetectedLocation, LocationError>) -> Void) {
        DispatchQueue.main.async { [weak self] in
            guard let self = self else { return }
            guard CLLocationManager.locationServicesEnabled() else {
                completion(.failure(.servicesDisabled))
                return
            }

            let status = self.manager.authorizationStatus
            if status == .denied || status == .restricted {
                completion(.failure(.permissionDenied))
                return
            }

            self.timeoutWork?.cancel()
            self.pendingCompletion = completion

            let work = DispatchWorkItem { [weak self] in
                self?.finish(.failure(.timeout))
            }
            self.timeoutWork = work
            DispatchQueue.main.asyncAfter(deadline: .now() + 10.0, execute: work)

            if status == .notDetermined {
                self.manager.requestWhenInUseAuthorization()
            } else {
                self.manager.requestLocation()
            }
        }
    }

    public func pushCurrentLocationToBackend(
        state: AppStateManager,
        completion: @escaping (Result<String, LocationError>) -> Void
    ) {
        let repoPath = state.repoPath
        requestCurrentLocation { result in
            switch result {
            case .failure(let err):
                completion(.failure(err))
            case .success(let loc):
                let payloadObj: [String: Any] = [
                    "lat": loc.lat,
                    "lon": loc.lon,
                    "timezone": loc.timezone,
                    "source": "mac_companion",
                ]
                guard let data = try? JSONSerialization.data(withJSONObject: payloadObj),
                      let jsonStr = String(data: data, encoding: .utf8) else {
                    completion(.failure(.failed("Failed to encode location payload.")))
                    return
                }
                DispatchQueue.global(qos: .userInitiated).async {
                    let res = AppStateManager.runPythonSync(
                        repoPath: repoPath,
                        arguments: ["cli_actions.py", "--set-location=\(jsonStr)"]
                    )
                    DispatchQueue.main.async {
                        guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                              json["success"] as? Bool == true else {
                            let errMsg = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any])?["error"] as? String
                                ?? "Failed to update backend weather location."
                            completion(.failure(.failed(errMsg)))
                            return
                        }
                        let city = (json["weather"] as? [String: Any])?["city"] as? String ?? "Current Location"
                        state.refreshStatus()
                        completion(.success(city))
                    }
                }
            }
        }
    }

    public func clearDeviceLocationOnBackend(
        state: AppStateManager,
        completion: @escaping (Result<Void, LocationError>) -> Void
    ) {
        let repoPath = state.repoPath
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: repoPath,
                arguments: ["cli_actions.py", "--clear-location"]
            )
            DispatchQueue.main.async {
                guard let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any],
                      json["success"] as? Bool == true else {
                    completion(.failure(.failed("Failed to reset location to Home.")))
                    return
                }
                state.refreshStatus()
                completion(.success(()))
            }
        }
    }

    private func finish(_ result: Result<DetectedLocation, LocationError>) {
        timeoutWork?.cancel()
        timeoutWork = nil
        let cb = pendingCompletion
        pendingCompletion = nil
        cb?(result)
    }

    public func locationManagerDidChangeAuthorization(_ manager: CLLocationManager) {
        guard pendingCompletion != nil else { return }
        switch manager.authorizationStatus {
        case .authorizedAlways, .authorized:
            manager.requestLocation()
        case .denied, .restricted:
            finish(.failure(.permissionDenied))
        case .notDetermined:
            break
        @unknown default:
            break
        }
    }

    public func locationManager(_ manager: CLLocationManager, didUpdateLocations locations: [CLLocation]) {
        guard let loc = locations.last else { return }
        let lat = (loc.coordinate.latitude * 100.0).rounded() / 100.0
        let lon = (loc.coordinate.longitude * 100.0).rounded() / 100.0
        finish(.success(DetectedLocation(lat: lat, lon: lon, timezone: TimeZone.current.identifier)))
    }

    public func locationManager(_ manager: CLLocationManager, didFailWithError error: Error) {
        if let clErr = error as? CLError, clErr.code == .denied {
            finish(.failure(.permissionDenied))
        } else {
            finish(.failure(.failed(error.localizedDescription)))
        }
    }
}
