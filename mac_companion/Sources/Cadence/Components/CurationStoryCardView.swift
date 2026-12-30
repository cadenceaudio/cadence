import SwiftUI

extension PendingPlaylistSummary {
    /// Sonic Depth / Song Path mixes: every track is a sound match, so bridge, biometric and skip cards don't apply.
    var isJourney: Bool { origin == "sonic_depth" || origin == "song_path" }
}

// MARK: - Curator Intelligence & Provenance View

struct CurationStoryCardView: View {
    let prov: CurationProvenanceDTO
    let theme: AppTheme
    /// Sonic Depth / Song Path: every track is a sound match, so only the sound and volume cards apply.
    var isJourney: Bool = false
    @State private var isExpanded: Bool = true

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            // Header Bar
            HStack(spacing: 6) {
                Button(action: {
                    withAnimation(.easeInOut(duration: 0.2)) {
                        isExpanded.toggle()
                    }
                }) {
                    HStack(spacing: 6) {
                        Image(systemName: "sparkles.rectangle.stack")
                            .font(.cadenceSystem(size: 11, weight: .bold))
                            .foregroundColor(theme.actionTint)
                        Text("CURATOR INTELLIGENCE & DATA SOURCES")
                            .font(.cadenceSystem(size: 10.5, weight: .bold))
                            .foregroundColor(theme.actionTint)
                    }
                }
                .buttonStyle(.plain)

                Spacer()

                Button(action: {
                    CurationProvenanceWindowController.shared.show(provenance: prov, playlistTitle: "Current Curation Audit")
                }) {
                    HStack(spacing: 4) {
                        Image(systemName: "chart.line.uptrend.xyaxis")
                            .font(.cadenceSystem(size: 9))
                        Text(prov.modules.isEmpty ? "View Provenance Audit" : "Provenance Audit (\(prov.modules.count) Modules) ↗")
                            .font(.cadenceSystem(size: 9.5, weight: .semibold))
                    }
                    .padding(.horizontal, 7)
                    .padding(.vertical, 3)
                    .background(theme.actionTint.opacity(0.14))
                    .foregroundColor(theme.actionTint)
                    .cornerRadius(4)
                }
                .buttonStyle(.plain)

                Text(prov.sonicLabel)
                    .font(.cadenceSystem(size: 8.5, weight: .semibold, design: .monospaced))
                    .padding(.horizontal, 6)
                    .padding(.vertical, 2)
                    .background(theme.actionTint.opacity(0.16))
                    .foregroundColor(theme.actionTint)
                    .cornerRadius(4)

                Button(action: {
                    withAnimation(.easeInOut(duration: 0.2)) {
                        isExpanded.toggle()
                    }
                }) {
                    Image(systemName: isExpanded ? "chevron.up" : "chevron.down")
                        .font(.cadenceSystem(size: 10, weight: .bold))
                        .foregroundColor(.cadenceSecondaryText)
                }
                .buttonStyle(.plain)
            }

