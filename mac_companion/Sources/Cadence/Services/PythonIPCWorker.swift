import Foundation

/// Long-lived NDJSON Python worker for high-frequency Mac companion operations
/// (`now_playing`, `playback_control`, `rate_track`, `resolve_art`), avoiding
/// per-poll Python interpreter cold starts while transparently falling back to
/// `AppStateManager.runPythonSync` if the worker is unavailable or times out.
public final class PythonIPCWorker {
    public static let shared = PythonIPCWorker()

    private final class PendingCall {
        let semaphore = DispatchSemaphore(value: 0)
        var data: Data? = nil
        var staleConfig: Bool = false
    }

    private let lock = NSLock()
    private var process: Process?
    private var stdinHandle: FileHandle?
    private var activeRepoPath: String = ""
    private var nextId: Int = 1
    private var pending: [Int: PendingCall] = [:]

    private init() {}

    /// Sends an allowlisted IPC operation to the persistent worker and returns the
    /// encoded JSON `data` payload, or `nil` if the caller should fall back to CLI spawn.
    public func call(
        repoPath: String,
        op: String,
        params: [String: Any] = [:],
        timeout: TimeInterval = 12.0
    ) -> Data? {
        if CadenceHostRoleStore.shared.isClientMode {
            return RemoteTransportClient.shared.callRemoteWorker(op: op, params: params, timeout: timeout)
        }
        guard !repoPath.isEmpty else { return nil }
        let workerPath = URL(fileURLWithPath: repoPath)
            .appendingPathComponent("src/ipc_worker.py").path
        guard FileManager.default.fileExists(atPath: workerPath) else { return nil }

        let first = callOnce(repoPath: repoPath, op: op, params: params, timeout: timeout)
        if first.staleConfig {
            stop()
            return callOnce(repoPath: repoPath, op: op, params: params, timeout: timeout).data
        }
        return first.data
    }

    /// Runs an allowlisted operation on the persistent worker and transparently falls back
    /// to `AppStateManager.runPythonSync` if the worker is unavailable.
    public func callOrCLI(
        repoPath: String,
        op: String,
        params: [String: Any] = [:],
        cliArguments: [String],
        timeout: TimeInterval = 12.0
    ) -> (data: Data, exitCode: Int32) {
        if let workerData = call(repoPath: repoPath, op: op, params: params, timeout: timeout) {
            return (workerData, 0)
        }
        // In Client Mode, `call(...)` already targeted the remote Host (with failover).
        // Do not fall back to `runRemoteCLI` against the same unreachable host.
        if CadenceHostRoleStore.shared.isClientMode {
            return (Data(), -1)
        }
        let res = AppStateManager.runPythonSync(repoPath: repoPath, arguments: cliArguments)
        return (res.data, res.exitCode)
    }

    /// Cleanly shuts down the persistent worker process (e.g. on app termination or config save).
    public func stop() {
        lock.lock()
        let proc = process
        let stdin = stdinHandle
        let waiters = Array(pending.values)
        process = nil
        stdinHandle = nil
        activeRepoPath = ""
        pending.removeAll()
        lock.unlock()

        try? stdin?.close()
        if let proc, proc.isRunning {
            proc.terminate()
        }
        for waiter in waiters {
            waiter.semaphore.signal()
        }
    }

    private func callOnce(
        repoPath: String,
        op: String,
        params: [String: Any],
        timeout: TimeInterval
    ) -> (data: Data?, staleConfig: Bool) {
        lock.lock()
        guard let stdin = ensureRunningLocked(repoPath: repoPath) else {
            lock.unlock()
            return (nil, false)
        }
        let reqId = nextId
        nextId += 1
        let waiter = PendingCall()
        pending[reqId] = waiter
        lock.unlock()

        let frame: [String: Any] = ["id": reqId, "op": op, "params": params]
        guard var lineData = try? JSONSerialization.data(withJSONObject: frame, options: []) else {
            removePending(id: reqId)
            return (nil, false)
        }
        lineData.append(0x0A)

        do {
            try stdin.write(contentsOf: lineData)
        } catch {
            removePending(id: reqId)
            stop()
            return (nil, false)
        }

        let waitResult = waiter.semaphore.wait(timeout: .now() + timeout)
        if waitResult == .timedOut {
            removePending(id: reqId)
            return (nil, false)
        }
        return (waiter.data, waiter.staleConfig)
    }

