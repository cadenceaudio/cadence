import SwiftUI
import AppKit

/// Standalone Window Controller for WHOOP 4.0 OAuth2 Authorization & Guided Setup Assistant.
public final class WhoopLoginWindowController: NSObject, NSWindowDelegate {
    public static let shared = WhoopLoginWindowController()

    private var window: NSWindow?
    private var onOAuthCodeCapturedCallback: ((String, String, String) -> Void)?

    private override init() {
        super.init()
    }

    public func show(
        initialClientId: String = "",
        initialClientSecret: String = "",
        onOAuthCodeCaptured: @escaping (String, String, String) -> Void
    ) {
        self.onOAuthCodeCapturedCallback = onOAuthCodeCaptured

        if let existing = window {
            existing.orderOut(nil)
            window = nil
        }

        let loginView = WhoopLoginWindowView(
            initialClientId: initialClientId,
            initialClientSecret: initialClientSecret,
            onDismiss: { [weak self] in
                self?.close()
            },
            onOAuthCodeCaptured: { [weak self] code, clientId, clientSecret in
                self?.onOAuthCodeCapturedCallback?(code, clientId, clientSecret)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
                    self?.close()
                }
            }
        )

        let hostingView = NSHostingView(rootView: loginView)
        let win = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 780, height: 800),
            styleMask: [.titled, .closable, .resizable, .miniaturizable],
            backing: .buffered,
            defer: false
        )
        win.title = "Continuum — WHOOP 4.0 OAuth2 Setup Assistant"
        win.contentView = hostingView
        win.delegate = self
        win.center()
        win.isReleasedWhenClosed = false
        win.level = .floating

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

struct WhoopLoginWindowView: View {
    var onDismiss: () -> Void
    var onOAuthCodeCaptured: (String, String, String) -> Void

    @State private var clientId: String
    @State private var clientSecret: String
    @State private var authURL: URL?
    @State private var isLoading = false
    @State private var copiedField: String? = nil
    @State private var statusText: String
    @State private var isExchanging = false
    @State private var exchangeSuccess: Bool? = nil

    private static let portalURL = "https://developer-dashboard.whoop.com/"
    private static let redirectURI = "https://localhost:8977/callback"
    private static let scopes = "offline read:profile read:recovery read:cycles read:workout read:sleep"

    init(
        initialClientId: String,
        initialClientSecret: String,
        onDismiss: @escaping () -> Void,
        onOAuthCodeCaptured: @escaping (String, String, String) -> Void
    ) {
        self.onDismiss = onDismiss
        self.onOAuthCodeCaptured = onOAuthCodeCaptured
        let cleanId = initialClientId.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanSecret = initialClientSecret.trimmingCharacters(in: .whitespacesAndNewlines)
        _clientId = State(initialValue: cleanId)
        _clientSecret = State(initialValue: cleanSecret)

        if !cleanId.isEmpty && !cleanSecret.isEmpty,
           let generated = Self.buildAuthorizeURL(clientId: cleanId) {
            _authURL = State(initialValue: generated)
            _statusText = State(initialValue: "Sign in to WHOOP below and click 'Allow' to authorize Cadence.")
        } else {
            _authURL = State(initialValue: nil)
            _statusText = State(initialValue: "Follow the 3-step cheat sheet below to register your app at developer-dashboard.whoop.com.")
        }
    }

    private static func buildAuthorizeURL(clientId: String) -> URL? {
        var comps = URLComponents(string: "https://api.prod.whoop.com/oauth/oauth2/auth")
        comps?.queryItems = [
            URLQueryItem(name: "response_type", value: "code"),
            URLQueryItem(name: "client_id", value: clientId),
            URLQueryItem(name: "redirect_uri", value: redirectURI),
            URLQueryItem(name: "scope", value: scopes),
            URLQueryItem(name: "state", value: "cadence_whoop_oauth2")
        ]
        return comps?.url
    }

    private func copyToClipboard(text: String, identifier: String) {
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(text, forType: .string)
        copiedField = identifier
        DispatchQueue.main.asyncAfter(deadline: .now() + 2.0) {
            if copiedField == identifier {
                copiedField = nil
            }
        }
    }

    private func pasteFromClipboard(target: Binding<String>) {
        if let clip = NSPasteboard.general.string(forType: .string)?.trimmingCharacters(in: .whitespacesAndNewlines), !clip.isEmpty {
            target.wrappedValue = clip
        }
    }

