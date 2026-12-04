import AppKit
import Charts
import SwiftUI

// MARK: - What the window draws

/// Everything Get Info shows that comes from the project's files, read off the
/// main actor by `GetInfoData.read`. Plain values, no I/O, so tests can build one.
struct GetInfoData: Equatable {
    var db = GetInfoDBFacts.empty
    var runs: [RunRecord] = []
    var timeline: [StageSpan] = []
    var runRows: [UsageRow] = []
    var afterRows: [UsageRow] = []
    var models: [String] = []
    var provider: LLMProvider?

    /// Every tab describes the newest attempt, as the sidebar row does (owner,
    /// 4 Dec 2026).
    var newest: RunRecord? { runs.last }
    var lastCompleted: RunRecord? { runs.last { $0.outcome == "completed" } }

    /// The report on screen is older than the newest attempt: the attempt ended
    /// without analysing a session, so the report is the last complete run's.
    var reportIsOlder: Bool {
        guard let newest, newest.outcome != "completed", newest.outcome != nil,
              lastCompleted != nil else { return false }
        return (newest.summary?.sessionsAnalysed?.done ?? 0) == 0
    }

    /// The run's AI spend: its terminus figure when it has one (the call log is
    /// trimmed and can be switched off), else the sum of the rows.
    var analysisTokens: Int {
        if let n = newest, let i = n.inputTokens { return i + (n.outputTokens ?? 0) }
        return runRows.reduce(0) { $0 + $1.tokens }
    }
    var analysisCost: Double? {
        if let c = newest?.costUSD { return c }
        let priced = runRows.compactMap(\.costUSD)
        return priced.isEmpty ? nil : priced.reduce(0, +)
    }

    nonisolated static func read(projectRoot: URL) -> GetInfoData {
        var d = GetInfoData()
        d.db = GetInfoDB.read(projectRoot: projectRoot)
        (d.runs, d.timeline) = RunHistoryReader.read(projectRoot: projectRoot)
        let calls = LLMCallsReader.read(projectRoot: projectRoot)
        if let newest = d.runs.last {
            d.runRows = LLMCallsReader.runRows(calls, runId: newest.runId)
            d.models = LLMCallsReader.models(calls, runId: newest.runId)
            if let since = newest.started { d.afterRows = LLMCallsReader.afterRunRows(calls, since: since) }
            d.provider = calls.last { $0.runId == newest.runId }?.system.flatMap(LLMProvider.init(rawValue:))
                ?? newest.cause?.llmProvider
        }
        return d
    }
}

/// The header's state line: the sidebar row's own words and glyph.
struct GetInfoStateLine: Equatable {
    let text: String
    let kind: MessageKind?
    let running: Bool
}

// MARK: - The shared model (popover and its detached window draw the same one)

@MainActor
final class GetInfoModel: ObservableObject {
    enum Tab: Hashable { case project, usage, performance }

    @Published var project: Project
    @Published var data: GetInfoData?
    @Published var tab: Tab = .project
    @Published var stateLine: GetInfoStateLine?
    /// Set once the window is detached: the Files list may then take the height.
    @Published var isWindow = false
    /// The Project pane's height in the popover, so every tab keeps it: a
    /// `.maxX` popover re-centres on its arrow when its height changes, which
    /// would slide the tabs under the pointer (measured 4 Dec 2026).
    @Published var popoverPaneHeight: CGFloat?

    var projectProvider: () -> Project? = { nil }
    var stateProvider: () -> GetInfoStateLine? = { nil }
    var agentsOffered: () -> Bool = { false }
    var lastAsked: () -> Date? = { nil }
    var onToggleAgentAccess: () -> Void = {}
    var onShowInFinder: () -> Void = {}
    var onChooseIcon: (NSView?) -> Void = { _ in }

    private var timer: Timer?
    private var signature: String?
    private var generation = 0
    /// Closes the window when the study has left the sidebar.
    var onGone: () -> Void = {}

    init(project: Project) { self.project = project }

    func start() {
        refresh()
        timer?.invalidate()
        timer = Timer.scheduledTimer(withTimeInterval: 1, repeats: true) { [weak self] _ in
            Task { @MainActor in self?.refresh() }
        }
    }

    func stop() {
        timer?.invalidate()
        timer = nil
    }

    /// Once a second while shown: the state line and the project from their
    /// owners, and a re-read of the files when the event log's last line moves
    /// (a run started or ended). Not per call: live counting is v2.
    func refresh() {
        let line = stateProvider()
        if line != stateLine { stateLine = line }
        guard let p = projectProvider() else { onGone(); return }
        if p != project { project = p }
        let events = PipelineRunner.eventsURL(for: project)
        let dir = events.deletingLastPathComponent()
        Task { [weak self] in
            // The event log's last line (a run started or ended), and the sizes
            // of the call log and the database files (the report spent, or the
            // researcher edited): any of them moving means a re-read.
            let sig = await Task.detached(priority: .utility) { () -> String in
                let tail = EventLogReader.tailEvent(at: events).map { "\($0.runId)|\($0.event)" } ?? "none"
                func size(_ name: String) -> String {
                    let a = try? FileManager.default.attributesOfItem(atPath: dir.appendingPathComponent(name).path)
                    return "\((a?[.size] as? NSNumber)?.int64Value ?? -1)@\((a?[.modificationDate] as? Date)?.timeIntervalSince1970 ?? 0)"
                }
                return [tail, size(LLMCallsReader.filename), size("bristlenose.db-wal"), size("bristlenose.db")].joined(separator: "|")
            }.value
            guard let self, sig != self.signature else { return }
            self.signature = sig
            self.reload()
        }
    }

