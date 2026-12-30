import SwiftUI
import AppKit

/// Standalone Window Controller for Oura Cloud OAuth2 Authorization & Guided Setup Assistant.
public final class OuraLoginWindowController: NSObject, NSWindowDelegate {
    public static let shared = OuraLoginWindowController()

    private var window: NSWindow?
    private var onOAuthCodeCapturedCallback: ((String, String, String) -> Void)?
    private var onTokenCapturedCallback: ((String) -> Void)?

    private override init() {
        super.init()
    }

    public func show(
        initialClientId: String = "",
        initialClientSecret: String = "",
        onOAuthCodeCaptured: @escaping (String, String, String) -> Void,
        onTokenCaptured: @escaping (String) -> Void
    ) {
        self.onOAuthCodeCapturedCallback = onOAuthCodeCaptured
        self.onTokenCapturedCallback = onTokenCaptured

        if let existing = window {
            existing.orderOut(nil)
            window = nil
        }

        let loginView = OuraLoginWindowView(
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
            },
            onTokenCaptured: { [weak self] token in
                self?.onTokenCapturedCallback?(token)
                DispatchQueue.main.asyncAfter(deadline: .now() + 0.8) {
                    self?.close()
                }
            }
        )

        let hostingView = NSHostingView(rootView: loginView)

        let win = NSWindow(
            contentRect: NSRect(x: 0, y: 0, width: 780, height: 840),
            styleMask: [.titled, .closable, .resizable, .miniaturizable],
            backing: .buffered,
            defer: false
        )
        win.title = "Continuum — Oura Ring OAuth2 Setup Assistant"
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

struct OuraLoginWindowView: View {
    var onDismiss: () -> Void
    var onOAuthCodeCaptured: (String, String, String) -> Void
    var onTokenCaptured: (String) -> Void

    @State private var clientId: String
    @State private var clientSecret: String
    @State private var legacyPat: String = ""
    @State private var authURL: URL?
    @State private var isLoading = false
    @State private var copiedField: String? = nil
    @State private var statusText: String

    private static let portalURL = "https://developer.ouraring.com/applications"
    private static let defaultDisplayName = "Continuum"
    private static let defaultDescription = "Personal AI DJ and readiness sync"
    private static let baseLocalURL = "http://localhost:8976/"
    private static let redirectURI = "http://localhost:8976/callback"
    private static let scopes = "email personal daily heartrate workout tag session spo2 stress"

    init(
        initialClientId: String,
        initialClientSecret: String,
        onDismiss: @escaping () -> Void,
        onOAuthCodeCaptured: @escaping (String, String, String) -> Void,
        onTokenCaptured: @escaping (String) -> Void
    ) {
        self.onDismiss = onDismiss
        self.onOAuthCodeCaptured = onOAuthCodeCaptured
        self.onTokenCaptured = onTokenCaptured
        let cleanId = initialClientId.trimmingCharacters(in: .whitespacesAndNewlines)
        let cleanSecret = initialClientSecret.trimmingCharacters(in: .whitespacesAndNewlines)
        _clientId = State(initialValue: cleanId)
        _clientSecret = State(initialValue: cleanSecret)

        if !cleanId.isEmpty && !cleanSecret.isEmpty,
           let generated = Self.buildAuthorizeURL(clientId: cleanId) {
            _authURL = State(initialValue: generated)
            _statusText = State(initialValue: "Sign in to Oura below and click 'Allow' to authorize Cadence.")
        } else {
            _authURL = State(initialValue: nil)
            _statusText = State(initialValue: "Follow the 3-step cheat sheet below to register your application at developer.ouraring.com.")
        }
    }

    private static func buildAuthorizeURL(clientId: String) -> URL? {
        var comps = URLComponents(string: "https://cloud.ouraring.com/oauth/authorize")
        comps?.queryItems = [
            URLQueryItem(name: "response_type", value: "code"),
            URLQueryItem(name: "client_id", value: clientId),
            URLQueryItem(name: "redirect_uri", value: redirectURI),
            URLQueryItem(name: "scope", value: scopes),
            URLQueryItem(name: "state", value: "cadence_oauth2")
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
            statusText = "Sign in to Oura below and click 'Allow' to complete authorization."
        }
    }

