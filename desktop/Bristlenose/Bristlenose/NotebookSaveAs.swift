import AppKit
import UniformTypeIdentifiers
import os

/// File ▸ Save Notebook As… and the Export popover's row on the Notebook lens
/// (docs/design-notebook.md §12.3; mockup `docs/mockups/notebook-save-panel.html`,
/// round 3, built 9 Dec 2026).
///
/// The system's own save panel, attached to the window, with one Format pop-up
/// as its accessory, as Preview, Pixelmator Pro and Notes draw it (owner, 8 Dec
/// 2026: "the dialog has a place for that"). Nothing else in the panel: the names
/// choice is the Export popover's switch, and nothing checks or explains it
/// (owner, 8 Dec: "the researcher is a grown up").
///
/// The order is the page's save, then the panel, then the work: the page saves
/// what is on screen and answers with the title and the open clips
/// (`prepareNotebookSave`, `notebookSavePrepare.ts`), so a long clip export asks
/// "where?" first, not at the end. With no open clips the panel saves one file,
/// fetched from the notebook's export route. With open clips it saves a folder
/// named as typed, holding the page and its `clips/`: a save panel grants the one
/// place chosen and nothing beside it, and an open clip travels with every export
/// (§17 decision 2). Built like Send to FigJam (`FigJamSheet.swift`): Swift is
/// presentation and the write, the bundled server builds the bytes.

// MARK: - API

/// What a save asks of the bundled server. `NotebookSaveAPI` is the real one; a
/// test stands in its own.
protocol NotebookSaveServer: Sendable {
    var port: Int { get }
    func file(_ format: NotebookFormat, anonymise: Bool, locale: String) async throws -> Data
    func startShare(anonymise: Bool, locale: String) async throws -> NotebookSaveAPI.ShareStatus
    func shareStatus() async throws -> NotebookSaveAPI.ShareStatus
    func shareFiles(_ format: NotebookFormat, job: String?) async throws -> [String]
    /// One file of that export, written to `dest` (a clip is not held in memory).
    func shareFile(_ format: NotebookFormat, name: String, job: String?, to dest: URL) async throws
}

struct NotebookSaveAPI: NotebookSaveServer {
    let port: Int
    let token: String?
    var projectID: Int = 1

    private static let log = Logger(subsystem: "app.bristlenose", category: "notebook")

    struct Failure: Error, Equatable { let status: Int }

    /// The clip job's state, as `GET …/notebook/share` reports it.
    struct ShareStatus: Decodable, Equatable {
        let status: String
        var jobId: String? = nil
        var missing: [Int]? = nil
        var pageMissing: Bool? = nil
    }

    func url(_ path: String, _ items: [URLQueryItem] = []) -> URL? {
        var c = URLComponents()
        c.scheme = "http"
        c.host = "127.0.0.1"
        c.port = port
        c.path = "/api/projects/\(projectID)/notebook/\(path)"
        if !items.isEmpty { c.queryItems = items }
        return c.url
    }

    private func authorised(_ request: URLRequest) -> URLRequest {
        var r = request
        if let token { r.setValue("Bearer \(token)", forHTTPHeaderField: "Authorization") }
        return r
    }

    private func check(_ response: URLResponse, _ r: URLRequest) throws {
        let status = (response as? HTTPURLResponse)?.statusCode ?? 0
        guard status == 200 else {
            Self.log.warning("notebook save refused status=\(status) path=\(r.url?.path ?? "?", privacy: .public)")
            throw Failure(status: status)
        }
    }

    private func send(_ request: URLRequest) async throws -> Data {
        let r = authorised(request)
        let (data, response) = try await URLSession.shared.data(for: r)
        try check(response, r)
        return data
    }

    private func get(_ path: String, _ items: [URLQueryItem] = []) async throws -> Data {
        guard let u = url(path, items) else { throw Failure(status: 0) }
        return try await send(URLRequest(url: u))
    }

    /// The one file: the export route the web dialog downloads.
    func file(_ format: NotebookFormat, anonymise: Bool, locale: String) async throws -> Data {
        var items: [URLQueryItem] = []
        if anonymise { items.append(URLQueryItem(name: "anonymise", value: "true")) }
        if format == .html { items.append(URLQueryItem(name: "locale", value: locale)) }
        return try await get(format.route, items)
    }