            if isExpanded {
                // 4-Card Provenance Grid
                LazyVGrid(columns: [GridItem(.flexible(), spacing: 10), GridItem(.flexible(), spacing: 10)], spacing: 10) {
                    // 1. Sound & Acoustics Engine
                    VStack(alignment: .leading, spacing: 5) {
                        HStack(spacing: 5) {
                            Image(systemName: "waveform")
                                .font(.cadenceSystem(size: 10, weight: .bold))
                                .foregroundColor(prov.sonicEngine == "audiomuse" ? .purple : (prov.sonicEngine == "plex" ? .blue : .secondary))
                            Text("SOUND & ACOUSTICS")
                                .font(.cadenceSystem(size: 9, weight: .bold))
                                .foregroundColor(.cadenceSecondaryText)
                            Spacer()
                            StatusWordBadge(
                                text: isJourney ? "Sound Matched" : (prov.sonicStatus == "active" ? "Bridges Added" : "No Bridges"),
                                tone: prov.sonicStatus == "active" ? .positive : .neutral,
                                tooltip: isJourney ? "Every track in this mix was chosen by acoustic similarity, so there are no separate bridge tracks." : prov.sonicStatus == "active" ? "Sonic bridges were placed in this mix." : "Not an error: no sonic bridges were placed, so tracks follow the AI's order plus your library's tempo and genres."
                            )
                        }
                        Text(prov.sonicLabel)
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                            .foregroundColor(.primary)
                        Text(prov.sonicSummary)
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(.cadenceSecondaryText)
                            .lineSpacing(1.5)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .topLeading)
                    .background(RoundedRectangle(cornerRadius: 7).fill(theme.cardSurface))
                    .overlay(RoundedRectangle(cornerRadius: 7).stroke(theme.cardBorder(isSelected: false), lineWidth: 1))

                    // 2. Seamless Volume Matching
                    VStack(alignment: .leading, spacing: 5) {
                        HStack(spacing: 5) {
                            Image(systemName: "speaker.wave.2.fill")
                                .font(.cadenceSystem(size: 10, weight: .bold))
                                .foregroundColor(prov.volumeMatched ? .cyan : .secondary)
                            Text("VOLUME MATCHING")
                                .font(.cadenceSystem(size: 9, weight: .bold))
                                .foregroundColor(.cadenceSecondaryText)
                            Spacer()
                            Text(prov.volumeMatched ? "Smooth" : "Not Measured")
                                .font(.cadenceSystem(size: 8, weight: .semibold))
                                .padding(.horizontal, 4)
                                .padding(.vertical, 1)
                                .background(prov.volumeMatched ? Color.cyan.opacity(0.18) : Color.secondary.opacity(0.15))
                                .foregroundColor(prov.volumeMatched ? .cyan : .secondary)
                                .cornerRadius(3)
                        }
                        Text(prov.volumeLabel)
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                            .foregroundColor(.primary)
                        Text(prov.volumeSummary)
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(.cadenceSecondaryText)
                            .lineSpacing(1.5)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .topLeading)
                    .background(RoundedRectangle(cornerRadius: 7).fill(theme.cardSurface))
                    .overlay(RoundedRectangle(cornerRadius: 7).stroke(theme.cardBorder(isSelected: false), lineWidth: 1))

                    // 3. Body & Recovery Match (daily/AI mixes only)
                    if !isJourney { VStack(alignment: .leading, spacing: 5) {
                        HStack(spacing: 5) {
                            Image(systemName: "heart.fill")
                                .font(.cadenceSystem(size: 10, weight: .bold))
                                .foregroundColor(.pink)
                            Text("BODY & RECOVERY")
                                .font(.cadenceSystem(size: 9, weight: .bold))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Text(prov.biometricLabel)
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                            .foregroundColor(.primary)
                        Text(prov.biometricSummary)
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(.cadenceSecondaryText)
                            .lineSpacing(1.5)
                            .fixedSize(horizontal: false, vertical: true)
                        if !prov.weatherSummary.isEmpty {
                            Text(prov.weatherSummary)
                                .font(.cadenceSystem(size: 9))
                                .foregroundColor(.secondary.opacity(0.85))
                                .italic()
                        }
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .topLeading)
                    .background(RoundedRectangle(cornerRadius: 7).fill(theme.cardSurface))
                    .overlay(RoundedRectangle(cornerRadius: 7).stroke(theme.cardBorder(isSelected: false), lineWidth: 1)) }

                    // 4. Smart Skip Protection (daily/AI mixes only)
                    if !isJourney { VStack(alignment: .leading, spacing: 5) {
                        HStack(spacing: 5) {
                            Image(systemName: "shield.fill")
                                .font(.cadenceSystem(size: 10, weight: .bold))
                                .foregroundColor(.green)
                            Text("SKIP PROTECTION")
                                .font(.cadenceSystem(size: 9, weight: .bold))
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        Text(prov.skipProtectionLabel)
                            .font(.cadenceSystem(size: 11, weight: .semibold))
                            .foregroundColor(.primary)
                        Text(ArtistCooldownSummary.formattedSkipSummary(prov.skipSummary))
                            .font(.cadenceSystem(size: 10))
                            .foregroundColor(.cadenceSecondaryText)
                            .lineSpacing(1.5)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                    .padding(10)
                    .frame(maxWidth: .infinity, alignment: .topLeading)
                    .background(RoundedRectangle(cornerRadius: 7).fill(theme.cardSurface))
                    .overlay(RoundedRectangle(cornerRadius: 7).stroke(theme.cardBorder(isSelected: false), lineWidth: 1)) }
                }
                let whyReasons = WhyThisMixRow.reasons(from: prov)
                if !isJourney && !whyReasons.isEmpty {
                    WhyThisMixRow(reasons: whyReasons, theme: theme) {
                        CurationProvenanceWindowController.shared.show(provenance: prov, playlistTitle: "Current Curation Audit")
                    }
                }
            }
        }
        .padding(12)
        .frame(maxWidth: .infinity, alignment: .leading)
        .background(RoundedRectangle(cornerRadius: 8).fill(theme.actionTint.opacity(0.06)))
        .overlay(RoundedRectangle(cornerRadius: 8).strokeBorder(theme.actionTint.opacity(0.2), lineWidth: 1))
    }
}
