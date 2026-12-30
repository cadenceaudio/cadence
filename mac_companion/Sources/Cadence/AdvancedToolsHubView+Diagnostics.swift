import SwiftUI

// Help guide, diagnostics and log console views (moved out of AdvancedToolsWindowController.swift).
extension AdvancedToolsHubView {
    // MARK: - Section 5: Help & Setup Guide

    var helpAndSetupGuideView: some View {
        HelpAndSetupGuideView(state: state, scrollTo: requestedHelpTopic)
    }

    var diagnosticsAndLogsView: some View {
        DiagnosticsAndLogsPaneView(
            state: state,
            isRunningUnitTests: isRunningUnitTests,
            logCategoryFilter: $logCategoryFilter,
            logLineLimit: $logLineLimit,
            logSearchFilter: $logSearchFilter,
            logAutoScroll: $logAutoScroll,
            onRunUnitTests: runUnitTests
        )
    }
}

/// Scoped diagnostics and live-log viewer so `LogManager.shared` polling only invalidates this pane when visible.
private struct DiagnosticsAndLogsPaneView: View {
    @ObservedObject var state: AppStateManager
    @ObservedObject private var logManager = LogManager.shared
    let isRunningUnitTests: Bool
    @Binding var logCategoryFilter: String
    @Binding var logLineLimit: Int
    @Binding var logSearchFilter: String
    @Binding var logAutoScroll: Bool
    let onRunUnitTests: () -> Void

    var body: some View {
        VStack(spacing: 12) {
            // Health Cards Row (fixed equal height, top-aligned)
            HStack(alignment: .top, spacing: 10) {
                diagnosticsCard(
                    title: "Plex Server",
                    icon: "server.rack",
                    serviceKey: "plex"
                )
                diagnosticsCard(
                    title: "Navidrome",
                    icon: "wave.3.forward.circle",
                    serviceKey: "navidrome"
                )
                diagnosticsCard(
                    title: "Jellyfin",
                    icon: "tv.fill",
                    serviceKey: "jellyfin"
                )
                diagnosticsCard(
                    title: "Hevy Fitness",
                    icon: "figure.strengthtraining.traditional",
                    serviceKey: "hevy"
                )
                diagnosticsCard(
                    title: "Gemini AI",
                    icon: "sparkles",
                    serviceKey: "gemini"
                )
                diagnosticsCard(
                    title: "AudioMuse",
                    icon: "waveform.path.ecg",
                    serviceKey: "audiomuse"
                )
                diagnosticsCard(
                    title: "Library DB",
                    icon: "opticaldisc",
                    serviceKey: "database"
                )
            }
            .padding(.horizontal, 20)
            .padding(.top, 12)

            // Diagnostics Action Bar
            HStack(spacing: 10) {
                Button(action: {
                    logManager.runDiagnosticsCheck(repoPath: state.repoPath)
                }) {
                HStack(spacing: 4) {
                        if logManager.isRunningDiagnostics {
                            ProgressView()
                                .controlSize(.mini)
                        } else {
                            Image(systemName: "arrow.triangle.2.circlepath")
                        }
                        Text("Run Health Check")
                    }
                }
                .buttonStyle(.bordered)
                .tint(state.currentTheme.buttonBorderTint)
                .controlSize(.small)
                .disabled(logManager.isRunningDiagnostics)

                Button(action: {
                    onRunUnitTests()
                }) {
                HStack(spacing: 4) {
                        if isRunningUnitTests {
                            ProgressView()
                                .controlSize(.mini)
                        } else {
                            Image(systemName: "checkmark.seal")
                        }
                        Text("Run Unit Tests")
                    }
                }
                .buttonStyle(.bordered)
                .tint(state.currentTheme.buttonBorderTint)
                .controlSize(.small)
                .disabled(isRunningUnitTests)

                Button(action: {
                    logManager.exportDiagnosticsBundle()
                }) {
                HStack(spacing: 4) {
                        Image(systemName: "square.and.arrow.down")
                        Text("Download Diagnostics Bundle")
                    }
                }
                .buttonStyle(.bordered)
                .tint(state.currentTheme.buttonBorderTint)
                .controlSize(.small)

                Button(action: {
                    logManager.copyDiagnosticsToClipboard()
                }) {
                HStack(spacing: 4) {
                        Image(systemName: "doc.on.doc")
                        Text("Copy Report")
                    }
                }
                .buttonStyle(.bordered)
                .tint(state.currentTheme.buttonBorderTint)
                .controlSize(.small)

                Button(action: {
                    logManager.revealLogInFinder()
                }) {
                HStack(spacing: 4) {
                        Image(systemName: "folder")
                        Text("Show in Finder")
                    }
                }
                .buttonStyle(.bordered)
                .tint(state.currentTheme.buttonBorderTint)
                .controlSize(.small)

                Spacer()

                Button(action: {
                    logManager.clearLogs()
                }) {
                HStack(spacing: 4) {
                        Image(systemName: "trash")
                        Text("Clear Logs")
                    }
                }
                .buttonStyle(.bordered)
                .tint(state.currentTheme.buttonBorderTint)
                .controlSize(.small)

                HelpSheetButton(state: state, topic: .diagnostics)
            }
            .padding(.horizontal, 20)

            Divider()

            // Filter Bar
            HStack(spacing: 12) {
                if CadenceHostRoleStore.shared.isClientMode {
                    Picker("Source", selection: $logManager.showHostLogs) {
                        Text("Host").tag(true)
                        Text("Local").tag(false)
                    }
                    .labelsHidden()
                    .pickerStyle(.segmented)
                    .frame(width: 115)
                    .onChange(of: logManager.showHostLogs) { isHost in
                        if isHost { logManager.refreshHostLogs(repoPath: state.repoPath) }
                    }
                }

                HStack(spacing: 4) {
                    Text("Category:")
                        .font(.caption)
                        .foregroundColor(.cadenceSecondaryText)
                    Picker("Category", selection: $logCategoryFilter) {
                        ForEach(LogCategory.allCases) { cat in
                            Text(cat.displayName).tag(cat.rawValue)
                        }
                    }
                    .labelsHidden()
                    .pickerStyle(.menu)
                    .frame(width: 165)
                }
                .fixedSize(horizontal: true, vertical: false)

                Text("Lines:")
                    .font(.caption)
                    .foregroundColor(.cadenceSecondaryText)
                Picker("Lines", selection: $logLineLimit) {
                    Text("Last 50").tag(50)
                    Text("Last 100").tag(100)
                    Text("Last 250").tag(250)
                    Text("Last 500").tag(500)
                    Text("All Lines").tag(0)
                }
                .labelsHidden()
                .pickerStyle(.menu)
                .frame(width: 95)

                TextField("Filter log messages...", text: $logSearchFilter)
                    .textFieldStyle(NeutralRoundedTextFieldStyle())

                Toggle("Auto-scroll", isOn: $logAutoScroll)
                    .toggleStyle(.checkbox)
                    .font(.caption)

                Text(logLineStatusText)
                    .font(.caption2)
                    .foregroundColor(.cadenceSecondaryText)
                    .frame(minWidth: 85, alignment: .trailing)
            }
            .padding(.horizontal, 20)

            // Log Console
            logConsoleView
                .padding(.horizontal, 20)
                .padding(.bottom, 16)
        }
    }

