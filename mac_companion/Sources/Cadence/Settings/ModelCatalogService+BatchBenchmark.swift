import Foundation

/// Sequential per-provider batch benchmarking (`Benchmark All` / `Benchmark Untested Only`).
extension ModelCatalogService {
    public func benchmarkAll(provider: String, onlyUntested: Bool = false) {
        guard benchmarkingModel == nil, batchProvider == nil else { return }
        let allOpts = options(for: provider)
        let targets = onlyUntested ? allOpts.filter { $0.verdict == "untested" } : allOpts
        guard !targets.isEmpty else { return }

        batchProvider = provider
        batchIndex = 0
        batchTotal = targets.count
        batchCompleted = 0
        batchFailed = 0
        batchCancelled = false
        batchSummaryByProvider[provider] = nil

        DispatchQueue.global(qos: .userInitiated).async {
            var passed = 0
            var failed = 0
            var latestCatalog: [String: Any]? = nil

            for (idx, item) in targets.enumerated() {
                if self.batchCancelled { break }
                let modelId = item.id
                let startTime = Date()

                DispatchQueue.main.async {
                    self.batchIndex = idx + 1
                    self.benchmarkingModel = modelId
                    self.benchmarkProgressPct = 0.15
                    self.benchmarkElapsedSeconds = 0
                    self.benchmarkStageIndex = 1
                    self.benchmarkStageTitle = "Candidate Pool"
                    self.benchmarkMessages[modelId] = (true, false, "Starting benchmark for \(modelId)…")
                    self.benchmarkTimer?.invalidate()
                    self.benchmarkTimer = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in
                        guard let self = self, let current = self.benchmarkingModel else { return }
                        let elapsed = Int(Date().timeIntervalSince(startTime))
                        self.benchmarkElapsedSeconds = elapsed
                        self.pollBenchmarkProgress(modelId: current, elapsed: elapsed)
                    }
                }

                let res = AppStateManager.runPythonSync(
                    repoPath: RepoLocator.shared.repoPath,
                    arguments: ["cli_actions.py", "--benchmark-model", modelId],
                    timeout: self.benchmarkTimeoutSeconds()
                )
                let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
                let ok = (json["success"] as? Bool) ?? false
                let verdict = (json["verdict"] as? String ?? (ok ? "ok" : "caution")).lowercased()
                let isCaution = (verdict == "caution" || verdict == "short_mixes")
                let tagline = (json["tagline"] as? String) ?? ""
                let cost = (json["cost"] as? String) ?? ""
                let err = (json["error"] as? String) ?? ""
                if let cat = json["catalog"] as? [String: Any] {
                    latestCatalog = cat
                }
                if ok { passed += 1 } else { failed += 1 }

                DispatchQueue.main.async {
                    self.benchmarkTimer?.invalidate()
                    self.benchmarkTimer = nil
                    self.batchCompleted = passed
                    self.batchFailed = failed
                    if ok {
                        let displayTag = (isCaution && !tagline.lowercased().hasPrefix("caution"))
                            ? (tagline.isEmpty ? "Caution" : "Caution • \(tagline)")
                            : tagline
                        let note = [displayTag, cost].filter { !$0.isEmpty }.joined(separator: " • ")
                        self.benchmarkMessages[modelId] = (true, isCaution, "Benchmark saved: \(note)")
                    } else {
                        let fallbackErr = res.output.trimmingCharacters(in: .whitespacesAndNewlines)
                        let displayErr = err.isEmpty ? (fallbackErr.isEmpty ? "Benchmark failed" : "Benchmark failed: \(fallbackErr)") : "Benchmark failed: \(err)"
                        self.benchmarkMessages[modelId] = (false, false, displayErr)
                    }
                }
            }

            DispatchQueue.main.async {
                self.benchmarkTimer?.invalidate()
                self.benchmarkTimer = nil
                self.benchmarkingModel = nil
                self.benchmarkProgressPct = 1.0
                let doneCount = passed + failed
                let prefix = self.batchCancelled ? "Stopped after" : "Benchmarked"
                self.batchSummaryByProvider[provider] = "\(prefix) \(doneCount)/\(targets.count) models (\(passed) passed, \(failed) failed)"
                self.batchProvider = nil
                if let cat = latestCatalog {
                    self.applyCatalogJSON(cat)
                } else {
                    self.refresh(force: true)
                }
            }
        }
    }

    public func cancelBatchBenchmark() {
        batchCancelled = true
        benchmarkTimer?.invalidate()
        benchmarkTimer = nil
        AppStateManager.cancelActiveGeneration()
    }

    public func benchmarkLocalLibrary(onlyUntested: Bool = false) {
        guard benchmarkingModel == nil, batchProvider == nil else { return }
        batchProvider = "local"
        batchIndex = 1
        batchTotal = 1
        batchCompleted = 0
        batchFailed = 0
        batchCancelled = false
        batchSummaryByProvider["local"] = nil

        let startTime = Date()
        benchmarkingModel = "LM Studio Library"
        benchmarkProgressPct = 0.05
        benchmarkElapsedSeconds = 0
        benchmarkStageIndex = 1
        benchmarkStageTitle = "Snapshotting LM Studio…"
        benchmarkMessages["LM Studio Library"] = (true, false, "Snapshotting loaded LM Studio models…")
        benchmarkTimer?.invalidate()
        benchmarkTimer = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in
            guard let self = self, let current = self.benchmarkingModel else { return }
            let elapsed = Int(Date().timeIntervalSince(startTime))
            self.benchmarkElapsedSeconds = elapsed
            self.pollBenchmarkProgress(modelId: current, elapsed: elapsed)
        }

        DispatchQueue.global(qos: .userInitiated).async {
            var args = ["cli_actions.py", "--benchmark-local-library"]
            if onlyUntested { args.append("--only-untested") }
            let res = AppStateManager.runPythonSync(
                repoPath: RepoLocator.shared.repoPath,
                arguments: args,
                timeout: 1800
            )
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let ok = (json["success"] as? Bool) ?? false
            let total = (json["total"] as? Int) ?? 0
            let passed = (json["passed"] as? Int) ?? 0
            let failed = (json["failed"] as? Int) ?? 0
            let msg = (json["message"] as? String) ?? (json["error"] as? String) ?? ""
            let cat = json["catalog"] as? [String: Any]

            DispatchQueue.main.async {
                self.benchmarkTimer?.invalidate()
                self.benchmarkTimer = nil
                self.benchmarkingModel = nil
                self.benchmarkProgressPct = 1.0
                self.batchProvider = nil
                if ok {
                    self.batchSummaryByProvider["local"] = total == 0
                        ? (msg.isEmpty ? "All downloaded LM Studio models are already benchmarked." : msg)
                        : "Library benchmarked \(passed)/\(total) models (\(failed) failed)"
                } else {
                    self.batchSummaryByProvider["local"] = msg.isEmpty ? "LM Studio library benchmark failed" : msg
                }
                if let cat = cat {
                    self.applyCatalogJSON(cat)
                } else {
                    self.refresh(force: true)
                }
            }
        }
    }
}