    private func removePending(id: Int) {
        lock.lock()
        pending.removeValue(forKey: id)
        lock.unlock()
    }

    private func ensureRunningLocked(repoPath: String) -> FileHandle? {
        if let proc = process, proc.isRunning, activeRepoPath == repoPath, let stdin = stdinHandle {
            return stdin
        }
        teardownLocked()

        let task = Process()
        task.executableURL = PythonIPCClient.resolvePythonExecutable()
        task.currentDirectoryURL = URL(fileURLWithPath: repoPath)
        task.arguments = ["-u", "src/ipc_worker.py"]

        var env = ProcessInfo.processInfo.environment
        env["PYTHONUNBUFFERED"] = "1"
        let srcDir = URL(fileURLWithPath: repoPath).appendingPathComponent("src").path
        if let existing = env["PYTHONPATH"], !existing.isEmpty {
            env["PYTHONPATH"] = "\(srcDir):\(existing)"
        } else {
            env["PYTHONPATH"] = srcDir
        }
        task.environment = env

        let inPipe = Pipe()
        let outPipe = Pipe()
        let errPipe = Pipe()
        task.standardInput = inPipe
        task.standardOutput = outPipe
        task.standardError = errPipe

        // Continuously drain stderr so the 64 KB macOS pipe buffer can never deadlock.
        let errHandle = errPipe.fileHandleForReading
        errHandle.readabilityHandler = { handle in
            let chunk = handle.availableData
            if chunk.isEmpty {
                handle.readabilityHandler = nil
            }
        }

        do {
            try task.run()
        } catch {
            errHandle.readabilityHandler = nil
            return nil
        }

        self.process = task
        self.stdinHandle = inPipe.fileHandleForWriting
        self.activeRepoPath = repoPath

        let outHandle = outPipe.fileHandleForReading
        DispatchQueue.global(qos: .utility).async { [weak self] in
            self?.readLoop(process: task, outHandle: outHandle, errHandle: errHandle)
        }
        return self.stdinHandle
    }

    private func teardownLocked() {
        let oldProc = process
        let oldStdin = stdinHandle
        let waiters = Array(pending.values)
        process = nil
        stdinHandle = nil
        activeRepoPath = ""
        pending.removeAll()

        try? oldStdin?.close()
        if let oldProc, oldProc.isRunning {
            oldProc.terminate()
        }
        for w in waiters {
            w.semaphore.signal()
        }
    }

    private func readLoop(process proc: Process, outHandle: FileHandle, errHandle: FileHandle) {
        var buffer = Data()
        while true {
            let chunk = outHandle.availableData
            if chunk.isEmpty { break }
            buffer.append(chunk)
            while let nlIndex = buffer.firstIndex(of: 0x0A) {
                let lineData = buffer.prefix(upTo: nlIndex)
                buffer.removeSubrange(buffer.startIndex...nlIndex)
                if !lineData.isEmpty {
                    handleResponseLine(Data(lineData))
                }
            }
        }
        errHandle.readabilityHandler = nil
        proc.waitUntilExit()

        // Wake any callers still waiting on this exited worker.
        lock.lock()
        let isCurrent = (self.process === proc)
        let waiters: [PendingCall]
        if isCurrent {
            self.process = nil
            self.stdinHandle = nil
            self.activeRepoPath = ""
            waiters = Array(self.pending.values)
            self.pending.removeAll()
        } else {
            waiters = []
        }
        lock.unlock()

        for waiter in waiters {
            waiter.semaphore.signal()
        }
    }

    private func handleResponseLine(_ lineData: Data) {
        guard let obj = (try? JSONSerialization.jsonObject(with: lineData)) as? [String: Any],
              let idNum = obj["id"] as? NSNumber else { return }
        let reqId = idNum.intValue

        lock.lock()
        let waiter = pending.removeValue(forKey: reqId)
        lock.unlock()
        guard let waiter else { return }

        if (obj["stale_config"] as? Bool) == true {
            waiter.staleConfig = true
        } else if (obj["ok"] as? Bool) == true, let payload = obj["data"] {
            waiter.data = try? JSONSerialization.data(withJSONObject: payload, options: [])
        }
        waiter.semaphore.signal()
    }
}