    func diagnosticsCard(title: String, icon: String, serviceKey: String) -> some View {
        let svc = logManager.latestDiagnostics?.services[serviceKey]
        let status = svc?.status ?? "unknown"
        let statusColor: Color
        switch status.lowercased() {
        case "ok": statusColor = .green
        case "warn": statusColor = .yellow
        case "error": statusColor = .red
        default: statusColor = .secondary
        }

        return VStack(alignment: .leading, spacing: 5) {
            HStack(spacing: 6) {
                Image(systemName: icon)
                    .font(.cadenceSystem(size: 11))
                    .foregroundColor(statusColor)
                Text(title)
                    .font(.cadenceSystem(size: 11, weight: .bold))
                    .lineLimit(1)
                    .minimumScaleFactor(0.85)
                Spacer(minLength: 2)
                Circle()
                    .fill(statusColor)
                    .frame(width: 7, height: 7)
                    .help(svc.map { "\($0.status.capitalized): \([$0.message, $0.hint].compactMap { $0 }.joined(separator: " "))" } ?? "Not checked yet. Run Health Check.")
            }

            if let svc = svc {
                Text(svc.message)
                    .font(.cadenceSystem(size: 10))
                    .foregroundColor(.primary)
                    .lineLimit(2)
                if let lat = svc.latency_ms {
                    Text("\(lat) ms")
                        .font(.cadenceSystem(size: 9, weight: .regular, design: .monospaced))
                        .foregroundColor(.cadenceSecondaryText)
                }
            } else {
                Text("Click 'Run Health Check'")
                    .font(.cadenceSystem(size: 10))
                    .foregroundColor(.cadenceSecondaryText)
            }
        }
        .padding(8)
        .frame(maxWidth: .infinity, alignment: .topLeading)
        .frame(height: 78, alignment: .topLeading)
        .background(state.currentTheme.cardSurface.opacity(0.6))
        .cornerRadius(8)
        .overlay(
            RoundedRectangle(cornerRadius: 8)
                .stroke(statusColor.opacity(0.35), lineWidth: 1)
        )
        .help(svc.map { [$0.message, $0.hint].compactMap { $0 }.joined(separator: "\n") } ?? title)
    }

