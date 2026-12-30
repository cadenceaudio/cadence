import Foundation
import AppKit
import AVFoundation
import ImageIO
import CoreGraphics

// MARK: - Active Screen Target (Captured on Main Thread)

public struct WallpaperScreenTarget {
    public let displayUUID: String?
    public let workspaceURL: URL?
    public let isDarkAppearance: Bool

    public init(displayUUID: String?, workspaceURL: URL?, isDarkAppearance: Bool) {
        self.displayUUID = displayUUID
        self.workspaceURL = workspaceURL
        self.isDarkAppearance = isDarkAppearance
    }

    public static func capture(preferredWindow: NSWindow? = nil) -> WallpaperScreenTarget {
        if Thread.isMainThread {
            return captureOnMain(preferredWindow: preferredWindow)
        }
        var result: WallpaperScreenTarget?
        DispatchQueue.main.sync {
            result = captureOnMain(preferredWindow: preferredWindow)
        }
        return result ?? WallpaperScreenTarget(displayUUID: nil, workspaceURL: nil, isDarkAppearance: true)
    }

    private static func captureOnMain(preferredWindow: NSWindow?) -> WallpaperScreenTarget {
        let screen = preferredWindow?.screen
            ?? NSApp.keyWindow?.screen
            ?? NSScreen.main
            ?? NSScreen.screens.first
        let uuid: String? = screen.flatMap { s in
            guard let num = s.deviceDescription[NSDeviceDescriptionKey("NSScreenNumber")] as? NSNumber,
                  let cfUUID = CGDisplayCreateUUIDFromDisplayID(CGDirectDisplayID(num.uint32Value))?.takeRetainedValue() else {
                return nil
            }
            return CFUUIDCreateString(nil, cfUUID) as String
        }
        let wsURL = screen.flatMap { NSWorkspace.shared.desktopImageURL(for: $0) }
        let isDark = NSApp.effectiveAppearance.bestMatch(from: [.darkAqua, .aqua]) == .darkAqua
        return WallpaperScreenTarget(displayUUID: uuid, workspaceURL: wsURL, isDarkAppearance: isDark)
    }
}

// MARK: - Resolved Desktop Source

public enum WallpaperResolvedSource {
    case solidColor(ExtractedRGB, isAchromatic: Bool)
    case palette([ExtractedRGB])
    case imageURL(URL)
    case videoURL(URL)
    case none
}

public struct WallpaperResolvedResult {
    public let source: WallpaperResolvedSource
    public let sourceLabel: String

    public init(source: WallpaperResolvedSource, sourceLabel: String) {
        self.source = source
        self.sourceLabel = sourceLabel
    }
}

// MARK: - macOS Wallpaper Store & .madesktop Resolver

public enum WallpaperDesktopResolver {
    private static var resolvedStoreIndexURL: URL? {
        let home = FileManager.default.homeDirectoryForCurrentUser
        let candidates = [
            home.appendingPathComponent("Library/Application Support/com.apple.wallpaper/Store/Index.plist"),
            home.appendingPathComponent("Library/Containers/com.apple.wallpaper.agent/Data/Library/Application Support/com.apple.wallpaper/Store/Index.plist"),
        ]
        return candidates.first { FileManager.default.fileExists(atPath: $0.path) }
    }
    private static let idleSnapshotsDir = URL(fileURLWithPath: "/Library/Application Support/com.apple.idleassetsd/snapshots")
    private static let idleCustomerDir = URL(fileURLWithPath: "/Library/Application Support/com.apple.idleassetsd/Customer")
    private static let aerialResFolders = ["4KSDR240FPS", "4KSDR", "4KHDR", "2KSDR", "2KHDR", "2KAVC"]
    private static let proceduralProviders = ["macintosh", "gradient", "sequoia", "sonoma", "ventura", "monterey"]
    private static let imageExts = Set(["heic", "jpg", "jpeg", "png", "webp", "tiff"])
    private static let videoExts = Set(["mov", "mp4", "m4v"])

    public static func resolveSource(target: WallpaperScreenTarget, storeIndexURL: URL? = nil) -> WallpaperResolvedResult {
        if let storeResult = resolveFromWallpaperStore(target: target, storeIndexURL: storeIndexURL) {
            return storeResult
        }
        if let wsURL = target.workspaceURL {
            let media = resolveMediaURL(wsURL, originPrefix: "NSWorkspace")
            if case .none = media.source {} else { return media }
        }
        return WallpaperResolvedResult(source: .none, sourceLabel: "System Accent Fallback")
    }