    /// Start the file-and-clips export (the share job).
    func startShare(anonymise: Bool, locale: String) async throws -> ShareStatus {
        guard let u = url("share") else { throw Failure(status: 0) }
        var r = URLRequest(url: u)
        r.httpMethod = "POST"
        r.setValue("application/json", forHTTPHeaderField: "Content-Type")
        r.httpBody = try JSONSerialization.data(withJSONObject: ["anonymise": anonymise, "locale": locale])
        return try JSONDecoder().decode(ShareStatus.self, from: try await send(r))
    }

    func shareStatus() async throws -> ShareStatus {
        try JSONDecoder().decode(ShareStatus.self, from: try await get("share"))
    }

    private struct Files: Decodable { let files: [String] }

    private static func items(_ format: NotebookFormat, job: String?) -> [URLQueryItem] {
        var items = [URLQueryItem(name: "format", value: format.rawValue)]
        if let job { items.append(URLQueryItem(name: "job", value: job)) }
        return items
    }

    /// The finished export's files for `format`: the chosen file and its clips,
    /// of export `job` only (the server refuses another's).
    func shareFiles(_ format: NotebookFormat, job: String?) async throws -> [String] {
        let data = try await get("share/files", Self.items(format, job: job))
        return try JSONDecoder().decode(Files.self, from: data).files
    }

    func shareFile(_ format: NotebookFormat, name: String, job: String?, to dest: URL) async throws {
        guard let u = url("share/file", Self.items(format, job: job) + [URLQueryItem(name: "name", value: name)])
        else { throw Failure(status: 0) }
        let r = authorised(URLRequest(url: u))
        let (downloaded, response) = try await URLSession.shared.download(for: r)
        do {
            try check(response, r)
            try FileManager.default.moveItem(at: downloaded, to: dest)
        } catch {
            try? FileManager.default.removeItem(at: downloaded)
            throw error
        }
    }
}

// MARK: - Model

@MainActor
final class NotebookSaveAs {
    /// The page's answer to `prepareNotebookSave`.
    struct Prepared: Equatable {
        var saved: Bool
        var title: String
        var clips: Int
        var failed = false

        init(saved: Bool, title: String, clips: Int, failed: Bool = false) {
            self.saved = saved
            self.title = title
            self.clips = clips
            self.failed = failed
        }

        /// From the page's answer, or nil for none (no notebook open, a page that failed).
        init?(answer: Any?) {
            guard let a = answer as? [String: Any], let saved = a["saved"] as? Bool else { return nil }
            self.saved = saved
            self.title = (a["title"] as? String) ?? ""
            self.clips = (a["clips"] as? NSNumber)?.intValue ?? 0
            self.failed = (a["failed"] as? Bool) ?? false
        }
    }

    /// What the panel is asked for.
    struct Request: Equatable {
        var name: String
        var format: NotebookFormat
        /// The saved item is a folder of the page and its clips.
        var folder: Bool
    }

    /// What the researcher chose in it.
    struct Choice: Equatable {
        var url: URL
        var format: NotebookFormat
        var hideExtension: Bool
    }

    enum Outcome: Equatable {
        case notReady, unsaved, cancelled, failed
        case saved(URL)
        /// Saved, but some clips could not be made (the job's `missing`).
        case savedWithout(URL, clips: Int)
    }

    /// Where the last choice of format is kept.
    static let lastFormatKey = "BristlenoseNotebookSaveFormat"
    /// Where the last folder is kept, per format, and once for a folder of clips.
    static func lastFolderKey(_ format: NotebookFormat?) -> String {
        "BristlenoseNotebookSaveFolder." + (format?.rawValue ?? "withClips")
    }

    private static let log = Logger(subsystem: "app.bristlenose", category: "notebook")
    /// One save at a time per server: a second press while one runs does nothing.
    private static var running: Set<Int> = []

    private let api: any NotebookSaveServer
    private let i18n: I18n
    private let projectName: String
    private let anonymise: Bool
    private let defaults: UserDefaults