    var logConsoleView: some View {
        ScrollViewReader { proxy in
            ScrollView {
                LazyVStack(alignment: .leading, spacing: 3) {
                    if displayedEntries.isEmpty {
                        Text("No log entries match the selected filter.")
                            .font(.cadenceSystem(size: 11, design: .monospaced))
                            .foregroundColor(.cadenceSecondaryText)
                            .padding(12)
                    } else {
                        ForEach(displayedEntries) { entry in
                            logLineView(entry: entry)
                                .id(entry.id)
                        }
                    }
                }
                .padding(10)
            }
            .frame(maxWidth: .infinity, maxHeight: .infinity)
            .background(state.currentTheme.inputSurface)
            .cornerRadius(8)
            .overlay(
                RoundedRectangle(cornerRadius: 8)
                    .stroke(Color.secondary.opacity(0.2), lineWidth: 1)
            )
            .onChange(of: logManager.entries.count) { _ in
                if !logManager.showHostLogs, logAutoScroll, let last = displayedEntries.last {
                    withAnimation(.easeOut(duration: 0.1)) {
                        proxy.scrollTo(last.id, anchor: .bottom)
                    }
                }
            }
            .onChange(of: logManager.hostEntries.count) { _ in
                if logManager.showHostLogs, logAutoScroll, let last = displayedEntries.last {
                    withAnimation(.easeOut(duration: 0.1)) {
                        proxy.scrollTo(last.id, anchor: .bottom)
                    }
                }
            }
        }
        .onAppear {
            if CadenceHostRoleStore.shared.isClientMode && !logManager.showHostLogs {
                logManager.showHostLogs = true
            }
            logManager.startPolling()
        }
        .onDisappear {
            logManager.stopPolling()
        }
    }

    func logLineView(entry: LogEntry) -> some View {
        HStack(alignment: .top, spacing: 6) {
            Text(entry.timestamp)
                .font(.cadenceSystem(size: 10, weight: .regular, design: .monospaced))
                .foregroundColor(.cadenceSecondaryText)

            Text("[\(entry.level.rawValue)]")
                .font(.cadenceSystem(size: 10, weight: .bold, design: .monospaced))
                .foregroundColor(levelColor(entry.level))

            Text("[\(entry.category)]")
                .font(.cadenceSystem(size: 10, weight: .semibold, design: .monospaced))
                .foregroundColor(categoryColor(entry.category))

            Text(entry.message)
                .font(.cadenceSystem(size: 10.5, design: .monospaced))
                .foregroundColor(.primary)
                .textSelection(.enabled)
        }
    }

    func levelColor(_ level: LogLevel) -> Color {
        switch level {
        case .error: return .red
        case .warning: return .orange
        case .info: return .secondary
        case .debug: return .gray
        }
    }

    func categoryColor(_ cat: String) -> Color {
        switch cat.uppercased() {
        case "PLEX": return .cyan
        case "NAVIDROME": return .teal
        case "AUDIOMUSE": return .mint
        case "HEVY": return .green
        case "AI": return .yellow
        case "LASTFM": return .red.opacity(0.9)
        case "LISTENBRAINZ": return .orange
        case "SYNC": return .indigo
        case "DIAG": return .purple
        case "SYSTEM": return .blue
        default: return .secondary
        }
    }

    var rawFilteredEntries: [LogEntry] {
        let entries = (CadenceHostRoleStore.shared.isClientMode && logManager.showHostLogs)
            ? logManager.hostEntries
            : logManager.entries
        return entries.filter { entry in
            if logCategoryFilter != "ALL" {
                if entry.category.uppercased() != logCategoryFilter {
                    return false
                }
            }
            if !logSearchFilter.isEmpty {
                let q = logSearchFilter.lowercased()
                return entry.message.lowercased().contains(q) ||
                       entry.category.lowercased().contains(q) ||
                       entry.level.rawValue.lowercased().contains(q)
            }
            return true
        }
    }

    var displayedEntries: [LogEntry] {
        let all = rawFilteredEntries
        if logLineLimit > 0 && all.count > logLineLimit {
            return Array(all.suffix(logLineLimit))
        }
        return all
    }

    var logLineStatusText: String {
        let total = rawFilteredEntries.count
        let shown = displayedEntries.count
        if logLineLimit > 0 && total > shown {
            return "\(shown) of \(total) lines"
        }
        return "\(total) lines"
    }
}
