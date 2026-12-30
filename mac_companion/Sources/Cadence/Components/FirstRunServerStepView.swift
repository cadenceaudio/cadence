import SwiftUI

/// Step 2 of the Onboarding Wizard: Configures the athlete's primary music server (Plex, Navidrome, or Jellyfin)
/// with live connection test verification so new users never land on "Plex Offline".
public struct FirstRunServerStepView: View {
    @ObservedObject var state: AppStateManager
    @Binding var selectedServerKind: String
    @Binding var plexUrl: String
    @Binding var plexToken: String
    @Binding var navidromeUrl: String
    @Binding var navidromeUser: String
    @Binding var navidromePassword: String

    @State private var isTesting: Bool = false
    @State private var testSuccess: Bool? = nil
    @State private var testMessage: String = ""

    public init(
        state: AppStateManager,
        selectedServerKind: Binding<String>,
        plexUrl: Binding<String>,
        plexToken: Binding<String>,
        navidromeUrl: Binding<String>,
        navidromeUser: Binding<String>,
        navidromePassword: Binding<String>
    ) {
        self.state = state
        self._selectedServerKind = selectedServerKind
        self._plexUrl = plexUrl
        self._plexToken = plexToken
        self._navidromeUrl = navidromeUrl
        self._navidromeUser = navidromeUser
        self._navidromePassword = navidromePassword
    }

    public var body: some View {
        VStack(alignment: .leading, spacing: 16) {
            VStack(alignment: .leading, spacing: 4) {
                Text("Connect Your Music Library")
                    .font(.system(size: 14, weight: .bold))
                Text("Continuum indexes your audio tracks and play history directly from your self-hosted media server.")
                    .font(.system(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }

            VStack(alignment: .leading, spacing: 12) {
                HStack(spacing: 8) {
                    Text("Server Platform:")
                        .font(.system(size: 11, weight: .medium))
                        .foregroundColor(.cadenceSecondaryText)
                        .lineLimit(1)
                        .fixedSize()
                    Picker("", selection: $selectedServerKind) {
                        Text("Plex Media Server").tag("plex")
                        Text("Navidrome (Subsonic)").tag("navidrome")
                        Text("Jellyfin").tag("jellyfin")
                    }
                    .pickerStyle(.segmented)
                }

                Divider().opacity(0.4)

                if selectedServerKind == "plex" {
                    plexFields
                } else if selectedServerKind == "navidrome" {
                    navidromeFields
                } else {
                    jellyfinFields
                }
            }
            .padding(14)
            .themeCard(theme: state.currentTheme)
        }
    }

    private var plexFields: some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 14, verticalSpacing: 10) {
            GridRow {
                Text("Plex Server URL:")
                    .font(.system(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .frame(width: 120, alignment: .leading)
                TextField("http://127.0.0.1:32400", text: $plexUrl)
                    .textFieldStyle(NeutralRoundedTextFieldStyle())
                    .font(.system(size: 11))
            }

            GridRow {
                Text("X-Plex-Token:")
                    .font(.system(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .frame(width: 120, alignment: .leading)
                HStack {
                    RevealableSecureField(placeholder: "Your 20-character Plex token", text: $plexToken)
                    ConnectionTestButton(
                        title: "Test Connection",
                        iconName: "antenna.radiowaves.left.and.right",
                        isTesting: isTesting,
                        onTest: { testPlexServer() }
                    )
                }
            }

            if !testMessage.isEmpty {
                GridRow {
                    Color.clear.frame(width: 120, height: 0)
                    ConnectionTestButton(
                        isTesting: isTesting,
                        message: testMessage,
                        success: testSuccess,
                        onTest: {}
                    ).resultView
                }
            }

            GridRow {
                Color.clear.frame(width: 120, height: 0)
                Text("Find your token in Plex Web under Settings → Account, or via browser Developer Tools. You can also sign in via OAuth in Continuum Settings later.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var navidromeFields: some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 14, verticalSpacing: 10) {
            GridRow {
                Text("Server URL:")
                    .font(.system(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .frame(width: 120, alignment: .leading)
                TextField("http://localhost:4533", text: $navidromeUrl)
                    .textFieldStyle(NeutralRoundedTextFieldStyle())
                    .font(.system(size: 11))
            }

            GridRow {
                Text("Username:")
                    .font(.system(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .frame(width: 120, alignment: .leading)
                TextField("admin", text: $navidromeUser)
                    .textFieldStyle(NeutralRoundedTextFieldStyle())
                    .font(.system(size: 11))
            }

            GridRow {
                Text("Password:")
                    .font(.system(size: 11))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .frame(width: 120, alignment: .leading)
                HStack {
                    RevealableSecureField(placeholder: "Subsonic Password or App Token", text: $navidromePassword)
                    ConnectionTestButton(
                        title: "Test Connection",
                        iconName: "antenna.radiowaves.left.and.right",
                        isTesting: isTesting,
                        onTest: { testNavidromeServer() }
                    )
                }
            }

            if !testMessage.isEmpty {
                GridRow {
                    Color.clear.frame(width: 120, height: 0)
                    ConnectionTestButton(
                        isTesting: isTesting,
                        message: testMessage,
                        success: testSuccess,
                        onTest: {}
                    ).resultView
                }
            }

            GridRow {
                Color.clear.frame(width: 120, height: 0)
                Text("Navidrome connects using standard OpenSubsonic REST authentication.")
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
    }

    private var jellyfinFields: some View {
        VStack(alignment: .leading, spacing: 8) {
            Text("Jellyfin support is available as a secondary provider. You can configure full server URLs and API keys in Continuum Settings.")
                .font(.caption2)
                .foregroundColor(.cadenceSecondaryText)
                .fixedSize(horizontal: false, vertical: true)
        }
    }

    private func testPlexServer() {
        let currentUrl = plexUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentToken = plexToken.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !currentToken.isEmpty else {
            testSuccess = false
            testMessage = "Please enter your Plex token."
            return
        }

        isTesting = true
        testSuccess = nil
        testMessage = "Testing Plex connection..."

        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: state.repoPath,
                arguments: ["cli_actions.py", "--test-plex", "--url", currentUrl, "--token", currentToken]
            )
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isTesting = false
                if let success = json["success"] as? Bool, success {
                    let name = json["server_name"] as? String ?? "Plex"
                    self.testSuccess = true
                    self.testMessage = "Connected to '\(name)'"
                } else {
                    self.testSuccess = false
                    self.testMessage = json["error"] as? String ?? "Connection failed"
                }
            }
        }
    }

    private func testNavidromeServer() {
        let currentUrl = navidromeUrl.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentUser = navidromeUser.trimmingCharacters(in: .whitespacesAndNewlines)
        let currentPw = navidromePassword.trimmingCharacters(in: .whitespacesAndNewlines)

        isTesting = true
        testSuccess = nil
        testMessage = "Testing Navidrome connection..."

        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--test-navidrome"]
            if !currentUrl.isEmpty { args.append(contentsOf: ["--navidrome-url", currentUrl]) }
            if !currentUser.isEmpty { args.append(contentsOf: ["--navidrome-user", currentUser]) }
            if !currentPw.isEmpty { args.append(contentsOf: ["--navidrome-password", currentPw]) }
            let res = AppStateManager.runPythonSync(
                repoPath: state.repoPath,
                arguments: args
            )
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.isTesting = false
                let success = json["success"] as? Bool ?? false
                let msg = json["message"] as? String ?? (success ? "Navidrome online" : "Connection failed")
                self.testSuccess = success
                self.testMessage = msg
            }
        }
    }
}
