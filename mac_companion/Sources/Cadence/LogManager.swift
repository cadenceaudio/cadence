import Foundation
import AppKit

public enum LogLevel: String, CaseIterable, Identifiable {
    case debug = "DEBUG"
    case info = "INFO"
    case warning = "WARN"
    case error = "ERROR"

    public var id: String { rawValue }
}

public enum LogCategory: String, CaseIterable, Identifiable {
    case all = "ALL"
    case ai = "AI"
    case audiomuse = "AUDIOMUSE"
    case diag = "DIAG"
    case hevy = "HEVY"
    case lastfm = "LASTFM"
    case listenbrainz = "LISTENBRAINZ"
    case navidrome = "NAVIDROME"
    case plex = "PLEX"
    case python = "PYTHON"
    case sync = "SYNC"
    case system = "SYSTEM"

    public var id: String { rawValue }

    public var displayName: String {
        switch self {
        case .all: return "All Categories"
        case .ai: return "AI & CURATION"
        case .audiomuse: return "AUDIOMUSE"
        case .diag: return "DIAGNOSTICS"
        case .hevy: return "HEVY & FITNESS"
        case .lastfm: return "LAST.FM"
        case .listenbrainz: return "LISTENBRAINZ"
        case .navidrome: return "NAVIDROME"
        case .plex: return "PLEX"
        case .python: return "PYTHON (GENERAL)"
        case .sync: return "RATINGS SYNC"
        case .system: return "SYSTEM"
        }
    }
}

public struct LogEntry: Identifiable, Equatable {
    public let id = UUID()
    public let timestamp: String
    public let level: LogLevel
    public let category: String
    public let message: String
    public let rawLine: String
}

public struct ServiceCheckResult: Codable {
    public let status: String
    public let latency_ms: Int?
    public let message: String
    public let hint: String?
}

public struct DiagnosticsReport: Codable {
    public struct EnvironmentInfo: Codable {
        public let python_version: String
        public let platform: String
        public let arch: String
        public let log_file_path: String
        public let log_file_size_kb: Double
    }
    public let timestamp: String
    public let environment: EnvironmentInfo
    public let services: [String: ServiceCheckResult]
}

@MainActor
public final class LogManager: ObservableObject {
    public static let shared = LogManager()

    @Published public private(set) var entries: [LogEntry] = []
    @Published public var hostEntries: [LogEntry] = []
    @Published public var hostLogPath: String = ""
    @Published public var showHostLogs: Bool = false
    @Published public var latestDiagnostics: DiagnosticsReport?
    @Published public var isRunningDiagnostics: Bool = false

    private let maxBufferSize = 2000
    private let pruneBatchSize = 250
    private let maxDiskFileSizeBytes: UInt64 = 5 * 1024 * 1024 // 5 MB disk rotation threshold (matching Python RotatingFileHandler)
    private let fileQueue = DispatchQueue(label: "com.evilkittens.cadence.logmanager.file", qos: .utility)
    private var lastReadOffset: UInt64 = 0

    public let logDirectoryURL: URL
    public let logFileURL: URL

    private init() {
        let libraryLogs = FileManager.default.urls(for: .libraryDirectory, in: .userDomainMask).first!
            .appendingPathComponent("Logs", isDirectory: true)
            .appendingPathComponent("Cadence", isDirectory: true)

        self.logDirectoryURL = libraryLogs
        self.logFileURL = libraryLogs.appendingPathComponent("cadence.log")

        ensureLogFileExists()
        fileQueue.async { [weak self] in
            self?.rotateDiskLogIfNeeded()
        }
        loadInitialTail()
    }

    public func log(_ message: String, level: LogLevel = .info, category: String = "APP") {
        let scrubbed = Self.scrubSecrets(message)
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyy-MM-dd HH:mm:ss.SSS"
        let timestamp = formatter.string(from: Date())
        let formattedLine = "[\(timestamp)] [\(level.rawValue)] [\(category)] \(scrubbed)"

        let entry = LogEntry(
            timestamp: timestamp,
            level: level,
            category: category,
            message: scrubbed,
            rawLine: formattedLine
        )
        appendEntry(entry)

        let fileURL = self.logFileURL
        fileQueue.async { [weak self] in
            guard let self = self else { return }
            self.rotateDiskLogIfNeeded()
            guard let data = (formattedLine + "\n").data(using: .utf8),
                  let handle = try? FileHandle(forWritingTo: fileURL) else { return }
            defer { try? handle.close() }
            _ = try? handle.seekToEnd()
            try? handle.write(contentsOf: data)
        }
    }