    /// The page's save and answer. Injected so a test needs no web view.
    var prepare: () async -> Prepared?
    /// The panel. Injected so a test can stand in for the researcher.
    var choose: (Request) async -> Choice?
    /// The window the command came from, taken when it was given: the panel and
    /// any alert attach there, however long the save takes and wherever the
    /// researcher has gone meanwhile (review, 9 Dec 2026).
    let host: NSWindow?
    /// An alert, as a sheet on that window. Injected so a test can read it.
    var alert: (NSAlert) async -> NSApplication.ModalResponse
    /// How long to wait between asks while the clips are made, and at most in all.
    var pollInterval: Duration = .milliseconds(800)
    var longest: Duration = .seconds(30 * 60)
    /// Show a saved folder in Finder (the clips-missing alert's second button).
    var reveal: (URL) -> Void = { NSWorkspace.shared.activateFileViewerSelecting([$0]) }

    init(api: any NotebookSaveServer, i18n: I18n, projectName: String, anonymise: Bool,
         bridge: BridgeHandler?, host: NSWindow?, defaults: UserDefaults = .standard) {
        self.api = api
        self.i18n = i18n
        self.projectName = projectName
        self.anonymise = anonymise
        self.defaults = defaults
        self.host = host
        self.prepare = { await NotebookSaveAs.ask(bridge) }
        self.choose = { [i18n, defaults, host] in
            await NotebookSaveAs.savePanel($0, i18n: i18n, defaults: defaults, host: host)
        }
        self.alert = { [host] in await NotebookSaveAs.present($0, on: host) }
    }

    /// The name the panel offers: the notebook's title, else the project's.
    static func suggestedName(title: String, projectName: String) -> String {
        // The app's name last, as Send to FigJam's file falls back to it: never an empty name.
        let pick = [title, projectName, "Bristlenose"].map {
            $0.trimmingCharacters(in: .whitespacesAndNewlines)
                .replacingOccurrences(of: "/", with: "-")
                .replacingOccurrences(of: ":", with: "-")
        }.first { !$0.isEmpty } ?? "Bristlenose"
        // A name of a reasonable length; the panel and Finder take care of the rest.
        return String(pick.prefix(120))
    }

    var lastFormat: NotebookFormat {
        defaults.string(forKey: Self.lastFormatKey).flatMap(NotebookFormat.init(rawValue:)) ?? .html
    }

    func run() async -> Outcome {
        let key = api.port
        guard !Self.running.contains(key) else { return .notReady }
        Self.running.insert(key)
        defer { Self.running.remove(key) }

        guard let ready = await prepare(), !ready.failed else {
            await say(i18n.t("notebook.dialog.saveFailed"))
            return .failed
        }
        guard ready.saved else {
            await say(i18n.t("notebook.unsavedChanges"))
            return .unsaved
        }
        let folder = ready.clips > 0
        let request = Request(name: Self.suggestedName(title: ready.title, projectName: projectName),
                              format: lastFormat, folder: folder)
        guard let choice = await choose(request) else { return .cancelled }
        defaults.set(choice.format.rawValue, forKey: Self.lastFormatKey)
        defaults.set(choice.url.deletingLastPathComponent().path,
                     forKey: Self.lastFolderKey(folder ? nil : choice.format))
        do {
            if folder {
                return try await saveFolder(choice)
            }
            let data = try await api.file(choice.format, anonymise: anonymise, locale: i18n.locale)
            try data.write(to: choice.url, options: .atomic)
            Self.hide(choice.url, choice.hideExtension)
            return .saved(choice.url)
        } catch {
            Self.log.error("notebook save failed: \(String(describing: error), privacy: .public)")
            await say(i18n.t("notebook.dialog.saveFailed"))
            return .failed
        }
    }

