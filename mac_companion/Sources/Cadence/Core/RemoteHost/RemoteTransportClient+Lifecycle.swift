import AppKit
import Foundation
import Network

extension RemoteTransportClient {
    // MARK: - Sleep / Wake, Network Path & Termination Lifecycle

    /// Begins observing macOS sleep/wake and network path transitions so stale sockets are
    /// torn down cleanly before sleep and never hang in-flight semaphores on wake or quit.
    public func startLifecycleMonitoring() {
        lock.lock()
        let alreadyInstalled = lifecycleInstalled
        lifecycleInstalled = true
        lock.unlock()
        guard !alreadyInstalled else { return }

        let wsCenter = NSWorkspace.shared.notificationCenter
        let sleepObs = wsCenter.addObserver(
            forName: NSWorkspace.willSleepNotification,
            object: nil,
            queue: nil
        ) { [weak self] _ in
            self?.suspendForSleep()
        }
        let wakeObs = wsCenter.addObserver(
            forName: NSWorkspace.didWakeNotification,
            object: nil,
            queue: nil
        ) { [weak self] _ in
            self?.resumeFromWake()
        }

        let monitor = NWPathMonitor()
        monitor.pathUpdateHandler = { [weak self] path in
            guard let self = self else { return }
            if path.status == .satisfied {
                self.resetOfflineCircuitBreaker()
            } else {
                // Network dropped: cancel hung sockets promptly rather than waiting for full timeout.
                self.cancelAllInFlightTasks(reason: "Network unavailable")
            }
        }
        monitor.start(queue: DispatchQueue(label: "cadence.remote.transport.netpath", qos: .utility))

        lock.lock()
        sleepObserver = sleepObs
        wakeObserver = wakeObs
        pathMonitor = monitor
        lock.unlock()
    }

    /// Cancels every in-flight task, signals every waiting semaphore, and tears down sessions
    /// so `applicationWillTerminate` exits immediately without hanging.
    public func shutdown() {
        lock.lock()
        isShuttingDown = true
        let sleepObs = sleepObserver
        let wakeObs = wakeObserver
        let monitor = pathMonitor
        sleepObserver = nil
        wakeObserver = nil
        pathMonitor = nil
        lifecycleInstalled = false
        lock.unlock()

        let wsCenter = NSWorkspace.shared.notificationCenter
        if let obs = sleepObs { wsCenter.removeObserver(obs) }
        if let obs = wakeObs { wsCenter.removeObserver(obs) }
        monitor?.cancel()

        cancelAllInFlightTasks(reason: "Application terminating")
        resetSessions()
    }

    public func suspendForSleep() {
        lock.lock()
        isSystemAsleep = true
        lock.unlock()
        cancelAllInFlightTasks(reason: "System going to sleep")
        resetSessions()
    }

    public func resumeFromWake() {
        lock.lock()
        isSystemAsleep = false
        offlineUntil = .distantPast
        offlineCooldownSeconds = 10.0
        lock.unlock()
        resetSessions()
    }

    public var isOfflineOrAsleep: Bool {
        lock.lock()
        defer { lock.unlock() }
        if isSystemAsleep || isShuttingDown { return true }
        return Date() < offlineUntil
    }

    var isTransportSuspended: Bool {
        lock.lock()
        defer { lock.unlock() }
        return isSystemAsleep || isShuttingDown
    }

    var isInOfflineCooldown: Bool {
        lock.lock()
        defer { lock.unlock() }
        return Date() < offlineUntil
    }

    public func resetOfflineCircuitBreaker() {
        lock.lock()
        offlineUntil = .distantPast
        offlineCooldownSeconds = 10.0
        lock.unlock()
    }

    func recordTransportSuccess() {
        lock.lock()
        offlineUntil = .distantPast
        offlineCooldownSeconds = 10.0
        lock.unlock()
        CadenceHostRoleStore.shared.setTLSMismatch(nil)
    }

    public func reconnectAfterTrustUpdate() {
        resetOfflineCircuitBreaker()
        resetSessions()
    }

    func recordTransportFailure() {
        lock.lock()
        let cooldown = offlineCooldownSeconds
        offlineUntil = Date().addingTimeInterval(cooldown)
        offlineCooldownSeconds = min(cooldown * 1.5, 30.0)
        lock.unlock()
    }

    // MARK: - Session Pool Management

    func activeSession() -> URLSession {
        lock.lock()
        defer { lock.unlock() }
        if let existing = _session { return existing }
        let created = makeTransportSession(maxConnectionsPerHost: 12)
        _session = created
        return created
    }

    func activeArtSession() -> URLSession {
        lock.lock()
        defer { lock.unlock() }
        if let existing = _artSession { return existing }
        let created = makeTransportSession(maxConnectionsPerHost: 4)
        _artSession = created
        return created
    }

