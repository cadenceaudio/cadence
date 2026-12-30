import SwiftUI
import AppKit

// Oura Ring Cloud API v2 (OAuth2 + Force Sync + Legacy PAT) card and actions.
extension AdvancedToolsHubView {
    @ViewBuilder
    var ouraProviderCard: some View {
        let isOuraDraftActive = draftEnabledProviders.contains("oura")
        let ouraCid = (draftProviderInputs["oura_client_id"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let ouraSecret = (draftProviderInputs["oura_client_secret"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let ouraPat = (draftProviderInputs["oura_token"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let ouraOAuthTok = (draftProviderInputs["oura_oauth_token"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let isOuraOAuthActive = state.ouraOAuthConnected || !ouraOAuthTok.isEmpty || (!ouraCid.isEmpty && !ouraSecret.isEmpty)
        let isOuraConfigured = isOuraOAuthActive || state.ouraConfigured || !ouraPat.isEmpty
        let isOuraDirty = isOuraDraftActive != initialProviderState.contains("oura")
            || ouraCid != (initialProviderInputs["oura_client_id"] ?? "")
            || ouraSecret != (initialProviderInputs["oura_client_secret"] ?? "")
            || ouraPat != (initialProviderInputs["oura_token"] ?? "")

        VStack(alignment: .leading, spacing: 8) {
            HStack(spacing: 12) {
                Toggle("", isOn: Binding(
                    get: { isOuraDraftActive },
                    set: { _ in toggleProviderDraft("oura") }
                ))
                .labelsHidden()

                ZStack {
                    RoundedRectangle(cornerRadius: 6)
                        .fill(Color.cyan.opacity(0.18))
                        .frame(width: 30, height: 30)
                    Image(systemName: "circle.circle.fill")
                        .foregroundColor(.cyan)
                }

                VStack(alignment: .leading, spacing: 2) {
                    HStack(spacing: 6) {
                        Text("Oura Ring (Cloud API v2 — OAuth2 Readiness & Sleep)")
                            .font(.cadenceSystem(size: 12.5, weight: .bold))
                        if isOuraDirty {
                            Text("• Unsaved Change")
                                .font(.caption2)
                                .foregroundColor(.orange)
                        }
                    }
                    Text("OAuth2 integration for continuous nocturnal rMSSD HRV, Readiness Score, Sleep Score, and automatic token rotation.")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                }
                Spacer()

                if isOuraDraftActive {
                    Text(isOuraConfigured ? "• Connected" : "• Setup Required")
                        .font(.cadenceSystem(size: 10.5, weight: .bold))
                        .padding(.horizontal, 8)
                        .padding(.vertical, 3)
                        .background((isOuraConfigured ? Color.green : Color.orange).opacity(0.16))
                        .foregroundColor(isOuraConfigured ? .green : .orange)
                        .cornerRadius(5)
                } else {
                    Text("• Disabled")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                }

                Link(destination: URL(string: "https://cloud.ouraring.com/oauth/applications")!) {
                    Image(systemName: "arrow.up.right.square")
                        .font(.caption)
                }
                .help("Open Oura Cloud OAuth2 Applications")
            }

            if isOuraDraftActive {
                VStack(alignment: .leading, spacing: 6) {
                    HStack(spacing: 8) {
                        Text("Client ID:")
                            .font(.cadenceSystem(size: 11, weight: .medium))
                            .foregroundColor(.cadenceSecondaryText)
                            .frame(width: 100, alignment: .leading)
                        TextField(
                            "Oura OAuth2 Client ID",
                            text: Binding(
                                get: { draftProviderInputs["oura_client_id"] ?? "" },
                                set: { draftProviderInputs["oura_client_id"] = $0 }
                            )
                        )
                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                        .controlSize(.small)
                    }

                    HStack(spacing: 8) {
                        Text("Client Secret:")
                            .font(.cadenceSystem(size: 11, weight: .medium))
                            .foregroundColor(.cadenceSecondaryText)
                            .frame(width: 100, alignment: .leading)
                        SecretFieldRow(key: "OURA_CLIENT_SECRET",
                            placeholder: "Oura OAuth2 Client Secret",
                            text: Binding(
                                get: { draftProviderInputs["oura_client_secret"] ?? "" },
                                set: { draftProviderInputs["oura_client_secret"] = $0 }
                            )
                        )
                    }

                    ViewThatFits(in: .horizontal) {
                        HStack(spacing: 8) {
                            ouraActionButtons(cid: ouraCid, secret: ouraSecret, isOAuthActive: isOuraOAuthActive)
                            Spacer(minLength: 8)
                            ouraCallbackView
                        }
                        VStack(alignment: .leading, spacing: 8) {
                            ouraActionButtons(cid: ouraCid, secret: ouraSecret, isOAuthActive: isOuraOAuthActive)
                            ouraCallbackView
                        }
                    }
                    .padding(.top, 2)

                    DisclosureGroup(
                        isExpanded: $showOuraLegacyPat,
                        content: {
                            HStack(spacing: 8) {
                                Text("Oura Token:")
                                    .font(.cadenceSystem(size: 11, weight: .medium))
                                    .foregroundColor(.cadenceSecondaryText)
                                    .frame(width: 100, alignment: .leading)
                                SecretFieldRow(key: "OURA_API_TOKEN",
                                    placeholder: "Oura Personal Access Token (Deprecated)",
                                    text: Binding(
                                        get: { draftProviderInputs["oura_token"] ?? "" },
                                        set: { draftProviderInputs["oura_token"] = $0 }
                                    )
                                )
                            }
                            .padding(.top, 4)
                        },
                        label: {
                            Text("Legacy Personal Access Token (Deprecated by Oura)")
                                .font(.cadenceSystem(size: 10.5, weight: .medium))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                    )
                    .padding(.top, 2)

                    if !testOuraMessage.isEmpty {
                        HStack(spacing: 5) {
                            Image(systemName: testOuraSuccess == true ? "checkmark.circle.fill" : (testOuraSuccess == false ? "exclamationmark.triangle.fill" : "clock.arrow.circlepath"))
                                .font(.caption)
                            LinkifiedText(testOuraMessage)
                                .font(.cadenceSystem(size: 11, weight: .semibold))
                        }
                        .foregroundColor(testOuraSuccess == true ? .green : (testOuraSuccess == false ? .red : .secondary))
                        .padding(.top, 2)
                    } else if isOuraOAuthActive {
                        HStack(spacing: 5) {
                            Image(systemName: "checkmark.circle.fill")
                                .font(.caption)
                            Text("Connected to Oura! (OAuth2 Auto-Refresh Active)")
                                .font(.cadenceSystem(size: 11, weight: .semibold))
                        }
                        .foregroundColor(.green)
                        .padding(.top, 2)
                    }

                    if let ouraSummary = state.providerSummary(for: "oura") {
                        ProviderDataHighlightCard(summary: ouraSummary, accentColor: .cyan)
                    }
                }
                .padding(.top, 4)
            }
        }
        .padding(10)
        .background(state.currentTheme.cardSurface)
        .cornerRadius(8)
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
    }

    @ViewBuilder
    private func ouraActionButtons(cid: String, secret: String, isOAuthActive: Bool) -> some View {
        HStack(spacing: 8) {
            Button(isOAuthActive ? "Re-Authorize Oura (OAuth2)..." : "Authorize Oura (OAuth2)...") {
                OuraLoginWindowController.shared.show(
                    initialClientId: cid,
                    initialClientSecret: secret,
                    onOAuthCodeCaptured: { code, capturedId, capturedSecret in
                        self.draftProviderInputs["oura_client_id"] = capturedId
                        self.draftProviderInputs["oura_client_secret"] = capturedSecret
                        self.exchangeOuraCode(code: code, clientId: capturedId, clientSecret: capturedSecret)
                    },
                    onTokenCaptured: { pat in
                        self.draftProviderInputs["oura_token"] = pat
                        self.testOura()
                    }
                )
            }
            .buttonStyle(.borderedProminent)
            .tint(.cyan)
            .controlSize(.small)

            Button("Test Connection") {
                testOura()
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(isTestingOura || isSyncingOura)

            Button(action: { syncOura() }) {
                HStack(spacing: 4) {
                    Image(systemName: "arrow.triangle.2.circlepath")
                    Text(isSyncingOura ? "Syncing..." : "Sync Now")
                }
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(isSyncingOura || isTestingOura)
            .help("Force an immediate 14-day Oura Cloud v2 sync and refresh readiness telemetry")
        }
    }

    private var ouraCallbackView: some View {
        HStack(spacing: 4) {
            Text("Callback:")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
            Text("http://localhost:8976/callback")
                .font(.cadenceSystem(size: 10.5, weight: .medium, design: .monospaced))
                .foregroundColor(.cyan)
            Button(action: {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString("http://localhost:8976/callback", forType: .string)
            }) {
                Image(systemName: "doc.on.doc")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
            }
            .buttonStyle(.plain)
            .help("Copy OAuth2 Callback URL")
        }
    }

    func testOura() {
        let currentCid = (draftProviderInputs["oura_client_id"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let currentSecret = (draftProviderInputs["oura_client_secret"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let currentToken = (draftProviderInputs["oura_token"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        isTestingOura = true
        testOuraSuccess = nil
        testOuraMessage = "Testing Oura Ring v2 connection..."
        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--test-oura"]
            if !currentCid.isEmpty { args.append(contentsOf: ["--oura-client-id", currentCid]) }
            if !currentSecret.isEmpty { args.append(contentsOf: ["--oura-client-secret", currentSecret]) }
            if !currentToken.isEmpty { args.append(contentsOf: ["--oura-token", currentToken]) }
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isTestingOura = false
                if let success = json["success"] as? Bool, success {
                    let msg = json["message"] as? String ?? "Connected to Oura! (OAuth2 Auto-Refresh Active)"
                    self.testOuraSuccess = true
                    self.testOuraMessage = msg
                    if !currentCid.isEmpty {
                        StorageManager.shared.setEnvValue(key: "OURA_CLIENT_ID", value: currentCid)
                        self.initialProviderInputs["oura_client_id"] = currentCid
                    }
                    if !currentSecret.isEmpty {
                        StorageManager.shared.setEnvValue(key: "OURA_CLIENT_SECRET", value: currentSecret)
                        self.initialProviderInputs["oura_client_secret"] = currentSecret
                    }
                    if !currentToken.isEmpty {
                        StorageManager.shared.setEnvValue(key: "OURA_API_TOKEN", value: currentToken)
                        self.initialProviderInputs["oura_token"] = currentToken
                    }
                    self.initialSettingsSnapshot = self.takeCurrentSettingsSnapshot()
                    self.state.refreshStatus()
                } else {
                    self.testOuraSuccess = false
                    self.testOuraMessage = json["error"] as? String ?? "Failed to verify Oura Ring v2 connection"
                }
            }
        }
    }

    func syncOura() {
        let currentCid = (draftProviderInputs["oura_client_id"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        let currentSecret = (draftProviderInputs["oura_client_secret"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
        isSyncingOura = true
        testOuraSuccess = nil
        testOuraMessage = "Syncing 14-day Oura Ring v2 telemetry..."
        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--sync-oura"]
            if !currentCid.isEmpty { args.append(contentsOf: ["--oura-client-id", currentCid]) }
            if !currentSecret.isEmpty { args.append(contentsOf: ["--oura-client-secret", currentSecret]) }
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isSyncingOura = false
                if let success = json["success"] as? Bool, success {
                    let day = json["day"] as? String ?? "today"
                    var parts: [String] = []
                    if let r = json["readiness_score"] as? Int { parts.append("Readiness \(r)") }
                    if let s = json["sleep_score"] as? Int { parts.append("Sleep \(s)") }
                    if let hrv = json["hrv_rmssd_ms"] as? Int { parts.append("HRV \(hrv)ms") }
                    if let ex = json["exercise_minutes"] as? Int, ex > 0 { parts.append("Exercise \(ex)m") }
                    let metricsStr = parts.isEmpty ? "Telemetry updated" : parts.joined(separator: " • ")
                    self.testOuraSuccess = true
                    self.testOuraMessage = "Synced Oura (\(day)): \(metricsStr)"
                    self.state.refreshStatus()
                } else {
                    self.testOuraSuccess = false
                    self.testOuraMessage = json["error"] as? String ?? "Oura Ring v2 sync failed"
                }
            }
        }
    }

    func exchangeOuraCode(code: String, clientId: String, clientSecret: String) {
        isTestingOura = true
        testOuraSuccess = nil
        testOuraMessage = "Exchanging Oura OAuth2 authorization code..."
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: [
                "cli_actions.py", "--exchange-oura-code", code,
                "--oura-client-id", clientId, "--oura-client-secret", clientSecret
            ])
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isTestingOura = false
                if let success = json["success"] as? Bool, success {
                    self.testOuraSuccess = true
                    self.testOuraMessage = json["message"] as? String ?? "Connected to Oura! (OAuth2 Auto-Refresh Active)"
                    if !clientId.isEmpty { StorageManager.shared.setEnvValue(key: "OURA_CLIENT_ID", value: clientId) }
                    if !clientSecret.isEmpty { StorageManager.shared.setEnvValue(key: "OURA_CLIENT_SECRET", value: clientSecret) }
                    self.draftProviderInputs["oura_client_id"] = clientId
                    self.draftProviderInputs["oura_client_secret"] = clientSecret
                    self.initialProviderInputs["oura_client_id"] = clientId
                    self.initialProviderInputs["oura_client_secret"] = clientSecret
                    self.initialSettingsSnapshot = self.takeCurrentSettingsSnapshot()
                    self.syncOura()
                } else {
                    self.testOuraSuccess = false
                    self.testOuraMessage = json["error"] as? String ?? "Failed to exchange Oura OAuth2 code"
                }
            }
        }
    }
}
