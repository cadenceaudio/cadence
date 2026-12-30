import CryptoKit
import Foundation
import SwiftUI

/// Shared in-memory and disk cache coordinator for album artwork thumbnails.
public enum ArtworkCacheEngine {
    public static let memoryCache = NSCache<NSString, NSImage>()
    private static var inFlightCallbacks: [String: [(NSImage?) -> Void]] = [:]
    private static var negativeCache: [String: Date] = [:]
    private static var upgradedKeys: Set<String> = []
    private static let negativeCacheTTL: TimeInterval = 600
    private static let minRetinaPixels: Int = 140
    private static let lock = NSLock()
    private static let remoteArtQueue: OperationQueue = {
        let q = OperationQueue()
        q.name = "cadence.artwork.remote"
        q.maxConcurrentOperationCount = 4
        q.qualityOfService = .utility
        return q
    }()

    public static func clearMemoryCache() {
        memoryCache.removeAllObjects()
        lock.lock()
        negativeCache.removeAll()
        upgradedKeys.removeAll()
        lock.unlock()
    }

    public static func computeKey(artist: String?, album: String?, ratingKey: Int?) -> String {
        let artClean = (artist ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        let albClean = (album ?? "").trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
        if !artClean.isEmpty && !albClean.isEmpty {
            let raw = "\(artClean)::\(albClean)"
            let digest = SHA256.hash(data: Data(raw.utf8))
            let hex = digest.map { String(format: "%02x", $0) }.joined()
            return String(hex.prefix(20))
        }
        if let rk = ratingKey, rk > 0 {
            return "rk_\(rk)"
        }
        return "unknown"
    }

    public static func diskPath(for key: String) -> String? {
        guard key != "unknown", !key.isEmpty else { return nil }
        let dir: URL
        if CadenceHostRoleStore.shared.isClientMode {
            dir = FileManager.default.homeDirectoryForCurrentUser
                .appendingPathComponent("Library/Caches/Cadence/remote_art")
        } else if let env = ProcessInfo.processInfo.environment["CADENCE_APP_SUPPORT_DIR"], !env.isEmpty {
            dir = URL(fileURLWithPath: env).appendingPathComponent("cache/album_art")
        } else {
            let home = FileManager.default.homeDirectoryForCurrentUser
            dir = home.appendingPathComponent("Library/Application Support/Cadence/cache/album_art")
        }
        let file = dir.appendingPathComponent("\(key).jpg")
        return FileManager.default.fileExists(atPath: file.path) ? file.path : nil
    }

    public static func resolveArtworkAsync(
        artist: String?,
        album: String?,
        ratingKey: Int?,
        repoPath: String,
        completion: @escaping (NSImage?) -> Void
    ) {
        let key = computeKey(artist: artist, album: album, ratingKey: ratingKey)
        guard key != "unknown" else {
            completion(nil)
            return
        }

        if let cached = memoryCache.object(forKey: key as NSString) {
            completion(cached)
            return
        }

        var needsRetinaUpgrade = false
        if let path = diskPath(for: key), let img = NSImage(contentsOfFile: path) {
            memoryCache.setObject(img, forKey: key as NSString)
            completion(img)
            let maxPx = img.representations.map { max($0.pixelsWide, $0.pixelsHigh) }.max() ?? 0
            lock.lock()
            let alreadyUpgraded = upgradedKeys.contains(key)
            if maxPx > 0 && maxPx < minRetinaPixels && !alreadyUpgraded && !repoPath.isEmpty {
                upgradedKeys.insert(key)
                needsRetinaUpgrade = true
            }
            lock.unlock()
            if !needsRetinaUpgrade {
                return
            }
        }

        if !needsRetinaUpgrade {
            lock.lock()
            if let expiry = negativeCache[key] {
                if expiry > Date() {
                    lock.unlock()
                    completion(nil)
                    return
                }
                negativeCache.removeValue(forKey: key)
            }
            lock.unlock()
        }

        guard !repoPath.isEmpty || CadenceHostRoleStore.shared.isClientMode else {
            if !needsRetinaUpgrade { completion(nil) }
            return
        }

        if CadenceHostRoleStore.shared.isClientMode && RemoteTransportClient.shared.isOfflineOrAsleep {
            if !needsRetinaUpgrade { completion(nil) }
            return
        }

        lock.lock()
        if var callbacks = inFlightCallbacks[key] {
            callbacks.append(completion)
            inFlightCallbacks[key] = callbacks
            lock.unlock()
            return
        }
        inFlightCallbacks[key] = [completion]
        lock.unlock()

        let work = {
            var resolvedImg: NSImage? = nil
            if CadenceHostRoleStore.shared.isClientMode {
                if !RemoteTransportClient.shared.isOfflineOrAsleep,
                   let artBytes = RemoteTransportClient.shared.fetchRemoteArt(
                    ratingKey: ratingKey,
                    artist: artist,
                    album: album,
                    title: nil
                ), let img = NSImage(data: artBytes) {
                    let cacheDir = FileManager.default.homeDirectoryForCurrentUser
                        .appendingPathComponent("Library/Caches/Cadence/remote_art")
                    try? FileManager.default.createDirectory(at: cacheDir, withIntermediateDirectories: true)
                    try? artBytes.write(to: cacheDir.appendingPathComponent("\(key).jpg"), options: .atomic)
                    resolvedImg = img
                    memoryCache.setObject(img, forKey: key as NSString)
                }
            } else {
                var params: [String: Any] = [:]
                if let rk = ratingKey, rk > 0 { params["rating_key"] = rk }
                if let art = artist, !art.isEmpty { params["artist"] = art }
                if let alb = album, !alb.isEmpty { params["album"] = alb }

                let payloadData: Data
                if let workerData = PythonIPCWorker.shared.call(
                    repoPath: repoPath,
                    op: "resolve_art",
                    params: params,
                    timeout: 12.0
                ) {
                    payloadData = workerData
                } else {
                    var args = ["cli_actions.py", "--resolve-art"]
                    if let rk = ratingKey, rk > 0 {
                        args.append(contentsOf: ["--art-rating-key", String(rk)])
                    }
                    if let art = artist, !art.isEmpty {
                        args.append(contentsOf: ["--art-artist", art])
                    }
                    if let alb = album, !alb.isEmpty {
                        args.append(contentsOf: ["--art-album", alb])
                    }
                    payloadData = AppStateManager.runPythonSync(repoPath: repoPath, arguments: args).data
                }

                if let json = try? JSONSerialization.jsonObject(with: payloadData) as? [String: Any],
                   let path = json["path"] as? String,
                   let img = NSImage(contentsOfFile: path) {
                    resolvedImg = img
                    memoryCache.setObject(img, forKey: key as NSString)
                } else if let path = diskPath(for: key), let img = NSImage(contentsOfFile: path) {
                    resolvedImg = img
                    memoryCache.setObject(img, forKey: key as NSString)
                }
            }

            if resolvedImg == nil {
                let skipNegativeCache = CadenceHostRoleStore.shared.isClientMode && RemoteTransportClient.shared.isOfflineOrAsleep
                if !skipNegativeCache {
                    lock.lock()
                    negativeCache[key] = Date().addingTimeInterval(negativeCacheTTL)
                    lock.unlock()
                }
            }

            lock.lock()
            let callbacks = inFlightCallbacks.removeValue(forKey: key) ?? []
            lock.unlock()

            DispatchQueue.main.async {
                for cb in callbacks {
                    cb(resolvedImg)
                }
            }
        }

        if CadenceHostRoleStore.shared.isClientMode {
            remoteArtQueue.addOperation(work)
        } else {
            DispatchQueue.global(qos: .utility).async(execute: work)
        }
    }
}

/// Compact 32×32 (or caller configurable) album artwork thumbnail with non-blocking async cache.
public struct TrackArtworkThumbnail: View {
    public let artist: String?
    public let album: String?
    public let ratingKey: Int?
    public let repoPath: String
    public var size: CGFloat = 32

