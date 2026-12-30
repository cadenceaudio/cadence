import SwiftUI
import AppKit

// MARK: - Wallpaper Harmony Modes

public enum WallpaperHarmonyMode: String, CaseIterable, Identifiable, Codable {
    case tonal = "tonal"
    case medianCut = "medianCut"
    case complementary = "complementary"
    case splitComplementary = "splitComplementary"

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .tonal: return "Coordinated Tonal"
        case .medianCut: return "Wallpaper Match"
        case .complementary: return "Complementary Pop"
        case .splitComplementary: return "Split-Complementary"
        }
    }

    public var shortDescription: String {
        switch self {
        case .tonal: return "Chroma-weighted dominant seed with analogous secondary"
        case .medianCut: return "Color Thief median-cut clustering of top 2 wallpaper colors"
        case .complementary: return "Opposite (+180°) accent for crisp contrast over wallpaper"
        case .splitComplementary: return "High-contrast +150° primary with wallpaper-echo secondary"
        }
    }

    public var iconName: String {
        switch self {
        case .tonal: return "circle.hexagongrid.fill"
        case .medianCut: return "eyedropper.halffull"
        case .complementary: return "circle.lefthalf.filled.righthalf.striped.horizontal"
        case .splitComplementary: return "triangle.fill"
        }
    }
}

// MARK: - Internal Color Math Helpers (Pure CoreGraphics / HSB)

public struct ExtractedRGB: Equatable, Hashable {
    public let r: Double // 0...1
    public let g: Double // 0...1
    public let b: Double // 0...1

    public var hexString: String {
        let ri = Int(round(min(max(r, 0), 1) * 255))
        let gi = Int(round(min(max(g, 0), 1) * 255))
        let bi = Int(round(min(max(b, 0), 1) * 255))
        return String(format: "#%02X%02X%02X", ri, gi, bi)
    }

    public var hsb: (h: Double, s: Double, b: Double) {
        let maxC = max(r, g, b)
        let minC = min(r, g, b)
        let delta = maxC - minC
        let bri = maxC
        let sat = maxC == 0 ? 0 : delta / maxC
        var hue: Double = 0
        if delta > 0.0001 {
            if maxC == r {
                hue = ((g - b) / delta).truncatingRemainder(dividingBy: 6)
            } else if maxC == g {
                hue = ((b - r) / delta) + 2
            } else {
                hue = ((r - g) / delta) + 4
            }
            hue /= 6.0
            if hue < 0 { hue += 1.0 }
        }
        return (hue, sat, bri)
    }

    public static func fromHSB(h: Double, s: Double, b: Double) -> ExtractedRGB {
        let hh = ((h.truncatingRemainder(dividingBy: 1.0)) + 1.0).truncatingRemainder(dividingBy: 1.0)
        let ss = min(max(s, 0), 1)
        let bb = min(max(b, 0), 1)
        let c = bb * ss
        let x = c * (1 - abs((hh * 6).truncatingRemainder(dividingBy: 2) - 1))
        let m = bb - c
        let (r1, g1, b1): (Double, Double, Double)
        switch hh * 6 {
        case 0..<1: (r1, g1, b1) = (c, x, 0)
        case 1..<2: (r1, g1, b1) = (x, c, 0)
        case 2..<3: (r1, g1, b1) = (0, c, x)
        case 3..<4: (r1, g1, b1) = (0, x, c)
        case 4..<5: (r1, g1, b1) = (x, 0, c)
        default:    (r1, g1, b1) = (c, 0, x)
        }
        return ExtractedRGB(r: r1 + m, g: g1 + m, b: b1 + m)
    }

    public func blended(with other: ExtractedRGB, fraction: Double) -> ExtractedRGB {
        let f = min(max(fraction, 0), 1)
        return ExtractedRGB(
            r: r * (1 - f) + other.r * f,
            g: g * (1 - f) + other.g * f,
            b: b * (1 - f) + other.b * f
        )
    }
}

public struct WallpaperExtractionResult {
    public let swatches: [ExtractedRGB]
    public let seed: ExtractedRGB
    public let usedFallback: Bool
    public let sourceLabel: String

    public init(swatches: [ExtractedRGB], seed: ExtractedRGB, usedFallback: Bool, sourceLabel: String = "") {
        self.swatches = swatches
        self.seed = seed
        self.usedFallback = usedFallback
        self.sourceLabel = sourceLabel
    }
}

// MARK: - Median-Cut Color Extractor (Color Thief Algorithm, Pure CoreGraphics)

