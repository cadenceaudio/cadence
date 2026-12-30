import SwiftUI

/// One model offered by a configured provider (from `--list-models`), with the benchmark note shown next to it.
public struct CatalogModel: Identifiable, Hashable {
    public let id: String
    public let provider: String
    public let label: String
    public let tagline: String
    public let cost: String
    public let verdict: String   // recommended | ok | untested | short_mixes | caution
    public let featured: Bool

    public var providerLabel: String {
        ["gemini": "Google Gemini", "openai": "OpenAI", "anthropic": "Anthropic Claude", "local": "Local LLM"][provider] ?? provider
    }

    public var isCaution: Bool {
        let v = verdict.lowercased()
        return v == "caution" || v == "short_mixes"
    }

    public var displayTagline: String {
        let t = tagline.trimmingCharacters(in: .whitespacesAndNewlines)
        if isCaution && !t.lowercased().hasPrefix("caution") {
            return t.isEmpty ? "Caution" : "Caution • \(t)"
        }
        return t
    }

    public var pickerLabel: String {
        let extra = [displayTagline, cost].filter { !$0.isEmpty }.joined(separator: " • ")
        return extra.isEmpty ? label : "\(label) (\(extra))"
    }
}

/// The models this setup can actually use, listed live from the providers that have a key (cached 12 h in Python).
/// Until the first answer, and whenever a provider is offline, the built-in `ModelRegistry` list is shown instead of an empty menu.
public final class ModelCatalogService: ObservableObject {
    public static let shared = ModelCatalogService()

    @Published public private(set) var models: [CatalogModel]
    @Published public private(set) var isLive = false
    @Published public private(set) var isRefreshing = false
    @Published public private(set) var providers: [String] = []
    @Published public internal(set) var benchmarkingModel: String? = nil
    @Published public internal(set) var benchmarkProgressPct: Double = 0.0
    @Published public internal(set) var benchmarkElapsedSeconds: Int = 0
    @Published public internal(set) var benchmarkStageIndex: Int = 0
    @Published public internal(set) var benchmarkStageTitle: String = ""
    @Published public internal(set) var benchmarkMessages: [String: (ok: Bool, isCaution: Bool, text: String)] = [:]
    @Published public internal(set) var batchProvider: String? = nil
    @Published public internal(set) var batchIndex: Int = 0
    @Published public internal(set) var batchTotal: Int = 0
    @Published public internal(set) var batchCompleted: Int = 0
    @Published public internal(set) var batchFailed: Int = 0
    @Published public internal(set) var batchSummaryByProvider: [String: String] = [:]
    var batchCancelled: Bool = false
    private var lastFetch = Date.distantPast
    private var inFlight = false
    private var isPollingBenchmarkProgress = false
    var benchmarkTimer: Timer? = nil

    private init() {
        models = Self.fallbackModels()
    }

    static func fallbackModels() -> [CatalogModel] {
        (ModelRegistry.geminiModels + ModelRegistry.openaiModels + ModelRegistry.anthropicModels).map {
            CatalogModel(id: $0.id, provider: $0.provider, label: $0.displayName, tagline: $0.tagLine, cost: $0.costPerMix,
                         verdict: "ok", featured: true)
        }
    }

    /// Featured models of one provider; the current selection is always kept so a saved choice never disappears.
    public func options(for provider: String, including current: String? = nil) -> [CatalogModel] {
        var list = models.filter { $0.provider == provider && $0.featured }
        if let current = current, !current.isEmpty, !list.contains(where: { $0.id == current }) {
            let extra = models.first(where: { $0.id == current })
                ?? CatalogModel(id: current, provider: provider, label: current, tagline: "Not in your provider's current list",
                                cost: "", verdict: "untested", featured: true)
            list.append(extra)
        }
        return list
    }

