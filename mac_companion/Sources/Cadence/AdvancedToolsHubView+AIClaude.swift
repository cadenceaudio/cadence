import SwiftUI

// Claude (Anthropic) provider card, shown beside the Gemini and OpenAI cards.
extension AdvancedToolsHubView {
    @ViewBuilder
    var aiClaudeCard: some View {
        let keySaved = !anthropicKey.isEmpty || state.anthropic.keyPresent
        SettingsBubbleCard(
            title: "Anthropic (Claude Models)",
            subtitle: "Use Claude as your default curator or as a Dual Shootout partner. Pay-per-token API key.",
            icon: "brain.head.profile",
            accentColor: .orange
        ) {
            VStack(alignment: .leading, spacing: 12) {
                HStack {
                    Toggle("Enable Claude", isOn: $enableAnthropic)
                        .toggleStyle(.switch)
                    Spacer()
                    if enableAnthropic && keySaved {
                        providerBadge("Active", color: .green, bold: true)
                    } else if !enableAnthropic && keySaved {
                        providerBadge("Disabled (Key Saved)", color: .secondary, bold: false)
                    }
                }

                if enableAnthropic {
                    Divider()

                    Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                        GridRow {
                            Text("Claude API Key:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            HStack {
                                SecretFieldRow(key: "ANTHROPIC_API_KEY", placeholder: "sk-ant-...", text: $anthropicKey)
                                ConnectionTestButton(
                                    title: "Test Claude Key",
                                    iconName: "brain.head.profile",
                                    isTesting: isTestingAi,
                                    onTest: { testAi(provider: "anthropic") }
                                )
                            }
                        }
                        GridRow {
                            Text("Claude Model:")
                                .lineLimit(1)
                                .frame(width: 140, alignment: .leading)
                            ProviderModelPicker(provider: "anthropic", selection: $anthropicModel)
                        }
                        GridRow {
                            Color.clear.frame(width: 140, height: 0)
                            Text("Create a key at console.anthropic.com. Continuum sends only the candidate track list and your prompt; no listening history or health data leaves your Mac. Costs are estimates based on a typical mix.")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                                .fixedSize(horizontal: false, vertical: true)
                        }
                    }
                }
            }
        }
    }

    private func providerBadge(_ text: String, color: Color, bold: Bool) -> some View {
        Text(text)
            .font(.cadenceSystem(size: 9.5, weight: bold ? .bold : .medium))
            .lineLimit(1)
            .fixedSize()
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(color.opacity(bold ? 0.15 : 0.12))
            .foregroundColor(color)
            .cornerRadius(4)
    }
}