    public func ingestSubprocessOutput(_ rawOutput: String, defaultCategory: String = "PYTHON") {
        let lines = rawOutput.components(separatedBy: .newlines).filter { !$0.trimmingCharacters(in: .whitespaces).isEmpty }
        guard !lines.isEmpty else { return }

        for line in lines {
            let parsed = parseLine(Self.scrubSecrets(line), fallbackCategory: defaultCategory)
            if entries.suffix(15).contains(where: { $0.rawLine == parsed.rawLine }) {
                continue
            }
            appendEntry(parsed)
        }
    }

    public func clearLogs() {
        entries.removeAll()
        fileQueue.async { [logFileURL] in
            try? "".write(to: logFileURL, atomically: true, encoding: .utf8)
            Task { @MainActor in
                self.lastReadOffset = 0
                self.log("Log buffer and file cleared by user.", level: .info, category: "SYSTEM")
            }
        }
    }

    public func revealLogInFinder() {
        ensureLogFileExists()
        NSWorkspace.shared.activateFileViewerSelecting([logFileURL])
    }

    public func copyDiagnosticsToClipboard() {
        let report = buildDiagnosticsMarkdown()
        NSPasteboard.general.clearContents()
        NSPasteboard.general.setString(report, forType: .string)
    }

    public func exportDiagnosticsBundle(window: NSWindow? = nil) {
        let savePanel = NSSavePanel()
        savePanel.title = "Download Continuum Diagnostics & Logs"
        savePanel.prompt = "Save Log"
        let formatter = DateFormatter()
        formatter.dateFormat = "yyyyMMdd-HHmmss"
        savePanel.nameFieldStringValue = "Continuum-Diagnostics-\(formatter.string(from: Date())).log"
        savePanel.canCreateDirectories = true

        let handler: (NSApplication.ModalResponse) -> Void = { [weak self] response in
            guard response == .OK, let url = savePanel.url, let self = self else { return }
            var fullOutput = self.buildDiagnosticsMarkdown()
            if let diskLogs = try? String(contentsOf: self.logFileURL, encoding: .utf8) {
                fullOutput += "\n\n========================================\n"
                fullOutput += "PERSISTENT DISK LOG (LAST SESSIONS)\n"
                fullOutput += "========================================\n"
                fullOutput += Self.scrubSecrets(diskLogs)
            }
            try? fullOutput.write(to: url, atomically: true, encoding: .utf8)
        }

        if let win = window {
            savePanel.beginSheetModal(for: win, completionHandler: handler)
        } else {
            savePanel.begin(completionHandler: handler)
        }
    }

    public func buildDiagnosticsMarkdown() -> String {
        let appVersion = Bundle.main.infoDictionary?["CFBundleShortVersionString"] as? String ?? "1.0.0"
        let buildNumber = Bundle.main.infoDictionary?["CFBundleVersion"] as? String ?? "27"
        let macOSVersion = ProcessInfo.processInfo.operatingSystemVersionString

        var md = """
        # Cadence Diagnostics Report
        - **Timestamp**: \(ISO8601DateFormatter().string(from: Date()))
        - **App Version**: \(appVersion) (\(buildNumber))
        - **macOS Version**: \(macOSVersion)
        - **Log Location**: `\(logFileURL.path)`

        """

        if let report = latestDiagnostics {
            md += "\n## Service Health Checks\n"
            for key in ["plex", "hevy", "gemini", "database"] {
                if let svc = report.services[key] {
                    let lat = svc.latency_ms.map { " (\($0) ms)" } ?? ""
                    md += "- **\(key.uppercased())**: `\(svc.status.uppercased())`\(lat) — \(svc.message)\n"
                    if let hint = svc.hint {
                        md += "  - *Note*: \(hint)\n"
                    }
                }
            }
            md += "\n## Environment\n"
            md += "- **Python**: \(report.environment.python_version) (\(report.environment.arch))\n"
            md += "- **Platform**: \(report.environment.platform)\n"
            md += "- **Log Size**: \(report.environment.log_file_size_kb) KB\n"
        }

        let errors = entries.filter { $0.level == .error }.suffix(15)
        if !errors.isEmpty {
            md += "\n## Recent Error Events\n```text\n"
            for err in errors {
                md += "\(err.rawLine)\n"
            }
            md += "```\n"
        }

        md += "\n## Recent In-Memory Logs (Last 150)\n```text\n"
        for e in entries.suffix(150) {
            md += "\(e.rawLine)\n"
        }
        md += "```\n"
        if CadenceHostRoleStore.shared.isClientMode && !hostEntries.isEmpty {
            md += "\n## Remote Host Logs (Last 150)\n```text\n"
            for e in hostEntries.suffix(150) {
                md += "\(e.rawLine)\n"
            }
            md += "```\n"
        }
        return md
    }

