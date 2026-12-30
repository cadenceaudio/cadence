import SwiftUI
import AppKit

/// Displays the official Cadence neon acoustic waveform mark with smooth rounded squircle geometry,
/// or renders a clean unboxed solid glyph (matching Equilibrium's header style) when solidColor is provided.
public struct CadenceBrandIconView: View {
    public let size: CGFloat
    public let cornerRadius: CGFloat
    public let glowColor: Color?
    public let solidColor: Color?

    public init(
        size: CGFloat = 24,
        cornerRadius: CGFloat? = nil,
        glowColor: Color? = nil,
        solidColor: Color? = nil
    ) {
        self.size = size
        self.cornerRadius = cornerRadius ?? (size * 0.22)
        self.glowColor = glowColor
        self.solidColor = solidColor
    }

    private var brandImage: NSImage {
        if let img = NSImage(named: NSImage.Name("CadenceLogo")) {
            return img
        }
        if let path = Bundle.main.path(forResource: "CadenceLogo", ofType: "png"),
           let img = NSImage(contentsOfFile: path) {
            return img
        }
        if let path = Bundle.main.path(forResource: "AppIcon", ofType: "icns"),
           let img = NSImage(contentsOfFile: path) {
            return img
        }
        return NSApp.applicationIconImage ?? NSImage(systemSymbolName: "waveform.circle.fill", accessibilityDescription: "Continuum") ?? NSImage()
    }

    public var body: some View {
        if let solidColor = solidColor {
            solidGlyphView(color: solidColor)
                .frame(width: size, height: size)
        } else {
            boxedAppIconView
                .frame(width: size, height: size)
        }
    }

    // MARK: - Unboxed Solid Glyph (Equilibrium Style)
    @ViewBuilder
    private func solidGlyphView(color: Color) -> some View {
        Canvas { context, canvasSize in
            let w = canvasSize.width
            let h = canvasSize.height
            let midY = h * 0.50

            // Optical center shifted slightly left to balance the right-side acoustic arch
            let center = CGPoint(x: w * 0.47, y: midY)

            // Proportional stroke weights tuned for 16pt - 32pt legibility
            let cStrokeWidth = max(2.0, w * 0.125)
            let innerStrokeWidth = max(1.3, w * 0.072)
            let archStrokeWidth = max(1.5, w * 0.085)

            // 1. Outer "C" Arc (Nearly complete circle; ~44° visual opening after round caps)
            var cPath = Path()
            cPath.addArc(
                center: center,
                radius: w * 0.36,
                startAngle: .degrees(34),
                endAngle: .degrees(326),
                clockwise: false
            )
            context.stroke(
                cPath,
                with: .color(color),
                style: StrokeStyle(lineWidth: cStrokeWidth, lineCap: .round)
            )

            // 2. Inner Acoustic Pulse Waveform (Shorter in height & length, 4 clean peaks)
            var wavePath = Path()
            // Start embedded inside the left "C" wall so it joins seamlessly
            wavePath.move(to: CGPoint(x: w * 0.14, y: midY))
            // Flat lead-in shelf
            wavePath.addLine(to: CGPoint(x: w * 0.25, y: midY))
            // 1st minor peak (up)
            wavePath.addLine(to: CGPoint(x: w * 0.31, y: h * 0.41))
            // 1st major trough (down)
            wavePath.addLine(to: CGPoint(x: w * 0.38, y: h * 0.64))
            // Center major peak (up - highest point, constrained to 0.33 for breathing room)
            wavePath.addLine(to: CGPoint(x: w * 0.46, y: h * 0.33))
            // 2nd minor trough (down)
            wavePath.addLine(to: CGPoint(x: w * 0.53, y: h * 0.59))
            // Return to centerline & short flat tail
            wavePath.addLine(to: CGPoint(x: w * 0.58, y: midY))
            wavePath.addLine(to: CGPoint(x: w * 0.61, y: midY))

            context.stroke(
                wavePath,
                with: .color(color),
                style: StrokeStyle(
                    lineWidth: innerStrokeWidth,
                    lineCap: .round,
                    lineJoin: .round
                )
            )

            // 3. Single Right-Side Acoustic Arch (Bridges the "C" opening cleanly)
            var archPath = Path()
            archPath.addArc(
                center: center,
                radius: w * 0.38,
                startAngle: .degrees(-24),
                endAngle: .degrees(24),
                clockwise: false
            )
            context.stroke(
                archPath,
                with: .color(color),
                style: StrokeStyle(lineWidth: archStrokeWidth, lineCap: .round)
            )
        }
        .accessibilityHidden(true)
    }

    // MARK: - Boxed Squircle App Icon (About / Modal Style)
    private var boxedAppIconView: some View {
        ZStack {
            if let glow = glowColor {
                RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                    .fill(glow.opacity(0.35))
                    .frame(width: size, height: size)
                    .blur(radius: size * 0.15)
            }

            Image(nsImage: brandImage)
                .resizable()
                .scaledToFit()
                .frame(width: size, height: size)
                .clipShape(RoundedRectangle(cornerRadius: cornerRadius, style: .continuous))
                .overlay(
                    RoundedRectangle(cornerRadius: cornerRadius, style: .continuous)
                        .strokeBorder(Color.white.opacity(0.12), lineWidth: 0.5)
                )
                .shadow(color: Color.black.opacity(0.28), radius: 2, x: 0, y: 1)
        }
    }
}
