import SwiftUI
import AppKit

public struct AppVersionInfo {
    public static var version: String {
        Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "1.0.0"
    }
    public static var build: String {
        Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "1"
    }
    public static var buildNumber: String {
        let parts = build.split(separator: ".")
        return parts.first.map(String.init) ?? build
    }
    public static var displayString: String {
        "v\(version) (b\(buildNumber))"
    }
    public static var fullDisplayString: String {
        "Version \(version) (Build \(build))"
    }
}

public final class AboutWindowController: NSObject, NSWindowDelegate {
    public static let shared = AboutWindowController()

    private var window: NSWindow?

    public func show() {
        if let existing = window {
            NSApp.activate(ignoringOtherApps: true)
            existing.makeKeyAndOrderFront(nil)
            return
        }

        let aboutView = AboutView { [weak self] in
            self?.close()
        }

        let hostingView = NSHostingView(rootView: aboutView)
        let win = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 440, height: 420),
            styleMask: [.titled, .closable],
            backing: .buffered,
            defer: false
        )
        win.title = "About Continuum"
        win.contentView = hostingView
        win.delegate = self
        win.center()
        win.isReleasedWhenClosed = false

        self.window = win
        NSApp.activate(ignoringOtherApps: true)
        win.makeKeyAndOrderFront(nil)
    }

    public func close() {
        window?.orderOut(nil)
        window = nil
    }

    public func windowWillClose(_ notification: Notification) {
        window = nil
    }
}

struct AboutView: View {
    var onDismiss: () -> Void

    var body: some View {
        VStack(spacing: 16) {
            CadenceBrandIconView(size: 92, cornerRadius: 21, glowColor: Color(red: 0.5, green: 0.35, blue: 0.95))

            VStack(spacing: 4) {
                Text("Continuum")
                    .font(.title)
                    .fontWeight(.bold)
                Text(AppVersionInfo.fullDisplayString)
                    .font(.subheadline)
                    .foregroundColor(.cadenceSecondaryText)
            }

            Text("Intelligent Music Workflow & Curation Studio\nBuilt with zero dependencies using pure Swift & Python")
                .font(.caption)
                .multilineTextAlignment(.center)
                .foregroundColor(.cadenceSecondaryText)
                .padding(.horizontal)

            Divider()

            VStack(alignment: .leading, spacing: 6) {
                HStack {
                    Text("• Local Library Protection:")
                        .fontWeight(.semibold)
                    Text("Zero hallucinated songs")
                        .foregroundColor(.cadenceSecondaryText)
                }
                HStack {
                    Text("• Sonic Analysis:")
                        .fontWeight(.semibold)
                    Text("Native waveform bridging")
                        .foregroundColor(.cadenceSecondaryText)
                }
                HStack {
                    Text("• Inter-App Sync:")
                        .fontWeight(.semibold)
                    Text("Equilibrium workout integration")
                        .foregroundColor(.cadenceSecondaryText)
                }
            }
            .font(.caption)
            .frame(maxWidth: .infinity, alignment: .leading)
            .padding(.horizontal, 24)

            Spacer()

            Button("Done") {
                onDismiss()
            }
            .keyboardShortcut(.defaultAction)
            .controlSize(.regular)
        }
        .padding(24)
        .frame(width: 440, height: 400)
    }
}
