import SwiftUI

/// OpenAI-compatible Local LLM (LM Studio / Ollama / vLLM) provider card in Settings › AI Curators.
extension AdvancedToolsHubView {
    @ViewBuilder
    var aiLocalLLMCard: some View {
        let urlSet = !localLlmBaseUrl.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        let modelSet = !localLlmModel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
        let configured = urlSet && modelSet

        SettingsBubbleCard(
            title: "Local LLM (LM Studio / OpenAI-Compatible)",
            subtitle: "Run a local model on your Mac Studio or LAN server for $0/mix, fallback, or Cloud ↔ Local shootouts.",
            icon: "desktopcomputer",
            accentColor: .purple
        ) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Toggle("Enable Local LLM", isOn: $enableLocalLlm)
                        .toggleStyle(.switch)
                    Spacer()
                    if enableLocalLlm && configured {
                        localBadge("Active", color: .green, bold: true)
                    } else if !enableLocalLlm && configured {
                        localBadge("Disabled (Configured)", color: .secondary, bold: false)
                    }
                }

                if enableLocalLlm {
                    Divider()

                    Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                        GridRow {
                            Text("Base URL:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            HStack {
                                TextField("http://macstudio.home.internal:1234/v1", text: $localLlmBaseUrl)
                                    .textFieldStyle(NeutralRoundedTextFieldStyle())
                                ConnectionTestButton(
                                    title: "Test Local LLM",
                                    iconName: "desktopcomputer",
                                    isTesting: isTestingAi,
                                    onTest: { testLocalLlm() }
                                )
                            }
                        }

                        GridRow {
                            Text("Model ID:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            VStack(alignment: .leading, spacing: 6) {
                                TextField("qwen/qwen3-next-80b", text: $localLlmModel)
                                    .textFieldStyle(NeutralRoundedTextFieldStyle())
                                ProviderModelPicker(provider: "local", selection: $localLlmModel)
                            }
                        }

                        GridRow {
                            Text("API Key (Optional):")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            SecretFieldRow(key: "LOCAL_LLM_API_KEY", placeholder: "Optional bearer token", text: $localLlmApiKey)
                        }

                        GridRow {
                            Text("Timeout & Pool Cap:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            HStack(spacing: 12) {
                                HStack(spacing: 4) {
                                    TextField("150", text: $localLlmTimeout)
                                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                                        .frame(width: 64)
                                    Text("s timeout")
                                        .font(.caption)
                                        .foregroundColor(.cadenceSecondaryText)
                                }
                                HStack(spacing: 4) {
                                    TextField("120", text: $localLlmCandidateCap)
                                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                                        .frame(width: 64)
                                    Text("max tracks")
                                        .font(.caption)
                                        .foregroundColor(.cadenceSecondaryText)
                                }
                                Spacer(minLength: 0)
                            }
                        }

                        GridRow {
                            Text("Reasoning Level:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            VStack(alignment: .leading, spacing: 4) {
                                Picker("", selection: $localLlmReasoningEffort) {
                                    Text("Off (Fastest)").tag("off")
                                    Text("Low (Recommended)").tag("low")
                                    Text("Server Default").tag("default")
                                }
                                .labelsHidden()
                                .pickerStyle(.menu)
                                .frame(width: 190, alignment: .leading)
                                Text("Lowers internal thinking tokens on reasoning models (Gemma 4, Qwen, GPT-OSS) for faster curation and benchmarks.")
                                    .font(.caption2)
                                    .foregroundColor(.cadenceSecondaryText)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }

                        GridRow {
                            Color.clear.frame(width: 140, height: 0)
                            Text("Continuum probes /v1/models (2.5s) before curating; if your local server is offline or asleep, single runs and shootouts automatically fall back to your cloud provider without erroring.")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            }
        }
    }

    private func localBadge(_ text: String, color: Color, bold: Bool) -> some View {
        Text(text)
            .font(.cadenceSystem(size: 9.5, weight: bold ? .bold : .medium))
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(color.opacity(0.14))
            .foregroundColor(color)
            .cornerRadius(4)
    }

    func testLocalLlm() {
        let url = localLlmBaseUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        let model = localLlmModel.trimmingCharacters(in: .whitespacesAndNewlines)
        let key = localLlmApiKey.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !url.isEmpty else {
            testAiSuccess = false
            testAiMessage = "Enter a Local LLM Base URL first."
            return
        }
        isTestingAi = true
        testAiSuccess = nil
        testAiMessage = "Testing Local LLM connection..."
        DispatchQueue.global(qos: .userInitiated).async {
            // Save URL/model/enable first so Python's test_local_llm_connection reads the latest values.
            var batch: [String: String] = [
                "LOCAL_LLM_BASE_URL": url,
                "ENABLE_LOCAL_LLM": enableLocalLlm ? "true" : "false",
                "LOCAL_LLM_REASONING_EFFORT": localLlmReasoningEffort,
            ]
            if !model.isEmpty { batch["LOCAL_LLM_MODEL"] = model }
            if !key.isEmpty { batch["LOCAL_LLM_API_KEY"] = key }
            StorageManager.shared.saveBatch(batch) { _ in
                DispatchQueue.global(qos: .userInitiated).async {
                    var args = ["cli_actions.py", "--test-ai", "--provider", "local"]
                    if !model.isEmpty { args.append(contentsOf: ["--model", model]) }
                    let res = AppStateManager.runPythonSync(repoPath: state.repoPath, arguments: args)
                    let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
                    DispatchQueue.main.async {
                        isTestingAi = false
                        if let ok = json["success"] as? Bool, ok {
                            testAiSuccess = true
                            testAiMessage = json["message"] as? String ?? "Connected to Local LLM"
                            if localLlmModel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty,
                               let models = json["models"] as? [String],
                               let firstModel = models.first, !firstModel.isEmpty {
                                localLlmModel = firstModel
                                StorageManager.shared.setEnvValue(key: "LOCAL_LLM_MODEL", value: firstModel)
                            }
                            ModelCatalogService.shared.refresh(force: true)
                            state.refreshStatus()
                        } else {
                            testAiSuccess = false
                            testAiMessage = json["error"] as? String ?? "Local LLM connection failed"
                        }
                    }
                }
            }
        }
    }
}