    private func parseCatalogModels(_ json: [String: Any]) -> ([CatalogModel], [String])? {
        guard let rows = json["models"] as? [[String: Any]] else { return nil }
        let parsed: [CatalogModel] = rows.compactMap { r in
            guard let id = r["id"] as? String, let provider = r["provider"] as? String else { return nil }
            return CatalogModel(id: id, provider: provider, label: r["label"] as? String ?? id,
                                tagline: r["tagline"] as? String ?? "", cost: r["cost"] as? String ?? "",
                                verdict: r["verdict"] as? String ?? "untested", featured: r["featured"] as? Bool ?? true)
        }
        let provs = (json["providers"] as? [String]) ?? []
        return (parsed, provs)
    }

    func applyCatalogJSON(_ json: [String: Any]) {
        if let (parsed, provs) = parseCatalogModels(json), !parsed.isEmpty {
            self.models = parsed
            self.providers = provs
            self.isLive = true
            self.lastFetch = Date()
        }
    }

    /// Clears cached model/benchmark state when switching between Standalone and Remote Client modes
    /// so the model picker immediately reflects the active target's catalog and benchmarks.
    public func resetAndRefreshForRoleChange() {
        benchmarkMessages.removeAll()
        lastFetch = Date.distantPast
        isLive = false
        models = Self.fallbackModels()
        refresh(force: true)
    }

    /// Fetch the live list (throttled to once an hour unless `force`). Never blocks the main thread.
    public func refresh(force: Bool = false) {
        guard !inFlight, force || Date().timeIntervalSince(lastFetch) > 3600 else { return }
        inFlight = true
        if force { isRefreshing = true }
        DispatchQueue.global(qos: .utility).async {
            var args = ["cli_actions.py", "--list-models"]
            if force { args.append("--refresh-models") }
            let res = AppStateManager.runPythonSync(repoPath: RepoLocator.shared.repoPath, arguments: args)
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            DispatchQueue.main.async {
                self.inFlight = false
                self.isRefreshing = false
                self.applyCatalogJSON(json)
            }
        }
    }

    func pollBenchmarkProgress(modelId: String, elapsed: Int) {
        let applyJSON: ([String: Any]) -> Void = { json in
            guard json["active"] as? Bool == true,
                  (json["model"] as? String) == modelId else { return }
            if let pct = json["progress_pct"] as? Double {
                self.benchmarkProgressPct = max(0.05, min(0.98, pct / 100.0))
            }
            if let idx = json["stage_index"] as? Int {
                self.benchmarkStageIndex = idx
            }
            if let title = json["stage_title"] as? String {
                self.benchmarkStageTitle = title
            }
            if let msg = json["message"] as? String, !msg.isEmpty {
                self.benchmarkMessages[modelId] = (true, false, msg)
            }
        }

        if CadenceHostRoleStore.shared.isClientMode {
            guard !isPollingBenchmarkProgress else { return }
            isPollingBenchmarkProgress = true
            DispatchQueue.global(qos: .utility).async {
                let data = RemoteTransportClient.shared.fetchRemoteProgress(kind: "benchmark")
                DispatchQueue.main.async {
                    self.isPollingBenchmarkProgress = false
                    if let data = data,
                       let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] {
                        applyJSON(json)
                    }
                }
            }
            return
        }

