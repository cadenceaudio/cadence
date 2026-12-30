import SwiftUI

// Section 1: AI Curators & Models (moved out of AdvancedToolsWindowController.swift).
extension AdvancedToolsHubView {
    // MARK: - Section 1: AI Curators & Models

    var aiCuratorsSectionView: some View {
        ScrollView {
            VStack(spacing: 16) {
                aiPrimaryEngineCard
                aiModelsCard
                aiConnectionTestCard
                aiClaudeCard
                aiLocalLLMCard
                aiTestMessageBanner
                aiUsageAndQuotaCard
            }
            .padding(20)
        }
    }

    @ViewBuilder
    var aiPrimaryEngineCard: some View {
        SettingsBubbleCard(
            title: "Primary AI Curation Engine",
            subtitle: "Select your preferred cloud LLM provider, or leave keys blank to use the offline Local Sonic DJ.",
            icon: "sparkles",
            accentColor: state.currentTheme.actionTint,
            actions: { HelpSheetButton(state: state, topic: .aiCurators) }
        ) {
            VStack(alignment: .leading, spacing: 12) {
                Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 12) {
                    GridRow {
                        Text("AI Engine:").frame(width: 140, alignment: .leading)
                        Picker("", selection: $aiProvider) {
                            Text("Gemini (Default)").tag("gemini").help("Google Gemini. Free tier available in AI Studio.")
                            Text("ChatGPT").tag("openai").help("OpenAI ChatGPT. Pay-per-token API.")
                            Text("Claude").tag("anthropic").help("Anthropic Claude. Pay-per-token API.")
                            Text("Local LLM").tag("local").help("Local OpenAI-compatible server (LM Studio / Ollama).")
                        }
                        .labelsHidden()
                        .pickerStyle(.segmented)
                    }

                    ProviderComparisonTable(state: state, defaultProvider: aiProvider)
                        .gridCellColumns(2)

                    Divider().gridCellColumns(2)

                    GridRow {
                        Text("Vibe Studio Layout:").frame(width: 140, alignment: .leading)
                        Picker("", selection: Binding(
                            get: { AppLayoutConfig.shared.vibeViewStyle },
                            set: { AppLayoutConfig.shared.setVibeViewStyle($0) }
                        )) {
                            ForEach(VibePresetViewStyle.allCases) { style in
                                Text(style.displayName).tag(style)
                            }
                        }
                        .labelsHidden()
                        .pickerStyle(.segmented)
                    }

                    GridRow {
                        Text("Sonic Bridges:").frame(width: 140, alignment: .leading)
                        HStack(spacing: 16) {
                            Picker("", selection: Binding(
                                get: { state.sonicBridgeMode },
                                set: { state.setSonicBridgeMode($0) }
                            )) {
                                Text("Off").tag("off")
                                Text("Subtle (Max 2)").tag("subtle")
                                Text("Balanced (Max 3)").tag("balanced")
                                Text("Expressive (Max 6)").tag("expressive")
                                Text("Flow Reorder + Bridge").tag("acoustic_flow")
                            }
                            .labelsHidden()
                            .pickerStyle(.menu)
                            .frame(width: 210, alignment: .leading)
                            SonicBridgesToggle()
                            Spacer(minLength: 0)
                        }
                    }

                    GridRow {
                        Text("Bridge Method (AI DJ):").frame(width: 140, alignment: .leading)
                        HStack(spacing: 0) {
                            SonicBridgeMethodPicker(width: 230)
                            Spacer(minLength: 0)
                        }
                    }
                    GridRow {
                        Color.clear.frame(width: 140, height: 0)
                        Text(SonicBridgeMethodPicker.explanation)
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    GridRow {
                        Text("Cohesion:").frame(width: 140, alignment: .leading)
                        HStack(spacing: 0) {
                            CohesionPicker(width: 230)
                            SonicMapToggle().padding(.leading, 12)
                            Spacer(minLength: 0)
                        }
                    }
                    GridRow {
                        Color.clear.frame(width: 140, height: 0)
                        Text(CohesionPicker.explanation + " " + SonicMapToggle.explanation)
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    GridRow {
                        Text("Curation Method:").frame(width: 140, alignment: .leading)
                        HStack(spacing: 6) {
                            CurationMethodPicker(domain: .ai, width: 230)
                            CurationMethodInfoButton(domain: .ai, state: state)
                            Spacer(minLength: 0)
                        }
                    }
                    GridRow {
                        Color.clear.frame(width: 140, height: 0)
                        Text(CurationMethodPicker.Domain.ai.explanation)
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    GridRow {
                        Text("Tempo & Key:").frame(width: 140, alignment: .leading)
                        HStack(spacing: 8) {
                            TempoAlignmentPicker(width: 155)
                            BpmTargetPresetPicker(width: 205)
                            Spacer(minLength: 0)
                        }
                    }
                    GridRow {
                        Color.clear.frame(width: 140, height: 0)
                        Text(TempoAlignmentPicker.explanation + " " + BpmTargetPresetPicker.explanation)
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }

                VStack(alignment: .leading, spacing: 6) {
                    HStack {
                        Toggle("Default to Dual A/B Shootout", isOn: $defaultDualCompare)
                            .toggleStyle(.switch)
                        Spacer()
                        if state.hasDualLLMCapability {
                            Text("Active (\(state.configuredLLMNames.count) LLMs Enabled)")
                                .font(.cadenceSystem(size: 9.5, weight: .bold))
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2)
                                .background(Color.green.opacity(0.15))
                                .foregroundColor(.green)
                                .cornerRadius(4)
                        } else {
                            let activeName = state.configuredLLMNames.first ?? "None"
                            Text("Standby (Single active: \(activeName))")
                                .font(.cadenceSystem(size: 9.5, weight: .medium))
                                .padding(.horizontal, 6)
                                .padding(.vertical, 2)
                                .background(Color.secondary.opacity(0.12))
                                .foregroundColor(.cadenceSecondaryText)
                                .cornerRadius(4)
                        }
                    }
                    if state.hasDualLLMCapability {
                        HStack {
                            Text("Shootout Partner:")
                                .frame(width: 140, alignment: .leading)
                            Picker("", selection: $shootoutPartner) {
                                Text("Automatic").tag("")
                                ForEach(LLMProvider.all.filter { $0.tag != aiProvider }, id: \.tag) { Text($0.name).tag($0.tag) }
                            }
                            .labelsHidden()
                            .pickerStyle(.menu)
                            .frame(width: 210, alignment: .leading)
                        }
                    }
                    Text("Automatic pairs your default engine with the next enabled provider (Gemini, then ChatGPT, then Claude, then Local LLM).")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                    Text("When two or more providers are enabled, interactive playlists (Quick Vibes, Custom Mood Studio, Fit, and Manual Flow) generate parallel A/B mixes: your default engine plus one partner, with an unbiased comparison from the third provider when available. At most two are queried. Scheduled background daily mixes remain single-model to conserve quota.")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }

                Label("Smart Local Fallback: If your AI API key is left blank, disabled, or unreachable offline, Continuum automatically uses the built-in Smart Mood DJ with your local catalog, ratings, and Sonic Analysis.", systemImage: "info.circle")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
            }
        }
    }

    @ViewBuilder
    var aiModelsCard: some View {
        SettingsBubbleCard(
            title: "Google AI Studio (Gemini Flash Lineup)",
            subtitle: "Fast, low-cost, high-context models ideal for 250+ track candidate pools.",
            icon: "sparkle",
            accentColor: .cyan
        ) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Toggle("Enable Gemini", isOn: $enableGemini)
                        .toggleStyle(.switch)
                    Spacer()
                    if enableGemini && (!geminiKey.isEmpty || state.geminiKeyPresent) {
                        Text("Active")
                            .font(.cadenceSystem(size: 9.5, weight: .bold))
                            .lineLimit(1)
                            .fixedSize()
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(Color.green.opacity(0.15))
                            .foregroundColor(.green)
                            .cornerRadius(4)
                    } else if !enableGemini && (!geminiKey.isEmpty || state.geminiKeyPresent) {
                        Text("Disabled (Key Saved)")
                            .font(.cadenceSystem(size: 9.5, weight: .medium))
                            .lineLimit(1)
                            .fixedSize()
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(Color.secondary.opacity(0.12))
                            .foregroundColor(.cadenceSecondaryText)
                            .cornerRadius(4)
                    }
                }

                if enableGemini {
                    Divider()

                    Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                        GridRow {
                            Text("Gemini API Key:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            HStack {
                                SecretFieldRow(key: "GEMINI_API_KEY", placeholder: "AIzaSy... or AQ...", text: $geminiKey)
                                ConnectionTestButton(
                                    title: "Test Gemini Key",
                                    iconName: "sparkle",
                                    isTesting: isTestingAi,
                                    onTest: { testAi(provider: "gemini") }
                                )
                            }
                        }

                        GridRow {
                            Text("Gemini Model:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            ProviderModelPicker(provider: "gemini", selection: $aiModel)
                        }

                        GridRow {
                            Color.clear.frame(width: 140, height: 0)
                            Text("✨ Free Tier: All Gemini Flash models include 1,500 free requests/day with no billing required in Google AI Studio. Costs shown reflect pay-as-you-go rates if a Google Cloud billing account is linked.")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder
    var aiConnectionTestCard: some View {
        SettingsBubbleCard(
            title: "OpenAI (ChatGPT Models)",
            subtitle: "Configure OpenAI for primary curation or Dual Shootout A/B comparison against Gemini.",
            icon: "cpu",
            accentColor: .purple
        ) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Toggle("Enable OpenAI", isOn: $enableOpenai)
                        .toggleStyle(.switch)
                    Spacer()
                    if enableOpenai && (!openaiKey.isEmpty || state.openaiKeyPresent) {
                        Text("Active")
                            .font(.cadenceSystem(size: 9.5, weight: .bold))
                            .lineLimit(1)
                            .fixedSize()
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(Color.green.opacity(0.15))
                            .foregroundColor(.green)
                            .cornerRadius(4)
                    } else if !enableOpenai && (!openaiKey.isEmpty || state.openaiKeyPresent) {
                        Text("Disabled (Key Saved)")
                            .font(.cadenceSystem(size: 9.5, weight: .medium))
                            .lineLimit(1)
                            .fixedSize()
                            .padding(.horizontal, 6)
                            .padding(.vertical, 2)
                            .background(Color.secondary.opacity(0.12))
                            .foregroundColor(.cadenceSecondaryText)
                            .cornerRadius(4)
                    }
                }

                if enableOpenai {
                    Divider()

                    Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                        GridRow {
                            Text("OpenAI API Key:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            HStack {
                                SecretFieldRow(key: "OPENAI_API_KEY", placeholder: "sk-proj-... or personal key", text: $openaiKey)
                                ConnectionTestButton(
                                    title: "Test OpenAI Key",
                                    iconName: "cpu",
                                    isTesting: isTestingAi,
                                    onTest: { testAi(provider: "openai") }
                                )
                            }
                        }

                        GridRow {
                            Text("ChatGPT Model:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            ProviderModelPicker(provider: "openai", selection: $openaiModel)
                        }

                        GridRow {
                            Color.clear.frame(width: 140, height: 0)
                            Text("o3-mini deliberates over candidate track tags and tempo progressions to prevent genre drift. GPT-4o Mini provides near-zero-cost fast curation with calibrated temperature guardrails.")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder
    var aiTestMessageBanner: some View {
        if !testAiMessage.isEmpty {
            HStack(spacing: 6) {
                Image(systemName: testAiSuccess == true ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                LinkifiedText(testAiMessage)
                    .font(.caption)
            }
            .foregroundColor(testAiSuccess == true ? .green : .red)
            .padding(.horizontal, 8)
        }
    }

    var dailyCapFraction: CGFloat {
        let lim = state.aiDailyRequestLimit
        guard lim > 0 else { return 0.15 }
        return min(1.0, CGFloat(state.aiUsage.todayRequests) / CGFloat(lim))
    }

    var dailyCapColor: Color {
        let lim = state.aiDailyRequestLimit
        guard lim > 0 else { return .green }
        let ratio = Double(state.aiUsage.todayRequests) / Double(lim)
        if ratio >= 0.90 { return .red }
        if ratio >= 0.70 { return .orange }
        return .green
    }

    func formatCompactTokens(_ count: Int) -> String {
        if count >= 1_000_000 {
            return String(format: "%.2fM", Double(count) / 1_000_000.0)
        } else if count >= 1_000 {
            return String(format: "%.1fk", Double(count) / 1_000.0)
        }
        return "\(count)"
    }
}
