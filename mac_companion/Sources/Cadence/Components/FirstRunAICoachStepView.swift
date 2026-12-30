import SwiftUI

/// Step 4 for FirstRunOnboardingSheet: AI Curation Engine (Cloud, Local LLM, or Zero-Key Smart DJ) & Theme Palette.
struct FirstRunAICoachStepView: View {
    @ObservedObject var state: AppStateManager
    @Binding var selectedAiProvider: String
    @Binding var geminiKey: String
    @Binding var openaiKey: String
    @Binding var claudeKey: String
    @Binding var localLlmUrl: String
    @Binding var localLlmKey: String
    @Binding var selectedTheme: ThemePalette

    var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            VStack(alignment: .leading, spacing: 4) {
                Text("AI Curation Engine & Theme Palette")
                    .font(.system(size: 14, weight: .bold))
                Text("Choose a cloud AI model, a local LLM server (LM Studio / Ollama), or Zero-Key Smart DJ.")
                    .font(.system(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }

            VStack(alignment: .leading, spacing: 10) {
                VStack(alignment: .leading, spacing: 6) {
                    Text("Curation Engine:")
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(.cadenceSecondaryText)
                    Picker("", selection: $selectedAiProvider) {
                        Text("Gemini").tag("gemini")
                        Text("OpenAI").tag("openai")
                        Text("Claude").tag("anthropic")
                        Text("Local LLM").tag("local")
                        Text("Smart DJ").tag("smart_dj")
                    }
                    .pickerStyle(.segmented)
                    .labelsHidden()
                }

                providerDetailView

                Divider().opacity(0.4)

                Text("Acoustic Palette Preview")
                    .font(.system(size: 11, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)

                ThemePreviewCard(palette: selectedTheme)

                ScrollView(.horizontal, showsIndicators: false) {
                    HStack(spacing: 8) {
                        ForEach(ThemePalette.allBuiltInPresets) { preset in
                            Button(action: {
                                selectedTheme = preset
                                state.currentTheme = preset
                            }) {
                                HStack(spacing: 6) {
                                    Circle().fill(preset.primaryAccent).frame(width: 8, height: 8)
                                    Text(preset.displayName)
                                        .font(.system(size: 10.5, weight: selectedTheme.id == preset.id ? .bold : .medium))
                                }
                                .padding(.horizontal, 8)
                                .padding(.vertical, 4)
                                .background(selectedTheme.id == preset.id ? preset.actionTint.opacity(0.2) : Color.primary.opacity(0.06))
                                .themePill(theme: selectedTheme)
                            }
                            .buttonStyle(.plain)
                        }
                    }
                }
            }
        }
    }

    @ViewBuilder
    private var providerDetailView: some View {
        switch selectedAiProvider {
        case "local":
            VStack(alignment: .leading, spacing: 8) {
                HStack(spacing: 8) {
                    Text("Server URL:")
                        .font(.system(size: 10.5))
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                        .fixedSize()
                    TextField("http://127.0.0.1:1234/v1", text: $localLlmUrl)
                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                        .controlSize(.small)
                }
                HStack(spacing: 8) {
                    Text("API Key (Optional):")
                        .font(.system(size: 10.5))
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                        .fixedSize()
                    SecureField("Optional bearer token for LM Studio / Ollama", text: $localLlmKey)
                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                        .controlSize(.small)
                }
                Text("Runs $0 private curation, liner notes, and library search against your own OpenAI-compatible local server.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        case "smart_dj":
            HStack(alignment: .top, spacing: 8) {
                Image(systemName: "waveform.path.ecg")
                    .foregroundColor(selectedTheme.actionTint)
                    .font(.system(size: 13))
                    .padding(.top, 1)
                Text("No API key required. Continuum curates immediately using your library's loudness, BPM, Camelot keys, moods, and genres. You can add cloud or local LLMs anytime in Settings.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
            .padding(9)
            .frame(maxWidth: .infinity, alignment: .leading)
            .background(selectedTheme.insetFill)
            .cornerRadius(7)
        default:
            HStack(spacing: 8) {
                Text("\(LLMProvider.label(selectedAiProvider)) Key:")
                    .font(.system(size: 10.5))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .fixedSize()
                SecureField(
                    ["openai": "OpenAI API Key", "anthropic": "Anthropic API Key (sk-ant-...)"][selectedAiProvider] ?? "AI Studio API Key",
                    text: selectedAiProvider == "openai" ? $openaiKey : (selectedAiProvider == "anthropic" ? $claudeKey : $geminiKey)
                )
                .textFieldStyle(NeutralRoundedTextFieldStyle())
                .controlSize(.small)
            }
        }
    }
}