        let stateUrl = StorageManager.shared.appSupportDir.appendingPathComponent("state/benchmark_progress.json")
        guard let data = try? Data(contentsOf: stateUrl),
              let json = try? JSONSerialization.jsonObject(with: data) as? [String: Any] else {
            return
        }
        applyJSON(json)
    }

    /// Returns the subprocess timeout for a single-model benchmark, exceeding LOCAL_LLM_TIMEOUT by 60s.
    public func benchmarkTimeoutSeconds() -> TimeInterval {
        let raw = StorageManager.shared.getEnvValue(for: "LOCAL_LLM_TIMEOUT") ?? "150"
        let parsed = Double(raw.trimmingCharacters(in: .whitespacesAndNewlines)) ?? 150.0
        let localTimeout = min(300.0, max(30.0, parsed))
        return max(180.0, localTimeout + 60.0)
    }

    /// Runs a single-model 60m stage-only benchmark and updates the cached catalog entry.
    public func benchmark(modelId: String) {
        guard benchmarkingModel == nil, !modelId.isEmpty else { return }
        benchmarkingModel = modelId
        benchmarkProgressPct = 0.15
        benchmarkElapsedSeconds = 0
        benchmarkStageIndex = 1
        benchmarkStageTitle = "Candidate Pool"
        batchIndex = 1
        batchTotal = 1
        batchCompleted = 0
        batchFailed = 0
        batchCancelled = false
        benchmarkMessages[modelId] = (true, false, "Starting benchmark for \(modelId)…")
        let startTime = Date()
        let timeoutSec = benchmarkTimeoutSeconds()

        DispatchQueue.main.async { [weak self] in
            guard let self = self else { return }
            self.benchmarkTimer?.invalidate()
            self.benchmarkTimer = Timer.scheduledTimer(withTimeInterval: 0.5, repeats: true) { [weak self] _ in
                guard let self = self, let current = self.benchmarkingModel else { return }
                let elapsed = Int(Date().timeIntervalSince(startTime))
                self.benchmarkElapsedSeconds = elapsed
                self.pollBenchmarkProgress(modelId: current, elapsed: elapsed)
            }
        }

        DispatchQueue.global(qos: .userInitiated).async {
            let res = AppStateManager.runPythonSync(
                repoPath: RepoLocator.shared.repoPath,
                arguments: ["cli_actions.py", "--benchmark-model", modelId],
                timeout: timeoutSec
            )
            let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
            let ok = (json["success"] as? Bool) ?? false
            let verdict = (json["verdict"] as? String ?? (ok ? "ok" : "caution")).lowercased()
            let isCaution = (verdict == "caution" || verdict == "short_mixes")
            let tagline = (json["tagline"] as? String) ?? ""
            let cost = (json["cost"] as? String) ?? ""
            let err = (json["error"] as? String) ?? ""
            DispatchQueue.main.async {
                self.benchmarkTimer?.invalidate()
                self.benchmarkTimer = nil
                self.benchmarkingModel = nil
                self.benchmarkProgressPct = ok ? 1.0 : 0.0
                self.batchIndex = 0
                self.batchTotal = 0
                self.batchCompleted = ok ? 1 : 0
                self.batchFailed = ok ? 0 : 1
                if ok {
                    let displayTag: String
                    if isCaution && !tagline.lowercased().hasPrefix("caution") {
                        displayTag = tagline.isEmpty ? "Caution" : "Caution • \(tagline)"
                    } else {
                        displayTag = tagline
                    }
                    let note = [displayTag, cost].filter { !$0.isEmpty }.joined(separator: " • ")
                    self.benchmarkMessages[modelId] = (true, isCaution, "Benchmark saved: \(note)")
                    if let cat = json["catalog"] as? [String: Any] {
                        self.applyCatalogJSON(cat)
                    } else {
                        self.refresh(force: true)
                    }
                } else {
                    let fallbackErr = res.output.trimmingCharacters(in: .whitespacesAndNewlines)
                    let displayErr = err.isEmpty ? (fallbackErr.isEmpty ? "Benchmark failed" : "Benchmark failed: \(fallbackErr)") : "Benchmark failed: \(err)"
                    self.benchmarkMessages[modelId] = (false, false, displayErr)
                }
            }
        }
    }
}

/// A provider's model menu (Gemini / ChatGPT / Claude settings), fed by the live catalog.
struct ProviderModelPicker: View {
    let provider: String
    @Binding var selection: String
    @ObservedObject private var catalog = ModelCatalogService.shared
    @ObservedObject private var themeManager = ThemeManager.shared

