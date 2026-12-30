import SwiftUI
import AppKit

/// One readiness source found in the folder (`readiness.<source>.csv`) and how fresh its newest row is.
struct ReadinessSource: Identifiable, Equatable {
    enum Freshness: String { case today = "today", yesterday = "yesterday", stale = "stale", unreadable = "unreadable" }
    let name: String
    let freshness: Freshness
    var id: String { name }
    var isFresh: Bool { freshness == .today || freshness == .yesterday }
    var title: String { name.replacingOccurrences(of: "_", with: " ").capitalized }
}

/// Folder scanning mirrors src/readiness.py: newest valid row (date + readiness 0-100) dated today or yesterday.
/// Disk work lives here, off the main actor; the Python engine stays the source of truth for the actual values.
enum ReadinessFolderScanner {
    static let defaultOrder = ["equilibrium", "shortcut"]

    static func defaultFolder() -> String {
        NSHomeDirectory() + "/Library/Mobile Documents/com~apple~CloudDocs/Cadence/Readiness"
    }

    static func scan(folder: String, now: Date = Date()) -> [String: ReadinessSource.Freshness] {
        let fm = FileManager.default
        guard let names = try? fm.contentsOfDirectory(atPath: folder) else { return [:] }
        var found: [String: ReadinessSource.Freshness] = [:]
        for file in names {
            let low = file.lowercased()
            guard low.hasPrefix("readiness."), low.hasSuffix(".csv"), low.count > "readiness..csv".count else { continue }
            let source = String(low.dropFirst("readiness.".count).dropLast(".csv".count))
            found[source] = freshness(ofFile: (folder as NSString).appendingPathComponent(file), now: now)
        }
        return found
    }

    static func ordered(_ names: Set<String>, saved: String) -> [String] {
        let preferred = saved.split(separator: ",").map { $0.trimmingCharacters(in: .whitespaces).lowercased() }.filter { !$0.isEmpty }
        let order = preferred.isEmpty ? defaultOrder : preferred
        let head = order.filter { names.contains($0) }
        return head + names.subtracting(head).sorted()
    }

    private static func freshness(ofFile path: String, now: Date) -> ReadinessSource.Freshness {
        guard let raw = try? String(contentsOfFile: path, encoding: .utf8) else { return .unreadable }
        let lines = raw.replacingOccurrences(of: "\u{FEFF}", with: "").components(separatedBy: .newlines).filter { !$0.isEmpty }
        guard let header = lines.first?.lowercased().split(separator: ",", omittingEmptySubsequences: false)
            .map({ $0.trimmingCharacters(in: .whitespaces) }),
              let dateIdx = header.firstIndex(of: "date"), let scoreIdx = header.firstIndex(of: "readiness") else { return .unreadable }
        let fmt = DateFormatter()
        fmt.locale = Locale(identifier: "en_US_POSIX")
        fmt.dateFormat = "yyyy-MM-dd"
        let today = fmt.string(from: now)
        let yesterday = fmt.string(from: now.addingTimeInterval(-86_400))
        var best: String? = nil
        for line in lines.dropFirst() {
            let cells = line.split(separator: ",", omittingEmptySubsequences: false).map { $0.trimmingCharacters(in: .whitespaces) }
            guard cells.count > max(dateIdx, scoreIdx), let score = Double(cells[scoreIdx]), (0...100).contains(score),
                  fmt.date(from: cells[dateIdx]) != nil else { continue }
            if best == nil || cells[dateIdx] >= best! { best = cells[dateIdx] }
        }
        guard let day = best else { return .stale }
        return day == today ? .today : (day == yesterday ? .yesterday : .stale)
    }
}

/// Settings card: where readiness files live, which sources exist, and which one wins.
struct ReadinessFilesCard: View {
    @ObservedObject var state: AppStateManager
    @State private var folder: String = ""
    @State private var sources: [ReadinessSource] = []
    @State private var isScanning = false

