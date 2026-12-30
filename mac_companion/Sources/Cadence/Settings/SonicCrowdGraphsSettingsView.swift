import SwiftUI

/// Section 0, Sub-Tab 2: Sonic & Crowd Graphs
/// Contains AudioMuse-AI, Last.fm, and ListenBrainz intelligence providers.
public struct SonicCrowdGraphsSettingsView: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var webAlerts = WebAlertsService.shared

    // AudioMuse Bindings
    @Binding var enableAudioMuse: Bool
    @Binding var audioMuseUrl: String
    @Binding var audioMuseToken: String
    @Binding var preferAudioMuse: Bool
    @Binding var isTestingAudioMuse: Bool
    @Binding var testAudioMuseMessage: String
    @Binding var testAudioMuseSuccess: Bool?
    @Binding var audioMuseIsScanning: Bool
    @Binding var audioMuseProgressPct: Double?
    @Binding var audioMuseSummary: String
    @Binding var isFetchingAudioMuseStatus: Bool
    let onTestAudioMuse: () -> Void
    let onFetchAudioMuseStatus: () -> Void

    // Last.fm Bindings
    @Binding var enableLastFM: Bool
    @Binding var lastfmApiKey: String
    @Binding var lastfmUsername: String
    @Binding var lastfmScrobbleMode: String
    @Binding var isTestingLastFM: Bool
    @Binding var testLastFMMessage: String
    @Binding var testLastFMSuccess: Bool?
    @Binding var showClearScrobblesAlert: Bool
    @Binding var isClearingScrobbles: Bool
    let onTestLastFM: () -> Void

    // ListenBrainz Bindings
    @Binding var enableListenBrainz: Bool
    @Binding var listenbrainzUsername: String
    @Binding var listenbrainzUserToken: String
    @Binding var isTestingListenBrainz: Bool
    @Binding var testListenBrainzMessage: String
    @Binding var testListenBrainzSuccess: Bool?
    @Binding var listenbrainzMirror: ListenBrainzMirrorDraft
    let onTestListenBrainz: () -> Void
    let onTestListenBrainzBackup: () -> Void

    public init(
        state: AppStateManager,
        enableAudioMuse: Binding<Bool>,
        audioMuseUrl: Binding<String>,
        audioMuseToken: Binding<String>,
        preferAudioMuse: Binding<Bool>,
        isTestingAudioMuse: Binding<Bool>,
        testAudioMuseMessage: Binding<String>,
        testAudioMuseSuccess: Binding<Bool?>,
        audioMuseIsScanning: Binding<Bool>,
        audioMuseProgressPct: Binding<Double?>,
        audioMuseSummary: Binding<String>,
        isFetchingAudioMuseStatus: Binding<Bool>,
        onTestAudioMuse: @escaping () -> Void,
        onFetchAudioMuseStatus: @escaping () -> Void,
        enableLastFM: Binding<Bool>,
        lastfmApiKey: Binding<String>,
        lastfmUsername: Binding<String>,
        lastfmScrobbleMode: Binding<String>,
        isTestingLastFM: Binding<Bool>,
        testLastFMMessage: Binding<String>,
        testLastFMSuccess: Binding<Bool?>,
        showClearScrobblesAlert: Binding<Bool>,
        isClearingScrobbles: Binding<Bool>,
        onTestLastFM: @escaping () -> Void,
        enableListenBrainz: Binding<Bool>,
        listenbrainzUsername: Binding<String>,
        listenbrainzUserToken: Binding<String>,
        isTestingListenBrainz: Binding<Bool>,
        testListenBrainzMessage: Binding<String>,
        testListenBrainzSuccess: Binding<Bool?>,
        listenbrainzMirror: Binding<ListenBrainzMirrorDraft>,
        onTestListenBrainz: @escaping () -> Void,
        onTestListenBrainzBackup: @escaping () -> Void
    ) {
        self.state = state
        self._enableAudioMuse = enableAudioMuse
        self._audioMuseUrl = audioMuseUrl
        self._audioMuseToken = audioMuseToken
        self._preferAudioMuse = preferAudioMuse
        self._isTestingAudioMuse = isTestingAudioMuse
        self._testAudioMuseMessage = testAudioMuseMessage
        self._testAudioMuseSuccess = testAudioMuseSuccess
        self._audioMuseIsScanning = audioMuseIsScanning
        self._audioMuseProgressPct = audioMuseProgressPct
        self._audioMuseSummary = audioMuseSummary
        self._isFetchingAudioMuseStatus = isFetchingAudioMuseStatus
        self.onTestAudioMuse = onTestAudioMuse
        self.onFetchAudioMuseStatus = onFetchAudioMuseStatus
        self._enableLastFM = enableLastFM
        self._lastfmApiKey = lastfmApiKey
        self._lastfmUsername = lastfmUsername
        self._lastfmScrobbleMode = lastfmScrobbleMode
        self._isTestingLastFM = isTestingLastFM
        self._testLastFMMessage = testLastFMMessage
        self._testLastFMSuccess = testLastFMSuccess
        self._showClearScrobblesAlert = showClearScrobblesAlert
        self._isClearingScrobbles = isClearingScrobbles
        self.onTestLastFM = onTestLastFM
        self._enableListenBrainz = enableListenBrainz
        self._listenbrainzUsername = listenbrainzUsername
        self._listenbrainzUserToken = listenbrainzUserToken
        self._isTestingListenBrainz = isTestingListenBrainz
        self._testListenBrainzMessage = testListenBrainzMessage
        self._testListenBrainzSuccess = testListenBrainzSuccess
        self._listenbrainzMirror = listenbrainzMirror
        self.onTestListenBrainz = onTestListenBrainz
        self.onTestListenBrainzBackup = onTestListenBrainzBackup
    }

    public var body: some View {
        VStack(spacing: 16) {
            audioMuseCardSection
            BpmHydrationSettingsCard(state: state)
            lastfmCardSection
            ListenBrainzSettingsCard(
                state: state,
                enableListenBrainz: $enableListenBrainz,
                username: $listenbrainzUsername,
                userToken: $listenbrainzUserToken,
                isTesting: $isTestingListenBrainz,
                testMessage: $testListenBrainzMessage,
                testSuccess: $testListenBrainzSuccess,
                mirror: $listenbrainzMirror,
                onTestPrimary: onTestListenBrainz,
                onTestBackup: onTestListenBrainzBackup
            )
        }
        .onAppear {
            if enableAudioMuse && state.audiomuseSummary == nil {
                state.fetchAudioMuseSummary()
            }
            webAlerts.poll(force: true)
        }
    }

    // MARK: - 1. AudioMuse-AI Card
    private var audioMuseCardSection: some View {
        SettingsBubbleCard(
            title: "AudioMuse-AI (Sonic Intelligence Provider)",
            subtitle: "Self-hosted local neural vector embeddings and smooth acoustic transitions.",
            icon: "waveform.path.ecg",
            accentColor: .purple
        ) {
            VStack(alignment: .leading, spacing: 12) {
                if !enableAudioMuse {
                    HStack(spacing: 8) {
                        Image(systemName: "pause.circle.fill")
                            .foregroundColor(.cadenceSecondaryText)
                        Text("AudioMuse-AI is paused.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                        Spacer()
                        Button("Enable AudioMuse") {
                            enableAudioMuse = true
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }
                } else {
                    HStack {
                        Text("Server URL:")
                            .frame(width: 140, alignment: .leading)
                        TextField("http://audiomuse.local:8000", text: $audioMuseUrl)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())

                        Button("Test Connection") {
                            onTestAudioMuse()
                        }
                        .buttonStyle(.bordered)
                        .disabled(isTestingAudioMuse)
                    }

                    HStack {
                        Text("API Token:")
                            .frame(width: 140, alignment: .leading)
                        SecretFieldRow(key: "AUDIOMUSE_TOKEN", placeholder: "Bearer Token from AudioMuse-AI", text: $audioMuseToken)
                    }

                    Toggle("Prioritize AudioMuse over Plex Sonic Analysis", isOn: $preferAudioMuse)
                        .font(.cadenceSystem(size: 11, weight: .medium))
                    Text("When enabled, AudioMuse-AI's vector embeddings are queried first. If an album has not yet been analyzed by AudioMuse, Continuum automatically falls back to Plex Sonic Analysis.")
                        .font(.caption2)
                        .foregroundColor(.cadenceSecondaryText)

                    if !testAudioMuseMessage.isEmpty {
                        HStack(spacing: 6) {
                            if isTestingAudioMuse {
                                ProgressView().controlSize(.mini)
                            } else if let success = testAudioMuseSuccess {
                                Image(systemName: success ? "checkmark.circle.fill" : "exclamationmark.triangle.fill")
                                    .foregroundColor(success ? .green : .red)
                            }
                            LinkifiedText(testAudioMuseMessage)
                                .font(.caption)
                                .foregroundColor(testAudioMuseSuccess == true ? .green : (testAudioMuseSuccess == false ? .red : .secondary))
                        }
                        .padding(.top, 2)
                    }

                    Divider().opacity(0.3)

                    // Coverage & Scan Status Box
                    VStack(alignment: .leading, spacing: 8) {
                        HStack {
                            Label("Library Sonic Analysis Coverage", systemImage: audioMuseIsScanning ? "waveform.badge.magnifyingglass" : "checkmark.seal.fill")
                                .font(.cadenceSystem(size: 11, weight: .bold))
                                .foregroundColor(audioMuseIsScanning ? .orange : .green)
                            Spacer()
                            Button(action: onFetchAudioMuseStatus) {
                                HStack(spacing: 3) {
                                    if isFetchingAudioMuseStatus {
                                        ProgressView().controlSize(.mini)
                                    } else {
                                        Image(systemName: "arrow.clockwise")
                                    }
                                    Text("Refresh Status")
                                }
                                .font(.cadenceSystem(size: 10, weight: .medium))
                            }
                            .buttonStyle(.bordered)
                            .controlSize(.mini)
                            .disabled(isFetchingAudioMuseStatus)
                        }

                        if let s = state.audiomuseSummary {
                            HStack(spacing: 6) {
                                if let clap = s.clapIndexed, clap > 0 {
                                    audiomuseStatPill(title: "CLAP Songs", value: "\(clap.formatted())")
                                }
                                if let artists = s.distinctArtists, artists > 0 {
                                    audiomuseStatPill(title: "Artists", value: "\(artists.formatted())")
                                }
                                if let albums = s.distinctAlbums, albums > 0 {
                                    audiomuseStatPill(title: "Albums", value: "\(albums.formatted())")
                                }
                                if let tempo = s.tempoProfile?.avgTempo, tempo > 0 {
                                    audiomuseStatPill(title: "Avg Tempo", value: String(format: "%.0f BPM", tempo))
                                }
                            }
                            .padding(.vertical, 2)
                        }

                        if !audioMuseSummary.isEmpty {
                            Text(audioMuseSummary)
                                .font(.cadenceSystem(size: 11, design: .monospaced))
                                .foregroundColor(.primary)

                            if audioMuseIsScanning, let pct = audioMuseProgressPct {
                                ProgressView(value: pct, total: 100.0)
                                    .progressViewStyle(.linear)
                            }
                        } else {
                            Text("Click 'Refresh Status' to inspect live AudioMuse scanning progress and track coverage.")
                                .font(.caption2)
                                .foregroundColor(.cadenceSecondaryText)
                        }

                        if let amSummary = state.providerSummary(for: "audiomuse") {
                            ProviderDataHighlightCard(summary: amSummary, accentColor: .purple)
                        }
                    }
                    .padding(10)
                    .background(state.currentTheme.cardSurface.opacity(0.5))
                    .cornerRadius(6)
                    .overlay(RoundedRectangle(cornerRadius: 6).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
                }
            }
        }
    }

    private func audiomuseStatPill(title: String, value: String) -> some View {
        VStack(spacing: 1) {
            Text(value)
                .font(.cadenceSystem(size: 11, weight: .bold))
                .foregroundColor(state.currentTheme.actionTint)
            Text(title)
                .font(.cadenceSystem(size: 9))
                .foregroundColor(.cadenceSecondaryText)
        }
        .frame(maxWidth: .infinity)
        .padding(.vertical, 4)
        .background(Color.primary.opacity(0.04))
        .cornerRadius(4)
    }

    // MARK: - 2. Last.fm Cultural Graph Card
    private var lastfmCardSection: some View {
        SettingsBubbleCard(
            title: "Last.fm (Cultural Graph & Collaborative Intelligence)",
            subtitle: "Global crowd co-scrobbles for similar artists, crate digging fallback, and scrobble momentum.",
            icon: "chart.line.uptrend.xyaxis.circle.fill",
            accentColor: .red
        ) {
            VStack(alignment: .leading, spacing: 12) {
                if !enableLastFM {
                    HStack(spacing: 8) {
                        Image(systemName: "pause.circle.fill")
                            .foregroundColor(.cadenceSecondaryText)
                        Text("Last.fm is paused.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                        Spacer()
                        Button("Enable Last.fm") {
                            enableLastFM = true
                        }
                        .buttonStyle(.bordered)
                        .controlSize(.small)
                    }
                } else {
                    HStack {
                        Text("API Key:")
                            .frame(width: 140, alignment: .leading)
                        SecretFieldRow(key: "LASTFM_API_KEY", placeholder: "Last.fm 32-character API key", text: $lastfmApiKey)

                        Button("Test Connection") {
                            onTestLastFM()
                        }
                        .buttonStyle(.bordered)
                        .disabled(isTestingLastFM)
                    }

                    HStack {
                        Text("Username (Optional):")
                            .frame(width: 140, alignment: .leading)
                        TextField("Your Last.fm username for scrobble context", text: $lastfmUsername)
                            .textFieldStyle(NeutralRoundedTextFieldStyle())
                    }

                    HStack {
                        Text("Scrobble Mode:")
                            .frame(width: 140, alignment: .leading)
                        Picker("", selection: $lastfmScrobbleMode) {
                            Text("Hybrid (Deduplicated)").tag("hybrid")
                            Text("External Only (Vinyl/Streaming)").tag("external_only")
                            Text("Full History").tag("full")
                        }
                        .pickerStyle(.segmented)
                    }

                    HStack {
                        Text("Telemetry Overlay:")
                            .font(.cadenceSystem(size: 11))
                            .foregroundColor(.cadenceSecondaryText)
                            .frame(width: 140, alignment: .leading)
                        Spacer()
                        Button(role: .destructive, action: {
                            showClearScrobblesAlert = true
                        }) {
                            HStack(spacing: 4) {
                                Image(systemName: "trash")
                                Text("Clear Scrobble Data")
                            }
                            .font(.cadenceSystem(size: 10.5))
                        }
                        .buttonStyle(.bordered)
                        .tint(.red)
                        .controlSize(.small)
                        .disabled(isClearingScrobbles)
                    }

                    if !testLastFMMessage.isEmpty {
                        HStack(spacing: 6) {
                            if isTestingLastFM {
                                ProgressView().controlSize(.mini)
                            } else if let success = testLastFMSuccess {
                                Image(systemName: success ? "checkmark.circle.fill" : "exclamationmark.circle.fill")
                                    .foregroundColor(success ? .green : .red)
                            }
                            LinkifiedText(testLastFMMessage)
                                .font(.caption)
                                .foregroundColor(testLastFMSuccess == true ? .green : (testLastFMSuccess == false ? .red : .secondary))
                        }
                        .padding(.top, 2)
                    }

                    if let lfmHealth = webAlerts.scrobbleHealth["lastfm"], lfmHealth.stale {
                        ScrobbleHealthBannerView(
                            health: lfmHealth,
                            isRechecking: isTestingLastFM,
                            onRecheck: onTestLastFM,
                            pauseLabel: "Pause Last.fm",
                            onPause: { enableLastFM = false }
                        )
                    }

                    if let lastfmSummary = state.providerSummary(for: "lastfm") {
                        ProviderDataHighlightCard(summary: lastfmSummary, accentColor: .red)
                    }

                    HStack(spacing: 8) {
                        Image(systemName: "info.circle")
                            .foregroundColor(.cadenceSecondaryText)
                            .font(.caption)
                        Text("Last.fm permanently requires a paid Last.fm Pro subscription for read API access (Error 33, effective Dec 2026); username-only reads are blocked by Last.fm. ListenBrainz works free with no API key.")
                            .font(.caption2)
                            .foregroundColor(.cadenceSecondaryText)
                            .fixedSize(horizontal: false, vertical: true)
                    }
                }
            }
        }
    }
}
