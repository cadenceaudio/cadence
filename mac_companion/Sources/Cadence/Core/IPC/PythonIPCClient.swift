//
//  PythonIPCClient.swift
//  Cadence
//
//  Phase 4 (Project Argon): Actor-isolated Python IPC Client with concurrent
//  stdout/stderr pipe draining to permanently eliminate macOS 64 KB pipe buffer deadlocks.
//  Zero external dependencies. Native Apple SF Symbols only.
//

import Foundation
import Darwin

// MARK: - IPC Execution Models & Errors

public struct IPCProcessOutput: Sendable, Equatable {
    public let exitCode: Int32
    public let stdoutData: Data
    public let stderrData: Data
    public let durationMs: Int

    public var stdoutString: String {
        String(data: stdoutData, encoding: .utf8) ?? ""
    }

    public var stderrString: String {
        String(data: stderrData, encoding: .utf8) ?? ""
    }
}

public enum PythonIPCError: Error, LocalizedError, Sendable {
    case pythonExecutableNotFound
    case processLaunchFailed(String)
    case processTimedOut(seconds: Double)
    case nonZeroExitCode(code: Int32, stderr: String)
    case emptyStdout(stderr: String)
    case jsonDecodingFailed(description: String, rawSnippet: String)

    public var errorDescription: String? {
        switch self {
        case .pythonExecutableNotFound:
            return "Python 3 executable not found on system."
        case .processLaunchFailed(let reason):
            return "Failed to launch Python subprocess: \(reason)"
        case .processTimedOut(let seconds):
            return "Python operation timed out after \(Int(seconds))s."
        case .nonZeroExitCode(let code, let stderr):
            let trimmed = stderr.trimmingCharacters(in: .whitespacesAndNewlines)
            return "Python exited with code \(code): \(trimmed.isEmpty ? "No stderr details" : trimmed)"
        case .emptyStdout(let stderr):
            let trimmed = stderr.trimmingCharacters(in: .whitespacesAndNewlines)
            return "Python returned empty output. Stderr: \(trimmed)"
        case .jsonDecodingFailed(let desc, let snippet):
            return "Failed to decode IPC JSON response: \(desc). Output snippet: \(snippet)"
        }
    }

    public var sfSymbolName: String {
        switch self {
        case .processTimedOut:
            return "clock.badge.exclamationmark"
        case .jsonDecodingFailed:
            return "curlybraces.square.fill"
        default:
            return "exclamationmark.triangle.fill"
        }
    }
}

// MARK: - Actor-Isolated Python IPC Client

