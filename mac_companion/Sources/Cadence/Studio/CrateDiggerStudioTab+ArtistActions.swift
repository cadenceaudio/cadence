import SwiftUI
import AppKit

/// Dormant-artist actions: open the artist's page in the library (Plexamp deep links proved unreliable)
/// and curate a real mix around the artist.
extension CrateDiggerStudioTab {
    /// Resolves the artist's Plex page via the backend (`--artist-links`) and opens it; falls back to the library home.
    func openPlexArtistPage(_ artistName: String) {
        let path = state.repoPath
        let fallback = state.serverWebUrl
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--artist-links=\(artistName)"])
            let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let target = (root?["plex"] as? String) ?? fallback
            DispatchQueue.main.async {
                if let url = URL(string: target) { NSWorkspace.shared.open(url) }
            }
        }
    }

    /// Resolves the artist's Navidrome page (direct artist page, else name-filtered list) via the backend and opens it.
    func openNavidromeArtistPage(_ artistName: String) {
        let path = state.repoPath
        let fallback = navidromeArtistUrl(baseUrl: state.navidromeUrl, artistName: artistName)
        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: ["cli_actions.py", "--artist-links=\(artistName)"])
            let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            let target = (root?["navidrome"] as? String) ?? fallback
            DispatchQueue.main.async {
                if let url = URL(string: target) { NSWorkspace.shared.open(url) }
            }
        }
    }

    func navidromeArtistButton(_ artistName: String, icon: String) -> some View {
        Button(action: { openNavidromeArtistPage(artistName) }) {
            HStack(spacing: 3) {
                Image(systemName: icon).font(.cadenceSystem(size: 9))
                Text("Navidrome").font(.cadenceSystem(size: 10)).lineLimit(1).fixedSize(horizontal: true, vertical: false)
            }
            .padding(.horizontal, 6).padding(.vertical, 3)
            .background(state.currentTheme.chipSurface).cornerRadius(4)
        }
        .buttonStyle(.plain)
        .help("Open \(artistName) in Navidrome")
    }

    /// Stages a mix of this artist's own library tracks (their album first, no AI) and opens Playlists & Archive
    /// to review it. Runs as a background job so leaving the tab doesn't lose it.
    func curateMix(for artist: DormantArtistRevisit) {
        var args = ["cli_actions.py", "--artist-mix=\(artist.artistName)", "--artist-mix-minutes=90"]
        if !artist.albumToPlay.isEmpty { args.append("--artist-mix-album=\(artist.albumToPlay)") }
        BackgroundJobCenter.shared.run(id: "artist-mix", title: "Curating \(artist.artistName) mix", tab: 4,
                                       repoPath: state.repoPath, arguments: args, timeout: 60) { [state] res in
            let root = (try? JSONSerialization.jsonObject(with: res.data)) as? [String: Any]
            guard res.exitCode == 0, root?["success"] as? Bool == true else {
                state.setStatus("Curate Mix: \((root?["error"] as? String) ?? "couldn't build the mix")", kind: .error)
                return
            }
            let count = root?["track_count"] as? Int ?? 0
            state.setStatus("\(count) \(artist.artistName) tracks staged for review", kind: .success)
            state.stagingService.fetchPendingPlaylist {
                state.refreshStatus()
                state.activeStudioTab = 4
            }
        }
    }

    func curateMixButton(for artist: DormantArtistRevisit) -> some View {
        Button(action: { curateMix(for: artist) }) {
            HStack(spacing: 4) {
                Image(systemName: "wand.and.stars")
                Text("Curate Mix")
            }
            .font(.cadenceSystem(size: 10.5, weight: .medium))
            .lineLimit(1)
            .fixedSize(horizontal: true, vertical: false)
            .padding(.horizontal, 8)
            .padding(.vertical, 4)
            .background(state.currentTheme.actionTint.opacity(0.18))
            .foregroundColor(state.currentTheme.actionTint)
            .cornerRadius(5)
        }
        .buttonStyle(.plain)
        .help("Stage a mix of \(artist.artistName) from your library, starting with \(artist.albumToPlay.isEmpty ? "their best-loved tracks" : artist.albumToPlay)")
    }
}
