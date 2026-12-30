import AppKit
import SwiftUI

public enum AppArtTintLevel: String, CaseIterable, Codable, Identifiable {
    case off = "off"
    case subtle = "subtle"
    case rich = "rich"

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .off: return "Off"
        case .subtle: return "Subtle"
        case .rich: return "Rich"
        }
    }

    public var mixFraction: Double {
        switch self {
        case .off: return 0.0
        case .subtle: return 0.10
        case .rich: return 0.18
        }
    }
}

public enum ArtTintEngine {
    private static let colorCache = NSCache<NSString, NSColor>()

    public static func dominantColor(for image: NSImage, key: String) -> Color? {
        if let cached = colorCache.object(forKey: key as NSString) {
            return Color(nsColor: cached)
        }
        guard let nsColor = extractAverageColor(from: image) else { return nil }
        colorCache.setObject(nsColor, forKey: key as NSString)
        return Color(nsColor: nsColor)
    }

    private static func extractAverageColor(from image: NSImage) -> NSColor? {
        guard let cg = image.cgImage(forProposedRect: nil, context: nil, hints: nil) else { return nil }
        let width = 16
        let height = 16
        var pixels = [UInt8](repeating: 0, count: width * height * 4)
        let colorSpace = CGColorSpaceCreateDeviceRGB()
        guard let ctx = CGContext(
            data: &pixels,
            width: width,
            height: height,
            bitsPerComponent: 8,
            bytesPerRow: width * 4,
            space: colorSpace,
            bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
        ) else { return nil }
        ctx.draw(cg, in: CGRect(x: 0, y: 0, width: width, height: height))

        var rSum = 0.0
        var gSum = 0.0
        var bSum = 0.0
        var count = 0.0
        for i in stride(from: 0, to: pixels.count, by: 4) {
            let a = Int(pixels[i + 3])
            let r = Int(pixels[i])
            let g = Int(pixels[i + 1])
            let b = Int(pixels[i + 2])
            let lum = (r + g + b) / 3
            if a < 200 || lum < 20 || lum > 235 { continue }
            rSum += Double(r) / 255.0
            gSum += Double(g) / 255.0
            bSum += Double(b) / 255.0
            count += 1.0
        }
        guard count > 0 else { return nil }
        let avg = NSColor(srgbRed: rSum / count, green: gSum / count, blue: bSum / count, alpha: 1.0)
        var h: CGFloat = 0
        var s: CGFloat = 0
        var bri: CGFloat = 0
        var a: CGFloat = 1
        avg.getHue(&h, saturation: &s, brightness: &bri, alpha: &a)
        let clampedSat = min(s, 0.60)
        let clampedBri = min(max(bri, 0.35), 0.70)
        return NSColor(hue: h, saturation: clampedSat, brightness: clampedBri, alpha: 1.0)
    }
}

public struct ArtTintBackgroundModifier: ViewModifier {
    let artist: String?
    let album: String?
    let ratingKey: Int?
    @ObservedObject var state: AppStateManager
    let baseColor: Color

    @State private var tintColor: Color? = nil

    private var taskKey: String {
        let lvl = state.currentTheme.isMonochrome ? "mono" : state.artTintLevel.rawValue
        return "\(lvl)::\(artist ?? "")::\(album ?? "")::\(ratingKey ?? 0)"
    }

    public func body(content: Content) -> some View {
        let activeLevel = state.currentTheme.isMonochrome ? AppArtTintLevel.off : state.artTintLevel
        content
            .background(
                ZStack {
                    baseColor
                    if activeLevel != .off, let tint = tintColor {
                        tint.opacity(activeLevel.mixFraction)
                    }
                }
            )
            .task(id: taskKey) {
                await resolveTint()
            }
    }

    private func resolveTint() async {
        if state.currentTheme.isMonochrome || state.artTintLevel == .off {
            tintColor = nil
            return
        }
        let cacheKey = ArtworkCacheEngine.computeKey(artist: artist, album: album, ratingKey: ratingKey)
        guard cacheKey != "unknown" else {
            tintColor = nil
            return
        }
        let repoPath = state.repoPath
        ArtworkCacheEngine.resolveArtworkAsync(
            artist: artist,
            album: album,
            ratingKey: ratingKey,
            repoPath: repoPath
        ) { img in
            if let img {
                tintColor = ArtTintEngine.dominantColor(for: img, key: cacheKey)
            } else {
                tintColor = nil
            }
        }
    }
}

public extension View {
    func artTintedSurface(
        artist: String?,
        album: String?,
        ratingKey: Int?,
        state: AppStateManager,
        baseColor: Color
    ) -> some View {
        modifier(ArtTintBackgroundModifier(
            artist: artist,
            album: album,
            ratingKey: ratingKey,
            state: state,
            baseColor: baseColor
        ))
    }
}
