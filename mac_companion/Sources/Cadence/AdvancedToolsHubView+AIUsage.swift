import SwiftUI

// AI usage and quota card (moved out of AdvancedToolsWindowController.swift).
extension AdvancedToolsHubView {
    @ViewBuilder
    var aiUsageAndQuotaCard: some View {
        // Card 4: LLM Usage, Quotas & Guardrails Overview
        SettingsBubbleCard(
            title: "LLM Usage, Quotas & Guardrails",
            subtitle: "Live token telemetry, provider rate-limit headers, estimated API value, and daily request caps.",
            icon: "gauge.with.dots.needle.bottom.50percent",
            accentColor: .green
        ) {
            VStack(alignment: .leading, spacing: 14) {
                // 3-Column KPI Strip
                HStack(spacing: 12) {
                    // KPI 1: Today's Requests & Progress Bar
                    VStack(alignment: .leading, spacing: 5) {
                        HStack(spacing: 4) {
                            Image(systemName: "bolt.horizontal.circle")
                                .font(.cadenceSystem(size: 11))
                                .foregroundColor(dailyCapColor)
                            Text("TODAY'S REQUESTS")
                                .font(.cadenceSystem(size: 9.5, weight: .bold))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        HStack(alignment: .firstTextBaseline, spacing: 4) {
                            Text("\(state.aiUsage.todayRequests)")
                                .font(.cadenceSystem(size: 16, weight: .bold, design: .monospaced))
                            Text(state.aiDailyRequestLimit > 0 ? "/ \(state.aiDailyRequestLimit) cap" : "/ Unlimited")
                                .font(.cadenceSystem(size: 11))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        GeometryReader { geo in
                            ZStack(alignment: .leading) {
                                RoundedRectangle(cornerRadius: 3)
                                    .fill(Color.primary.opacity(0.08))
                                    .frame(height: 5)
                                RoundedRectangle(cornerRadius: 3)
                                    .fill(dailyCapColor)
                                    .frame(width: max(4, geo.size.width * dailyCapFraction), height: 5)
                            }
                        }
                        .frame(height: 5)
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 8).fill(state.currentTheme.cardSurface))
                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))

                    // KPI 2: 30-Day & Today's Token Volume
                    VStack(alignment: .leading, spacing: 5) {
                        HStack(spacing: 4) {
                            Image(systemName: "number.circle")
                                .font(.cadenceSystem(size: 11))
                                .foregroundColor(.cyan)
                            Text("30-DAY TOKEN VOLUME")
                                .font(.cadenceSystem(size: 9.5, weight: .bold))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Text("\(formatCompactTokens(state.aiUsage.days30Tokens)) tokens")
                            .font(.cadenceSystem(size: 16, weight: .bold, design: .monospaced))
                        Text("\(formatCompactTokens(state.aiUsage.todayTokens)) used today • \(state.aiUsage.days30Requests) total calls")
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(.cadenceSecondaryText)
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 8).fill(state.currentTheme.cardSurface))
                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))

                    // KPI 3: Estimated 30-Day API Cost
                    VStack(alignment: .leading, spacing: 5) {
                        HStack(spacing: 4) {
                            Image(systemName: "dollarsign.circle")
                                .font(.cadenceSystem(size: 11))
                                .foregroundColor(.green)
                            Text("EST. 30-DAY API COST")
                                .font(.cadenceSystem(size: 9.5, weight: .bold))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Text(String(format: "$%.4f", state.aiUsage.days30CostUsd))
                            .font(.cadenceSystem(size: 16, weight: .bold, design: .monospaced))
                            .foregroundColor(.green)
                        Text(String(format: "Today: $%.4f • Flash Free-Tier Eligible", state.aiUsage.todayCostUsd))
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(.cadenceSecondaryText)
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .leading)
                    .background(RoundedRectangle(cornerRadius: 8).fill(state.currentTheme.cardSurface))
                    .overlay(RoundedRectangle(cornerRadius: 8).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
                }

                Divider().opacity(0.5)

                // Live Provider Rate-Limit Snapshot
                VStack(alignment: .leading, spacing: 6) {
                    Text("LIVE PROVIDER RATE-LIMIT SNAPSHOT")
                        .font(.cadenceSystem(size: 9.5, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)

                    HStack(spacing: 8) {
                        Image(systemName: "sparkles")
                            .font(.cadenceSystem(size: 10.5))
                            .foregroundColor(.cyan)
                            .frame(width: 16)
                        Text("Google Gemini (\(aiModel)):")
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                        Text("\(state.aiUsage.todayRequests) / \(state.aiUsage.geminiReferenceRpd) Free-Tier RPD Reference")
                            .font(.cadenceSystem(size: 11, design: .monospaced))
                            .foregroundColor(.cadenceSecondaryText)
                        Spacer()
                        if state.aiUsage.today429Hits > 0 {
                            HStack(spacing: 3) {
                                Image(systemName: "clock.badge.exclamationmark")
                                    .font(.cadenceSystem(size: 9.5))
                                Text("\(state.aiUsage.today429Hits) Rate-Limit Fallback(s) Today")
                                    .font(.cadenceSystem(size: 9.5, weight: .semibold))
                            }
                            .foregroundColor(.orange)
                        } else {
                            HStack(spacing: 3) {
                                Image(systemName: "checkmark.circle.fill")
                                    .font(.cadenceSystem(size: 9.5))
                                Text("Quota Healthy")
                                    .font(.cadenceSystem(size: 9.5, weight: .semibold))
                            }
                            .foregroundColor(.green)
                        }
                    }

                    HStack(spacing: 8) {
                        Image(systemName: "cpu")
                            .font(.cadenceSystem(size: 10.5))
                            .foregroundColor(.purple)
                            .frame(width: 16)
                        Text("OpenAI (\(openaiModel)):")
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                        if state.aiUsage.openaiLimitRequests > 0 || state.aiUsage.openaiLimitTokens > 0 {
                            Text("\(state.aiUsage.openaiRemainingRequests)/\(state.aiUsage.openaiLimitRequests) RPM rem • \(formatCompactTokens(state.aiUsage.openaiRemainingTokens))/\(formatCompactTokens(state.aiUsage.openaiLimitTokens)) TPM rem")
                                .font(.cadenceSystem(size: 11, design: .monospaced))
                                .foregroundColor(.cadenceSecondaryText)
                        } else {
                            Text("Live x-ratelimit-* headers populate automatically after first OpenAI call")
                                .font(.cadenceSystem(size: 10.5))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Spacer()
                    }

                    if enableLocalLlm || state.aiUsage.days30LocalRequests > 0 || state.aiUsage.models.contains(where: { $0.provider == "local" }) {
                        let localLabel = !localLlmModel.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                            ? localLlmModel
                            : (!state.aiUsage.localActiveModel.isEmpty ? state.aiUsage.localActiveModel : "Not selected")
                        HStack(spacing: 8) {
                            Image(systemName: "desktopcomputer")
                                .font(.cadenceSystem(size: 10.5))
                                .foregroundColor(.purple)
                                .frame(width: 16)
                            Text("Local LLM (\(localLabel)):")
                                .font(.cadenceSystem(size: 11, weight: .semibold))
                            Text("\(state.aiUsage.todayLocalRequests) reqs today • \(formatCompactTokens(state.aiUsage.todayLocalTokens)) tok")
                                .font(.cadenceSystem(size: 11, design: .monospaced))
                                .foregroundColor(.cadenceSecondaryText)
                                .lineLimit(1)
                            Spacer()
                            HStack(spacing: 3) {
                                Image(systemName: "checkmark.circle.fill")
                                    .font(.cadenceSystem(size: 9.5))
                                Text("Local · $0 / No Limit")
                                    .font(.cadenceSystem(size: 9.5, weight: .semibold))
                            }
                            .foregroundColor(.green)
                        }
                    }
                }

                // Per-Model Breakdown (Last 30 Days)
                if !state.aiUsage.models.isEmpty {
                    Divider().opacity(0.5)

                    VStack(alignment: .leading, spacing: 6) {
                        Text("PER-MODEL USAGE BREAKDOWN (LAST 30 DAYS)")
                            .font(.cadenceSystem(size: 9.5, weight: .bold))
                            .foregroundColor(.cadenceSecondaryText)

                        ForEach(state.aiUsage.models) { item in
                            HStack(spacing: 10) {
                                Image(systemName: ["openai": "cpu", "anthropic": "brain", "local": "desktopcomputer"][item.provider] ?? "sparkles")
                                    .font(.cadenceSystem(size: 10.5))
                                    .foregroundColor(["openai": Color.purple, "anthropic": .orange, "local": .purple][item.provider] ?? .cyan)
                                    .frame(width: 16)
                                Text(item.model)
                                    .font(.cadenceSystem(size: 11.5, weight: .semibold, design: .monospaced))
                                    .lineLimit(1)
                                Spacer()
                                Text("\(item.requests) reqs")
                                    .font(.cadenceSystem(size: 10.5, design: .monospaced))
                                    .foregroundColor(.cadenceSecondaryText)
                                    .lineLimit(1)
                                    .fixedSize(horizontal: true, vertical: false)
                                    .frame(minWidth: 68, alignment: .trailing)
                                Text("\(formatCompactTokens(item.totalTokens)) tok")
                                    .font(.cadenceSystem(size: 10.5, design: .monospaced))
                                    .foregroundColor(.cadenceSecondaryText)
                                    .lineLimit(1)
                                    .fixedSize(horizontal: true, vertical: false)
                                    .frame(minWidth: 82, alignment: .trailing)
                                Text(String(format: "$%.4f", item.estimatedCostUsd))
                                    .font(.cadenceSystem(size: 10.5, weight: .medium, design: .monospaced))
                                    .foregroundColor(.primary)
                                    .lineLimit(1)
                                    .fixedSize(horizontal: true, vertical: false)
                                    .frame(minWidth: 68, alignment: .trailing)
                                Text(item.lastStatus == "rate_limited" ? "429 Cooldown" : "Healthy")
                                    .font(.cadenceSystem(size: 9, weight: .bold))
                                    .padding(.horizontal, 6)
                                    .padding(.vertical, 2)
                                    .background(
                                        RoundedRectangle(cornerRadius: 4)
                                            .fill((item.lastStatus == "rate_limited" ? Color.orange : Color.green).opacity(0.16))
                                    )
                                    .foregroundColor(item.lastStatus == "rate_limited" ? .orange : .green)
                            }
                            .padding(.vertical, 2)
                        }
                    }
                }

                Divider().opacity(0.5)

                // Guardrail Footer: Daily Cloud DJ Cap & Reset
                HStack(spacing: 12) {
                    Text("Daily Cloud DJ Cap:")
                        .frame(width: 140, alignment: .leading)
                    Picker("", selection: Binding(
                        get: { state.aiDailyRequestLimit },
                        set: { state.setAiDailyRequestLimit($0) }
                    )) {
                        Text("25 requests / day (Conservative)").tag(25)
                        Text("100 requests / day (Recommended)").tag(100)
                        Text("250 requests / day (Heavy)").tag(250)
                        Text("500 requests / day (Gemini Free-Tier RPD)").tag(500)
                        Text("Unlimited (No Local Cap)").tag(0)
                    }
                    .labelsHidden()
                    .pickerStyle(.menu)
                    .frame(width: 250, alignment: .leading)

                    Spacer()

                    Button(action: {
                        state.refreshStatus()
                    }) {
                        HStack(spacing: 4) {
                            Image(systemName: "arrow.clockwise")
                            Text("Refresh")
                        }
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)

                    Button(action: {
                        state.resetAiUsage()
                    }) {
                        HStack(spacing: 4) {
                            Image(systemName: "arrow.counterclockwise")
                            Text("Reset Usage Stats")
                        }
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }

                Label("Automatic Quota Guardrail: When your daily request cap is reached, Continuum automatically switches to the zero-cost Local Sonic DJ for the remainder of the day.", systemImage: "shield.lefthalf.filled")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
            }
        }
    }
}