    public static func loadCGImage(from source: WallpaperResolvedSource, isDarkAppearance: Bool) -> CGImage? {
        switch source {
        case .solidColor, .palette, .none:
            return nil
        case .videoURL(let url):
            let asset = AVURLAsset(url: url)
            let gen = AVAssetImageGenerator(asset: asset)
            gen.appliesPreferredTrackTransform = true
            gen.maximumSize = CGSize(width: 256, height: 256)
            return try? gen.copyCGImage(at: CMTime(seconds: 0.5, preferredTimescale: 600), actualTime: nil)
        case .imageURL(let url):
            guard let imgSrc = CGImageSourceCreateWithURL(url as CFURL, nil) else {
                guard let img = NSImage(contentsOf: url) else { return nil }
                var rect = NSRect(origin: .zero, size: CGSize(width: 256, height: 256))
                return img.cgImage(forProposedRect: &rect, context: nil, hints: nil)
            }
            let count = CGImageSourceGetCount(imgSrc)
            guard count > 0 else { return nil }
            let frameIndex: Int
            if count == 1 {
                frameIndex = 0
            } else if count == 2 {
                frameIndex = isDarkAppearance ? 1 : 0
            } else {
                frameIndex = isDarkAppearance ? max(count - 2, 0) : max(count / 2, 0)
            }
            let opts: [CFString: Any] = [
                kCGImageSourceThumbnailMaxPixelSize: 256,
                kCGImageSourceCreateThumbnailFromImageAlways: true,
                kCGImageSourceCreateThumbnailWithTransform: true,
            ]
            return CGImageSourceCreateThumbnailAtIndex(imgSrc, frameIndex, opts as CFDictionary)
                ?? CGImageSourceCreateImageAtIndex(imgSrc, frameIndex, nil)
        }
    }

    // MARK: - Index.plist Store Parsing

    private static func resolveFromWallpaperStore(target: WallpaperScreenTarget, storeIndexURL: URL? = nil) -> WallpaperResolvedResult? {
        guard let storeURL = storeIndexURL ?? resolvedStoreIndexURL,
              let data = try? Data(contentsOf: storeURL),
              let plist = try? PropertyListSerialization.propertyList(from: data, options: [], format: nil) as? [String: Any] else {
            return nil
        }

        guard let selected = selectBestDesktopNode(in: plist, displayUUID: target.displayUUID),
              let content = selected.node["Content"] as? [String: Any],
              let choices = content["Choices"] as? [[String: Any]],
              let choice = choices.first else {
            return nil
        }

        let provider = (choice["Provider"] as? String ?? "").lowercased()
        let shortProv = provider.split(separator: ".").last.map(String.init) ?? (provider.isEmpty ? "wallpaper" : provider)
        let tier = selected.tier
        let configDict = mergedConfig(
            primary: decodeConfigData(choice["Configuration"]),
            options: decodeConfigData(content["EncodedOptionValues"])
        )
        let hasShuffle = (content["Shuffle"] as? [String: Any]).map { !$0.isEmpty } ?? false

        if provider.contains("color"), let colorRes = parseColorChoice(configDict, labelPrefix: "Store (\(tier)) · \(shortProv)") {
            return colorRes
        }
        if provider.contains("aerial"),
           let assetID = configDict?["assetID"] as? String, !assetID.isEmpty,
           let aerialSource = resolveAerialAsset(assetID: assetID, tier: tier) {
            return aerialSource
        }

        if let candidateURL = extractChoiceURL(files: choice["Files"], config: configDict) {
            var isDir: ObjCBool = false
            let pointsToDir = FileManager.default.fileExists(atPath: candidateURL.path, isDirectory: &isDir) && isDir.boolValue
            if (hasShuffle || pointsToDir), let wsURL = target.workspaceURL, !isDefaultDesktopURL(wsURL) {
                return resolveMediaURL(wsURL, originPrefix: "Store (\(tier)) · \(shortProv)")
            }
            let resolved = resolveMediaURL(candidateURL, originPrefix: "Store (\(tier)) · \(shortProv)")
            if case .none = resolved.source {} else { return resolved }
        }

        if let match = proceduralProviders.first(where: { provider.contains($0) }) {
            return resolveProceduralChoice(
                kind: match,
                config: configDict,
                tier: tier,
                isDark: target.isDarkAppearance
            )
        }

        if let wsURL = target.workspaceURL, !isDefaultDesktopURL(wsURL) {
            return resolveMediaURL(wsURL, originPrefix: "NSWorkspace")
        }
        return nil
    }

