import SwiftUI

// Connected providers card (moved out of AdvancedToolsWindowController.swift).
extension AdvancedToolsHubView {
    @ViewBuilder
    var fitnessProvidersCard: some View {
        // Dynamic Connected Providers & Sources Card (Driven by ProviderRegistry via Capabilities)
        SettingsBubbleCard(
            title: "Connected Wearable & Resistance Providers",
            subtitle: "Pluggable provider ecosystem dynamically registered with Continuum.",
            icon: "point.3.filled.connected.trianglepath.dotted",
            accentColor: state.currentTheme.actionTint
        ) {
            VStack(spacing: 12) {
                #if !PUBLIC_EDITION
                // 0. Opt-in Equilibrium Bridge (Local, iCloud, LAN mDNS)
                EquilibriumBridgeCard(state: state)

                // 1. Readiness files (Shortcuts, scripts, CSV)
                ReadinessFilesCard(state: state)

                // 2. Oura Ring v2 Provider (OAuth2 + Force Sync)
                ouraProviderCard

                // 3. WHOOP Provider
                let isWhoopDraftActive = draftEnabledProviders.contains("whoop")
                let isWhoopDirty = isWhoopDraftActive != initialProviderState.contains("whoop")
                let hasWhoopCid = !(draftProviderInputs["whoop_client_id"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                let hasWhoopSecret = !(draftProviderInputs["whoop_client_secret"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                let hasWhoopToken = !(draftProviderInputs["whoop_token"] ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                let isWhoopConfigured = hasWhoopToken || (hasWhoopCid && hasWhoopSecret)
                VStack(alignment: .leading, spacing: 8) {
                    HStack(spacing: 12) {
                        Toggle("", isOn: Binding(
                            get: { isWhoopDraftActive },
                            set: { _ in toggleProviderDraft("whoop") }
                        ))
                        .labelsHidden()

                        ZStack {
                            RoundedRectangle(cornerRadius: 6)
                                .fill(Color.yellow.opacity(0.18))
                                .frame(width: 30, height: 30)
                            Image(systemName: "figure.run")
                                .foregroundColor(.yellow)
                        }

                        VStack(alignment: .leading, spacing: 2) {
                            HStack(spacing: 6) {
                                Text("WHOOP 4.0 Strap (OAuth API)")
                                    .font(.cadenceSystem(size: 12.5, weight: .bold))
                                if isWhoopDraftActive {
                                    Text(isWhoopConfigured ? "• Connected" : "• OAuth Required")
                                        .font(.caption2)
                                        .foregroundColor(isWhoopConfigured ? .green : .orange)
                                } else {
                                    Text("• Disabled")
                                        .font(.caption2)
                                        .foregroundColor(.cadenceSecondaryText)
                                }
                                if isWhoopDirty {
                                    Text("• Unsaved Change")
                                        .font(.caption2)
                                        .foregroundColor(.orange)
                                }
                            }
                            Text("Real-time physiological strain, recovery cycle, and sleep coaching metrics.")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Spacer()

                        Link(destination: URL(string: "https://developer-dashboard.whoop.com/")!) {
                            Image(systemName: "arrow.up.right.square")
                                .font(.caption)
                        }
                        .help("Open WHOOP Developer Dashboard")
                    }

                    if isWhoopDraftActive {
                        VStack(alignment: .leading, spacing: 6) {
                            HStack(spacing: 8) {
                                Text("Client ID:")
                                    .font(.cadenceSystem(size: 11, weight: .medium))
                                    .foregroundColor(.cadenceSecondaryText)
                                    .frame(width: 100, alignment: .leading)
                                TextField(
                                    "WHOOP Client ID",
                                    text: Binding(
                                        get: { draftProviderInputs["whoop_client_id"] ?? "" },
                                        set: { draftProviderInputs["whoop_client_id"] = $0 }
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
                                SecretFieldRow(key: "WHOOP_CLIENT_SECRET",
                                    placeholder: "WHOOP Client Secret",
                                    text: Binding(
                                        get: { draftProviderInputs["whoop_client_secret"] ?? "" },
                                        set: { draftProviderInputs["whoop_client_secret"] = $0 }
                                    )
                                )
                            }

                            ViewThatFits(in: .horizontal) {
                                HStack(spacing: 8) {
                                    whoopActionButtons
                                    Spacer(minLength: 8)
                                    whoopCallbackView
                                }
                                VStack(alignment: .leading, spacing: 8) {
                                    whoopActionButtons
                                    whoopCallbackView
                                }
                            }
                            .padding(.top, 2)

                            if !testWhoopMessage.isEmpty {
                                HStack(spacing: 4) {
                                    Image(systemName: testWhoopSuccess == true ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                                        .font(.caption)
                                    LinkifiedText(testWhoopMessage)
                                        .font(.caption)
                                }
                                .foregroundColor(testWhoopSuccess == true ? .green : .red)
                            }

                            if let whoopSummary = state.providerSummary(for: "whoop") {
                                ProviderDataHighlightCard(summary: whoopSummary, accentColor: .yellow)
                            }
                        }
                        .padding(.top, 4)
                    }
                }
                .padding(10)
                .background(state.currentTheme.cardSurface)
                .cornerRadius(8)
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
                #endif

                // 4. Hevy Strength Provider
                let isHevyDraftActive = draftEnabledProviders.contains("hevy")
                let isHevyDirty = isHevyDraftActive != initialProviderState.contains("hevy")
                VStack(alignment: .leading, spacing: 8) {
                    HStack(spacing: 12) {
                        Toggle("", isOn: Binding(
                            get: { isHevyDraftActive },
                            set: { _ in toggleProviderDraft("hevy") }
                        ))
                        .labelsHidden()

                        ZStack {
                            RoundedRectangle(cornerRadius: 6)
                                .fill(Color.orange.opacity(0.18))
                                .frame(width: 30, height: 30)
                            Image(systemName: "dumbbell.fill")
                                .foregroundColor(.orange)
                        }

                        VStack(alignment: .leading, spacing: 2) {
                            HStack(spacing: 6) {
                                Text("Hevy Strength Tracker")
                                    .font(.cadenceSystem(size: 12.5, weight: .bold))
                                if isHevyDraftActive {
                                    Text(state.hevyConfigured ? "• Active (\(state.hevyRoutines.count) routines)" : "• Key Required")
                                        .font(.caption2)
                                        .foregroundColor(state.hevyConfigured ? .green : .orange)
                                } else {
                                    Text("• Disabled")
                                        .font(.caption2)
                                        .foregroundColor(.cadenceSecondaryText)
                                }
                                if isHevyDirty {
                                    Text("• Unsaved Change")
                                        .font(.caption2)
                                        .foregroundColor(.orange)
                                }
                            }
                            Text("Syncs scheduled workout routines and exercise context to guide playlist energy and acoustic pacing.")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                        Spacer()

                        Link(destination: URL(string: "https://hevy.com/settings?developer")!) {
                            Image(systemName: "arrow.up.right.square")
                                .font(.caption)
                        }
                    }

                    if isHevyDraftActive {
                        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                            GridRow {
                                Text("Hevy API Key:")
                                    .font(.cadenceSystem(size: 11, weight: .medium))
                                    .foregroundColor(.cadenceSecondaryText)
                                    .lineLimit(1)
                                    .frame(width: 140, alignment: .leading)
                                HStack {
                                    SecretFieldRow(key: "HEVY_API_KEY",
                                        placeholder: "Personal API Key (UUID)",
                                        text: Binding(
                                            get: { draftProviderInputs["hevy_key"] ?? hevyKey },
                                            set: {
                                                draftProviderInputs["hevy_key"] = $0
                                                hevyKey = $0
                                            }
                                        )
                                    )

                                    ConnectionTestButton(
                                        title: "Test Key",
                                        iconName: "dumbbell.fill",
                                        isTesting: isTestingHevy,
                                        onTest: { testHevy() }
                                    )
                                }
                            }

                            if !testHevyMessage.isEmpty {
                                GridRow {
                                    Color.clear.frame(width: 140, height: 0)
                                    ConnectionTestButton(
                                        isTesting: isTestingHevy,
                                        message: testHevyMessage,
                                        success: testHevySuccess,
                                        onTest: {}
                                    ).resultView
                                }
                            }
                        }
                        .padding(.top, 4)

                        if let hevySummary = state.providerSummary(for: "hevy") {
                            ProviderDataHighlightCard(summary: hevySummary, accentColor: .orange)
                        }
                    }
                }
                .padding(10)
                .background(state.currentTheme.cardSurface)
                .cornerRadius(8)
                .overlay(RoundedRectangle(cornerRadius: 8).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
            }
        }
    }

    private var whoopActionButtons: some View {
        HStack(spacing: 8) {
            Button("Authorize (OAuth2)") {
                let cid = draftProviderInputs["whoop_client_id"] ?? ""
                let csec = draftProviderInputs["whoop_client_secret"] ?? ""
                WhoopLoginWindowController.shared.show(
                    initialClientId: cid,
                    initialClientSecret: csec,
                    onOAuthCodeCaptured: { code, capturedId, capturedSecret in
                        self.draftProviderInputs["whoop_client_id"] = capturedId
                        self.draftProviderInputs["whoop_client_secret"] = capturedSecret
                        self.exchangeWhoopCode(code: code, clientId: capturedId, clientSecret: capturedSecret)
                    }
                )
            }
            .buttonStyle(.bordered)
            .tint(state.currentTheme.buttonBorderTint)
            .controlSize(.small)

            Button("Test Connection") {
                testWhoop()
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(isTestingWhoop || isSyncingWhoop)

            Button(action: { syncWhoop() }) {
                HStack(spacing: 4) {
                    Image(systemName: "arrow.triangle.2.circlepath")
                    Text(isSyncingWhoop ? "Syncing..." : "Sync Now")
                }
            }
            .buttonStyle(.bordered)
            .controlSize(.small)
            .disabled(isSyncingWhoop || isTestingWhoop)
            .help("Force an immediate WHOOP 4.0 telemetry sync")
        }
    }

    private var whoopCallbackView: some View {
        HStack(spacing: 4) {
            Text("Callback:")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
            Text("https://localhost:8977/callback")
                .font(.cadenceSystem(size: 10.5, weight: .medium, design: .monospaced))
                .foregroundColor(.cyan)
            Button(action: {
                NSPasteboard.general.clearContents()
                NSPasteboard.general.setString("https://localhost:8977/callback", forType: .string)
            }) {
                Image(systemName: "doc.on.doc")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
            }
            .buttonStyle(.plain)
            .help("Copy OAuth2 Callback URL")
        }
    }
}