    private var selectedEntry: CatalogModel? {
        catalog.options(for: provider, including: selection).first(where: { $0.id == selection })
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 4) {
            HStack(spacing: 8) {
                let opts = catalog.options(for: provider, including: selection)
                Picker("", selection: $selection) {
                    if selection.isEmpty {
                        Text(opts.isEmpty ? "No models loaded" : "Select a model…").tag("")
                    }
                    ForEach(opts) { m in
                        Text(m.pickerLabel).tag(m.id)
                    }
                }
                .labelsHidden()
                .pickerStyle(.menu)
                .frame(minWidth: 180, alignment: .leading)

                let busy = catalog.benchmarkingModel == selection
                let isUntested = selectedEntry?.verdict == "untested"
                Button(action: { catalog.benchmark(modelId: selection) }) {
                    HStack(spacing: 4) {
                        if busy {
                            ProgressView().controlSize(.mini)
                        } else {
                            Image(systemName: "speedometer")
                        }
                        Text(busy ? "Benchmarking…" : (isUntested ? "Benchmark Model" : "Re-benchmark"))
                    }
                }
                .controlSize(.small)
                .disabled(catalog.benchmarkingModel != nil || catalog.batchProvider != nil || selection.isEmpty)
                .help(isUntested ? "Run a quick stage-only curation test on \(selection) and save its benchmark rating." : "Re-run the curation benchmark on \(selection) to update its speed, cost, and flow rating.")

                let isBatchHere = catalog.batchProvider == provider
                let untestedCount = opts.filter { $0.verdict == "untested" }.count
                if isBatchHere {
                    Button("Stop Batch") { catalog.cancelBatchBenchmark() }
                        .controlSize(.small)
                } else {
                    Menu {
                        Button("Benchmark Untested Only (\(untestedCount))") {
                            catalog.benchmarkAll(provider: provider, onlyUntested: true)
                        }
                        .disabled(untestedCount == 0)
                        Button("Benchmark All (\(opts.count) models)") {
                            catalog.benchmarkAll(provider: provider, onlyUntested: false)
                        }
                        if provider == "local" {
                            Divider()
                            Button("Benchmark Untested Library (Load → Unload)") {
                                catalog.benchmarkLocalLibrary(onlyUntested: true)
                            }
                            Button("Benchmark All Library (Load → Unload)") {
                                catalog.benchmarkLocalLibrary(onlyUntested: false)
                            }
                        }
                    } label: {
                        Label("Benchmark All", systemImage: "square.stack.3d.up")
                    }
                    .menuStyle(.borderedButton)
                    .fixedSize()
                    .controlSize(.small)
                    .disabled(catalog.benchmarkingModel != nil || catalog.batchProvider != nil || opts.isEmpty)
                    .help("Sequentially benchmark all models in this provider section.")
                }

                Button(action: { catalog.refresh(force: true) }) {
                    if catalog.isRefreshing {
                        ProgressView().controlSize(.mini)
                    } else {
                        Image(systemName: "arrow.clockwise")
                    }
                }
                .controlSize(.small)
                .disabled(catalog.isRefreshing || catalog.benchmarkingModel != nil || catalog.batchProvider != nil)
                .help("Refresh models live from \(provider.capitalized) API (bypasses 12h cache).")
            }

            let isBatchHere = catalog.batchProvider == provider
            let busy = catalog.benchmarkingModel == selection || isBatchHere
            let activeMsgKey = isBatchHere ? (catalog.benchmarkingModel ?? selection) : selection
            if busy {
                BenchmarkProgressCard(
                    provider: provider,
                    activeModel: catalog.benchmarkingModel ?? selection,
                    detailMessage: catalog.benchmarkMessages[activeMsgKey]?.text,
                    theme: themeManager.activePalette
                )
            } else if let msg = catalog.benchmarkMessages[activeMsgKey] {
                HStack(spacing: 4) {
                    if msg.isCaution {
                        Image(systemName: "exclamationmark.triangle.fill")
                            .font(.caption2)
                            .foregroundColor(.orange)
                    }
                    Text(msg.text)
                        .font(.caption2)
                        .foregroundColor(msg.ok ? (msg.isCaution ? .orange : .green) : .red)
                        .fixedSize(horizontal: false, vertical: true)
                }
            } else if let summary = catalog.batchSummaryByProvider[provider], !summary.isEmpty {
                Text(summary)
                    .font(.caption2)
                    .foregroundColor(.secondary)
                    .fixedSize(horizontal: false, vertical: true)
            }
        }
        .onAppear { catalog.refresh() }
    }
}