    private static func selectBestDesktopNode(in plist: [String: Any], displayUUID: String?) -> (node: [String: Any], tier: String)? {
        var candidates: [(node: [String: Any], date: Date, priority: Int, tier: String)] = []

        func consider(_ container: Any?, priority: Int, tier: String) {
            guard let dict = container as? [String: Any] else { return }
            let typeStr = (dict["Type"] as? String)?.lowercased()
            let nodeKeys = (typeStr == "linked") ? ["Linked", "Desktop"] : ["Desktop", "Linked"]
            for key in nodeKeys {
                guard let node = dict[key] as? [String: Any],
                      let content = node["Content"] as? [String: Any],
                      let choices = content["Choices"] as? [[String: Any]], !choices.isEmpty else {
                    continue
                }
                let dt = (node["LastUse"] as? Date) ?? (node["LastSet"] as? Date) ?? Date.distantPast
                let label = (key == "Linked") ? "\(tier) · Linked" : tier
                candidates.append((node, dt, priority, label))
                return
            }
        }

        let uuid = displayUUID?.lowercased()
        if let displays = plist["Displays"] as? [String: Any] {
            for (k, v) in displays {
                let matched = (uuid != nil && k.lowercased() == uuid)
                consider(v, priority: matched ? 4 : 1, tier: matched ? "Displays" : "Displays (Other)")
            }
        }
        if let spaces = plist["Spaces"] as? [String: Any] {
            for spaceVal in spaces.values {
                guard let spaceDict = spaceVal as? [String: Any] else { continue }
                if let spaceDisplays = spaceDict["Displays"] as? [String: Any] {
                    for (k, v) in spaceDisplays {
                        let matched = (uuid != nil && k.lowercased() == uuid)
                        consider(v, priority: matched ? 5 : 1, tier: matched ? "Spaces" : "Spaces (Other)")
                    }
                }
                consider(spaceDict["Default"], priority: 3, tier: "Spaces Default")
            }
        }
        consider(plist["AllSpacesAndDisplays"], priority: 2, tier: "AllSpacesAndDisplays")
        consider(plist["SystemDefault"], priority: 0, tier: "SystemDefault")

        guard let best = candidates.max(by: { lhs, rhs in
            if lhs.priority != rhs.priority { return lhs.priority < rhs.priority }
            return lhs.date < rhs.date
        }) else {
            return nil
        }
        return (best.node, best.tier)
    }

    private static func mergedConfig(primary: [String: Any]?, options: [String: Any]?) -> [String: Any]? {
        switch (primary, options) {
        case (nil, nil): return nil
        case (let p?, nil): return p
        case (nil, let o?): return o
        case (let p?, let o?): return o.merging(p) { _, new in new }
        }
    }

    private static func decodeConfigData(_ raw: Any?) -> [String: Any]? {
        guard let data = raw as? Data else { return raw as? [String: Any] }
        return try? PropertyListSerialization.propertyList(from: data, options: [], format: nil) as? [String: Any]
    }

    private static func extractChoiceURL(files: Any?, config: [String: Any]?) -> URL? {
        if let arr = files as? [[String: Any]] {
            for item in arr {
                if let rel = item["relative"] as? String, let u = urlFromString(rel) { return u }
                if let path = item["path"] as? String, !path.isEmpty { return URL(fileURLWithPath: path) }
            }
        } else if let strArr = files as? [String], let first = strArr.first, let u = urlFromString(first) {
            return u
        }
        if let urlDict = config?["url"] as? [String: Any], let rel = urlDict["relative"] as? String, let u = urlFromString(rel) {
            return u
        }
        if let str = (config?["url"] as? String) ?? (config?["path"] as? String) ?? (config?["location"] as? String) {
            return urlFromString(str)
        }
        return nil
    }

    private static func urlFromString(_ s: String) -> URL? {
        let trimmed = s.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty else { return nil }
        if trimmed.hasPrefix("file://"), let u = URL(string: trimmed) { return u }
        if trimmed.hasPrefix("/") { return URL(fileURLWithPath: trimmed) }
        return URL(string: trimmed)
    }

