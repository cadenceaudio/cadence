import AppKit
import Foundation
import UniformTypeIdentifiers

extension AppStateManager {
    /// Presents a native macOS save panel for an Extended M3U8 playlist.
    @MainActor
    public static func promptSaveM3U(defaultTitle: String, completion: @escaping (URL?) -> Void) {
        let panel = NSSavePanel()
        panel.title = "Export Playlist as M3U8"
        panel.message = "Choose a destination for the Extended M3U8 playlist."
        let cleanName = defaultTitle.replacingOccurrences(of: "/", with: "-")
        panel.nameFieldStringValue = cleanName.hasSuffix(".m3u8") ? cleanName : "\(cleanName).m3u8"
        if let m3u8Type = UTType(filenameExtension: "m3u8") {
            panel.allowedContentTypes = [m3u8Type]
        }
        panel.canCreateDirectories = true

        panel.begin { response in
            if response == .OK {
                completion(panel.url)
            } else {
                completion(nil)
            }
        }
    }

    /// Exports the staged playlist to an .m3u8 or .plif file and archives & clears the queue.
    /// In Client Mode, fetches the generated content from the Host and writes locally to `outputPath`.
    public func exportStagedM3U(
        outputPath: String,
        format: String = "m3u8",
        archiveAndClear: Bool = true,
        completion: ((Bool, String) -> Void)? = nil
    ) {
        let path = RepoLocator.shared.repoPath
        let isRemote = CadenceHostRoleStore.shared.isClientMode
        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            var args = ["cli_actions.py", "--export-m3u-staged"]
            if !isRemote {
                args.append(outputPath)
            }
            args.append(contentsOf: ["--export-format", format])
            if archiveAndClear {
                args.append("--archive-and-clear")
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            var success = json.boolValue(forKey: "success")
            var err = json.stringValue(forKey: "error", default: "Failed to export playlist.")
            if success && isRemote {
                let text = (json[format] as? String) ?? (json["m3u8"] as? String) ?? (json["plif"] as? String) ?? ""
                if text.isEmpty {
                    success = false
                    err = "Host returned empty export payload."
                } else {
                    do {
                        try text.write(to: URL(fileURLWithPath: outputPath), atomically: true, encoding: .utf8)
                    } catch {
                        success = false
                        err = "Failed to save file locally: \(error.localizedDescription)"
                    }
                }
            }

            DispatchQueue.main.async {
                if success && archiveAndClear {
                    self.pendingPlaylist = nil
                    self.fetchPendingPlaylist()
                    self.fetchArchivedPlaylists()
                }
                completion?(success, err)
            }
        }
    }

    /// Exports an archived playlist by archive ID to an .m3u8 or .plif file.
    public func exportArchivedM3U(
        archiveId: String,
        outputPath: String,
        format: String = "m3u8",
        completion: ((Bool, String) -> Void)? = nil
    ) {
        let path = RepoLocator.shared.repoPath
        let isRemote = CadenceHostRoleStore.shared.isClientMode
        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--export-m3u-archive", archiveId, "--export-format", format]
            if !isRemote {
                args.append(contentsOf: ["--output-path", outputPath])
            }
            let res = AppStateManager.runPythonSync(repoPath: path, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            var success = json.boolValue(forKey: "success")
            var err = json.stringValue(forKey: "error", default: "Failed to export archived playlist.")
            if success && isRemote {
                let text = (json[format] as? String) ?? (json["m3u8"] as? String) ?? (json["plif"] as? String) ?? ""
                if text.isEmpty {
                    success = false
                    err = "Host returned empty export payload."
                } else {
                    do {
                        try text.write(to: URL(fileURLWithPath: outputPath), atomically: true, encoding: .utf8)
                    } catch {
                        success = false
                        err = "Failed to save file locally: \(error.localizedDescription)"
                    }
                }
            }

            DispatchQueue.main.async {
                completion?(success, err)
            }
        }
    }
}
