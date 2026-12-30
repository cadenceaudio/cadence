import SwiftUI

/// Fast Knowledge Graph Ingestion Button and Dynamic Provider Info Popover for Crate Digger.
struct CrateDiggerGraphSyncButton: View {
    @ObservedObject var state: AppStateManager
    let isHarvestingGraph: Bool
    let isDiscovering: Bool
    var progressPct: Double? = nil
    let onSync: () -> Void

    @State private var showingGraphInfoPopover = false

    private var syncButtonTitle: String {
        guard isHarvestingGraph else { return "Sync Similar Graph" }
        if let pct = progressPct, pct >= 1 {
            return "Syncing \(Int(pct.rounded()))%"
        }
        return "Syncing…"
    }

    private var activeSources: [String] {
        var sources: [String] = []
        let storage = StorageManager.shared
        if state.enablePlex && state.plexConfigured {
            sources.append("Plex Media Server (Native Similar Artists & Critic Ratings)")
        }
        if state.enableNavidrome && state.navidromeConfigured {
            sources.append("Navidrome Subsonic (Similar Artist Relations)")
        }
        if state.jellyfin.enabled && state.jellyfin.configured {
            sources.append("Jellyfin Server (Similar Artists)")
        }
        let lfmOn = (storage.getEnvValue(for: "ENABLE_LASTFM") ?? "false").lowercased() == "true" || storage.isSecretStored("LASTFM_API_KEY")
        if lfmOn {
            sources.append("Last.fm (Community Affinity & Match Scores)")
        }
        let amOn = (storage.getEnvValue(for: "AUDIOMUSE_ENABLED") ?? "false").lowercased() == "true"
        if amOn {
            sources.append("AudioMuse-AI (Local Neural Acoustic Twins)")
        }
        return sources
    }

    var body: some View {
        HStack(spacing: 4) {
            Button(action: onSync) {
                HStack(spacing: 5) {
                    if isHarvestingGraph {
                        ProgressView()
                            .controlSize(.small)
                    } else {
                        Image(systemName: "network")
                    }
                    Text(syncButtonTitle)
                        .font(.cadenceSystem(size: 11, weight: .medium))
                        .lineLimit(1)
                }
                .padding(.horizontal, 8)
                .padding(.vertical, 4)
                .background(state.currentTheme.chipSurface)
                .themePill(theme: state.currentTheme)
                .overlay(
                    state.currentTheme.shape(for: .control)
                        .stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1)
                )
            }
            .buttonStyle(.plain)
            .fixedSize()
            .disabled(isHarvestingGraph || isDiscovering)
            .help("Harvests multi-provider Similar Artist edges and album critic ratings across your configured sources without re-scanning audio tracks.")

            Button(action: { showingGraphInfoPopover.toggle() }) {
                Image(systemName: "info.circle")
                    .font(.cadenceSystem(size: 12))
                    .foregroundColor(.cadenceSecondaryText)
            }
            .buttonStyle(.plain)
            .popover(isPresented: $showingGraphInfoPopover, arrowEdge: .bottom) {
                VStack(alignment: .leading, spacing: 8) {
                    HStack(spacing: 6) {
                        Image(systemName: "network")
                            .foregroundColor(state.currentTheme.actionTint)
                        Text("Multi-Source Similarity Knowledge Graph")
                            .font(.cadenceSystem(size: 12, weight: .bold))
                    }

                    Text("Crate Digger leverages multi-source consensus across your configured media servers and music intelligence providers to discover high-affinity unowned artists and hidden library gems.")
                        .font(.cadenceSystem(size: 11))
                        .foregroundColor(.primary.opacity(0.9))
                        .fixedSize(horizontal: false, vertical: true)

                    if !activeSources.isEmpty {
                        VStack(alignment: .leading, spacing: 4) {
                            Text("Active Similarity Providers:")
                                .font(.cadenceSystem(size: 10, weight: .semibold))
                                .foregroundColor(.cadenceSecondaryText)
                            ForEach(activeSources, id: \.self) { src in
                                HStack(alignment: .top, spacing: 4) {
                                    Text("•")
                                        .font(.caption2)
                                        .foregroundColor(state.currentTheme.actionTint)
                                    Text(src)
                                        .font(.cadenceSystem(size: 10.5))
                                        .foregroundColor(.primary.opacity(0.85))
                                }
                            }
                        }
                        .padding(.vertical, 2)
                    }

                    Text("When multiple providers independently endorse an artist connection, Crate Digger applies a 1.25× consensus affinity boost to surface the highest-confidence discoveries.")
                        .font(.cadenceSystem(size: 10))
                        .foregroundColor(.cadenceSecondaryText)
                        .fixedSize(horizontal: false, vertical: true)
                }
                .padding(12)
                .frame(width: 320)
            }
        }
    }
}
