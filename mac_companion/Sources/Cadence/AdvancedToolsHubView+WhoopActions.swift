import SwiftUI

extension AdvancedToolsHubView {
    func testWhoop() {
        let currentCid = (draftProviderInputs["whoop_client_id"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let currentSecret = (draftProviderInputs["whoop_client_secret"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let currentToken = (draftProviderInputs["whoop_token"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        isTestingWhoop = true
        testWhoopSuccess = nil
        testWhoopMessage = "Testing WHOOP 4.0 connection..."
        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--test-whoop"]
            if !currentCid.isEmpty {
                args.append(contentsOf: ["--whoop-client-id", currentCid])
            }
            if !currentSecret.isEmpty {
                args.append(contentsOf: ["--whoop-client-secret", currentSecret])
            }
            if !currentToken.isEmpty {
                args.append(contentsOf: ["--whoop-token", currentToken])
            }
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isTestingWhoop = false
                if let success = json["success"] as? Bool, success {
                    let msg = json["message"] as? String ?? "Connected to WHOOP!"
                    self.testWhoopSuccess = true
                    self.testWhoopMessage = msg
                    self.state.refreshStatus()
                } else {
                    self.testWhoopSuccess = false
                    self.testWhoopMessage = json["error"] as? String ?? "Failed to connect to WHOOP"
                }
            }
        }
    }

    func exchangeWhoopCode(code: String, clientId: String, clientSecret: String) {
        isTestingWhoop = true
        testWhoopSuccess = nil
        testWhoopMessage = "Exchanging WHOOP authorization code for tokens..."
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: [
                "cli_actions.py", "--exchange-whoop-code", code,
                "--whoop-client-id", clientId, "--whoop-client-secret", clientSecret
            ])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isTestingWhoop = false
                if let success = json["success"] as? Bool, success {
                    self.testWhoopSuccess = true
                    self.testWhoopMessage = "Connected to WHOOP!"
                    StorageManager.shared.setEnvValue(key: "WHOOP_CLIENT_ID", value: clientId)
                    StorageManager.shared.setEnvValue(key: "WHOOP_CLIENT_SECRET", value: clientSecret)
                    self.draftProviderInputs["whoop_client_id"] = clientId
                    self.draftProviderInputs["whoop_client_secret"] = clientSecret
                    self.initialProviderInputs["whoop_client_id"] = clientId
                    self.initialProviderInputs["whoop_client_secret"] = clientSecret
                    self.state.refreshStatus()
                    self.syncWhoop()
                } else {
                    self.testWhoopSuccess = false
                    self.testWhoopMessage = json["error"] as? String ?? "Failed to exchange WHOOP code"
                }
            }
        }
    }

    func syncWhoop() {
        let currentCid = (draftProviderInputs["whoop_client_id"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let currentSecret = (draftProviderInputs["whoop_client_secret"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        isSyncingWhoop = true
        testWhoopSuccess = nil
        testWhoopMessage = "Syncing WHOOP 4.0 telemetry..."
        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--sync-whoop"]
            if !currentCid.isEmpty { args.append(contentsOf: ["--whoop-client-id", currentCid]) }
            if !currentSecret.isEmpty { args.append(contentsOf: ["--whoop-client-secret", currentSecret]) }
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isSyncingWhoop = false
                if let success = json["success"] as? Bool, success {
                    let day = json["day"] as? String ?? "today"
                    var parts: [String] = []
                    if let rec = json["recovery_score"] as? Double { parts.append("Recovery \(Int(rec))%") }
                    if let strain = json["day_strain"] as? Double { parts.append(String(format: "Strain %.1f", strain)) }
                    if let hrv = json["hrv_rmssd_ms"] as? Double { parts.append("HRV \(Int(hrv))ms") }
                    let metricsStr = parts.isEmpty ? "Telemetry updated" : parts.joined(separator: " • ")
                    self.testWhoopSuccess = true
                    self.testWhoopMessage = "Synced WHOOP (\(day)): \(metricsStr)"
                    self.state.refreshStatus()
                } else {
                    self.testWhoopSuccess = false
                    self.testWhoopMessage = json["error"] as? String ?? "WHOOP sync failed"
                }
            }
        }
    }
}
