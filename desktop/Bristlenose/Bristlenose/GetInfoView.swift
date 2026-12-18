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
    /// The newest run's calls cut off at the deadline, which no row counts.
    var cancelledCalls = 0

    /// Said under the table only for a completed run: a stop or a failure
    /// cancels calls too, and those were not stopped for running too long.
    var notCountedCalls: Int {
        newest?.outcome == "completed" ? cancelledCalls : 0
    }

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
            d.cancelledCalls = LLMCallsReader.cancelledCalls(calls, runId: newest.runId)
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
    /// Opens on the tab the researcher last left for this study (owner,
    /// 5 Dec 2026: ⌘I, close, ⌘I should come back to Performance). For the
    /// app's session, not across a relaunch.
    @Published var tab: Tab = .project { didSet { Self.lastTab[project.id] = tab } }
    private static var lastTab: [UUID: Tab] = [:]
    @Published var stateLine: GetInfoStateLine?
    /// The Project pane's height in the popover, so every tab keeps it: a
    /// `.maxX` popover re-centres on its arrow when its height changes, which
    /// would slide the tabs under the pointer (measured 4 Dec 2026).
    @Published var popoverPaneHeight: CGFloat?
    /// The Project pane's height in the window, as it now is (the drag and
    /// zoom change it), so the other tabs keep it too and a tab switch leaves
    /// the window where it is, as the popover does (owner, 5 Dec 2026: the
    /// window resizing on every switch was too much movement). A tab taller
    /// than Project still grows the window.
    @Published var windowPaneHeight: CGFloat?
    /// In the window, how much of the Files list is scrolled out of sight:
    /// the window's deepest is its height plus this (zoom and the drag stop
    /// there). Not published: nothing redraws on it.
    var filesHidden: CGFloat = 0
    /// How much the Files list can give up before it is down to three rows:
    /// the window's shallowest is its height less this.
    var filesSpare: CGFloat = 0
    /// What the researcher has opened on the Project tab. On the model so a
    /// tear-off keeps it: the window draws a new view, whose own state would
    /// start closed again.
    @Published var recordingsOpen = true
    @Published var notUsedOpen = false
    @Published var runsOpen = false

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

    init(project: Project) {
        self.project = project
        tab = Self.lastTab[project.id] ?? .project
    }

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

/// Every tab's width: the shared one Get Info sets in the environment.
struct GetInfoPaneWidth: ViewModifier {
    @Environment(\.getInfoPaneWidth) private var width
    func body(content: Content) -> some View {
        content.frame(width: width, alignment: .leading)
    }
}

private struct GetInfoPaneWidthKey: EnvironmentKey { static let defaultValue = GetInfoView.paneWidth }

extension EnvironmentValues {
    var getInfoPaneWidth: CGFloat {
        get { self[GetInfoPaneWidthKey.self] }
        set { self[GetInfoPaneWidthKey.self] = newValue }
    }
}

/// The detached window's root. The glass behind it and the fade to opaque
/// are the window's own (`GetInfoPresenter.makeWindow`): the hosting view
/// sits inside a container, never as the window's content view, or SwiftUI
/// resizes the window itself to each tab in one step.
struct GetInfoWindowRoot: View {
    @ObservedObject var model: GetInfoModel

    var body: some View {
        GetInfoView(model: model)
            .environment(\.getInfoInWindow, true)
    }
}

/// True in the detached window's view, false in the popover's. A property of
/// each view, never of the shared model: AppKit shows the popover and its
/// detached window together during the drag, and a flag on the model switched
/// the popover's own content to the window's unbounded layout mid-drag (the
/// crash of 5 Dec 2026). Apple's note on `detachableWindow(for:)`: the two
/// "cannot share a content view".
private struct GetInfoInWindowKey: EnvironmentKey { static let defaultValue = false }
extension EnvironmentValues {
    var getInfoInWindow: Bool {
        get { self[GetInfoInWindowKey.self] }
        set { self[GetInfoInWindowKey.self] = newValue }
    }
}

struct GetInfoView: View {
    @ObservedObject var model: GetInfoModel
    @EnvironmentObject private var i18n: I18n
    @Environment(\.getInfoInWindow) private var inWindow
    @State private var usageFloor: CGFloat = 0
    @State private var tabsFloor: CGFloat = 0