public enum WallpaperColorExtractor {
    private static let sampleDim = 64

    /// Extracts dominant swatches from the active macOS desktop wallpaper (zero permissions required).
    public static func extractFromCurrentDesktop(target: WallpaperScreenTarget? = nil) -> WallpaperExtractionResult {
        let resolvedTarget = target ?? WallpaperScreenTarget.capture()
        let resolved = WallpaperDesktopResolver.resolveSource(target: resolvedTarget)
        switch resolved.source {
        case .solidColor(let rgb, let isAchromatic):
            if isAchromatic {
                let fallback = systemAccentRGB()
                return WallpaperExtractionResult(swatches: [fallback], seed: fallback, usedFallback: true, sourceLabel: resolved.sourceLabel)
            }
            return WallpaperExtractionResult(swatches: [rgb], seed: rgb, usedFallback: false, sourceLabel: resolved.sourceLabel)
        case .palette(let colors):
            let swatches = Array(colors.prefix(5))
            let seed = swatches.first ?? systemAccentRGB()
            return WallpaperExtractionResult(swatches: swatches.isEmpty ? [seed] : swatches, seed: seed, usedFallback: false, sourceLabel: resolved.sourceLabel)
        case .none:
            let fallback = systemAccentRGB()
            return WallpaperExtractionResult(swatches: [fallback], seed: fallback, usedFallback: true, sourceLabel: resolved.sourceLabel)
        case .imageURL, .videoURL:
            break
        }
        guard let cgImage = WallpaperDesktopResolver.loadCGImage(from: resolved.source, isDarkAppearance: resolvedTarget.isDarkAppearance) else {
            let fallback = systemAccentRGB()
            return WallpaperExtractionResult(swatches: [fallback], seed: fallback, usedFallback: true, sourceLabel: resolved.sourceLabel)
        }
        let pixels = downsamplePixels(cgImage: cgImage, size: sampleDim)
        guard !pixels.isEmpty else {
            let fallback = systemAccentRGB()
            return WallpaperExtractionResult(swatches: [fallback], seed: fallback, usedFallback: true, sourceLabel: resolved.sourceLabel)
        }

        let clusters = medianCut(pixels: pixels, targetCount: 6)
        let sorted = clusters.sorted { lhs, rhs in
            chromaScore(lhs.color, count: lhs.count) > chromaScore(rhs.color, count: rhs.count)
        }
        let swatches = sorted.prefix(5).map(\.color)
        let seed = swatches.first ?? systemAccentRGB()
        return WallpaperExtractionResult(swatches: swatches, seed: seed, usedFallback: false, sourceLabel: resolved.sourceLabel)
    }

    private static func systemAccentRGB() -> ExtractedRGB {
        let ns = NSColor.controlAccentColor.usingColorSpace(.sRGB) ?? NSColor(srgbRed: 0.05, green: 0.78, blue: 0.65, alpha: 1)
        return ExtractedRGB(r: Double(ns.redComponent), g: Double(ns.greenComponent), b: Double(ns.blueComponent))
    }

    private static func downsamplePixels(cgImage: CGImage, size: Int) -> [ExtractedRGB] {
        let bytesPerPixel = 4
        let bytesPerRow = size * bytesPerPixel
        var buffer = [UInt8](repeating: 0, count: size * bytesPerRow)
        guard let colorSpace = CGColorSpace(name: CGColorSpace.sRGB),
              let ctx = CGContext(
                data: &buffer,
                width: size,
                height: size,
                bitsPerComponent: 8,
                bytesPerRow: bytesPerRow,
                space: colorSpace,
                bitmapInfo: CGImageAlphaInfo.premultipliedLast.rawValue
              ) else {
            return []
        }
        ctx.interpolationQuality = .low
        ctx.draw(cgImage, in: CGRect(x: 0, y: 0, width: size, height: size))

        var chromatic: [ExtractedRGB] = []
        var allValid: [ExtractedRGB] = []
        for i in stride(from: 0, to: buffer.count, by: 4) {
            let a = buffer[i + 3]
            if a < 128 { continue }
            let rgb = ExtractedRGB(
                r: Double(buffer[i]) / 255.0,
                g: Double(buffer[i + 1]) / 255.0,
                b: Double(buffer[i + 2]) / 255.0
            )
            let hsb = rgb.hsb
            allValid.append(rgb)
            if hsb.s >= 0.16 && hsb.b >= 0.14 && hsb.b <= 0.96 {
                chromatic.append(rgb)
            }
        }
        return chromatic.count >= 24 ? chromatic : allValid
    }