    public func runDiagnosticsCheck(repoPath: String) {
        guard !isRunningDiagnostics else { return }
        isRunningDiagnostics = true
        log("Running full system diagnostics check...", level: .info, category: "DIAG")

        DispatchQueue.global(qos: .userInitiated).async { [weak self] in
            guard let self = self else { return }
            let res = AppStateManager.runPythonSync(repoPath: repoPath, arguments: ["cli_actions.py", "--diagnostics"])
            let report = try? JSONDecoder().decode(DiagnosticsReport.self, from: res.data)

            Task { @MainActor in
                self.isRunningDiagnostics = false
                if let rep = report {
                    self.latestDiagnostics = rep
                    self.log("Diagnostics check completed successfully.", level: .info, category: "DIAG")
                } else {
                    self.log("Diagnostics probe failed to parse response.", level: .warning, category: "DIAG")
                }
            }
        }
    }

    private func appendEntry(_ entry: LogEntry) {
        entries.append(entry)
        if entries.count > maxBufferSize {
            let overflow = entries.count - maxBufferSize
            let removeCount = min(entries.count, max(overflow, pruneBatchSize))
            entries.removeFirst(removeCount)
        }
    }

    nonisolated private func rotateDiskLogIfNeeded() {
        let fileManager = FileManager.default
        let path = logFileURL.path

        guard let attrs = try? fileManager.attributesOfItem(atPath: path),
              let fileSize = attrs[.size] as? UInt64,
              fileSize >= maxDiskFileSizeBytes else {
            return
        }

        let backupURL = logDirectoryURL.appendingPathComponent("cadence.log.1")

        do {
            if fileManager.fileExists(atPath: backupURL.path) {
                try fileManager.removeItem(at: backupURL)
            }
            try fileManager.moveItem(at: logFileURL, to: backupURL)
            fileManager.createFile(atPath: path, contents: nil, attributes: nil)
        } catch {
            print("LogManager: Failed to rotate log file: \(error)")
        }
    }

    func parseLine(_ line: String, fallbackCategory: String = "PYTHON") -> LogEntry {
        // Expected format: [2026-10-24 14:41:12.528] [INFO] [SYSTEM] Message
        let parts = line.components(separatedBy: "] ")
        if parts.count >= 3 && parts[0].hasPrefix("[") {
            let ts = parts[0].trimmingCharacters(in: CharacterSet(charactersIn: "[]"))
            let lvlStr = parts[1].trimmingCharacters(in: CharacterSet(charactersIn: "[]")).uppercased()
            let catAndMsg = parts[2...].joined(separator: "] ")

            var cat = fallbackCategory
            var msg = catAndMsg
            if catAndMsg.hasPrefix("[") && catAndMsg.contains("] ") {
                let subParts = catAndMsg.components(separatedBy: "] ")
                cat = subParts[0].trimmingCharacters(in: CharacterSet(charactersIn: "[]")).uppercased()
                msg = subParts[1...].joined(separator: "] ")
            }

            if cat == "PYTHON" || cat.isEmpty {
                let lower = msg.lowercased()
                if lower.contains("navidrome") || lower.contains("subsonic") {
                    cat = "NAVIDROME"
                } else if lower.contains("audiomuse") {
                    cat = "AUDIOMUSE"
                } else if lower.contains("lastfm") || lower.contains("last.fm") {
                    cat = "LASTFM"
                } else if lower.contains("listenbrainz") || lower.contains("musicbrainz") || lower.contains("mbid") {
                    cat = "LISTENBRAINZ"
                } else if lower.contains("ratings_sync") || lower.contains("rating sync") || lower.contains("ratings sync") || lower.contains("pushed to navidrome") {
                    cat = "SYNC"
                } else if lower.contains("plex") {
                    cat = "PLEX"
                } else if lower.contains("hevy") {
                    cat = "HEVY"
                } else if lower.contains("gemini") || lower.contains("openai") || lower.contains("ai dj") || lower.contains("playlist generation") {
                    cat = "AI"
                } else if lower.contains("diag") {
                    cat = "DIAG"
                } else if lower.contains("test") {
                    cat = "TEST"
                }
            }

            let lvl: LogLevel
            switch lvlStr {
            case "ERROR", "CRITICAL": lvl = .error
            case "WARN", "WARNING": lvl = .warning
            case "DEBUG": lvl = .debug
            default: lvl = .info
            }

            return LogEntry(timestamp: ts, level: lvl, category: cat, message: msg, rawLine: line)
        }

        let nowStr = DateFormatter.localizedString(from: Date(), dateStyle: .none, timeStyle: .medium)
        let isErr = line.lowercased().contains("error") || line.lowercased().contains("failed") || line.lowercased().contains("traceback")
        var inferredCat = fallbackCategory
        let lower = line.lowercased()
        if lower.contains("navidrome") || lower.contains("subsonic") {
            inferredCat = "NAVIDROME"
        } else if lower.contains("audiomuse") {
            inferredCat = "AUDIOMUSE"
        } else if lower.contains("lastfm") || lower.contains("last.fm") {
            inferredCat = "LASTFM"
        } else if lower.contains("listenbrainz") || lower.contains("musicbrainz") || lower.contains("mbid") {
            inferredCat = "LISTENBRAINZ"
        } else if lower.contains("ratings_sync") || lower.contains("rating sync") || lower.contains("ratings sync") || lower.contains("pushed to navidrome") {
            inferredCat = "SYNC"
        } else if lower.contains("plex") {
            inferredCat = "PLEX"
        } else if lower.contains("hevy") {
            inferredCat = "HEVY"
        } else if lower.contains("gemini") || lower.contains("openai") || lower.contains("ai dj") || lower.contains("playlist generation") {
            inferredCat = "AI"
        } else if lower.contains("diag") {
            inferredCat = "DIAG"
        } else if lower.contains("test") {
            inferredCat = "TEST"
        }
        return LogEntry(
            timestamp: nowStr,
            level: isErr ? .error : .info,
            category: inferredCat,
            message: line,
            rawLine: line
        )
    }