/// Fit model menu: Default Active Curator, Smart Local, and every model your configured providers offer.
struct CadenceFitModelPicker: View {
    @ObservedObject var state: AppStateManager
    var showsLabel: Bool = true
    var width: CGFloat = 195
    @ObservedObject private var catalog = ModelCatalogService.shared

    private var entries: [(id: String, label: String)] {
        var out: [(id: String, label: String)] = [("default", "Default Active Curator")]
        for provider in ["gemini", "openai", "anthropic", "local"] {
            for m in catalog.options(for: provider, including: DailyPulseModelPicker.provider(of: state.cadenceFitModel) == provider ? state.cadenceFitModel : nil) {
                out.append((m.id, "\(m.providerLabel) \(m.pickerLabel)"))
            }
        }
        out.append(("local", "Smart Local (Offline Engine)"))
        return out
    }

    var body: some View {
        HStack(spacing: 6) {
            if showsLabel {
                Text("Curator Model:")
                    .font(.cadenceSystem(size: 11, weight: .medium))
                    .foregroundColor(.cadenceSecondaryText)
                    .lineLimit(1)
                    .fixedSize(horizontal: true, vertical: false)
            }
            Picker("", selection: Binding(
                get: { state.cadenceFitModel },
                set: { state.setCadenceFitModel($0) }
            )) {
                ForEach(entries, id: \.id) { Text($0.label).tag($0.id) }
            }
            .labelsHidden()
            .pickerStyle(.menu)
            .frame(width: width, alignment: .leading)
            .controlSize(.small)
        }
        .onAppear { catalog.refresh() }
    }
}

/// Auto-Curator model menu: default provider, Smart Local, and every model your configured providers offer.
struct DailyPulseModelPicker: View {
    @Binding var selection: String
    var width: CGFloat
    @ObservedObject private var catalog = ModelCatalogService.shared

    private var entries: [(id: String, label: String)] {
        var out: [(id: String, label: String)] = [("default", "Default Active Provider")]
        for provider in ["gemini", "openai", "anthropic", "local"] {
            for m in catalog.options(for: provider, including: Self.provider(of: selection) == provider ? selection : nil) {
                out.append((m.id, "\(m.providerLabel) \(m.pickerLabel)"))
            }
        }
        out.append(("local", "Smart Local (Offline Engine)"))
        return out
    }

    static func provider(of model: String) -> String {
        let m = model.lowercased()
        if m.isEmpty || m == "default" || m == "local" { return "" }
        if m.hasPrefix("claude") { return "anthropic" }
        if m.hasPrefix("gemini") { return "gemini" }
        if m.hasPrefix("gpt") || m.hasPrefix("chatgpt") || (m.hasPrefix("o") && m.dropFirst().first?.isNumber == true) { return "openai" }
        if let matched = ModelCatalogService.shared.models.first(where: { $0.id.lowercased() == m })?.provider { return matched }
        return m.contains("/") ? "local" : ""
    }

    var body: some View {
        Picker("", selection: $selection) {
            ForEach(entries, id: \.id) { Text($0.label).tag($0.id) }
        }
        .labelsHidden()
        .pickerStyle(.menu)
        .frame(width: width, alignment: .leading)
        .onAppear { catalog.refresh() }
    }
}

/// The provider sections of the Crate Digger model switcher menu.
struct CatalogModelMenuItems: View {
    var onSelect: (String, String) -> Void
    @ObservedObject private var catalog = ModelCatalogService.shared

    var body: some View {
        ForEach(["gemini", "openai", "anthropic", "local"], id: \.self) { provider in
            let opts = catalog.options(for: provider)
            if !opts.isEmpty {
                Section(opts[0].providerLabel) {
                    ForEach(opts) { m in
                        Button(m.label + (m.displayTagline.isEmpty ? "" : " (\(m.displayTagline))")) { onSelect(provider, m.id) }
                    }
                }
            }
        }
    }
}