    private struct ColorBox {
        var pixels: [ExtractedRGB]

        var dominantChannel: Int {
            var rMin = 1.0, rMax = 0.0, gMin = 1.0, gMax = 0.0, bMin = 1.0, bMax = 0.0
            for p in pixels {
                if p.r < rMin { rMin = p.r }; if p.r > rMax { rMax = p.r }
                if p.g < gMin { gMin = p.g }; if p.g > gMax { gMax = p.g }
                if p.b < bMin { bMin = p.b }; if p.b > bMax { bMax = p.b }
            }
            let rRange = rMax - rMin, gRange = gMax - gMin, bRange = bMax - bMin
            if rRange >= gRange && rRange >= bRange { return 0 }
            return gRange >= bRange ? 1 : 2
        }

        var average: ExtractedRGB {
            let n = Double(max(pixels.count, 1))
            var sr = 0.0, sg = 0.0, sb = 0.0
            for p in pixels { sr += p.r; sg += p.g; sb += p.b }
            return ExtractedRGB(r: sr / n, g: sg / n, b: sb / n)
        }
    }

    private static func medianCut(pixels: [ExtractedRGB], targetCount: Int) -> [(color: ExtractedRGB, count: Int)] {
        var boxes = [ColorBox(pixels: pixels)]
        while boxes.count < targetCount {
            guard let splitIdx = boxes.indices.max(by: { boxes[$0].pixels.count < boxes[$1].pixels.count }),
                  boxes[splitIdx].pixels.count >= 2 else { break }
            var box = boxes.remove(at: splitIdx)
            let ch = box.dominantChannel
            box.pixels.sort { lhs, rhs in
                switch ch {
                case 0: return lhs.r < rhs.r
                case 1: return lhs.g < rhs.g
                default: return lhs.b < rhs.b
                }
            }
            let mid = box.pixels.count / 2
            boxes.append(ColorBox(pixels: Array(box.pixels[..<mid])))
            boxes.append(ColorBox(pixels: Array(box.pixels[mid...])))
        }
        return boxes.map { ($0.average, $0.pixels.count) }
    }

    private static func chromaScore(_ rgb: ExtractedRGB, count: Int) -> Double {
        let hsb = rgb.hsb
        return pow(hsb.s, 1.35) * (0.4 + 0.6 * hsb.b) * sqrt(Double(max(count, 1)))
    }
}

// MARK: - Palette Synthesizer

public enum WallpaperPaletteSynthesizer {
    public static let dynamicPaletteId = "dynamic_wallpaper"

    public static func synthesize(
        from extraction: WallpaperExtractionResult,
        mode: WallpaperHarmonyMode,
        surfaceTint: Bool
    ) -> ThemePalette {
        let seedHSB = extraction.seed.hsb
        let primaryRGB: ExtractedRGB
        let secondaryRGB: ExtractedRGB

        switch mode {
        case .tonal:
            primaryRGB = clampAccent(h: seedHSB.h, s: max(seedHSB.s, 0.52), b: seedHSB.b)
            secondaryRGB = clampAccent(h: seedHSB.h + (30.0 / 360.0), s: max(seedHSB.s * 0.85, 0.45), b: seedHSB.b)
        case .medianCut:
            let first = extraction.swatches.first ?? extraction.seed
            let second = extraction.swatches.dropFirst().first(where: { hueDistance(first.hsb.h, $0.hsb.h) >= (35.0 / 360.0) })
                ?? ExtractedRGB.fromHSB(h: first.hsb.h + (35.0 / 360.0), s: first.hsb.s, b: first.hsb.b)
            primaryRGB = clampAccent(h: first.hsb.h, s: max(first.hsb.s, 0.48), b: first.hsb.b)
            secondaryRGB = clampAccent(h: second.hsb.h, s: max(second.hsb.s, 0.44), b: second.hsb.b)
        case .complementary:
            primaryRGB = clampAccent(h: seedHSB.h + 0.5, s: max(seedHSB.s, 0.56), b: 0.82)
            secondaryRGB = clampAccent(h: seedHSB.h + (150.0 / 360.0), s: max(seedHSB.s * 0.85, 0.46), b: 0.78)
        case .splitComplementary:
            primaryRGB = clampAccent(h: seedHSB.h + (150.0 / 360.0), s: max(seedHSB.s, 0.56), b: 0.82)
            secondaryRGB = clampAccent(h: seedHSB.h, s: max(seedHSB.s * 0.80, 0.44), b: 0.78)
        }

        let windowHex: String?
        let cardHex: String?
        if surfaceTint {
            let neutralWin = ExtractedRGB(r: 0.106, g: 0.106, b: 0.118)
            let neutralCard = ExtractedRGB(r: 0.137, g: 0.137, b: 0.153)
            windowHex = neutralWin.blended(with: primaryRGB, fraction: 0.045).hexString
            cardHex = neutralCard.blended(with: primaryRGB, fraction: 0.055).hexString
        } else {
            windowHex = nil
            cardHex = nil
        }

        return ThemePalette(
            id: dynamicPaletteId,
            displayName: "Dynamic Wallpaper",
            subtitle: "\(mode.displayName) • Auto-synced from desktop",
            iconName: "photo.artframe",
            primaryAccentHex: primaryRGB.hexString,
            secondaryAccentHex: secondaryRGB.hexString,
            isMonochrome: false,
            isCustom: false,
            waveformHex: primaryRGB.hexString,
            cardBorderHex: nil,
            wellWashHex: nil,
            badgeFillHex: nil,
            primarySurfaceHex: cardHex,
            windowSurfaceHex: windowHex
        )
    }