    private func ensureLogFileExists() {
        try? FileManager.default.createDirectory(at: logDirectoryURL, withIntermediateDirectories: true)
        if !FileManager.default.fileExists(atPath: logFileURL.path) {
            FileManager.default.createFile(atPath: logFileURL.path, contents: nil)
        }
    }

    private func loadInitialTail() {
        guard let data = try? Data(contentsOf: logFileURL),
              let content = String(data: data, encoding: .utf8) else { return }

        self.lastReadOffset = UInt64(data.count)
        let lines = content.components(separatedBy: .newlines).filter { !$0.isEmpty }.suffix(500)
        self.entries = lines.map { parseLine(Self.scrubSecrets($0)) }
    }

    private var pollTimer: Timer?
    private var hostPollTickCount: Int = 0

    public func startPolling() {
        stopPolling()
        refreshTail()
        if CadenceHostRoleStore.shared.isClientMode {
            refreshHostLogs()
        }
        pollTimer = Timer.scheduledTimer(withTimeInterval: 2.0, repeats: true) { [weak self] _ in
            Task { @MainActor [weak self] in
                guard let self = self else { return }
                self.refreshTail()
                if CadenceHostRoleStore.shared.isClientMode && self.showHostLogs {
                    self.hostPollTickCount += 1
                    if self.hostPollTickCount % 2 == 0 {
                        self.refreshHostLogs()
                    }
                }
            }
        }
    }

    public func stopPolling() {
        pollTimer?.invalidate()
        pollTimer = nil
    }

    public func refreshTail() {
        let fileURL = self.logFileURL
        let currentOffset = self.lastReadOffset
        fileQueue.async { [weak self] in
            guard let self = self else { return }
            guard let handle = try? FileHandle(forReadingFrom: fileURL) else { return }
            defer { try? handle.close() }

            let fileSize = handle.seekToEndOfFile()
            let readFrom: UInt64
            if fileSize < currentOffset {
                readFrom = 0
            } else {
                readFrom = currentOffset
            }

            guard fileSize > readFrom else { return }
            handle.seek(toFileOffset: readFrom)
            let newData = handle.readDataToEndOfFile()

            guard let text = String(data: newData, encoding: .utf8), !text.isEmpty else { return }
            let lines = text.components(separatedBy: .newlines).filter { !$0.trimmingCharacters(in: .whitespaces).isEmpty }
            guard !lines.isEmpty else { return }

            Task { @MainActor [weak self] in
                guard let self = self else { return }
                self.lastReadOffset = fileSize
                for line in lines {
                    let parsed = self.parseLine(Self.scrubSecrets(line))
                    if self.entries.suffix(20).contains(where: { $0.rawLine == parsed.rawLine }) {
                        continue
                    }
                    self.appendEntry(parsed)
                }
            }
        }
    }

    public static func scrubSecrets(_ text: String) -> String {
        var result = text
        result = result.replacingOccurrences(of: #"(?i)(X-Plex-Token|api_key|api-key|key|token)=[^&\s"']+"#, with: "$1=[REDACTED]", options: .regularExpression)
        result = result.replacingOccurrences(of: #"(?i)AQ\.[0-9A-Za-z\-_]{20,}"#, with: "[REDACTED_GEMINI_KEY]", options: .regularExpression)
        result = result.replacingOccurrences(of: #"(?i)AIza[0-9A-Za-z\-_]{20,}"#, with: "[REDACTED_GEMINI_KEY]", options: .regularExpression)
        return result
    }
}