    /// Each reload is numbered; a slower, older one landing late is dropped.
    func reload() {
        let root = URL(fileURLWithPath: project.path)
        generation += 1
        let mine = generation
        Task { [weak self] in
            let d = await Task.detached(priority: .userInitiated) { GetInfoData.read(projectRoot: root) }.value
            guard let self, mine == self.generation else { return }
            if d != self.data { self.data = d }
        }
    }
}

// MARK: - The view

struct GetInfoView: View {
    @ObservedObject var model: GetInfoModel
    @EnvironmentObject private var i18n: I18n

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            header
            TabView(selection: $model.tab) {
                pane(GetInfoProjectPane(model: model, data: model.data ?? GetInfoData()), measure: true)
                    .tabItem { Text(i18n.t("desktop.getInfo.tabProject")) }
                    .tag(GetInfoModel.Tab.project)
                pane(GetInfoUsagePane(data: model.data ?? GetInfoData()), measure: false)
                    .tabItem { Text(i18n.t("desktop.getInfo.tabUsage")) }
                    .tag(GetInfoModel.Tab.usage)
                pane(GetInfoPerformancePane(data: model.data ?? GetInfoData()), measure: false)
                    .tabItem { Text(i18n.t("desktop.getInfo.tabPerformance")) }
                    .tag(GetInfoModel.Tab.performance)
            }
            // The classic boxed tab view, asked for by name: in a real popover on recent
            // macOS the automatic style drew no tabs at all (owner's screenshot, 4 Dec
            // 2026), leaving Usage and Performance unreachable.
            .tabViewStyle(.grouped)
            .fixedSize(horizontal: true, vertical: !model.isWindow || model.tab != .project)
            HStack {
                Spacer()
                Button(i18n.t("desktop.menu.project.showInFinder")) { model.onShowInFinder() }
                    .buttonStyle(.bordered)   // a push button; the popover's default drew a link
            }
        }
        .padding(EdgeInsets(top: 12, leading: 16, bottom: 14, trailing: 16))
        .fixedSize(horizontal: true, vertical: false)
        .frame(maxHeight: model.isWindow && model.tab == .project ? .infinity : nil, alignment: .top)
    }

    /// Each tab's content, top-aligned. In the popover, the Project pane's height
    /// is measured and the others take it as their minimum (see `popoverPaneHeight`).
    @ViewBuilder
    private func pane<V: View>(_ content: V, measure: Bool) -> some View {
        let padded = content.padding(10).frame(maxWidth: .infinity, alignment: .topLeading)
        if model.isWindow {
            padded.frame(maxHeight: .infinity, alignment: .top)
        } else if measure {
            padded.onGeometryChange(for: CGFloat.self) { $0.size.height } action: { h in
                if model.popoverPaneHeight == nil || h > (model.popoverPaneHeight ?? 0) { model.popoverPaneHeight = h }
            }
        } else {
            padded.frame(minHeight: model.popoverPaneHeight, alignment: .top)
        }
    }

    private var header: some View {
        HStack(alignment: .center, spacing: 8) {
            IconButton(symbol: model.project.icon ?? IconPickerPopover.defaultIcon,
                       help: i18n.t("desktop.menu.project.chooseIcon")) { view in model.onChooseIcon(view) }
            VStack(alignment: .leading, spacing: 1) {
                Text(model.project.name).font(.headline).lineLimit(1).truncationMode(.middle)
                if let facts = factsLine {
                    Text(facts).font(.subheadline).foregroundStyle(.secondary)
                }
                if let line = model.stateLine { stateLineView(line) }
            }
        }
    }

    @ViewBuilder
    private func stateLineView(_ line: GetInfoStateLine) -> some View {
        HStack(spacing: 4) {
            if let kind = line.kind {
                Image(systemName: kind.symbolName).foregroundStyle(kind.tint).imageScale(.small)
            }
            if line.running {
                ShimmerText(text: line.text, rest: .secondary, font: .subheadline,
                            animate: GetInfoFormat.animateShimmer)
            } else {
                Text(line.text).font(.subheadline).foregroundStyle(.secondary)
            }
        }
    }

    /// "3 sessions · 3 participants · 1h 32m". Performance shows the length as
    /// a figure, so its header leaves it out.
    private var factsLine: String? {
        guard let db = model.data?.db, db.sessionCount > 0 else { return nil }
        var parts = [i18n.plural("desktop.runBanner.sessions", count: db.sessionCount)]
        if db.participantCount > 0 { parts.append(i18n.plural("desktop.getInfo.participants", count: db.participantCount)) }
        if db.totalDuration > 0, model.tab != .performance { parts.append(DurationFormat.human(seconds: db.totalDuration)) }
        return parts.joined(separator: " · ")
    }
}