    /// The page and its clips, made by the share job, written into the folder named.
    /// Built beside it and swapped in only once every file is there: a failure
    /// part-way leaves what was at that name untouched, and no half folder
    /// (review, 9 Dec 2026).
    private func saveFolder(_ choice: Choice) async throws -> Outcome {
        var status = try await api.startShare(anonymise: anonymise, locale: i18n.locale)
        let job = status.jobId
        let clock = ContinuousClock()
        let deadline = clock.now.advanced(by: longest)
        while status.status == "running" {
            guard clock.now < deadline else { throw NotebookSaveAPI.Failure(status: 0) }
            try await Task.sleep(for: pollInterval)
            status = try await api.shareStatus()
        }
        // Only the web page needs the page built; Markdown and Word are written either way.
        guard status.status == "completed" || status.status == "incomplete",
              !(choice.format == .html && status.pageMissing == true) else {
            throw NotebookSaveAPI.Failure(status: 0)
        }
        let names = try await api.shareFiles(choice.format, job: job)
        let fm = FileManager.default
        // Beside the place chosen, on its volume; asked of the folder it goes in,
        // since a new save's own name doesn't exist yet.
        let build = try fm.url(for: .itemReplacementDirectory, in: .userDomainMask,
                               appropriateFor: choice.url.deletingLastPathComponent(), create: true)
        defer { try? fm.removeItem(at: build) }
        let folder = build.appendingPathComponent(choice.url.lastPathComponent, isDirectory: true)
        try fm.createDirectory(at: folder, withIntermediateDirectories: true)
        for name in names {
            // The server's list is the only way in (`share/files`); this is the belt.
            let parts = name.split(separator: "/")
            guard !name.hasPrefix("/"), !parts.isEmpty,
                  !parts.contains(where: { $0 == ".." || $0 == "." }) else { continue }
            let dest = folder.appendingPathComponent(name)
            try fm.createDirectory(at: dest.deletingLastPathComponent(), withIntermediateDirectories: true)
            try await api.shareFile(choice.format, name: name, job: job, to: dest)
        }
        // The panel asked about Replace already; a Replace replaces, whole.
        if fm.fileExists(atPath: choice.url.path) {
            _ = try fm.replaceItemAt(choice.url, withItemAt: folder)
        } else {
            try fm.moveItem(at: folder, to: choice.url)
        }
        let missing = status.missing?.count ?? 0
        guard missing > 0 else { return .saved(choice.url) }
        let note = NSAlert()
        note.alertStyle = .informational
        note.messageText = i18n.plural("notebook.dialog.clipsMissing", count: missing)
        note.addButton(withTitle: i18n.t("common.buttons.ok"))
        note.addButton(withTitle: i18n.t("common.export.clips.revealMac"))
        if await alert(note) == .alertSecondButtonReturn { reveal(choice.url) }
        return .savedWithout(choice.url, clips: missing)
    }

    private func say(_ text: String) async {
        let a = NSAlert()
        a.alertStyle = .warning
        a.messageText = text
        a.addButton(withTitle: i18n.t("common.buttons.ok"))
        _ = await alert(a)
    }

    /// Hide Extension, as the researcher left it in the panel. AppKit sets it
    /// itself only for an `NSDocument` app.
    static func hide(_ url: URL, _ hidden: Bool) {
        var u = url
        var values = URLResourceValues()
        values.hasHiddenExtension = hidden
        try? u.setResourceValues(values)
    }

    // MARK: The page

    /// Ask the page to save and answer, at most `timeout`: a page that never
    /// answers (no notebook open, a call that failed) is a save that can't start.
    static func ask(_ bridge: BridgeHandler?, timeout: Duration = .seconds(10)) async -> Prepared? {
        guard let bridge else { return nil }
        return await withCheckedContinuation { continuation in
            let answer = Once(continuation)
            bridge.menuAction("prepareNotebookSave") { answer.resume(Prepared(answer: $0)) }
            Task { @MainActor in
                try? await Task.sleep(for: timeout)
                answer.resume(nil)
            }
        }
    }

    /// A continuation resumed once, whichever comes first.
    @MainActor
    private final class Once {
        private var continuation: CheckedContinuation<Prepared?, Never>?
        init(_ c: CheckedContinuation<Prepared?, Never>) { continuation = c }
        func resume(_ value: Prepared?) {
            continuation?.resume(returning: value)
            continuation = nil
        }
    }

    // MARK: The panel

    /// The type the panel saves for `format`.
    static func contentType(_ format: NotebookFormat) -> UTType {
        UTType(format.typeIdentifier) ?? UTType(filenameExtension: format.fileExtension) ?? .data
    }