    /// A card-sized change of state: 200 ms, ease-out, the duration
    /// `docs/design-motion.md` gives a card or modal appearing (R4, R7, R8).
    /// The web's motion tokens are CSS and do not reach AppKit.
    static let tearOffFade: Double = 0.2

    /// One width for every tab, so a tab switch changes only the height
    /// (owner, 5 Dec 2026): a 470 pt window, chosen by eye across studies.
    /// Never narrower than the Usage table or the tab strip in the current
    /// language, each measured hidden (`usageFloor`, `tabsFloor`): no language
    /// squeezes its labels or figures, and no tab title is cut short
    /// (`docs/design-control-labels.md`). Other labels wrap.
    /// File names truncate (user data may); the path folds its middle folders.
    static let paneWidth: CGFloat = 412


    /// The tab box's fill: a light platter, as Calendar's Info panel sets its
    /// text on, so the content reads more clearly than the glass around it.
    /// The grouped box's own fill is darker and lets more show through (owner
    /// review, 5 Dec 2026; chosen from four on real glass).
    static var platter: some View { Color(nsColor: .controlBackgroundColor).opacity(0.7) }

    /// How far below the grouped TabView's top its box's edge is drawn, read
    /// once from a stock grouped TabView rendered off screen. It follows the
    /// system's control height: 11 pt on macOS 15 (a 22 pt tab control), 10 pt
    /// on macOS 27 (measured 16 Dec 2026), where the fixed 11 left the
    /// platter's corners a point inside the box. 11 if the read finds no edge.
    static let boxTop: CGFloat = MainActor.assumeIsolated { GroupedTabBoxProbe.boxTop() } ?? 11

    var body: some View {
        VStack(alignment: .leading, spacing: 10) {
            header
            TabView(selection: $model.tab) {
                pane(GetInfoProjectPane(model: model, data: model.data ?? GetInfoData()), measure: true)
                    .tabItem { Text(i18n.t("desktop.getInfo.tabProject")) }
                    .tag(GetInfoModel.Tab.project)
                pane(GetInfoUsagePane(data: model.data ?? GetInfoData(), running: model.stateLine?.running == true), measure: false)
                    .tabItem { Text(i18n.t("desktop.getInfo.tabUsage")) }
                    .tag(GetInfoModel.Tab.usage)
                pane(GetInfoPerformancePane(data: model.data ?? GetInfoData(), running: model.stateLine?.running == true), measure: false)
                    .tabItem { Text(i18n.t("desktop.getInfo.tabPerformance")) }
                    .tag(GetInfoModel.Tab.performance)
            }
            // The classic boxed tab view, asked for by name: in a real popover on recent
            // macOS the automatic style drew no tabs at all (owner's screenshot, 4 Dec
            // 2026), leaving Usage and Performance unreachable.
            .tabViewStyle(.grouped)
            // Behind the whole box, not each tab's content: on the content it
            // left a band under the tabs, a rim at the edges, and in the
            // popover the glass still showed below a short tab (owner's
            // screenshots, 5 Dec 2026). The box starts partway down the tab
            // control, where depends on the system's control height
            // (`boxTop`).
            .background {
                GetInfoView.platter
                    .clipShape(RoundedRectangle(cornerRadius: 6, style: .continuous))
                    .padding(.top, GetInfoView.boxTop)
            }
            .fixedSize(horizontal: true, vertical: !inWindow || model.tab != .project)
            .environment(\.getInfoPaneWidth, max(GetInfoView.paneWidth, usageFloor, tabsFloor))
            // The Usage table at its natural size, never drawn: its width in
            // this language is the floor for every tab's width.
            .background(alignment: .topLeading) {
                GetInfoUsageTable(data: model.data ?? GetInfoData())
                    .fixedSize()
                    .hidden()
                    .accessibilityHidden(true)
                    .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { usageFloor = $0.rounded(.up) }
            }
            // The tab titles at their natural size, drawn as the stock
            // segmented control the grouped tabs are: the box is wider than
            // the pane, so a pane this wide always holds them.
            .background(alignment: .topLeading) {
                Picker("", selection: .constant(GetInfoModel.Tab.project)) {
                    Text(i18n.t("desktop.getInfo.tabProject")).tag(GetInfoModel.Tab.project)
                    Text(i18n.t("desktop.getInfo.tabUsage")).tag(GetInfoModel.Tab.usage)
                    Text(i18n.t("desktop.getInfo.tabPerformance")).tag(GetInfoModel.Tab.performance)
                }
                .pickerStyle(.segmented)
                .labelsHidden()
                .fixedSize()
                .hidden()
                .accessibilityHidden(true)
                .onGeometryChange(for: CGFloat.self) { $0.size.width } action: { tabsFloor = $0.rounded(.up) }
            }
            HStack {
                Spacer()
                Button(i18n.t("desktop.menu.project.showInFinder")) { model.onShowInFinder() }
                    .buttonStyle(.bordered)   // a push button; the popover's default drew a link
            }
        }
        .padding(EdgeInsets(top: 12, leading: 16, bottom: 14, trailing: 16))
        .fixedSize(horizontal: true, vertical: false)
        .frame(alignment: .top)
    }