/// The header icon: a plain button that opens the icon picker, as clicking the
/// icon in Finder's Get Info selects it. It hands its own view to the presenter
/// so the picker can anchor to it.
private struct IconButton: NSViewRepresentable {
    let symbol: String
    let help: String
    let action: (NSView) -> Void

    func makeNSView(context: Context) -> NSButton {
        let b = NSButton(image: NSImage(), target: context.coordinator, action: #selector(Coordinator.click(_:)))
        b.bezelStyle = .accessoryBarAction
        b.showsBorderOnlyWhileMouseInside = true
        b.imageScaling = .scaleProportionallyUpOrDown
        b.contentTintColor = .controlAccentColor
        b.setAccessibilityLabel(help)
        return b
    }

    func updateNSView(_ b: NSButton, context: Context) {
        context.coordinator.action = action
        let config = NSImage.SymbolConfiguration(pointSize: 22, weight: .regular)
        b.image = NSImage(systemSymbolName: symbol, accessibilityDescription: help)?.withSymbolConfiguration(config)
        b.toolTip = help
    }

    func makeCoordinator() -> Coordinator { Coordinator(action: action) }

    final class Coordinator: NSObject {
        var action: (NSView) -> Void
        init(action: @escaping (NSView) -> Void) { self.action = action }
        @objc func click(_ sender: NSButton) { action(sender) }
    }

    func sizeThatFits(_ proposal: ProposedViewSize, nsView: NSButton, context: Context) -> CGSize? {
        CGSize(width: 30, height: 30)
    }
}

// MARK: - Formatting

enum GetInfoFormat {
    /// The app's language with the Mac's region: an English UI on a British Mac
    /// writes "21 Nov 2026", not "Nov 21, 2026". The bare language code alone
    /// would take the language's default region.
    static func formatLocale(_ language: String) -> Locale {
        guard let region = Locale.current.region?.identifier else { return Locale(identifier: language) }
        return Locale(identifier: "\(language)_\(region)")
    }

    /// The Mac's own date form, relative where it can be: "Today at 09:12",
    /// "21 Nov 2026 at 10:45".
    static func date(_ d: Date, locale: String) -> String {
        let f = DateFormatter()
        f.locale = formatLocale(locale)
        f.dateStyle = .medium
        f.timeStyle = .short
        f.doesRelativeDateFormatting = true
        return f.string(from: d)
    }

    /// "9 May – 27 Sep 2026", written the way the language writes a range.
    static func dayRange(_ a: Date, _ b: Date, locale: String) -> String {
        if Calendar.current.isDate(a, inSameDayAs: b) { return day(a, locale: locale) }
        return (min(a, b)..<max(a, b)).formatted(
            Date.IntervalFormatStyle(date: .abbreviated, time: .omitted).locale(formatLocale(locale)))
    }

    static func day(_ d: Date, locale: String) -> String {
        d.formatted(Date.FormatStyle(date: .abbreviated, time: .omitted).locale(formatLocale(locale)))
    }

    /// A run's length with seconds, in the Mac's localised narrow units ("9m 24s"
    /// in English, beside the house "1h 31m"; Foundation writes each language's).
    /// Swift-only: no other language renders it, so it is not a shared format.
    static func runLength(_ seconds: TimeInterval, locale: String) -> String {
        let total = Int(seconds.rounded())
        let style = Duration.UnitsFormatStyle(allowedUnits: total >= 3600 ? [.hours, .minutes] : [.minutes, .seconds],
                                              width: .narrow)
        return Duration.seconds(total).formatted(style.locale(formatLocale(locale)))
    }

    static func tokens(_ n: Int, locale: String) -> String {
        n == 0 ? "–" : RunUsageLine.compactTokens(n, locale: Locale(identifier: locale))
    }

    static func cost(_ usd: Double?, locale: String) -> String {
        guard let usd else { return "–" }
        return RunUsageLine.dollars(usd, locale: Locale(identifier: locale))
    }

    /// "claude-sonnet-4-6" → "Sonnet 4.6"; any other id as the provider wrote it.
    static func model(_ id: String) -> String {
        let parts = id.split(separator: "-")
        guard parts.first == "claude", parts.count >= 3 else { return id }
        let family = parts[1].capitalized
        let numbers = parts.dropFirst(2).prefix { $0.count <= 2 && Int($0) != nil }
        return numbers.isEmpty ? id : "\(family) \(numbers.joined(separator: "."))"
    }