public actor PythonIPCClient {
    public static let shared = PythonIPCClient()

    public let repoPath: String
    public let pythonExecutableURL: URL
    public let defaultTimeoutSeconds: TimeInterval

    private let jsonDecoder: JSONDecoder

    public init(
        repoPath: String? = nil,
        pythonURL: URL? = nil,
        defaultTimeout: TimeInterval = 120.0
    ) {
        self.repoPath = repoPath ?? RepoLocator.shared.repoPath
        self.pythonExecutableURL = pythonURL ?? Self.resolvePythonExecutable()
        self.defaultTimeoutSeconds = defaultTimeout
        self.jsonDecoder = JSONDecoder()
    }

    /// Resolves python3 executable searching common macOS Homebrew and system locations.
    public static func resolvePythonExecutable() -> URL {
        // Order: explicit override, embedded runtime inside the app, then Homebrew/system Python.
        var candidates = [
            "/opt/homebrew/bin/python3",
            "/usr/local/bin/python3",
            "/usr/bin/python3"
        ]
        if let bundled = Bundle.main.resourceURL?.appendingPathComponent("python/bin/python3").path {
            candidates.insert(bundled, at: 0)
        }
        if let override = ProcessInfo.processInfo.environment["CADENCE_PYTHON"], !override.isEmpty {
            candidates.insert(override, at: 0)
        }
        let fm = FileManager.default
        for path in candidates {
            if fm.isExecutableFile(atPath: path) {
                return URL(fileURLWithPath: path)
            }
        }
        return URL(fileURLWithPath: "/usr/bin/python3")
    }

    /// Executes a Python script with concurrent pipe draining to prevent 64 KB buffer deadlocks.
    public func executeRaw(
        arguments: [String],
        timeout: TimeInterval? = nil
    ) async throws -> IPCProcessOutput {
        if CadenceHostRoleStore.shared.isClientMode {
            let effectiveTimeout = timeout ?? defaultTimeoutSeconds
            let start = DispatchTime.now()
            let res = await Task.detached(priority: .userInitiated) {
                RemoteTransportClient.shared.runRemoteCLI(arguments: arguments, timeout: effectiveTimeout)
            }.value
            let elapsedMs = Int((DispatchTime.now().uptimeNanoseconds - start.uptimeNanoseconds) / 1_000_000)
            if res.exitCode != 0 {
                throw PythonIPCError.nonZeroExitCode(code: res.exitCode, stderr: res.output)
            }
            return IPCProcessOutput(
                exitCode: res.exitCode,
                stdoutData: res.data,
                stderrData: Data(),
                durationMs: elapsedMs
            )
        }
        let task = Process()
        task.executableURL = pythonExecutableURL
        task.currentDirectoryURL = URL(fileURLWithPath: repoPath)
        task.arguments = arguments
        task.standardInput = FileHandle.nullDevice

        let stdoutPipe = Pipe()
        let stderrPipe = Pipe()
        task.standardOutput = stdoutPipe
        task.standardError = stderrPipe

        let startTime = DispatchTime.now()

        do {
            try task.run()
        } catch {
            throw PythonIPCError.processLaunchFailed(error.localizedDescription)
        }

        let effectiveTimeout = timeout ?? defaultTimeoutSeconds

        // CONCURRENT PIPE DRAINING: Read both stdout and stderr in detached tasks concurrently
        // BEFORE waiting for exit. This permanently avoids kernel pipe saturation deadlocks.
        let stdoutHandle = stdoutPipe.fileHandleForReading
        let stderrHandle = stderrPipe.fileHandleForReading

        let stdoutTask = Task.detached { () -> Data in
            stdoutHandle.readDataToEndOfFile()
        }
        let stderrTask = Task.detached { () -> Data in
            stderrHandle.readDataToEndOfFile()
        }

        // Timeout race
        let executionTask = Task { () -> (Data, Data) in
            let out = await stdoutTask.value
            let err = await stderrTask.value
            task.waitUntilExit()
            return (out, err)
        }

        let timeoutTask = Task {
            try await Task.sleep(nanoseconds: UInt64(effectiveTimeout * 1_000_000_000))
            if task.isRunning {
                task.terminate()
            }
        }

        let (stdoutData, stderrData): (Data, Data)
        (stdoutData, stderrData) = await withTaskCancellationHandler {
            let result = await executionTask.value
            timeoutTask.cancel()
            return result
        } onCancel: {
            if task.isRunning {
                task.terminate()
            }
        }

        let elapsed = Int(Double(DispatchTime.now().uptimeNanoseconds - startTime.uptimeNanoseconds) / 1_000_000)

        // Stream stderr logs into LogManager asynchronously
        if let errStr = String(data: stderrData, encoding: .utf8), !errStr.isEmpty {
            await MainActor.run {
                LogManager.shared.ingestSubprocessOutput(errStr, defaultCategory: "PYTHON_IPC")
            }
        }

        if task.terminationStatus != 0 {
            let errStr = String(data: stderrData, encoding: .utf8) ?? ""
            if task.terminationReason == .uncaughtSignal {
                throw PythonIPCError.processTimedOut(seconds: effectiveTimeout)
            }
            throw PythonIPCError.nonZeroExitCode(code: task.terminationStatus, stderr: errStr)
        }

        return IPCProcessOutput(
            exitCode: task.terminationStatus,
            stdoutData: stdoutData,
            stderrData: stderrData,
            durationMs: elapsed
        )
    }

    /// Executes Python script and decodes typed JSON payload directly.
    public func execute<T: Decodable>(
        arguments: [String],
        as responseType: T.Type,
        timeout: TimeInterval? = nil
    ) async throws -> T {
        let raw = try await executeRaw(arguments: arguments, timeout: timeout)
        guard !raw.stdoutData.isEmpty else {
            throw PythonIPCError.emptyStdout(stderr: raw.stderrString)
        }

        do {
            return try jsonDecoder.decode(T.self, from: raw.stdoutData)
        } catch {
            let snippet = String(data: raw.stdoutData.prefix(250), encoding: .utf8) ?? ""
            throw PythonIPCError.jsonDecodingFailed(description: error.localizedDescription, rawSnippet: snippet)
        }
    }
}
