import SwiftUI

/// Setup card displaying album artwork cache footprint, LRU auto-prune limit, and purge controls.
public struct ArtworkCacheCard: View {
    @ObservedObject var state: AppStateManager

    @State private var cacheFormattedSize: String = "Loading..."
    @State private var coverCount: Int = 0
    @State private var maxLimitMb: Int = 100
    @State private var cachePath: String = ""
    @State private var isLoading: Bool = false
    @State private var confirmPurge: Bool = false
    @State private var feedbackMessage: String? = nil

    public init(state: AppStateManager) {
        self.state = state
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            headerRow

            Grid(alignment: .topLeading, horizontalSpacing: 10, verticalSpacing: 6) {
                GridRow {
                    Text("Disk Footprint:").font(.caption).foregroundColor(.cadenceSecondaryText)
                    HStack(spacing: 8) {
                        Text("\(cacheFormattedSize) (\(coverCount) \(coverCount == 1 ? "cover" : "covers"))")
                            .font(.caption)
                            .fontWeight(.semibold)
                            .lineLimit(1)
                            .fixedSize()

                        if isLoading {
                            ProgressView().controlSize(.mini)
                        }
                    }
                }

                GridRow {
                    Text("LRU Limit:").font(.caption).foregroundColor(.cadenceSecondaryText)
                    Text("\(maxLimitMb) MB automatic cap")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                        .fixedSize()
                }
            }

            Text("Thumbnails are cached by album to avoid duplicate disk storage. Bounded to \(maxLimitMb) MB with automatic LRU pruning of the oldest covers on overflow.")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)

            if let msg = feedbackMessage {
                Text(msg)
                    .font(.caption2)
                    .foregroundColor(.green)
                    .transition(.opacity)
            }

            actionsRow
        }
        .frame(maxWidth: .infinity, alignment: .leading)
        .padding(14)
        .themeCard(theme: state.currentTheme)
        .onAppear {
            refreshStats()
        }
        .alert("Purge Artwork Cache?", isPresented: $confirmPurge) {
            Button("Cancel", role: .cancel) {}
            Button("Purge Cache", role: .destructive) {
                purgeCache()
            }
        } message: {
            Text("This deletes all cached album art thumbnails. Covers will re-download on demand from your media server when viewed.")
        }
    }

    private var headerRow: some View {
        HStack(spacing: 6) {
            Image(systemName: "photo.stack")
                .foregroundColor(state.currentTheme.primaryAccent)
                .font(.cadenceSystem(size: 11))
            Text("ALBUM ARTWORK CACHE")
                .font(.cadenceSystem(size: 9.5, weight: .bold))
                .foregroundColor(.cadenceSecondaryText)
            Spacer()
        }
    }

    private var actionsRow: some View {
        HStack(spacing: 8) {
            Button(action: {
                confirmPurge = true
            }) {
                HStack(spacing: 4) {
                    Image(systemName: "trash")
                    Text("Purge Artwork Cache")
                }
            }
            .buttonStyle(.bordered)
            .tint(Color.red.opacity(0.85))
            .controlSize(.small)
            .disabled(isLoading || coverCount == 0)

            Button(action: {
                revealInFinder()
            }) {
                HStack(spacing: 4) {
                    Image(systemName: "folder")
                    Text("Reveal in Finder")
                }
            }
            .buttonStyle(.bordered)
            .tint(state.currentTheme.buttonBorderTint)
            .controlSize(.small)

            Button(action: {
                refreshStats()
            }) {
                HStack(spacing: 4) {
                    Image(systemName: "arrow.triangle.2.circlepath")
                    Text("Refresh")
                }
            }
            .buttonStyle(.bordered)
            .tint(state.currentTheme.buttonBorderTint)
            .controlSize(.small)
            .disabled(isLoading)
        }
        .padding(.top, 4)
    }

    private func refreshStats() {
        isLoading = true
        let repo = state.repoPath
        DispatchQueue.global(qos: .utility).async {
            let res = AppStateManager.runPythonSync(repoPath: repo, arguments: ["cli_actions.py", "--art-cache-stats"])
            var formatted = "0.0 KB"
            var count = 0
            var limit = 100
            var path = ""

            if let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any] {
                formatted = json["formatted_size"] as? String ?? "0.0 KB"
                count = json["count"] as? Int ?? 0
                limit = json["max_mb"] as? Int ?? 100
                path = json["path"] as? String ?? ""
            }

            DispatchQueue.main.async {
                self.cacheFormattedSize = formatted
                self.coverCount = count
                self.maxLimitMb = limit
                self.cachePath = path
                self.isLoading = false
            }
        }
    }

    private func purgeCache() {
        isLoading = true
        let repo = state.repoPath
        DispatchQueue.global(qos: .utility).async {
            let res = AppStateManager.runPythonSync(repoPath: repo, arguments: ["cli_actions.py", "--purge-art-cache"])
            var freedMsg = "Cache purged successfully"

            if let json = try? JSONSerialization.jsonObject(with: res.data) as? [String: Any] {
                let deleted = json["deleted_count"] as? Int ?? 0
                let freedMb = json["freed_mb"] as? Double ?? 0.0
                freedMsg = "✓ Purged \(deleted) covers (\(String(format: "%.1f", freedMb)) MB freed)"
            }

            ArtworkCacheEngine.clearMemoryCache()

            DispatchQueue.main.async {
                self.feedbackMessage = freedMsg
                self.refreshStats()
                DispatchQueue.main.asyncAfter(deadline: .now() + 4.0) {
                    self.feedbackMessage = nil
                }
            }
        }
    }

    private func revealInFinder() {
        let p: String
        if CadenceHostRoleStore.shared.isClientMode {
            let dir = FileManager.default.homeDirectoryForCurrentUser
                .appendingPathComponent("Library/Caches/Cadence/remote_art")
            try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
            p = dir.path
        } else if !cachePath.isEmpty {
            p = cachePath
        } else if let env = ProcessInfo.processInfo.environment["CADENCE_APP_SUPPORT_DIR"], !env.isEmpty {
            p = "\(env)/cache/album_art"
        } else {
            let home = FileManager.default.homeDirectoryForCurrentUser.path
            p = "\(home)/Library/Application Support/Cadence/cache/album_art"
        }
        NSWorkspace.shared.selectFile(nil, inFileViewerRootedAtPath: p)
    }
}