    @State private var image: NSImage? = nil
    @State private var loadedKey: String = ""

    private var artworkKey: String {
        ArtworkCacheEngine.computeKey(artist: artist, album: album, ratingKey: ratingKey)
    }

    public init(artist: String?, album: String?, ratingKey: Int?, repoPath: String, size: CGFloat = 32) {
        self.artist = artist
        self.album = album
        self.ratingKey = ratingKey
        self.repoPath = repoPath
        self.size = size
    }

    public var body: some View {
        let key = artworkKey
        let displayImage: NSImage? = (loadedKey == key ? image : nil)
            ?? ArtworkCacheEngine.memoryCache.object(forKey: key as NSString)
        return Group {
            if let img = displayImage {
                Image(nsImage: img)
                    .resizable()
                    .aspectRatio(contentMode: .fill)
                    .frame(width: size, height: size)
                    .clipShape(RoundedRectangle(cornerRadius: 4, style: .continuous))
                    .overlay(
                        RoundedRectangle(cornerRadius: 4, style: .continuous)
                            .stroke(Color.secondary.opacity(0.2), lineWidth: 0.5)
                    )
                    .transition(.opacity)
            } else {
                placeholderView
                    .transition(.opacity)
            }
        }
        .animation(.easeInOut(duration: 0.18), value: displayImage != nil)
        .frame(width: size, height: size)
        .task(id: "\(key)|\(repoPath)") {
            loadArtwork(for: key)
        }
    }

    private var placeholderView: some View {
        ZStack {
            RoundedRectangle(cornerRadius: 4, style: .continuous)
                .fill(Color.secondary.opacity(0.12))
                .overlay(
                    RoundedRectangle(cornerRadius: 4, style: .continuous)
                        .stroke(Color.secondary.opacity(0.15), lineWidth: 0.5)
                )

            Image(systemName: "music.note")
                .font(.system(size: max(10, size * 0.38)))
                .foregroundColor(.secondary.opacity(0.6))
        }
    }

    private func loadArtwork(for key: String) {
        if let cached = ArtworkCacheEngine.memoryCache.object(forKey: key as NSString) {
            if loadedKey != key { loadedKey = key }
            if self.image !== cached { self.image = cached }
            return
        }
        guard loadedKey != key || (self.image == nil && !repoPath.isEmpty) else { return }
        loadedKey = key
        self.image = nil

        ArtworkCacheEngine.resolveArtworkAsync(
            artist: artist,
            album: album,
            ratingKey: ratingKey,
            repoPath: repoPath
        ) { img in
            guard self.artworkKey == key else { return }
            self.loadedKey = key
            self.image = img
        }
    }
}