    /// The system's save panel as a sheet on the window, its accessory the Format
    /// pop-up. Every other control is AppKit's: Save As, Tags, Where, the full
    /// browser with its sidebar and New Folder, Hide Extension, Cancel and Save.
    static func savePanel(_ request: Request, i18n: I18n, defaults: UserDefaults, host: NSWindow?) async -> Choice? {
        let panel = NSSavePanel()
        panel.canCreateDirectories = true
        panel.canSelectHiddenExtension = !request.folder
        let accessory = FormatAccessory(selected: request.format, i18n: i18n)
        panel.accessoryView = accessory.view
        func apply(_ format: NotebookFormat) {
            // A folder of the page and its clips has no type of its own; one file has its format's.
            panel.allowedContentTypes = request.folder ? [] : [contentType(format)]
        }
        accessory.onChange = { apply($0) }
        apply(request.format)
        // Where the last save of this kind went, once: changing Format never moves
        // the panel away from a folder the researcher has browsed to (review, 9 Dec).
        if let dir = defaults.string(forKey: lastFolderKey(request.folder ? nil : request.format)) {
            panel.directoryURL = URL(fileURLWithPath: dir, isDirectory: true)
        }
        panel.nameFieldStringValue = request.folder
            ? request.name : request.name + "." + request.format.fileExtension
        panel.adoptHostAppearance(host)
        let response: NSApplication.ModalResponse
        if let host {
            response = await withCheckedContinuation { done in
                panel.beginSheetModal(for: host) { done.resume(returning: $0) }
            }
        } else {
            response = await panel.begin()
        }
        guard response == .OK, let url = panel.url else { return nil }
        return Choice(url: url, format: accessory.selected, hideExtension: panel.isExtensionHidden)
    }

    /// An alert as a sheet on `host`, or on its own where there is none.
    static func present(_ alert: NSAlert, on host: NSWindow?) async -> NSApplication.ModalResponse {
        guard let host, host.isVisible else { return alert.runModal() }
        return await withCheckedContinuation { done in
            alert.beginSheetModal(for: host) { done.resume(returning: $0) }
        }
    }
}

// MARK: - The Format pop-up

/// "Format:" and its pop-up, the panel's options group, laid out as AppKit lays
/// out Preview's: a right-aligned label and the control beside it, sized by its
/// own content, so no language's words are cut.
@MainActor
final class FormatAccessory: NSObject {
    let view: NSView
    private let popUp: NSPopUpButton
    private(set) var selected: NotebookFormat
    var onChange: ((NotebookFormat) -> Void)?

    init(selected: NotebookFormat, i18n: I18n) {
        self.selected = selected
        let label = NSTextField(labelWithString: i18n.t("notebook.formatLabel"))
        label.alignment = .right
        popUp = NSPopUpButton(frame: .zero, pullsDown: false)
        for format in NotebookFormat.allCases {
            popUp.addItem(withTitle: i18n.t(format.nameKey))
            popUp.lastItem?.representedObject = format.rawValue
        }
        popUp.selectItem(at: NotebookFormat.allCases.firstIndex(of: selected) ?? 0)
        popUp.setAccessibilityTitleUIElement(label)
        let row = NSStackView(views: [label, popUp])
        row.orientation = .horizontal
        row.alignment = .firstBaseline
        row.spacing = 8
        row.edgeInsets = NSEdgeInsets(top: 12, left: 20, bottom: 12, right: 20)
        row.translatesAutoresizingMaskIntoConstraints = true
        row.setFrameSize(row.fittingSize)
        view = row
        super.init()
        popUp.target = self
        popUp.action = #selector(changed)
    }

    @objc private func changed() {
        guard let raw = popUp.selectedItem?.representedObject as? String,
              let format = NotebookFormat(rawValue: raw) else { return }
        selected = format
        onChange?(format)
    }

    /// For a test: choose `format` as the researcher would.
    func choose(_ format: NotebookFormat) {
        popUp.selectItem(at: NotebookFormat.allCases.firstIndex(of: format) ?? 0)
        changed()
    }

    /// For a test: the pop-up's titles, in order.
    var titles: [String] { popUp.itemTitles }
}