    private func startOAuthFlow() {
        let cleanId = clientId.trimmingCharacters(in: .whitespacesAndNewlines)
        if let url = Self.buildAuthorizeURL(clientId: cleanId) {
            authURL = url
            statusText = "Sign in to WHOOP below and click 'Allow' to complete authorization."
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            // Header Bar
            HStack(alignment: .center, spacing: 12) {
                Image(systemName: "figure.run")
                    .foregroundColor(.yellow)
                    .font(.system(size: 26))

                VStack(alignment: .leading, spacing: 2) {
                    Text("WHOOP 4.0 Strap — OAuth2 Setup")
                        .font(.headline)
                    Text(statusText)
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                }

                Spacer()

                if authURL != nil {
                    Button("Back to Cheat Sheet") {
                        authURL = nil
                        statusText = "Follow the 3-step cheat sheet below to register your app at developer-dashboard.whoop.com."
                    }
                    .buttonStyle(.bordered)
                    .controlSize(.small)
                }

                Button("Cancel") {
                    onDismiss()
                }
                .buttonStyle(.bordered)
                .controlSize(.small)
                .keyboardShortcut(.cancelAction)
            }
            .padding(.horizontal, 16)
            .padding(.vertical, 12)
            .background(Color(NSColor.windowBackgroundColor))

            Divider()

            if let activeURL = authURL {
                ZStack(alignment: .top) {
                    WhoopWebViewRepresentable(
                        targetURL: activeURL,
                        onLoadingChanged: { loading in
                            self.isLoading = loading
                        },
                        onOAuthCodeReceived: { code in
                            let cleanId = clientId.trimmingCharacters(in: .whitespacesAndNewlines)
                            let cleanSecret = clientSecret.trimmingCharacters(in: .whitespacesAndNewlines)
                            self.isExchanging = true
                            self.statusText = "OAuth2 Authorization Code received! Exchanging for tokens..."
                            onOAuthCodeCaptured(code, cleanId, cleanSecret)
                        }
                    )

                    if isLoading {
                        HStack(spacing: 8) {
                            ProgressView()
                                .controlSize(.small)
                            Text("Loading WHOOP Authorization...")
                                .font(.caption)
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        .padding(8)
                        .background(.regularMaterial, in: RoundedRectangle(cornerRadius: 8))
                        .padding(.top, 12)
                    }
                }
            } else {
                ScrollView {
                    VStack(alignment: .leading, spacing: 18) {
                        // Reassurance Banner
                        HStack(alignment: .top, spacing: 10) {
                            Image(systemName: "shield.lefthalf.filled")
                                .foregroundColor(.yellow)
                                .font(.title3)
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Local Privacy Architecture & Shared Health Signal")
                                    .font(.subheadline.bold())
                                Text("Continuum runs 100% locally on your Mac. Biometrics are ingested directly from WHOOP's official OAuth2 REST API and securely stored in your personal macOS environment.")
                                    .font(.caption)
                                    .foregroundColor(.cadenceSecondaryText)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .padding(12)
                        .background(Color.yellow.opacity(0.08))
                        .cornerRadius(8)

                        // Step 1: Open Developer Dashboard
                        VStack(alignment: .leading, spacing: 8) {
                            HStack {
                                Text("Step 1: Open WHOOP Developer Dashboard")
                                    .font(.subheadline.bold())
                                Spacer()
                                Link(destination: URL(string: Self.portalURL)!) {
                                    Label("Open Developer Portal", systemImage: "arrow.up.right.square")
                                        .font(.caption)
                                }
                            }
                            Text("Log in with your WHOOP athlete account at developer-dashboard.whoop.com and create or open your app.")
                                .font(.caption)
                                .foregroundColor(.cadenceSecondaryText)
                        }
                        .padding(12)
                        .background(Color(NSColor.controlBackgroundColor))
                        .cornerRadius(8)

                        // Step 2: Configure Redirect URI
                        VStack(alignment: .leading, spacing: 8) {
                            Text("Step 2: Add Redirect URI to WHOOP App Settings")
                                .font(.subheadline.bold())
                            Text("Under your app's 'Redirect URIs' in the WHOOP dashboard, add the exact callback URL below:")
                                .font(.caption)
                                .foregroundColor(.cadenceSecondaryText)

                            HStack(spacing: 8) {
                                Text(Self.redirectURI)
                                    .font(.system(.caption, design: .monospaced))
                                    .foregroundColor(.primary)
                                    .padding(.horizontal, 8)
                                    .padding(.vertical, 4)
                                    .background(ThemeManager.shared.activePalette.inputSurface)
                                    .cornerRadius(4)
                                Spacer()
                                Button(copiedField == "redirect_uri" ? "✓ Copied" : "Copy URI") {
                                    copyToClipboard(text: Self.redirectURI, identifier: "redirect_uri")
                                }
                                .buttonStyle(.bordered)
                                .controlSize(.small)
                            }
                        }
                        .padding(12)
                        .background(Color(NSColor.controlBackgroundColor))
                        .cornerRadius(8)

                        // Step 3: Enter Client ID & Secret
                        VStack(alignment: .leading, spacing: 12) {
                            Text("Step 3: Paste Client ID & Client Secret")
                                .font(.subheadline.bold())

                            VStack(alignment: .leading, spacing: 6) {
                                Text("Client ID:")
                                    .font(.caption)
                                    .foregroundColor(.cadenceSecondaryText)
                                HStack(spacing: 8) {
                                    TextField("e.g. 02e32e8a-8348-4136-9e53-87ad6602733e", text: $clientId)
                                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                                    Button("Paste") {
                                        pasteFromClipboard(target: $clientId)
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                                }
                            }

                            VStack(alignment: .leading, spacing: 6) {
                                Text("Client Secret:")
                                    .font(.caption)
                                    .foregroundColor(.cadenceSecondaryText)
                                HStack(spacing: 8) {
                                    SecureField("Paste WHOOP Client Secret", text: $clientSecret)
                                        .textFieldStyle(NeutralRoundedTextFieldStyle())
                                    Button("Paste") {
                                        pasteFromClipboard(target: $clientSecret)
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                                }
                            }

                            HStack {
                                Spacer()
                                Button("Authorize & Connect WHOOP (OAuth2)") {
                                    startOAuthFlow()
                                }
                                .buttonStyle(.borderedProminent)
                                .tint(.yellow)
                                .disabled(clientId.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty || clientSecret.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                            }
                            .padding(.top, 4)
                        }
                        .padding(12)
                        .background(Color(NSColor.controlBackgroundColor))
                        .cornerRadius(8)
                    }
                    .padding(16)
                }
            }
        }
    }
}