    /// The shimmer's own gate: the user's analysis-animation preference and
    /// Reduce Motion, as the sidebar's status line has it.
    @MainActor static var animateShimmer: Bool {
        let pref = UserDefaults.standard.object(forKey: "showAnalysisAnimation") as? Bool ?? true
        return pref && !NSWorkspace.shared.accessibilityDisplayShouldReduceMotion
    }

    /// The label for a stage id: the shipped progress verb, or Preparing.
    @MainActor static func stageLabel(_ id: String, i18n: I18n) -> String {
        if id == "prepare" { return i18n.t("desktop.getInfo.preparing") }
        if let key = RunProgressSubtitle.stageVerbKey(id) { return i18n.t(key) }
        return i18n.t("desktop.getInfo.otherUse")
    }
}

// MARK: - Project

private struct SectionHead: View {
    let title: String
    var body: some View {
        Text(title).font(.subheadline.weight(.semibold)).foregroundStyle(.secondary)
            .padding(.top, 14).padding(.bottom, 3)
    }
}

struct GetInfoProjectPane: View {
    @ObservedObject var model: GetInfoModel
    let data: GetInfoData
    @EnvironmentObject private var i18n: I18n
    @State private var recordingsOpen = true
    @State private var notUsedOpen = false
    @State private var runsOpen = false

    private var loc: String { i18n.locale }

    /// One grid for the whole tab, as `NSGridView` does: the label column fits
    /// the widest label in any language, and every section shares it.
    var body: some View {
        Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 8, verticalSpacing: 3) {
            head("desktop.getInfo.where", first: true)
            GridRow {
                GetInfoPathBar(url: URL(fileURLWithPath: model.project.path))
                    .gridCellColumns(2)
                    .accessibilityElement(children: .contain)
                    .accessibilityLabel(i18n.t("desktop.getInfo.where"))
            }
            head("desktop.getInfo.analysis")
            analysisRows
            head("desktop.getInfo.history")
            historyRows
            head("desktop.getInfo.files")
            filesRows
            if model.agentsOffered() {
                head("desktop.getInfo.agents")
                GridRow {
                    Color.clear.frame(width: 0, height: 0)
                    agentsSection
                }
            }
        }
        .font(.body)
        .frame(minWidth: 330, alignment: .leading)
    }

    private func head(_ key: String, first: Bool = false) -> some View {
        GridRow {
            SectionHead(title: i18n.t(key)).padding(.top, first ? -14 : 0).gridCellColumns(2)
        }
    }

    private func row(_ key: String, _ value: String) -> some View {
        GridRow {
            Text(i18n.t(key)).foregroundStyle(.secondary).gridColumnAlignment(.trailing)
            Text(value).textSelection(.enabled)
        }
    }

    @ViewBuilder private var analysisRows: some View {
        if let n = data.newest {
            if n.outcome == "completed", n.kind == "transcribe-only" {
                if let ended = n.ended { row("desktop.getInfo.transcribedOn", GetInfoFormat.date(ended, locale: loc)) }
            } else if n.outcome == "completed" {
                if let ended = n.ended { row("desktop.getInfo.analysed", GetInfoFormat.date(ended, locale: loc)) }
                if let d = n.duration { row("desktop.getInfo.analysedIn", GetInfoFormat.runLength(d, locale: loc)) }
            } else if let d = n.duration
                        ?? (model.stateLine?.running == true ? n.started.map({ Date().timeIntervalSince($0) }) : nil)
                        ?? data.timeline.last?.end {
                // A run with no end that is not running was stranded (a crash, a
                // power cut): its last recorded moment, never a clock that grows.
                row("desktop.getInfo.ranFor", GetInfoFormat.runLength(d, locale: loc))
            }
            switch AnalysisUsageDisplay.current {
            case .tokens where data.analysisTokens > 0:
                row("desktop.getInfo.tokens", GetInfoFormat.tokens(data.analysisTokens, locale: loc))
            case .cost where data.analysisCost != nil:
                row("desktop.getInfo.estimatedCost", GetInfoFormat.cost(data.analysisCost, locale: loc))
            default: EmptyView()
            }
            if let m = data.models.first {
                row("desktop.getInfo.llmModel", [data.provider?.displayName, GetInfoFormat.model(m)].compactMap { $0 }.joined(separator: " · "))
            }
            if data.reportIsOlder, let ended = data.lastCompleted?.ended {
                row("desktop.getInfo.report", i18n.t("desktop.getInfo.reportFrom", ["date": GetInfoFormat.date(ended, locale: loc)]))
            }
        } else {
            GridRow { Text(i18n.t("desktop.getInfo.notAnalysedYet")).foregroundStyle(.secondary).gridCellColumns(2) }
        }
    }