    private func makeTransportSession(maxConnectionsPerHost: Int) -> URLSession {
        let cfg = URLSessionConfiguration.ephemeral
        cfg.waitsForConnectivity = false
        // Let per-request URLRequest.timeoutInterval govern individual calls (including 120s-300s RPCs).
        cfg.timeoutIntervalForRequest = 600
        cfg.timeoutIntervalForResource = 600
        cfg.httpMaximumConnectionsPerHost = maxConnectionsPerHost
        return URLSession(configuration: cfg, delegate: self, delegateQueue: delegateQueue)
    }

    func resetSessions() {
        lock.lock()
        let oldMain = _session
        let oldArt = _artSession
        _session = nil
        _artSession = nil
        lock.unlock()
        oldMain?.invalidateAndCancel()
        oldArt?.invalidateAndCancel()
    }

    // MARK: - Unified Cancel-Safe Semaphore Wait

    public func cancelAllInFlightTasks(reason: String = "Cancelled") {
        lock.lock()
        let waiters = Array(inFlightWaits.values)
        inFlightWaits.removeAll()
        let rpcIds = Array(activeRequestIds)
        activeRequestIds.removeAll()
        let rpcTasks = Array(activeTasks.values)
        activeTasks.removeAll()
        lock.unlock()

        for entry in waiters {
            entry.cancelReason = reason
            entry.task.cancel()
            entry.semaphore.signal()
        }
        for t in rpcTasks { t.cancel() }
        if !isTransportSuspended {
            for id in rpcIds { sendCancel(requestId: id) }
        }
    }

    /// Executes a `URLSessionDataTask` synchronously on a background thread with:
    /// - Wall-clock timeout (`DispatchWallTime`) so macOS sleep counts toward deadline
    /// - Guaranteed `task.cancel()` on timeout or sleep/shutdown
    /// - Immediate semaphore wakeup when `suspendForSleep()` or `shutdown()` runs
    func awaitDataTask(
        _ request: URLRequest,
        using targetSession: URLSession? = nil,
        timeout: TimeInterval,
        requestId: String? = nil
    ) -> (data: Data?, response: HTTPURLResponse?, error: Error?, timedOut: Bool) {
        if isTransportSuspended {
            let err = NSError(domain: "CadenceRemote", code: NSURLErrorCancelled,
                              userInfo: [NSLocalizedDescriptionKey: "Transport paused during sleep/shutdown."])
            return (nil, nil, err, false)
        }

        let waitId = UUID()
        let entry = InFlightWait()
        var respData: Data?
        var respHTTP: HTTPURLResponse?
        var respErr: Error?
        let completionLock = NSLock()
        var completed = false

        let sess = targetSession ?? activeSession()
        let task = sess.dataTask(with: request) { data, resp, err in
            completionLock.lock()
            let shouldSignal = !completed
            if shouldSignal {
                completed = true
                respData = data
                respHTTP = resp as? HTTPURLResponse
                respErr = err
            }
            completionLock.unlock()
            if shouldSignal {
                entry.semaphore.signal()
            }
        }
        entry.task = task

        lock.lock()
        if isSystemAsleep || isShuttingDown {
            lock.unlock()
            task.cancel()
            let err = NSError(domain: "CadenceRemote", code: NSURLErrorCancelled,
                              userInfo: [NSLocalizedDescriptionKey: "Transport paused during sleep/shutdown."])
            return (nil, nil, err, false)
        }
        inFlightWaits[waitId] = entry
        if let rid = requestId {
            activeRequestIds.insert(rid)
            activeTasks[rid] = task
        }
        lock.unlock()

        defer {
            lock.lock()
            inFlightWaits.removeValue(forKey: waitId)
            if let rid = requestId {
                activeRequestIds.remove(rid)
                activeTasks.removeValue(forKey: rid)
            }
            lock.unlock()
        }

        task.resume()
        let wallDeadline = DispatchWallTime.now() + timeout
        let waitRes = entry.semaphore.wait(wallTimeout: wallDeadline)

        if waitRes == .timedOut {
            completionLock.lock()
            let alreadyDone = completed
            completed = true
            completionLock.unlock()
            if !alreadyDone {
                task.cancel()
                return (nil, nil, nil, true)
            }
        }

        if let reason = entry.cancelReason {
            task.cancel()
            let err = NSError(domain: "CadenceRemote", code: NSURLErrorCancelled,
                              userInfo: [NSLocalizedDescriptionKey: reason])
            return (nil, nil, err, false)
        }

        completionLock.lock()
        let out = (respData, respHTTP, respErr)
        completionLock.unlock()
        return (out.0, out.1, out.2, false)
    }
}