    private let storage = StorageManager.shared

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            header
            Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 16, verticalSpacing: 10) {
                folderRow
                sourcesRow
            }
            .frame(maxWidth: .infinity, alignment: .leading)

            if let rSummary = state.providerSummary(for: "readiness_csv") {
                ProviderDataHighlightCard(summary: rSummary, accentColor: .pink)
            }
        }
        .padding(10)
        .background(state.currentTheme.cardSurface)
        .cornerRadius(8)
        .overlay(RoundedRectangle(cornerRadius: 8).stroke(state.currentTheme.cardBorder(isSelected: false), lineWidth: 1))
        .onAppear { loadSettings(); rescan() }
    }

    // MARK: - Sections

    private var header: some View {
        HStack(spacing: 12) {
            ZStack {
                RoundedRectangle(cornerRadius: 6).fill(Color.pink.opacity(0.18)).frame(width: 30, height: 30)
                Image(systemName: "doc.text.fill").foregroundColor(.pink)
            }
            VStack(alignment: .leading, spacing: 2) {
                Text("Readiness Files (CSV)")
                    .font(.cadenceSystem(size: 12.5, weight: .bold))
                    .lineLimit(1)
                    .fixedSize()
                helpText("Daily readiness from a CSV file.")
            }
            Spacer(minLength: 8)
            statusBadge
            HelpSheetButton(state: state, topic: .biometrics)
        }
    }

    private var statusBadge: some View {
        let tint: Color = activeIndex != nil ? .green : (sources.isEmpty ? .secondary : .orange)
        return HStack(spacing: 5) {
            Circle().fill(tint).frame(width: 7, height: 7)
            Text(statusText).font(.caption).foregroundColor(tint).lineLimit(1).fixedSize()
        }
        .padding(.horizontal, 8)
        .frame(minHeight: 24)
        .background(Capsule().fill(tint.opacity(0.14)))
        .help(statusText)
    }

    private var folderRow: some View {
        GridRow {
            rowLabel("Folder:")
            VStack(alignment: .leading, spacing: 4) {
                HStack(spacing: 8) {
                    Text(displayFolder)
                        .lineLimit(1)
                        .truncationMode(.middle)
                        .help(folder.isEmpty ? ReadinessFolderScanner.defaultFolder() : folder)
                        .frame(maxWidth: .infinity, alignment: .leading)
                    Button("Choose…") { chooseFolder() }
                        .frame(minHeight: 24)
                        .disabled(CadenceHostRoleStore.shared.isClientMode)
                        .help(CadenceHostRoleStore.shared.isClientMode
                              ? "Readiness folder browsing is available on the Host."
                              : "Choose the folder holding readiness.<source>.csv files.")
                    Button("Test Folder") { rescan() }.frame(minHeight: 24).disabled(isScanning)
                }
                helpText("Files named readiness.<source>.csv.")
            }
            .gridColumnAlignment(.leading)
        }
    }

    private var sourcesRow: some View {
        GridRow {
            rowLabel("Sources:")
            VStack(alignment: .leading, spacing: 4) {
                if sources.isEmpty {
                    Text("No readiness files found").foregroundColor(.cadenceSecondaryText)
                } else {
                    ForEach(Array(sources.enumerated()), id: \.element.id) { index, source in
                        sourceLine(source, index: index)
                    }
                }
                helpText("Highest source with a recent row wins; others are fallbacks.")
                if sources.count > 1 {
                    Button("Reset Order") { resetOrder() }
                        .frame(minHeight: 24)
                        .help("Restore the default order (Equilibrium, then Shortcut, then the rest alphabetically).")
                }
            }
            .gridColumnAlignment(.leading)
        }
    }

    private func sourceLine(_ source: ReadinessSource, index: Int) -> some View {
        HStack(spacing: 8) {
            Text("\(index + 1).").foregroundColor(.cadenceSecondaryText).frame(width: 20, alignment: .trailing)
            Text(source.title).lineLimit(1).fixedSize()
            Text("· \(source.freshness.rawValue)")
                .font(.caption2)
                .foregroundColor(source.isFresh ? .green : .secondary)
                .lineLimit(1)
                .fixedSize()
            Spacer(minLength: 8)
            Button { move(index, by: -1) } label: { Image(systemName: "chevron.up") }
                .disabled(index == 0).frame(minWidth: 24, minHeight: 24).help("Move up (higher priority)")
            Button { move(index, by: 1) } label: { Image(systemName: "chevron.down") }
                .disabled(index == sources.count - 1).frame(minWidth: 24, minHeight: 24).help("Move down (lower priority)")
        }
        .buttonStyle(.borderless)
    }

    // MARK: - Helpers

    private func rowLabel(_ title: String) -> some View {
        Text(title).lineLimit(1).fixedSize()
    }

    private func helpText(_ text: String) -> some View {
        Text(text)
            .font(.caption2)
            .foregroundColor(.cadenceSecondaryText)
            .multilineTextAlignment(.leading)
            .fixedSize(horizontal: false, vertical: true)
            .frame(maxWidth: .infinity, alignment: .leading)
    }

    private var displayFolder: String {
        (folder.isEmpty ? ReadinessFolderScanner.defaultFolder() : folder).replacingOccurrences(of: NSHomeDirectory(), with: "~")
    }

    private var activeIndex: Int? { sources.firstIndex(where: { $0.isFresh }) }

    private var statusText: String {
        guard let index = activeIndex else { return sources.isEmpty ? "No readiness files" : "No fresh readiness row" }
        let source = sources[index]
        return "\(source.title)\(index > 0 ? " (fallback)" : "") · \(source.freshness.rawValue)"
    }

    // MARK: - Actions

    private func loadSettings() {
        folder = storage.getEnvValue(for: "READINESS_DIR") ?? ""
    }

    private func chooseFolder() {
        let panel = NSOpenPanel()
        panel.canChooseDirectories = true
        panel.canChooseFiles = false
        panel.canCreateDirectories = true
        panel.prompt = "Choose"
        panel.message = "Choose the folder that holds your readiness.<source>.csv files."
        guard panel.runModal() == .OK, let url = panel.url else { return }
        folder = url.path
        storage.setEnvValue(key: "READINESS_DIR", value: folder)
        rescan()
    }

    private func move(_ index: Int, by delta: Int) {
        let target = index + delta
        guard sources.indices.contains(index), sources.indices.contains(target) else { return }
        sources.swapAt(index, target)
        storage.setEnvValue(key: "READINESS_SOURCE_ORDER", value: sources.map(\.name).joined(separator: ","))
    }

    private func resetOrder() {
        storage.setEnvValue(key: "READINESS_SOURCE_ORDER", value: "")
        rescan()
    }

    private func rescan() {
        if CadenceHostRoleStore.shared.isClientMode {
            isScanning = true
            let repoPath = state.repoPath
            DispatchQueue.global(qos: .utility).async {
                let res = AppStateManager.runPythonSync(repoPath: repoPath, arguments: ["cli_actions.py", "--scan-readiness"])
                let json = (try? JSONSerialization.jsonObject(with: res.data) as? [String: Any]) ?? [:]
                let hostFolder = json["folder"] as? String ?? ""
                let rawSources = json["sources"] as? [[String: Any]] ?? []
                let rows: [ReadinessSource] = rawSources.compactMap { row in
                    guard let name = row["name"] as? String,
                          let rawFresh = row["freshness"] as? String,
                          let fresh = ReadinessSource.Freshness(rawValue: rawFresh) else { return nil }
                    return ReadinessSource(name: name, freshness: fresh)
                }
                DispatchQueue.main.async {
                    if !hostFolder.isEmpty { self.folder = hostFolder }
                    self.sources = rows
                    self.isScanning = false
                }
            }
            return
        }
        let path = folder.isEmpty ? ReadinessFolderScanner.defaultFolder() : folder
        let saved = storage.getEnvValue(for: "READINESS_SOURCE_ORDER") ?? ""
        isScanning = true
        Task.detached(priority: .utility) {
            let found = ReadinessFolderScanner.scan(folder: path)
            let order = ReadinessFolderScanner.ordered(Set(found.keys), saved: saved)
            let rows = order.compactMap { name in found[name].map { ReadinessSource(name: name, freshness: $0) } }
            await MainActor.run {
                sources = rows
                isScanning = false
            }
        }
    }
}