    @ViewBuilder private var historyRows: some View {
        if let a = data.db.firstInterview, let b = data.db.lastInterview {
            row("desktop.getInfo.interviews", GetInfoFormat.dayRange(a, b, locale: loc))
        }
        row("desktop.getInfo.added", GetInfoFormat.day(model.project.createdAt, locale: loc))
        if data.db.editedKnown, let e = data.db.lastEdited { row("desktop.getInfo.edited", GetInfoFormat.date(e, locale: loc)) }
        if let o = model.project.lastOpened { row("desktop.getInfo.lastOpened", GetInfoFormat.date(o, locale: loc)) }
        if data.runs.count > 1 {
            GridRow {
                Text(i18n.t("desktop.getInfo.runs")).foregroundStyle(.secondary)
                DisclosureGroup(isExpanded: $runsOpen) {
                    VStack(alignment: .leading, spacing: 2) {
                        ForEach(Array(data.runs.reversed().enumerated()), id: \.offset) { _, r in
                            HStack(spacing: 10) {
                                Text(r.started.map { GetInfoFormat.date($0, locale: loc) } ?? "–")
                                Text(outcomeWord(r))
                                Spacer(minLength: 4)
                                Text(r.duration.map { GetInfoFormat.runLength($0, locale: loc) } ?? "").foregroundStyle(.secondary)
                            }
                        }
                    }
                } label: {
                    Text(i18n.plural("desktop.getInfo.runCount", count: data.runs.count))
                }
            }
        }
    }

    private func outcomeWord(_ r: RunRecord) -> String {
        switch r.outcome {
        case "completed": return i18n.t("desktop.getInfo.analysed")
        case "cancelled": return i18n.t("desktop.chrome.pipeline.stopped")
        case "failed": return i18n.t("desktop.pipeline.diagnostic.header.failed")
        default: return ""
        }
    }

    /// Recordings (open), Not used (closed), Left alone (a count: the names are
    /// only in the run's log today). In the popover the list stops at eight and
    /// a half rows (the half row says there is more); in the window it takes the
    /// window's height.
    @ViewBuilder private var filesRows: some View {
        let failures = data.newest?.summary?.allFailures.filter { !$0.isOverflowPlaceholder && $0.sourceFile != nil } ?? []
        let leftAlone = data.newest?.summary?.ingest?.leftAlone ?? 0
        Group {
            if !data.db.recordings.isEmpty {
                GridRow {
                    Text(i18n.t("desktop.getInfo.recordings")).foregroundStyle(.secondary).gridColumnAlignment(.trailing)
                    DisclosureGroup(isExpanded: $recordingsOpen) {
                        recordingsList
                    } label: {
                        Text(i18n.plural("desktop.getInfo.recordingsAnalysed", count: data.db.recordings.count))
                    }
                }
            }
            if !failures.isEmpty {
                GridRow {
                    Text(i18n.t("desktop.getInfo.notUsed")).foregroundStyle(.secondary)
                    DisclosureGroup(isExpanded: $notUsedOpen) {
                        VStack(alignment: .leading, spacing: 2) {
                            ForEach(Array(failures.enumerated()), id: \.offset) { _, f in
                                fileRow(name: (f.sourceFile! as NSString).lastPathComponent, detail: nil,
                                        warning: true, tip: ProjectDiagnosticPopover.localisedReason(for: f.cause, i18n: i18n))
                            }
                        }
                    } label: {
                        Text(i18n.plural("desktop.getInfo.notUsedCount", count: failures.count))
                    }
                }
            }
            if leftAlone > 0 {
                row("desktop.getInfo.leftAlone", i18n.plural("desktop.getInfo.leftAloneCount", count: leftAlone))
            }
        }
    }

    private var recordingsList: some View {
        let rowH: CGFloat = 20
        let list = VStack(alignment: .leading, spacing: 2) {
            ForEach(data.db.recordings) { r in
                fileRow(name: r.name, detail: r.duration.map { GetInfoFormat.clock($0) }, warning: false, tip: nil)
            }
        }
        return Group {
            if model.isWindow {
                // Ideal is the popover's height, so a window opens (and returns
                // to Project) at eight and a half rows; the drag takes it from
                // three rows to the whole list.
                ScrollView { list }.frame(minHeight: rowH * 3,
                                          idealHeight: rowH * min(Double(data.db.recordings.count), 8.5),
                                          maxHeight: .infinity)
            } else if data.db.recordings.count > 8 {
                ScrollView { list }.frame(height: rowH * 8.5)
            } else {
                list
            }
        }
    }

    private func fileRow(name: String, detail: String?, warning: Bool, tip: String?) -> some View {
        HStack(spacing: 6) {
            Image(systemName: warning ? MessageKind.warning.symbolName : "doc")
                .foregroundStyle(warning ? MessageKind.warning.tint : .secondary).imageScale(.small)
            Text(name).lineLimit(1).truncationMode(.middle).foregroundStyle(warning ? .secondary : .primary)
            Spacer(minLength: 6)
            if let detail { Text(detail).font(.subheadline).foregroundStyle(.secondary).monospacedDigit() }
        }
        .help(tip ?? name)
        .frame(height: 18)
    }

