import Foundation
import AppKit

/// Shared timeout profiles for both local Python subprocesses and Client Mode remote RPCs.
public enum SubprocessTimeoutProfile {
    public static let standard: TimeInterval = 35.0
    public static let longRunning: TimeInterval = 120.0
    public static let curation: TimeInterval = 300.0

    private static let curationFlags: Set<String> = [
        "--generate-playlist", "--daily-pulse", "--daily-pulse-check",
        "--sync-library", "--discover-artists", "--sync-graph",
    ]

    private static let longRunningFlags: Set<String> = [
        "--sync-jellyfin", "--sync-navidrome", "--sync-ratings", "--sync-play-ledger",
        "--backup-now", "--restore-backup", "--run-tests", "--auto-sync-hevy-playlists",
        "--curate-hevy", "--benchmark-model", "--push-playlist", "--push-both",
        "--repush-archived", "--picks-publish", "--picks-publish-today", "--picks-refresh-pushed",
        "--personal-mix-publish", "--personal-mix-publish-enabled", "--personal-mix-refresh-pushed",
        "--artist-mix",
    ]

    public static func isCuration(_ arguments: [String]) -> Bool {
        arguments.contains { arg in
            let flag = arg.split(separator: "=", maxSplits: 1).first.map(String.init) ?? arg
            return curationFlags.contains(flag)
        }
    }

    public static func isLongRunning(_ arguments: [String]) -> Bool {
        arguments.contains { arg in
            let flag = arg.split(separator: "=", maxSplits: 1).first.map(String.init) ?? arg
            return longRunningFlags.contains(flag)
        }
    }

    public static func effectiveTimeout(for arguments: [String], requested: TimeInterval) -> TimeInterval {
        if isCuration(arguments) {
            return max(requested, curation)
        }
        if isLongRunning(arguments) {
            return max(requested, longRunning)
        }
        return requested
    }
}

extension AppStateManager {
    // Thread-safe registry for actively curating processes
    private static let executionLock = NSLock()
    private static var activeGenerationProcesses: Set<Process> = []

    public static func registerActiveGeneration(_ process: Process) {
        executionLock.lock()
        activeGenerationProcesses.insert(process)
        executionLock.unlock()
    }

    public static func unregisterActiveGeneration(_ process: Process) {
        executionLock.lock()
        activeGenerationProcesses.remove(process)
        executionLock.unlock()
    }

    public static func cancelActiveGeneration() {
        if CadenceHostRoleStore.shared.isClientMode {
            RemoteTransportClient.shared.cancelActiveRemoteJobs()
        }
        executionLock.lock()
        let toCancel = Array(activeGenerationProcesses)
        activeGenerationProcesses.removeAll()
        executionLock.unlock()

        for proc in toCancel {
            if proc.isRunning {
                proc.terminate()
            }
        }
    }

    public func cancelGeneration() {
        AppStateManager.cancelActiveGeneration()
        DispatchQueue.main.async {
            self.isGenerating = false
            self.isGeneratingDailyPulse = false
            self.setStatus("Generation cancelled by user", kind: .idle)
        }
    }

    // MARK: - Deadlock-Free Subprocess Execution Engine with Timeout & Cancellation

    public static func runPythonSync(
        repoPath: String,
        arguments: [String],
        timeout: TimeInterval = 35.0,
        stdinData: Data? = nil
    ) -> (output: String, data: Data, exitCode: Int32) {
        var arguments = arguments
        var stdinData = stdinData
        if stdinData == nil, let split = SecretArgs.split(arguments) {  // secrets never appear in `ps`
            arguments = split.arguments
            stdinData = split.stdin
        }
        if CadenceHostRoleStore.shared.isClientMode {
            return RemoteTransportClient.shared.runRemoteCLI(
                arguments: arguments,
                timeout: timeout,
                stdinData: stdinData
            )
        }
        let task = Process()
        task.executableURL = PythonIPCClient.resolvePythonExecutable()
        task.currentDirectoryURL = URL(fileURLWithPath: repoPath)
        task.arguments = arguments
        // Secrets are passed on stdin, never argv (argv is visible to `ps`).
        let inPipe: Pipe? = stdinData == nil ? nil : Pipe()
        task.standardInput = inPipe ?? FileHandle.nullDevice

        let outPipe = Pipe()
        let errPipe = Pipe()
        task.standardOutput = outPipe
        task.standardError = errPipe

        let isCurationCmd = SubprocessTimeoutProfile.isCuration(arguments)
        if isCurationCmd {
            registerActiveGeneration(task)
        }
        defer {
            if isCurationCmd {
                unregisterActiveGeneration(task)
            }
        }

        do {
            try task.run()
        } catch {
            return ("", Data(), -1)
        }

        if let inPipe = inPipe, let stdinData = stdinData {
            DispatchQueue.global(qos: .userInitiated).async {
                try? inPipe.fileHandleForWriting.write(contentsOf: stdinData)
                try? inPipe.fileHandleForWriting.close()
            }
        }

        // REQUIRED: Read pipe data to EOF concurrently before waitUntilExit() to prevent deadlocks
        let outHandle = outPipe.fileHandleForReading
        let errHandle = errPipe.fileHandleForReading

        let group = DispatchGroup()
        var outData = Data()
        var errData = Data()

        group.enter()
        DispatchQueue.global(qos: .userInitiated).async {
            outData = outHandle.readDataToEndOfFile()
            group.leave()
        }

        group.enter()
        DispatchQueue.global(qos: .userInitiated).async {
            errData = errHandle.readDataToEndOfFile()
            group.leave()
        }

        // Apply timeout race: curation commands get 300s, long-running sync/backup/push get 120s, others get passed timeout
        let effectiveTimeout = SubprocessTimeoutProfile.effectiveTimeout(for: arguments, requested: timeout)
        let waitResult = group.wait(timeout: .now() + effectiveTimeout)

        if waitResult == .timedOut {
            if task.isRunning {
                task.terminate()
            }
            let timeoutMsg = "Python command killed after \(Int(effectiveTimeout))s timeout: \(arguments.prefix(2).joined(separator: " "))"
            let logCategory = isCurationCmd ? "AI" : "PYTHON"
            DispatchQueue.main.async {
                LogManager.shared.log(timeoutMsg, level: .warning, category: logCategory)
            }
            return ("", Data(), -1)
        }

        task.waitUntilExit()

        if let errStr = String(data: errData, encoding: .utf8), !errStr.isEmpty {
            DispatchQueue.main.async {
                LogManager.shared.ingestSubprocessOutput(errStr, defaultCategory: "PYTHON")
            }
        }

        let output = String(data: outData, encoding: .utf8) ?? ""
        return (output, outData, task.terminationStatus)
    }
}