    private static func resolveAerialAsset(assetID: String, tier: String) -> WallpaperResolvedResult? {
        let fm = FileManager.default
        for ext in ["jpg", "heic", "png"] {
            let preview = idleSnapshotsDir.appendingPathComponent("asset-preview-\(assetID).\(ext)")
            if fm.fileExists(atPath: preview.path) {
                return WallpaperResolvedResult(source: .imageURL(preview), sourceLabel: "Store (\(tier)) · Aerial Preview (\(preview.lastPathComponent))")
            }
        }
        for folder in aerialResFolders {
            let dir = idleCustomerDir.appendingPathComponent(folder)
            for ext in ["mov", "mp4", "heic", "jpg"] {
                let candidate = dir.appendingPathComponent("\(assetID).\(ext)")
                if fm.fileExists(atPath: candidate.path) {
                    let src: WallpaperResolvedSource = videoExts.contains(ext) ? .videoURL(candidate) : .imageURL(candidate)
                    return WallpaperResolvedResult(source: src, sourceLabel: "Store (\(tier)) · Aerial \(folder)/\(candidate.lastPathComponent)")
                }
            }
        }
        if let enumerator = fm.enumerator(at: idleCustomerDir, includingPropertiesForKeys: nil) {
            for case let fileURL as URL in enumerator where fileURL.lastPathComponent.contains(assetID) {
                let ext = fileURL.pathExtension.lowercased()
                if videoExts.contains(ext) {
                    return WallpaperResolvedResult(source: .videoURL(fileURL), sourceLabel: "Store (\(tier)) · Aerial \(fileURL.lastPathComponent)")
                }
                if imageExts.contains(ext) {
                    return WallpaperResolvedResult(source: .imageURL(fileURL), sourceLabel: "Store (\(tier)) · Aerial \(fileURL.lastPathComponent)")
                }
            }
        }
        return nil
    }

    private static func resolveProceduralChoice(kind: String, config: [String: Any]?, tier: String, isDark: Bool) -> WallpaperResolvedResult {
        if let config = config {
            if let direct = parseColorChoice(config, labelPrefix: "Store (\(tier)) · \(kind)") {
                return direct
            }
            if let (token, rgb, achromatic) = scanProceduralConfig(config, kind: kind) {
                if let rgb = rgb {
                    return WallpaperResolvedResult(
                        source: .solidColor(rgb, isAchromatic: achromatic),
                        sourceLabel: "Store (\(tier)) · \(kind) [\(token)]"
                    )
                }
                if kind == "macintosh" && (token == "spectrum" || token == "random") {
                    return WallpaperResolvedResult(source: .palette(macintoshSpectrumSwatches), sourceLabel: "Store (\(tier)) · macintosh [\(token)]")
                }
            }
        }

        let thumbNames: [String]
        switch kind {
        case "sonoma":   thumbNames = isDark ? ["Sonoma Dark.heic", "Sonoma.heic"] : ["Sonoma Light.heic", "Sonoma.heic"]
        case "ventura":  thumbNames = isDark ? ["Ventura Graphic Dark.heic", "Ventura Graphic.heic"] : ["Ventura Graphic Light.heic", "Ventura Graphic.heic"]
        case "monterey": thumbNames = isDark ? ["Monterey Graphic Dark.heic", "Monterey Graphic.heic"] : ["Monterey Graphic Light.heic", "Monterey Graphic.heic"]
        case "gradient": thumbNames = ["Solar Gradients.heic", "Chroma Blue.heic"]
        case "sequoia":  thumbNames = ["Sequoia Sunrise.heic", "Sequoia.heic", "Solar Gradients.heic"]
        default:         thumbNames = []
        }
        let fm = FileManager.default
        for name in thumbNames {
            let thumbURL = URL(fileURLWithPath: "/System/Library/Desktop Pictures/.thumbnails/\(name)")
            if fm.fileExists(atPath: thumbURL.path) {
                return WallpaperResolvedResult(source: .imageURL(thumbURL), sourceLabel: "Store (\(tier)) · \(kind) → \(name)")
            }
        }

        if kind == "macintosh" {
            return WallpaperResolvedResult(source: .palette(macintoshSpectrumSwatches), sourceLabel: "Store (\(tier)) · macintosh")
        }
        let seqPalette = [ExtractedRGB(r: 0.87, g: 0.48, b: 0.24), ExtractedRGB(r: 0.26, g: 0.45, b: 0.58)]
        return WallpaperResolvedResult(source: .palette(seqPalette), sourceLabel: "Store (\(tier)) · \(kind)")
    }