    @ViewBuilder private var agentsSection: some View {
        VStack(alignment: .leading, spacing: 2) {
            Toggle(i18n.t("desktop.getInfo.agentAccess"), isOn: Binding(
                get: { model.project.agentAccess },
                set: { _ in model.onToggleAgentAccess() }))
                .toggleStyle(.checkbox)
            // Shown only when known: Last asked is held in memory per serve, so
            // a missing time after a relaunch is not "Never" (plan, v2).
            if let when = model.lastAsked() {
                Text(i18n.t("desktop.getInfo.lastAsked", ["when": GetInfoFormat.date(when, locale: loc)]))
                    .font(.subheadline).foregroundStyle(.secondary).padding(.leading, 20)
            }
        }
    }
}

extension GetInfoFormat {
    /// A recording's length as a clock, "37:53" or "1:02:10".
    static func clock(_ seconds: Double) -> String {
        let s = Int(seconds.rounded())
        return s >= 3600 ? String(format: "%d:%02d:%02d", s / 3600, (s % 3600) / 60, s % 60)
                         : String(format: "%d:%02d", s / 60, s % 60)
    }
}

// MARK: - Where: the folder as Finder draws a location

/// One item per folder, with its real icon and display name, grey chevrons
/// between; each reveals its folder. Rooted at the home folder, or at a cloud
/// provider's folder, as `NSPathControl` and Finder do. Short of room it keeps
/// both ends, in four steps (`ViewThatFits`): the middle names drop to icons,
/// then fold into "…" (a menu of them), then the first item keeps only its
/// icon, last the folder's own name truncates in the middle.
struct GetInfoPathBar: View {
    let url: URL
    private let all: [Item]

    struct Item: Identifiable {
        let url: URL
        let name: String
        let icon: NSImage
        var id: String { url.path }
    }

    init(url: URL) {
        self.url = url
        self.all = Self.items(for: url)
    }

    private static func items(for url: URL) -> [Item] {
        let comps = url.standardizedFileURL.pathComponents
        // The real home folder: under the sandbox `homeDirectoryForCurrentUser`
        // is the app's container, which no study lives in.
        let homePath = getpwuid(getuid()).flatMap { $0.pointee.pw_dir.map { String(cString: $0) } }
            ?? FileManager.default.homeDirectoryForCurrentUser.path
        let home = URL(fileURLWithPath: homePath).standardizedFileURL.pathComponents
        var start = 1
        if comps.starts(with: home) {
            start = home.count - 1
            // A cloud location starts at its provider: ~/Library/CloudStorage/<Provider>.
            if comps.count > home.count + 2, comps[home.count] == "Library", comps[home.count + 1] == "CloudStorage" {
                start = home.count + 2
            }
        }
        var result: [Item] = []
        for i in max(1, start)..<comps.count {
            let u = URL(fileURLWithPath: NSString.path(withComponents: Array(comps[0...i])))
            result.append(Item(url: u, name: FileManager.default.displayName(atPath: u.path),
                               icon: NSWorkspace.shared.icon(forFile: u.path)))
        }
        return result
    }

    var body: some View {
        ViewThatFits(in: .horizontal) {
            bar(all, iconOnly: [])
            bar(all, iconOnly: Set(all.dropFirst().dropLast().map(\.id)))
            folded(all, firstIconOnly: false)
            folded(all, firstIconOnly: true)
            folded(all, firstIconOnly: true, squeeze: true)
        }
        .help(url.path)
    }

    private func bar(_ all: [Item], iconOnly: Set<String>) -> some View {
        HStack(spacing: 2) {
            ForEach(Array(all.enumerated()), id: \.element.id) { i, item in
                if i > 0 { chevron }
                cell(item, iconOnly: iconOnly.contains(item.id))
            }
        }
        .fixedSize()
    }

    @ViewBuilder
    private func folded(_ all: [Item], firstIconOnly: Bool, squeeze: Bool = false) -> some View {
        if all.count > 2 {
            HStack(spacing: 2) {
                cell(all[0], iconOnly: firstIconOnly).fixedSize()
                chevron
                Menu {
                    ForEach(all.dropFirst().dropLast().reversed()) { item in
                        Button(item.name) { reveal(item.url) }
                    }
                } label: { Text("\u{2026}") }
                    .menuStyle(.borderlessButton).menuIndicator(.hidden).fixedSize()
                    .accessibilityLabel(all.dropFirst().dropLast().map(\.name).joined(separator: ", "))
                chevron
                if squeeze { cell(all[all.count - 1], iconOnly: false) } else { cell(all[all.count - 1], iconOnly: false).fixedSize() }
            }
        } else {
            // One or two items: the folder's own name is what truncates.
            HStack(spacing: 2) {
                ForEach(Array(all.enumerated()), id: \.element.id) { i, item in
                    if i > 0 { chevron }
                    if i == all.count - 1 { cell(item, iconOnly: false) } else { cell(item, iconOnly: false).fixedSize() }
                }
            }
        }
    }

    private var chevron: some View {
        Image(systemName: "chevron.right").font(.system(size: 9, weight: .semibold)).foregroundStyle(.tertiary)
            .accessibilityHidden(true)
    }