    /// Each tab's content, top-aligned. In the popover, the Project pane's height
    /// is measured and the others take it as their minimum (see `popoverPaneHeight`).
    @ViewBuilder
    private func pane<V: View>(_ content: V, measure: Bool) -> some View {
        let padded = content.padding(10).frame(maxWidth: .infinity, alignment: .topLeading)
        if inWindow {
            // No infinite height: the window is as deep as the Files list
            // fully open and no deeper (owner, 5 Dec 2026: it could be pulled
            // into an empty well below the content). The other tabs take
            // Project's height as their minimum, so switching moves nothing.
            if measure {
                padded.onGeometryChange(for: CGFloat.self) { $0.size.height } action: { h in
                    // Only while Project is in front: leaving it, its pane
                    // shrinks to its natural height before it goes.
                    if model.tab == .project { model.windowPaneHeight = h }
                }
            } else {
                padded.frame(minHeight: model.windowPaneHeight ?? model.popoverPaneHeight, alignment: .top)
            }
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
                    .accessibilityLabel(kindWord(kind))
                    .accessibilityHidden(kindWord(kind).isEmpty)
            }
            if line.running {
                ShimmerText(text: line.text, rest: .secondary, font: .subheadline,
                            animate: GetInfoFormat.animateShimmer)
            } else {
                Text(line.text).font(.subheadline).foregroundStyle(.secondary)
            }
        }
    }

    /// The word a screen reader says for a state icon: a warning or an error
    /// is news the line's text may not carry; the other kinds are decoration.
    private func kindWord(_ kind: MessageKind) -> String {
        switch kind {
        case .warning: return i18n.t("desktop.providerProblem.kind.warning")
        case .error: return i18n.t("desktop.providerProblem.kind.error")
        default: return ""
        }
    }

    /// "3 sessions · 3 participants · 1h 32m", the same on every tab, so the
    /// header holds still when the tab changes (owner, 5 Dec 2026).
    private var factsLine: String? {
        guard let db = model.data?.db, db.sessionCount > 0 else { return nil }
        var parts = [i18n.plural("desktop.runBanner.sessions", count: db.sessionCount)]
        if db.participantCount > 0 { parts.append(i18n.plural("desktop.getInfo.participants", count: db.participantCount)) }
        if db.totalDuration > 0 { parts.append(DurationFormat.human(seconds: db.totalDuration)) }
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
    @Environment(\.getInfoInWindow) private var inWindow
    @State private var contentH: CGFloat = 0
    @State private var visibleH: CGFloat = 0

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
            if hasFileRows {
                head("desktop.getInfo.files")
                filesRows
            }
            if model.agentsOffered() {
                head("desktop.getInfo.agents")
                GridRow {
                    Color.clear.frame(width: 0, height: 0)
                    agentsSection
                }
            }
            // Zero height: the value column takes any width the grid is given
            // beyond its content (the tab box is as wide as its widest tab).
            // Without it a short tab, such as one mid-run with no files yet,
            // shared the slack between both columns and the labels drifted
            // right (owner's screenshot, 5 Dec 2026).
            GridRow {
                Color.clear.frame(width: 0, height: 0)
                Color.clear.frame(maxWidth: .infinity).frame(height: 0)
            }
        }
        .font(.body)
        .modifier(GetInfoPaneWidth())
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
            } else if n.duration == nil, model.stateLine?.running == true, let start = n.started {
                // Live: the clock ticks while the popover is open (the model
                // refreshes on events, not per second).
                GridRow {
                    Text(i18n.t("desktop.getInfo.ranFor")).foregroundStyle(.secondary).gridColumnAlignment(.trailing)
                    TimelineView(.periodic(from: .now, by: 1)) { ctx in
                        Text(GetInfoFormat.runLength(max(0, ctx.date.timeIntervalSince(start)), locale: loc))
                            .monospacedDigit()
                    }
                }
            } else if let d = n.duration ?? data.timeline.last?.end {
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
                DisclosureGroup(isExpanded: $model.runsOpen) {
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

    private var fileFailures: [SessionFailure] {
        data.newest?.summary?.allFailures.filter { !$0.isOverflowPlaceholder && $0.sourceFile != nil } ?? []
    }

    /// Mid-run the database is being rebuilt and has no recordings yet: no
    /// heading over nothing.
    private var hasFileRows: Bool {
        !data.db.recordings.isEmpty || !fileFailures.isEmpty || (data.newest?.summary?.ingest?.leftAlone ?? 0) > 0
    }

    /// Recordings (open), Not used (closed), Left alone (a count: the names are
    /// only in the run's log today). In the popover the list stops at eight and
    /// a half rows (the half row says there is more); in the window it takes the
    /// window's height.
    @ViewBuilder private var filesRows: some View {
        let failures = fileFailures
        let leftAlone = data.newest?.summary?.ingest?.leftAlone ?? 0
        Group {
            if !data.db.recordings.isEmpty {
                GridRow {
                    Text(i18n.t("desktop.getInfo.recordings")).foregroundStyle(.secondary).gridColumnAlignment(.trailing)
                    DisclosureGroup(isExpanded: $model.recordingsOpen) {
                        recordingsList
                    } label: {
                        Text(i18n.plural("desktop.getInfo.recordingsAnalysed", count: data.db.recordings.count))
                    }
                }
            }
            if !failures.isEmpty {
                GridRow {
                    Text(i18n.t("desktop.getInfo.notUsed")).foregroundStyle(.secondary)
                    DisclosureGroup(isExpanded: $model.notUsedOpen) {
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
        let names = GetInfoDBFacts.displayNames(data.db.recordings)
        let list = VStack(alignment: .leading, spacing: 2) {
            ForEach(data.db.recordings) { r in
                let shown = names[r.id] ?? r.name
                fileRow(name: shown, detail: r.duration.map { GetInfoFormat.clock($0) }, warning: false,
                        tip: shown == r.name ? nil : "\(r.folder)/\(r.name)")
            }
        }
        return Group {
            if inWindow {
                // Ideal is the popover's height, so a window opens (and returns
                // to Project) at eight and a half rows; the drag takes it from
                // three rows to the whole list, and no further.
                ScrollView {
                    list.onGeometryChange(for: CGFloat.self) { $0.size.height } action: { contentH = $0 }
                }
                .onGeometryChange(for: CGFloat.self) { $0.size.height } action: { h in
                    model.filesHidden = max(0, contentH - h)
                    model.filesSpare = max(0, h - rowH * Double(min(data.db.recordings.count, 3)))
                    visibleH = h
                }
                .onChange(of: contentH) { _, c in model.filesHidden = max(0, c - visibleH) }
                .frame(minHeight: rowH * Double(min(data.db.recordings.count, 3)),
                                          idealHeight: rowH * min(Double(data.db.recordings.count), 8.5),
                                          maxHeight: rowH * Double(max(data.db.recordings.count, 3)) + 4)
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
                // Spoken as "Warning" before the name; the plain file icon
                // says nothing the row does not.
                .accessibilityLabel(warning ? i18n.t("desktop.providerProblem.kind.warning") : "")
                .accessibilityHidden(!warning)
            // From the end: platforms put the title and date first and a fixed
            // tail last ("-Meeting Recording.mp4"), so the end is what to lose.
            Text(name).lineLimit(1).truncationMode(.tail).foregroundStyle(warning ? .secondary : .primary)
            Spacer(minLength: 6)
            if let detail { Text(detail).font(.subheadline).foregroundStyle(.secondary).monospacedDigit() }
        }
        .help(tip ?? name)
        .frame(height: 18)
        .accessibilityElement(children: .combine)
        // Why it was not used, which sighted readers get from the tooltip.
        .accessibilityHint(warning ? (tip ?? "") : "")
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
/// both ends, in steps (`ViewThatFits`): the middle names drop to icons one
/// at a time from the root end, then fold into "…" (a menu of them), then
/// the first item keeps only its icon, last the folder's own name truncates
/// in the middle. Not the stock `NSPathControl`: measured 4 Dec 2026, short
/// of room it keeps only the last name and then cuts that, losing the end the
/// researcher most needs, and it cannot root a cloud path at its provider
/// (`docs/mockups/project-get-info.html`, "Long paths, measured").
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
            // One middle name at a time, from the root end: the folders
            // nearest the study keep their names while there is room.
            ForEach(Array(middleSteps.enumerated()), id: \.offset) { _, iconOnly in
                bar(all, iconOnly: iconOnly)
            }
            folded(all, firstIconOnly: false)
            folded(all, firstIconOnly: true)
            folded(all, firstIconOnly: true, squeeze: true)
        }
        .help(url.path)
    }

    /// The middle items shown as icons only, one more per step.
    private var middleSteps: [Set<String>] {
        let middle = all.dropFirst().dropLast().map(\.id)
        return middle.indices.map { Set(middle[...$0]) }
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
    /// Mid-run, no calls yet is not "none were recorded".
    var running = false
    @EnvironmentObject private var i18n: I18n
    private var loc: String { i18n.locale }

    var body: some View {
        VStack(alignment: .leading, spacing: 0) {
            if data.newest == nil {
                Text(i18n.t("desktop.getInfo.notAnalysedYet")).foregroundStyle(.secondary)
            } else {
                GetInfoUsageTable(data: data)
                if data.runRows.isEmpty, !running {
                    Text(i18n.t("desktop.getInfo.noUsage")).font(.subheadline).foregroundStyle(.secondary).padding(.top, 6)
                }
                // The CLI's run summary says the same (`_print_pipeline_summary`).
                if data.notCountedCalls > 0 {
                    Text(i18n.plural("desktop.getInfo.notCounted", count: data.notCountedCalls))
                        .font(.subheadline).foregroundStyle(.secondary).padding(.top, 10)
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
        .modifier(GetInfoPaneWidth())
    }

}

/// The Usage tab's table on its own, so Get Info can also measure it hidden:
/// its natural width in the current language is the floor for every tab.
struct GetInfoUsageTable: View {
    let data: GetInfoData
    @EnvironmentObject private var i18n: I18n
    private var loc: String { i18n.locale }

    var body: some View { table.font(.body).monospacedDigit() }

    private var table: some View {
        let afterTokens = data.afterRows.reduce(0) { $0 + $1.tokens }
        let afterCost = data.afterRows.compactMap(\.costUSD).reduce(0, +)
        let totalCost: Double? = data.analysisCost.map { $0 + afterCost } ?? (afterCost > 0 ? afterCost : nil)
        return Grid(alignment: .leadingFirstTextBaseline, horizontalSpacing: 12, verticalSpacing: 3) {
            GridRow {
                // Stage takes the pane's spare width; the others stay their
                // content's width, so no column is squeezed to share it
                // (owner, 5 Dec 2026: the phase names are the long ones).
                head("desktop.getInfo.colStage").frame(maxWidth: .infinity, alignment: .leading)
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
    /// A run in progress: its run time ticks (from its start, while the state
    /// line says running; a stranded run with no end never ticks).
    var running = false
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
            } else if let n = data.newest, n.duration != nil || (running && n.started != nil) {
                // An attempt that ended before its first stage mark (stopped
                // early, say): its length, and no chart. "Not analysed yet"
                // would be false for a study with an older report.
                figures(n)
            } else {
                Text(i18n.t("desktop.getInfo.notAnalysedYet")).foregroundStyle(.secondary)
            }
        }
        .modifier(GetInfoPaneWidth())
    }

    private func figures(_ n: RunRecord) -> some View {
        let live = n.duration == nil && running && n.started != nil
        let length = n.duration ?? data.timeline.last?.end ?? 0
        return HStack(alignment: .top, spacing: 22) {
            if live, let start = n.started {
                TimelineView(.periodic(from: .now, by: 1)) { ctx in
                    figure(GetInfoFormat.runLength(max(0, ctx.date.timeIntervalSince(start)), locale: loc),
                           "desktop.getInfo.ranFor")
                }
            } else {
                figure(GetInfoFormat.runLength(length, locale: loc),
                       n.outcome == "completed" ? "desktop.getInfo.analysedIn" : "desktop.getInfo.ranFor")
            }
            if data.db.totalDuration > 0 {
                figure(DurationFormat.human(seconds: data.db.totalDuration), "desktop.getInfo.recordings")
                // A re-run served from the cache finishes in seconds: thousands
                // of times "faster than real time" says nothing true (owner's
                // screenshot, 5 Dec 2026: 3,570.1x for a 2 s re-run).
                if n.outcome == "completed", length > 0, data.db.totalDuration / length <= Self.speedCeiling {
                    figure((data.db.totalDuration / length).formatted(.number.precision(.fractionLength(1)).locale(Locale(identifier: loc))) + "×",
                           "desktop.getInfo.fasterThanRealTime")
                }
            }
        }
    }

    /// Above this the run did not do the work (a cache hit), so no speed figure.
    static let speedCeiling: Double = 100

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
            // The blue bars always get a key. The provider's name when the
            // call log has this run; when it has been trimmed past it (a run
            // older than the log, owner's screenshot 5 Dec 2026), the generic
            // label rather than a guess at which provider it was.
            if data.provider != nil || data.timeline.contains(where: \.usesAI) {
                Label { Text(data.provider?.displayName ?? i18n.t("desktop.getInfo.llmModel")) } icon: {
                    Circle().fill(Color.accentColor).frame(width: 8, height: 8)
                }
            }
        }
        .font(.subheadline)
        .foregroundStyle(.secondary)
    }
}

/// Reads where a stock grouped TabView draws its box's top edge: renders one
/// off screen, in light mode on white, and finds the first dark row in a
/// column clear of the tabs. Run once (`GetInfoView.boxTop`).
@MainActor
enum GroupedTabBoxProbe {
    static func boxTop() -> CGFloat? {
        let probe = TabView {
            Color.clear.frame(width: 300, height: 60).tabItem { Text("A") }
        }
        .tabViewStyle(.grouped)
        .fixedSize()
        .background(Color.white)
        let host = NSHostingView(rootView: probe)
        host.frame.size = host.fittingSize
        let window = NSWindow(contentRect: host.frame, styleMask: [.borderless], backing: .buffered, defer: true)
        window.isReleasedWhenClosed = false
        window.appearance = AppAppearance.nsAppearance(for: "light")   // measured in light, always
        window.contentView = host
        host.layoutSubtreeIfNeeded()
        defer { window.contentView = nil }
        guard host.bounds.width > 40, let rep = host.bitmapImageRepForCachingDisplay(in: host.bounds) else { return nil }
        host.cacheDisplay(in: host.bounds, to: rep)
        let scale = CGFloat(rep.pixelsWide) / host.bounds.width
        let x = Int(30 * scale)   // left of the centred tab, right of the corner
        for y in 0..<min(rep.pixelsHigh, Int(40 * scale)) {
            guard let c = rep.colorAt(x: x, y: y)?.usingColorSpace(.deviceRGB) else { continue }
            if c.alphaComponent > 0.05, (c.redComponent + c.greenComponent + c.blueComponent) / 3 < 0.97 {
                return (CGFloat(y) / scale).rounded(.down)
            }
        }
        return nil
    }
}
