import Foundation

extension RemoteTransportClient {
    // MARK: - Failover Helper for Endpoint Requests

    private func performWithFailover(
        path: String,
        method: String,
        timeout: TimeInterval,
        useArtSession: Bool = false,
        allowDuringCooldown: Bool = false,
        configure: ((inout URLRequest) -> Void)? = nil
    ) -> (data: Data?, response: HTTPURLResponse?, error: Error?) {
        if isTransportSuspended || (!allowDuringCooldown && isInOfflineCooldown) {
            let reason = isTransportSuspended ? "Transport paused during sleep." : "Host unreachable (offline cooldown)."
            return (nil, nil, NSError(domain: "CadenceRemote", code: NSURLErrorNotConnectedToInternet,
                                      userInfo: [NSLocalizedDescriptionKey: reason]))
        }
        let candidates = CadenceHostRoleStore.shared.currentSnapshot().profile?.allCandidateURLs ?? []
        guard !candidates.isEmpty else {
            return (nil, nil, NSError(domain: "CadenceRemote", code: 2, userInfo: [NSLocalizedDescriptionKey: "Not paired with a remote host."]))
        }

        let targetSess = useArtSession ? activeArtSession() : activeSession()
        var lastErr: Error? = nil
        for candidate in candidates {
            if isTransportSuspended { break }
            guard var req = authorizedRequest(baseOverride: candidate, path: path, method: method, timeout: timeout) else {
                continue
            }
            configure?(&req)

            let res = awaitDataTask(req, using: targetSess, timeout: timeout + 1.0)
            if res.timedOut {
                lastErr = NSError(domain: "CadenceRemote", code: NSURLErrorTimedOut,
                                  userInfo: [NSLocalizedDescriptionKey: "Request timed out"])
                continue
            }
            if let err = res.error {
                lastErr = err
                continue
            }
            if let http = res.response {
                if http.statusCode == 401 || http.statusCode == 403 {
                    recordTransportFailure()
                    CadenceHostRoleStore.shared.updateConnectionStatus(.offline("Authorization revoked — re-pair"))
                    return (res.data, http, nil)
                }
                recordTransportSuccess()
                CadenceHostRoleStore.shared.promoteActiveBaseURL(candidate)
                if case .offline = CadenceHostRoleStore.shared.currentConnectionStatus() {
                    CadenceHostRoleStore.shared.updateConnectionStatus(.connected(latencyMs: 0, hostVersion: ""))
                }
                return (res.data, http, nil)
            }
        }
        if lastErr != nil {
            recordTransportFailure()
            CadenceHostRoleStore.shared.updateConnectionStatus(.offline("Host Unreachable"))
        }
        return (nil, nil, lastErr)
    }

    // MARK: - Fast In-Process Worker, Artwork, Progress & Theme

    public func callRemoteWorker(op: String, params: [String: Any] = [:], timeout: TimeInterval = 12.0) -> Data? {
        guard let body = try? JSONSerialization.data(withJSONObject: ["op": op, "params": params]) else { return nil }
        let res = performWithFailover(path: "/api/companion/worker", method: "POST", timeout: timeout) { req in
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = body
        }
        guard res.response?.statusCode == 200,
              let data = res.data,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              obj["success"] as? Bool == true,
              let inner = obj["data"] else { return nil }
        return try? JSONSerialization.data(withJSONObject: inner)
    }

    public func fetchRemoteArt(ratingKey: Int?, artist: String?, album: String?, title: String?) -> Data? {
        var comps: [String] = []
        if let rk = ratingKey, rk > 0 { comps.append("rating_key=\(rk)") }
        let enc: (String) -> String = { $0.addingPercentEncoding(withAllowedCharacters: .urlQueryAllowed) ?? "" }
        if let a = artist, !a.isEmpty { comps.append("artist=\(enc(a))") }
        if let b = album, !b.isEmpty { comps.append("album=\(enc(b))") }
        if let t = title, !t.isEmpty { comps.append("title=\(enc(t))") }
        let path = "/api/companion/art" + (comps.isEmpty ? "" : "?" + comps.joined(separator: "&"))

        let res = performWithFailover(path: path, method: "GET", timeout: 10.0, useArtSession: true)
        guard let http = res.response, http.statusCode == 200, let data = res.data, !data.isEmpty else { return nil }
        let ct = (http.value(forHTTPHeaderField: "Content-Type") ?? "").lowercased()
        return ct.contains("image/") ? data : nil
    }

    public func fetchRemoteProgress(kind: String) -> Data? {
        let res = performWithFailover(path: "/api/companion/progress/\(kind)", method: "GET", timeout: 6.0)
        guard res.response?.statusCode == 200,
              let data = res.data,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any],
              let prog = obj["progress"], !(prog is NSNull) else { return nil }
        return try? JSONSerialization.data(withJSONObject: prog)
    }

    public func fetchRemoteCertDER() -> Data? {
        let res = performWithFailover(path: "/api/companion/cert", method: "GET", timeout: 10.0)
        guard res.response?.statusCode == 200, let data = res.data, !data.isEmpty else { return nil }
        return data
    }

    public func uploadRestoreBackup(zipData: Data, filename: String) -> (ok: Bool, message: String) {
        let payload: [String: Any] = [
            "filename": filename,
            "zip_b64": zipData.base64EncodedString(),
        ]
        guard let body = try? JSONSerialization.data(withJSONObject: payload) else {
            return (false, "Could not encode backup archive.")
        }
        let res = performWithFailover(path: "/api/companion/restore", method: "POST", timeout: 120.0, allowDuringCooldown: true) { req in
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = body
        }
        guard let data = res.data,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return (false, res.error?.localizedDescription ?? "Failed to upload backup to remote Host.")
        }
        let ok = obj["success"] as? Bool ?? false
        let msg = (obj["message"] as? String) ?? (obj["error"] as? String) ?? (ok ? "Backup restored." : "Restore failed.")
        return (ok, msg)
    }

    public func setRemoteTailscaleServe(enable: Bool) -> (ok: Bool, message: String) {
        guard let body = try? JSONSerialization.data(withJSONObject: ["enable": enable]) else {
            return (false, "Invalid request")
        }
        let res = performWithFailover(path: "/api/companion/tailscale-serve", method: "POST", timeout: 20.0, allowDuringCooldown: true) { req in
            req.setValue("application/json", forHTTPHeaderField: "Content-Type")
            req.httpBody = body
        }
        guard let data = res.data,
              let obj = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return (false, res.error?.localizedDescription ?? "Could not reach remote Host.")
        }
        let ok = obj["success"] as? Bool ?? false
        let msg = (obj["message"] as? String) ?? (obj["error"] as? String) ?? ""
        return (ok, msg)
    }

    public func pushTheme(_ payload: [String: Any]) {
        guard !isTransportSuspended,
              CadenceHostRoleStore.shared.isClientMode,
              var req = authorizedRequest(path: "/api/companion/theme", method: "POST", timeout: 8.0) else { return }
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.httpBody = try? JSONSerialization.data(withJSONObject: payload)
        activeSession().dataTask(with: req) { _, _, _ in }.resume()
    }
}