    private func cell(_ item: Item, iconOnly: Bool) -> some View {
        Button { reveal(item.url) } label: {
            HStack(spacing: 4) {
                Image(nsImage: item.icon).resizable().frame(width: 16, height: 16)
                if !iconOnly { Text(item.name).lineLimit(1).truncationMode(.middle) }
            }
        }
        .buttonStyle(.plain)
        .help(item.name)
        .accessibilityLabel(item.name)
    }

    private func reveal(_ u: URL) { NSWorkspace.shared.activateFileViewerSelecting([u]) }
}

// MARK: - Usage

struct GetInfoUsagePane: View {
    let data: GetInfoData
    @EnvironmentObject private var i18n: I18n
    private var loc: String { i18n.locale }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if data.newest == nil {
                Text(i18n.t("desktop.getInfo.notAnalysedYet")).foregroundStyle(.secondary)
            } else {
                table
                if data.runRows.isEmpty {
                    Text(i18n.t("desktop.getInfo.noUsage")).font(.subheadline).foregroundStyle(.secondary).padding(.top, 6)
                }
                Text(i18n.t("desktop.getInfo.footnote")).font(.subheadline).foregroundStyle(.secondary).padding(.top, 10)
                if let p = data.provider, let link = p.links.billing ?? p.links.console {
                    Link(i18n.t("desktop.getInfo.billingLink", ["provider": p.displayName]), destination: link)
                        .padding(.top, 4)
                }
            }
        }
        .font(.body)
        .monospacedDigit()
    }

    private var table: some View {
        let afterTokens = data.afterRows.reduce(0) { $0 + $1.tokens }
        let afterCost = data.afterRows.compactMap(\.costUSD).reduce(0, +)
        let totalCost: Double? = data.analysisCost.map { $0 + afterCost } ?? (afterCost > 0 ? afterCost : nil)
        return Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 3) {
            GridRow {
                head("desktop.getInfo.colStage")
                head("desktop.getInfo.colModel")
                head("desktop.getInfo.tokens").gridColumnAlignment(.trailing)
                head("desktop.getInfo.colCost").gridColumnAlignment(.trailing)
            }
            Divider().gridCellUnsizedAxes(.horizontal)
            if data.timeline.contains(where: { $0.stage == "transcribe" }) {
                GridRow {
                    Text(GetInfoFormat.stageLabel("transcribe", i18n: i18n))
                    Text(i18n.t("desktop.getInfo.onThisMac")).foregroundStyle(.secondary)
                    Text("–"); Text("–")
                }
            }
            ForEach(data.runRows) { usageRow($0) }
            Divider().gridCellUnsizedAxes(.horizontal)
            totalRow(i18n.t("desktop.getInfo.analysis"), data.analysisTokens, data.analysisCost, bold: false)
            if !data.afterRows.isEmpty {
                GridRow {
                    Text(i18n.t("desktop.getInfo.afterTheRun")).font(.subheadline.weight(.semibold))
                        .foregroundStyle(.secondary).gridCellColumns(4).padding(.top, 8)
                }
                ForEach(data.afterRows) { usageRow($0) }
                Divider().gridCellUnsizedAxes(.horizontal)
                totalRow(i18n.t("desktop.getInfo.total"), data.analysisTokens + afterTokens, totalCost, bold: true)
            }
        }
    }

    private func head(_ key: String) -> some View {
        Text(i18n.t(key)).font(.subheadline).foregroundStyle(.secondary)
    }

    private func label(_ row: UsageRow) -> String {
        switch row.kind {
        case .stage(let id): return GetInfoFormat.stageLabel(id, i18n: i18n)
        case .signals: return i18n.t("desktop.toolbar.signals")
        case .autocode: return i18n.t("desktop.getInfo.autocode")
        case .ask: return i18n.t("desktop.getInfo.ask")
        case .codebookBuilder: return i18n.t("desktop.getInfo.codebookBuilder")
        case .other: return i18n.t("desktop.getInfo.otherUse")
        }
    }

    private func usageRow(_ r: UsageRow) -> some View {
        GridRow {
            Text(label(r))
            Text(r.model.map(GetInfoFormat.model) ?? "").foregroundStyle(.secondary)
            Text(GetInfoFormat.tokens(r.tokens, locale: loc))
            Text(GetInfoFormat.cost(r.costUSD, locale: loc))
        }
        .help(i18n.t("desktop.getInfo.callsTooltip", ["input": r.inputTokens.formatted(), "output": r.outputTokens.formatted()]))
    }

    private func totalRow(_ title: String, _ tokens: Int, _ cost: Double?, bold: Bool) -> some View {
        GridRow {
            Text(title)
            Text("")
            Text(GetInfoFormat.tokens(tokens, locale: loc))
            Text(GetInfoFormat.cost(cost, locale: loc))
        }
        .fontWeight(bold ? .semibold : .regular)
    }
}

// MARK: - Performance

struct GetInfoPerformancePane: View {
    let data: GetInfoData
    @EnvironmentObject private var i18n: I18n
    private var loc: String { i18n.locale }