    private static let macintoshSpectrumSwatches: [ExtractedRGB] = [
        ExtractedRGB(r: 0.91, g: 0.51, b: 0.16), // Warm Macintosh orange
        ExtractedRGB(r: 0.95, g: 0.72, b: 0.19), // Retro golden yellow
        ExtractedRGB(r: 0.85, g: 0.30, b: 0.25), // Retro coral red
        ExtractedRGB(r: 0.29, g: 0.61, b: 0.43), // Classic Mac green
        ExtractedRGB(r: 0.24, g: 0.50, b: 0.74), // Retro blue
    ]

    private static func scanProceduralConfig(_ node: Any, kind: String) -> (token: String, rgb: ExtractedRGB?, achromatic: Bool)? {
        if let str = node as? String {
            let clean = str.trimmingCharacters(in: .whitespacesAndNewlines).lowercased()
            if clean == "accent" {
                let ns = NSColor.controlAccentColor.usingColorSpace(.sRGB) ?? NSColor(srgbRed: 0.9, green: 0.5, blue: 0.2, alpha: 1)
                return ("accent", ExtractedRGB(r: Double(ns.redComponent), g: Double(ns.greenComponent), b: Double(ns.blueComponent)), false)
            }
            if clean == "spectrum" || clean == "random" {
                return (clean, nil, false)
            }
            if let rgb = namedSystemWallpaperColor(clean) {
                return (clean, rgb, rgb.hsb.s < 0.08)
            }
            if ["black", "white", "gray", "grey", "silver", "graphite", "dark_gray", "darkgray", "slate", "charcoal"].contains(clean) {
                return (clean, ExtractedRGB(r: 0, g: 0, b: 0), true)
            }
            return nil
        }
        if let dict = node as? [String: Any] {
            for key in ["colorScheme", "colorName", "style", "variant", "theme", "palette", "color", "systemColor", "values", "picker", "_0", "id", "name", "type"] {
                if let val = dict[key], let hit = scanProceduralConfig(val, kind: kind) {
                    return hit
                }
            }
            for (k, v) in dict {
                if let hit = scanProceduralConfig(k, kind: kind) { return hit }
                if let nested = scanProceduralConfig(v, kind: kind) { return nested }
            }
        }
        return nil
    }

    private static func parseColorChoice(_ config: [String: Any]?, labelPrefix: String) -> WallpaperResolvedResult? {
        guard let config = config else { return nil }
        if let sysColor = config["systemColor"] as? [String: Any], let name = sysColor.keys.first?.lowercased() {
            if let rgb = namedSystemWallpaperColor(name) {
                let achromatic = rgb.hsb.s < 0.08
                return WallpaperResolvedResult(source: .solidColor(rgb, isAchromatic: achromatic), sourceLabel: "\(labelPrefix) [\(name)]")
            }
            if ["black", "white", "gray", "grey", "silver", "graphite"].contains(name) {
                return WallpaperResolvedResult(source: .solidColor(ExtractedRGB(r: 0, g: 0, b: 0), isAchromatic: true), sourceLabel: "\(labelPrefix) [\(name)]")
            }
        }
        if let rgbDict = (config["rgb"] as? [String: Any]) ?? (config["color"] as? [String: Any]) {
            if let comps = rgbDict["components"] as? [Double], comps.count >= 3 {
                let rgb = ExtractedRGB(r: comps[0], g: comps[1], b: comps[2])
                return WallpaperResolvedResult(source: .solidColor(rgb, isAchromatic: rgb.hsb.s < 0.08), sourceLabel: "\(labelPrefix) [rgb]")
            }
            if let r = rgbDict["red"] as? Double, let g = rgbDict["green"] as? Double, let b = rgbDict["blue"] as? Double {
                let rgb = ExtractedRGB(r: r, g: g, b: b)
                return WallpaperResolvedResult(source: .solidColor(rgb, isAchromatic: rgb.hsb.s < 0.08), sourceLabel: "\(labelPrefix) [rgb]")
            }
        }
        if let r = config["red"] as? Double, let g = config["green"] as? Double, let b = config["blue"] as? Double {
            let rgb = ExtractedRGB(r: r, g: g, b: b)
            return WallpaperResolvedResult(source: .solidColor(rgb, isAchromatic: rgb.hsb.s < 0.08), sourceLabel: "\(labelPrefix) [rgb]")
        }
        return nil
    }