    var body: some View {
        VStack(spacing: 0) {
            // Header Bar
            HStack(alignment: .center, spacing: 12) {
                Image(systemName: "circle.circle.fill")
                    .foregroundColor(.blue)
                    .font(.system(size: 28))

                VStack(alignment: .leading, spacing: 2) {
                    Text("Oura Ring Cloud v2 — OAuth2 Setup")
                        .font(.headline)
                    Text(statusText)
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                }

                Spacer()

                if authURL != nil {
                    Button("Back to Cheat Sheet") {
                        authURL = nil
                        statusText = "Follow the 3-step cheat sheet below to register your application at developer.ouraring.com."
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

            // Main Body: Consent WebKit View OR Step-by-Step Setup Guide
            if let activeURL = authURL {
                ZStack(alignment: .top) {
                    OuraWebViewRepresentable(
                        targetURL: activeURL,
                        onLoadingChanged: { loading in
                            self.isLoading = loading
                        },
                        onOAuthCodeReceived: { code in
                            let cleanId = clientId.trimmingCharacters(in: .whitespacesAndNewlines)
                            let cleanSecret = clientSecret.trimmingCharacters(in: .whitespacesAndNewlines)
                            self.statusText = "OAuth2 Authorization Code received! Exchanging for tokens..."
                            onOAuthCodeCaptured(code, cleanId, cleanSecret)
                        },
                        onTokenCaptured: { token in
                            self.statusText = "Legacy token detected! Saving..."
                            onTokenCaptured(token)
                        }
                    )

                    if isLoading {
                        HStack(spacing: 8) {
                            ProgressView()
                                .controlSize(.small)
                            Text("Loading Oura Authorization...")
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
                                .foregroundColor(.blue)
                                .font(.title3)
                            VStack(alignment: .leading, spacing: 2) {
                                Text("Local Privacy Architecture & Shared Equilibrium Credentials")
                                    .font(.subheadline.bold())
                                Text("Continuum runs 100% locally on your Mac and shares Oura OAuth2 credentials seamlessly with Equilibrium. Use the 1-click cheat sheet below to register or authorize your personal developer key.")
                                    .font(.caption)
                                    .foregroundColor(.cadenceSecondaryText)
                                    .fixedSize(horizontal: false, vertical: true)
                            }
                        }
                        .padding(12)
                        .background(Color.blue.opacity(0.08))
                        .cornerRadius(8)

                        // STEP 1: Open Developer Portal
                        VStack(alignment: .leading, spacing: 8) {
                            HStack(spacing: 8) {
                                stepBadge("1")
                                Text("Open the Oura Developer Portal")
                                    .font(.headline)
                            }
                            Text("Click below to open the developer portal in your browser, sign in, and click '+ New Application' (or select your existing Equilibrium/Cadence app):")
                                .font(.caption)
                                .foregroundColor(.cadenceSecondaryText)

                            Button(action: {
                                if let url = URL(string: Self.portalURL) {
                                    NSWorkspace.shared.open(url)
                                }
                            }) {
                                HStack(spacing: 6) {
                                    Image(systemName: "arrow.up.right.square")
                                    Text("Open developer.ouraring.com/applications ↗")
                                        .bold()
                                }
                            }
                            .buttonStyle(.borderedProminent)
                            .controlSize(.regular)
                        }

                        // STEP 2: 1-Click Copy Cheat Sheet
                        VStack(alignment: .leading, spacing: 10) {
                            HStack(spacing: 8) {
                                stepBadge("2")
                                Text("Fill Out Oura's Form (1-Click Copy Cheat Sheet)")
                                    .font(.headline)
                            }
                            Text("Click [Copy] on each field below and paste it directly into the corresponding box on Oura's web form:")
                                .font(.caption)
                                .foregroundColor(.cadenceSecondaryText)

                            VStack(spacing: 8) {
                                cheatSheetRow(
                                    title: "Display Name*",
                                    value: Self.defaultDisplayName,
                                    identifier: "display_name",
                                    hint: "Name displayed on your personal consent screen."
                                )
                                cheatSheetRow(
                                    title: "Description*",
                                    value: Self.defaultDescription,
                                    identifier: "description",
                                    hint: "Short summary of what your application does."
                                )
                                cheatSheetRow(
                                    title: "Website / Privacy / Terms*",
                                    value: Self.baseLocalURL,
                                    identifier: "base_url",
                                    hint: "Paste this same URL into Website, Privacy Policy, and Terms of Service."
                                )
                                cheatSheetRow(
                                    title: "Redirect URIs*",
                                    value: Self.redirectURI,
                                    identifier: "redirect_uri",
                                    hint: "Paste into Redirect URIs and click '+ Add URI' below the box."
                                )

                                // Scopes Helper Row
                                VStack(alignment: .leading, spacing: 6) {
                                    HStack {
                                        Text("Scopes:")
                                            .font(.caption.bold())
                                        Spacer()
                                        Text("Check all 11 boxes")
                                            .font(.caption)
                                            .foregroundColor(.blue)
                                    }
                                    HStack(spacing: 4) {
                                        scopeBadge("Daily")
                                        scopeBadge("Heartrate")
                                        scopeBadge("SpO2")
                                        scopeBadge("Stress")
                                        scopeBadge("Workout")
                                        scopeBadge("Session")
                                        scopeBadge("Personal")
                                        scopeBadge("Tag")
                                        scopeBadge("Heart Health")
                                    }
                                    Text("Tip: Simply check ALL checkboxes under Scopes on Oura's form, then click 'Save' / 'Create Application'.")
                                        .font(.caption2)
                                        .foregroundColor(.cadenceSecondaryText)
                                }
                                .padding(10)
                                .background(Color.secondary.opacity(0.06))
                                .cornerRadius(8)
                            }
                            .padding(10)
                            .background(Color.secondary.opacity(0.04))
                            .cornerRadius(10)
                        }

                        // STEP 3: Enter Client ID & Secret
                        VStack(alignment: .leading, spacing: 10) {
                            HStack(spacing: 8) {
                                stepBadge("3")
                                Text("Paste Credentials & Connect")
                                    .font(.headline)
                            }
                            Text("Once created, Oura displays your Client ID and Client Secret. Copy them from the webpage and paste below:")
                                .font(.caption)
                                .foregroundColor(.cadenceSecondaryText)

                            VStack(spacing: 10) {
                                HStack(spacing: 8) {
                                    TextField("Enter Oura Client ID", text: $clientId)
                                        .textFieldStyle(NeutralRoundedTextFieldStyle())

                                    Button("Paste") {
                                        pasteFromClipboard(target: $clientId)
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                                }

                                HStack(spacing: 8) {
                                    SecureField("Enter Oura Client Secret", text: $clientSecret)
                                        .textFieldStyle(NeutralRoundedTextFieldStyle())

                                    Button("Paste") {
                                        pasteFromClipboard(target: $clientSecret)
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                                }

                                HStack {
                                    Spacer()
                                    Button("Authorize & Connect Oura (OAuth2)") {
                                        startOAuthFlow()
                                    }
                                    .buttonStyle(.borderedProminent)
                                    .controlSize(.large)
                                    .disabled(
                                        clientId.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ||
                                        clientSecret.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
                                    )
                                    Spacer()
                                }
                                .padding(.top, 4)
                            }
                            .padding(12)
                            .background(Color.secondary.opacity(0.06))
                            .cornerRadius(10)
                        }

                        // Secondary Fallback for Legacy PATs
                        DisclosureGroup("Legacy Personal Access Token (Deprecated by Oura)") {
                            VStack(alignment: .leading, spacing: 6) {
                                Text("If you already have an active legacy token created before October 2025, you can enter it here:")
                                    .font(.caption)
                                    .foregroundColor(.cadenceSecondaryText)

                                HStack(spacing: 8) {
                                    SecureField("Existing Personal Access Token", text: $legacyPat)
                                        .textFieldStyle(NeutralRoundedTextFieldStyle())

                                    Button("Use Token") {
                                        let clean = legacyPat.trimmingCharacters(in: .whitespacesAndNewlines)
                                        if !clean.isEmpty {
                                            onTokenCaptured(clean)
                                        }
                                    }
                                    .buttonStyle(.bordered)
                                    .controlSize(.small)
                                    .disabled(legacyPat.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                                }
                            }
                            .padding(.top, 6)
                        }
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                    }
                    .padding(20)
                }
            }
        }
    }

    // MARK: - View Helpers

    private func stepBadge(_ number: String) -> some View {
        Text(number)
            .font(.caption.bold())
            .foregroundColor(.white)
            .frame(width: 22, height: 22)
            .background(Circle().fill(Color.blue))
    }

    private func scopeBadge(_ title: String) -> some View {
        Text("✓ \(title)")
            .font(.system(size: 10, weight: .semibold))
            .padding(.horizontal, 6)
            .padding(.vertical, 2)
            .background(Color.blue.opacity(0.12))
            .foregroundColor(.blue)
            .cornerRadius(4)
    }

    private func cheatSheetRow(title: String, value: String, identifier: String, hint: String) -> some View {
        VStack(alignment: .leading, spacing: 3) {
            HStack {
                Text(title)
                    .font(.caption.bold())
                Spacer()
                Button(action: {
                    copyToClipboard(text: value, identifier: identifier)
                }) {
                    HStack(spacing: 4) {
                        Image(systemName: copiedField == identifier ? "checkmark" : "doc.on.doc")
                        Text(copiedField == identifier ? "Copied! ✓" : "Copy")
                    }
                }
                .buttonStyle(.bordered)
                .controlSize(.mini)
                .foregroundColor(copiedField == identifier ? .green : .primary)
            }

            Text(value)
                .font(.system(.caption, design: .monospaced))
                .padding(.horizontal, 6)
                .padding(.vertical, 3)
                .frame(maxWidth: .infinity, alignment: .leading)
                .background(ThemeManager.shared.activePalette.inputSurface)
                .cornerRadius(4)

            Text(hint)
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
        }
        .padding(8)
        .background(Color.secondary.opacity(0.04))
        .cornerRadius(6)
    }
}