    /// A duration's tidy axis maxima are a clock's, each with its tick step
    /// (mockup §6, owner 4 Dec 2026): never 1-2-5.
    static let axisSteps: [(max: Double, step: Double)] = [
        (300, 60), (600, 120), (900, 300), (1200, 300), (1800, 600), (3600, 900),
        (7200, 1800), (10800, 3600), (21600, 3600),
    ]
    /// The first step that holds `seconds`. An ended run fits exactly (9 min 24 s
    /// sits on 10 min); a live one (v2) keeps 10% headroom so the axis moves up
    /// before the bar reaches the edge.
    static func axis(for seconds: Double, live: Bool = false) -> (max: Double, step: Double) {
        let need = live ? seconds / 0.9 : seconds
        return axisSteps.first { $0.max >= need } ?? axisSteps[axisSteps.count - 1]
    }

    var body: some View {
        VStack(alignment: .leading, spacing: 12) {
            if let n = data.newest, !data.timeline.isEmpty {
                figures(n)
                chart
                legend
            } else {
                Text(i18n.t("desktop.getInfo.notAnalysedYet")).foregroundStyle(.secondary)
            }
        }
        .frame(width: 528, alignment: .leading)
    }

    private func figures(_ n: RunRecord) -> some View {
        let length = n.duration ?? data.timeline.last?.end ?? 0
        return HStack(alignment: .top, spacing: 22) {
            figure(GetInfoFormat.runLength(length, locale: loc),
                   n.outcome == "completed" ? "desktop.getInfo.analysedIn" : "desktop.getInfo.ranFor")
            if data.db.totalDuration > 0 {
                figure(DurationFormat.human(seconds: data.db.totalDuration), "desktop.getInfo.recordings")
                if n.outcome == "completed", length > 0 {
                    figure((data.db.totalDuration / length).formatted(.number.precision(.fractionLength(1)).locale(Locale(identifier: loc))) + "×",
                           "desktop.getInfo.fasterThanRealTime")
                }
            }
        }
    }

    private func figure(_ value: String, _ captionKey: String) -> some View {
        VStack(alignment: .leading, spacing: 0) {
            Text(i18n.t(captionKey)).font(.subheadline).foregroundStyle(.secondary)
            Text(value).font(.title3.weight(.semibold)).monospacedDigit()
        }
    }

    /// The stage names are our own column, beside a chart that draws only bars,
    /// gridlines and the time axis: Swift Charts set its category labels inside
    /// the plot, over the bars (rendered 4 Dec 2026). Rows match one for one.
    private var chart: some View {
        let end = data.timeline.map(\.end).max() ?? 0
        let ax = Self.axis(for: end)
        let hours = ax.max > 3600
        let rowH: CGFloat = 17
        return HStack(alignment: .top, spacing: 8) {
            VStack(alignment: .trailing, spacing: 0) {
                ForEach(data.timeline) { span in
                    Text(GetInfoFormat.stageLabel(span.stage, i18n: i18n))
                        .font(.caption).foregroundStyle(.secondary).lineLimit(1)
                        .frame(height: rowH)
                }
            }
            .fixedSize()
            .accessibilityHidden(true)
            Chart(data.timeline) { span in
                BarMark(xStart: .value(i18n.t("desktop.getInfo.ranFor"), span.start),
                        xEnd: .value(i18n.t("desktop.getInfo.ranFor"), max(span.end, span.start + ax.max / 250)),
                        y: .value(i18n.t("desktop.getInfo.colStage"), span.id),
                        height: .fixed(9))
                    .foregroundStyle(span.usesAI ? Color.accentColor : Color.secondary)
                    .cornerRadius(2)
                    .accessibilityLabel(GetInfoFormat.stageLabel(span.stage, i18n: i18n))
                    .accessibilityValue(GetInfoFormat.runLength(span.duration, locale: loc))
            }
            .chartXScale(domain: 0...ax.max)
            .chartYScale(domain: data.timeline.map(\.id))
            .chartYAxis(.hidden)
            .chartXAxis {
                AxisMarks(values: Array(stride(from: 0, through: ax.max, by: ax.step))) { v in
                    AxisGridLine()
                    AxisValueLabel {
                        if let s = v.as(Double.self) { Text(hours ? (s / 3600).formatted() : Int(s / 60).formatted()) }
                    }
                }
            }
            .chartXAxisLabel(i18n.t(hours ? "desktop.getInfo.axisHours" : "desktop.getInfo.axisMinutes"), alignment: .trailing)
            .chartPlotStyle { $0.frame(height: CGFloat(data.timeline.count) * rowH) }
        }
    }

    private var legend: some View {
        HStack(spacing: 12) {
            Label { Text(i18n.t("desktop.getInfo.thisMac")) } icon: { Circle().fill(Color.secondary).frame(width: 8, height: 8) }
            if let p = data.provider {
                Label { Text(p.displayName) } icon: { Circle().fill(Color.accentColor).frame(width: 8, height: 8) }
            }
        }
        .font(.subheadline)
        .foregroundStyle(.secondary)
    }
}