    private static func namedSystemWallpaperColor(_ name: String) -> ExtractedRGB? {
        switch name {
        case "blue":     return ExtractedRGB(r: 0.16, g: 0.44, b: 0.86)
        case "indigo":   return ExtractedRGB(r: 0.35, g: 0.34, b: 0.84)
        case "purple":   return ExtractedRGB(r: 0.58, g: 0.31, b: 0.78)
        case "pink":     return ExtractedRGB(r: 0.86, g: 0.31, b: 0.56)
        case "red":      return ExtractedRGB(r: 0.82, g: 0.25, b: 0.24)
        case "orange":   return ExtractedRGB(r: 0.90, g: 0.50, b: 0.18)
        case "yellow":   return ExtractedRGB(r: 0.88, g: 0.72, b: 0.20)
        case "gold":     return ExtractedRGB(r: 0.78, g: 0.62, b: 0.30)
        case "green":    return ExtractedRGB(r: 0.23, g: 0.64, b: 0.38)
        case "mint":     return ExtractedRGB(r: 0.24, g: 0.74, b: 0.65)
        case "teal":     return ExtractedRGB(r: 0.19, g: 0.59, b: 0.68)
        case "cyan":     return ExtractedRGB(r: 0.22, g: 0.68, b: 0.84)
        case "brown", "stone": return ExtractedRGB(r: 0.52, g: 0.41, b: 0.32)
        default:         return nil
        }
    }

    private static func resolveMediaURL(_ url: URL, originPrefix: String) -> WallpaperResolvedResult {
        let fm = FileManager.default
        var isDir: ObjCBool = false
        let fileURL: URL
        if fm.fileExists(atPath: url.path, isDirectory: &isDir), isDir.boolValue {
            guard let items = try? fm.contentsOfDirectory(at: url, includingPropertiesForKeys: nil),
                  let first = items.first(where: {
                      let e = $0.pathExtension.lowercased()
                      return imageExts.contains(e) || videoExts.contains(e) || e == "madesktop"
                  }) else {
                return WallpaperResolvedResult(source: .none, sourceLabel: originPrefix)
            }
            fileURL = first
        } else {
            fileURL = url
        }

        let ext = fileURL.pathExtension.lowercased()
        if ext == "madesktop" {
            return resolveMadesktopPlist(fileURL, originPrefix: originPrefix)
        }
        if videoExts.contains(ext) {
            return WallpaperResolvedResult(source: .videoURL(fileURL), sourceLabel: "\(originPrefix): \(fileURL.lastPathComponent)")
        }
        if fm.fileExists(atPath: fileURL.path) {
            return WallpaperResolvedResult(source: .imageURL(fileURL), sourceLabel: "\(originPrefix): \(fileURL.lastPathComponent)")
        }
        return WallpaperResolvedResult(source: .none, sourceLabel: originPrefix)
    }

    private static func resolveMadesktopPlist(_ url: URL, originPrefix: String) -> WallpaperResolvedResult {
        guard let data = try? Data(contentsOf: url),
              let dict = try? PropertyListSerialization.propertyList(from: data, options: [], format: nil) as? [String: Any] else {
            return WallpaperResolvedResult(source: .none, sourceLabel: originPrefix)
        }
        let fm = FileManager.default
        let baseName = url.lastPathComponent
        if let thumbPath = dict["thumbnailPath"] as? String, fm.fileExists(atPath: thumbPath) {
            let thumbURL = URL(fileURLWithPath: thumbPath)
            return WallpaperResolvedResult(source: .imageURL(thumbURL), sourceLabel: "\(originPrefix): \(baseName) → \(thumbURL.lastPathComponent)")
        }
        if let assetID = dict["mobileAssetID"] as? String {
            let guessed = URL(fileURLWithPath: "/System/Library/Desktop Pictures/.thumbnails/\(assetID).heic")
            if fm.fileExists(atPath: guessed.path) {
                return WallpaperResolvedResult(source: .imageURL(guessed), sourceLabel: "\(originPrefix): \(baseName) → \(guessed.lastPathComponent)")
            }
        }
        return WallpaperResolvedResult(source: .none, sourceLabel: originPrefix)
    }

    private static func isDefaultDesktopURL(_ url: URL) -> Bool {
        url.path == "/System/Library/CoreServices/DefaultDesktop.heic"
    }
}