    private static func clampAccent(h: Double, s: Double, b: Double) -> ExtractedRGB {
        let clampedS = min(max(s, 0.42), 0.78)
        let clampedB = min(max(b, 0.66), 0.86)
        return ExtractedRGB.fromHSB(h: h, s: clampedS, b: clampedB)
    }

    private static func hueDistance(_ a: Double, _ b: Double) -> Double {
        let diff = abs(a - b).truncatingRemainder(dividingBy: 1.0)
        return min(diff, 1.0 - diff)
    }
}

// MARK: - Event-Driven Desktop Wallpaper Observer (No Polling)

public final class WallpaperChangeObserver {
    private var tokens: [NSObjectProtocol] = []
    private var storeSource: DispatchSourceFileSystemObject?
    private var debounceWork: DispatchWorkItem?
    private let onChange: () -> Void

    public init(onChange: @escaping () -> Void) {
        self.onChange = onChange
    }

    public func start() {
        guard tokens.isEmpty else { return }
        let wsToken = NSWorkspace.shared.notificationCenter.addObserver(
            forName: NSWorkspace.activeSpaceDidChangeNotification,
            object: nil,
            queue: .main
        ) { [weak self] _ in self?.scheduleNotify() }

        let distToken = DistributedNotificationCenter.default().addObserver(
            forName: Notification.Name("com.apple.desktop.ready"),
            object: nil,
            queue: .main
        ) { [weak self] _ in self?.scheduleNotify() }

        let wpToken = DistributedNotificationCenter.default().addObserver(
            forName: Notification.Name("com.apple.wallpaper.changed"),
            object: nil,
            queue: .main
        ) { [weak self] _ in self?.scheduleNotify() }

        tokens = [wsToken, distToken, wpToken]
        startStoreWatcher()
    }

    private func startStoreWatcher() {
        guard storeSource == nil else { return }
        let home = FileManager.default.homeDirectoryForCurrentUser
        let candidates = [
            home.appendingPathComponent("Library/Application Support/com.apple.wallpaper/Store"),
            home.appendingPathComponent("Library/Containers/com.apple.wallpaper.agent/Data/Library/Application Support/com.apple.wallpaper/Store"),
        ]
        guard let storeDir = candidates.first(where: { FileManager.default.fileExists(atPath: $0.path) }) else { return }
        let fd = open(storeDir.path, O_EVTONLY)
        guard fd >= 0 else { return }
        let src = DispatchSource.makeFileSystemObjectSource(
            fileDescriptor: fd,
            eventMask: [.write, .rename, .delete],
            queue: .main
        )
        src.setEventHandler { [weak self] in self?.scheduleNotify() }
        src.setCancelHandler { close(fd) }
        src.resume()
        storeSource = src
    }

    public func stop() {
        debounceWork?.cancel()
        debounceWork = nil
        storeSource?.cancel()
        storeSource = nil
        for token in tokens {
            NSWorkspace.shared.notificationCenter.removeObserver(token)
            DistributedNotificationCenter.default().removeObserver(token)
        }
        tokens = []
    }

    private func scheduleNotify() {
        debounceWork?.cancel()
        let work = DispatchWorkItem { [weak self] in self?.onChange() }
        debounceWork = work
        DispatchQueue.main.asyncAfter(deadline: .now() + 0.5, execute: work)
    }

    deinit { stop() }
}
