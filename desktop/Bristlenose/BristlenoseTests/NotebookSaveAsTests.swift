import AppKit
import Foundation
import Testing
@testable import Bristlenose

/// Save Notebook As… (docs/design-notebook.md §12.3): the page saves first, the
/// system's panel asks where, and the file, or the folder of the page and its
/// clips, is on disk before it says anything. What a researcher would notice: a
/// file of an older draft; a panel that saves one file when their open clips
/// needed a folder; a file named "Untitled"; a save that says nothing when clips
/// are missing; a name from the server written outside the folder they chose.
@MainActor
@Suite("Save Notebook As")
struct NotebookSaveAsTests {

    /// A server that answers from memory and records what it was asked.
    final class FakeServer: NotebookSaveServer, @unchecked Sendable {
        /// Its own, so tests running side by side never meet the one-save-at-a-time guard.
        let port = Int.random(in: 20_000...60_000)
        var fileBytes = Data("the notebook".utf8)
        var statuses: [NotebookSaveAPI.ShareStatus] = [.init(status: "completed")]
        var listed: [String] = ["notebook.html"]
        var asked: [String] = []
        var failFile = false
        /// A file whose fetch fails part-way through a folder.
        var failName: String?

        func file(_ format: NotebookFormat, anonymise: Bool, locale: String) async throws -> Data {
            asked.append("file \(format.rawValue) anonymise=\(anonymise)")
            if failFile { throw NotebookSaveAPI.Failure(status: 500) }
            return fileBytes
        }
        func startShare(anonymise: Bool, locale: String) async throws -> NotebookSaveAPI.ShareStatus {
            asked.append("share anonymise=\(anonymise)")
            return NotebookSaveAPI.ShareStatus(status: "running", jobId: "job-1")
        }
        func shareStatus() async throws -> NotebookSaveAPI.ShareStatus {
            asked.append("status")
            return statuses.count > 1 ? statuses.removeFirst() : statuses[0]
        }
        func shareFiles(_ format: NotebookFormat, job: String?) async throws -> [String] {
            asked.append("files \(format.rawValue) job=\(job ?? "-")")
            return listed
        }
        func shareFile(_ format: NotebookFormat, name: String, job: String?, to dest: URL) async throws {
            asked.append("get \(name) job=\(job ?? "-")")
            if name == failName { throw NotebookSaveAPI.Failure(status: 409) }
            try Data("bytes of \(name)".utf8).write(to: dest)
        }
    }

    nonisolated private static func defaults() -> UserDefaults {
        let name = "NotebookSaveAsTests-\(UUID().uuidString)"
        let d = UserDefaults(suiteName: name)!
        d.removePersistentDomain(forName: name)
        return d
    }

    private static func scratch() throws -> URL {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("NotebookSaveAsTests-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    private static func model(
        _ server: FakeServer,
        prepared: NotebookSaveAs.Prepared?,
        defaults: UserDefaults = defaults(),
        anonymise: Bool = false,
        choose: @escaping (NotebookSaveAs.Request) -> NotebookSaveAs.Choice?
    ) -> (NotebookSaveAs, [NSAlert].Box, I18n) {
        let i18n = I18n()
        let m = NotebookSaveAs(api: server, i18n: i18n, projectName: "Checkout study",
                               anonymise: anonymise, bridge: nil, host: nil, defaults: defaults)
        m.prepare = { prepared }
        m.choose = { choose($0) }
        m.pollInterval = .zero
        let alerts = [NSAlert].Box()
        m.alert = { alerts.value.append($0); return .alertFirstButtonReturn }
        m.reveal = { _ in }
        return (m, alerts, i18n)
    }

    @Test("one file: the page saved first, then the panel, then the export route's bytes on disk")
    func oneFile() async throws {
        let dir = try Self.scratch()
        let server = FakeServer()
        var asked: NotebookSaveAs.Request?
        let target = dir.appendingPathComponent("Checkout findings.md")
        let (m, alerts, _) = Self.model(server, prepared: .init(saved: true, title: "Checkout findings", clips: 0),
                                        anonymise: true) { r in
            asked = r
            return .init(url: target, format: .md, hideExtension: false)
        }
        #expect(await m.run() == .saved(target))
        #expect(asked == .init(name: "Checkout findings", format: .html, folder: false))
        #expect(try Data(contentsOf: target) == server.fileBytes)
        #expect(server.asked == ["file md anonymise=true"])
        #expect(alerts.value.isEmpty) // a save that worked says nothing
    }

    @Test("open clips: a folder named as typed, holding the page and its clips, and nothing else")
    func folderOfClips() async throws {
        let dir = try Self.scratch()
        let target = dir.appendingPathComponent("Checkout findings")
        // A folder of that name is already there (the panel asked about Replace).
        try FileManager.default.createDirectory(at: target, withIntermediateDirectories: true)
        try Data("stale".utf8).write(to: target.appendingPathComponent("old.txt"))
        let server = FakeServer()
        server.statuses = [.init(status: "running"), .init(status: "incomplete", missing: [2])]
        server.listed = ["clips/01 p3 12-34.mp4", "notebook.html", "../outside.txt", "/etc/x"]
        var asked: NotebookSaveAs.Request?
        let (m, alerts, i18n) = Self.model(server, prepared: .init(saved: true, title: "Checkout findings", clips: 2)) { r in
            asked = r
            return .init(url: target, format: .html, hideExtension: false)
        }
        #expect(await m.run() == .savedWithout(target, clips: 1))
        #expect(asked?.folder == true)
        let fm = FileManager.default
        #expect(fm.fileExists(atPath: target.appendingPathComponent("notebook.html").path))
        #expect(fm.fileExists(atPath: target.appendingPathComponent("clips/01 p3 12-34.mp4").path))
        #expect(!fm.fileExists(atPath: target.appendingPathComponent("old.txt").path))
        #expect(!fm.fileExists(atPath: dir.appendingPathComponent("outside.txt").path))
        #expect(!server.asked.contains { $0.hasPrefix("get ../") || $0.hasPrefix("get /etc") })
        #expect(server.asked.first == "share anonymise=false")
        // Every file of the export the Mac started, and of no other.
        #expect(server.asked.filter { $0.hasPrefix("get ") || $0.hasPrefix("files ") }.allSatisfy { $0.hasSuffix("job=job-1") })
        // Some clips couldn't be made: said once, plainly, with the way to the folder.
        let note = try #require(alerts.value.first)
        #expect(note.alertStyle == .informational)
        #expect(note.messageText == i18n.plural("notebook.dialog.clipsMissing", count: 1))
        #expect(note.buttons.map(\.title) == [i18n.t("common.buttons.ok"), i18n.t("common.export.clips.revealMac")])
    }

    @Test("a file that fails part-way: the folder already there is untouched, and no half folder is left")
    func failsPartWay() async throws {
        let dir = try Self.scratch()
        let target = dir.appendingPathComponent("Checkout findings")
        try FileManager.default.createDirectory(at: target, withIntermediateDirectories: true)
        try Data("the earlier export".utf8).write(to: target.appendingPathComponent("old.txt"))
        let server = FakeServer()
        server.listed = ["clips/01 p3 12-34.mp4", "notebook.html"]
        server.failName = "notebook.html"
        let (m, alerts, i18n) = Self.model(server, prepared: .init(saved: true, title: "T", clips: 1)) { _ in
            .init(url: target, format: .html, hideExtension: false)
        }
        #expect(await m.run() == .failed)
        let fm = FileManager.default
        #expect(fm.fileExists(atPath: target.appendingPathComponent("old.txt").path))
        #expect(!fm.fileExists(atPath: target.appendingPathComponent("clips").path))
        #expect(alerts.value.map(\.messageText) == [i18n.t("notebook.dialog.saveFailed")])
    }

    @Test("a Word or Markdown save with clips goes ahead when only the web page couldn't be built")
    func pageMissingOnlyMattersForTheWebPage() async throws {
        let dir = try Self.scratch()
        let server = FakeServer()
        server.statuses = [.init(status: "incomplete", pageMissing: true)]
        server.listed = ["clips/01 p3 12-34.mp4", "notebook.md"]
        // Named before the folder exists: afterwards Foundation would spell it as a directory.
        let target = dir.appendingPathComponent("T")
        let (m, _, _) = Self.model(server, prepared: .init(saved: true, title: "T", clips: 1)) { _ in
            .init(url: target, format: .md, hideExtension: false)
        }
        let outcome = await m.run()
        #expect(outcome == .saved(target), "\(outcome)")
        #expect(FileManager.default.fileExists(atPath: target.appendingPathComponent("notebook.md").path))
    }

    @Test("writing not all on the server: says so, and asks nothing more")
    func unsaved() async throws {
        let server = FakeServer()
        var chosen = false
        let (m, alerts, i18n) = Self.model(server, prepared: .init(saved: false, title: "T", clips: 0)) { _ in
            chosen = true
            return nil
        }
        #expect(await m.run() == .unsaved)
        #expect(!chosen && server.asked.isEmpty)
        #expect(alerts.value.map(\.messageText) == [i18n.t("notebook.unsavedChanges")])
    }

    @Test("no answer from the page, or a failed count: the save failed, and nothing is asked")
    func noAnswer() async throws {
        for prepared in [nil, NotebookSaveAs.Prepared(saved: true, title: "", clips: 0, failed: true)] {
            let server = FakeServer()
            let (m, alerts, i18n) = Self.model(server, prepared: prepared) { _ in nil }
            #expect(await m.run() == .failed)
            #expect(alerts.value.map(\.messageText) == [i18n.t("notebook.dialog.saveFailed")])
            #expect(server.asked.isEmpty)
        }
    }

    @Test("Cancel in the panel: nothing fetched, nothing said")
    func cancelled() async throws {
        let server = FakeServer()
        let (m, alerts, _) = Self.model(server, prepared: .init(saved: true, title: "T", clips: 3)) { _ in nil }
        #expect(await m.run() == .cancelled)
        #expect(server.asked.isEmpty && alerts.value.isEmpty)
    }

    @Test("a server that fails: the save failed, said once")
    func serverFails() async throws {
        let dir = try Self.scratch()
        let server = FakeServer()
        server.failFile = true
        let (m, alerts, i18n) = Self.model(server, prepared: .init(saved: true, title: "T", clips: 0)) { _ in
            .init(url: dir.appendingPathComponent("T.docx"), format: .docx, hideExtension: false)
        }
        #expect(await m.run() == .failed)
        #expect(alerts.value.map(\.messageText) == [i18n.t("notebook.dialog.saveFailed")])
    }

    @Test("remembers the format chosen, and offers it next time")
    func remembersFormat() async throws {
        let dir = try Self.scratch()
        let d = Self.defaults()
        let (first, _, _) = Self.model(FakeServer(), prepared: .init(saved: true, title: "T", clips: 0), defaults: d) { _ in
            .init(url: dir.appendingPathComponent("T.docx"), format: .docx, hideExtension: false)
        }
        _ = await first.run()
        var offered: NotebookFormat?
        let (second, _, _) = Self.model(FakeServer(), prepared: .init(saved: true, title: "T", clips: 0), defaults: d) { r in
            offered = r.format
            return nil
        }
        _ = await second.run()
        #expect(offered == .docx)
        #expect(d.string(forKey: NotebookSaveAs.lastFolderKey(.docx)) == dir.path)
    }

    @Test("the name: the notebook's title, else the project's, never empty, never a path")
    func names() {
        #expect(NotebookSaveAs.suggestedName(title: "Basket: v2/final", projectName: "P") == "Basket- v2-final")
        #expect(NotebookSaveAs.suggestedName(title: "  ", projectName: "Checkout study") == "Checkout study")
        #expect(NotebookSaveAs.suggestedName(title: "", projectName: "") == "Bristlenose")
    }

    @Test("reads the page's answer, and nothing from a page that answered something else")
    func answer() {
        let a = NotebookSaveAs.Prepared(answer: ["saved": true, "title": "T", "clips": NSNumber(value: 2)])
        #expect(a == .init(saved: true, title: "T", clips: 2))
        #expect(NotebookSaveAs.Prepared(answer: ["failed": true, "saved": true])?.failed == true)
        #expect(NotebookSaveAs.Prepared(answer: nil) == nil)
        #expect(NotebookSaveAs.Prepared(answer: true) == nil)
    }

    @Test("the routes it asks: the export route with names and language, the share files by format")
    func routes() throws {
        let api = NotebookSaveAPI(port: 8150, token: "t0k")
        let u = try #require(api.url("export.html", [URLQueryItem(name: "locale", value: "de")]))
        #expect(u.host == "127.0.0.1" && u.port == 8150)
        #expect(u.path == "/api/projects/1/notebook/export.html" && u.query == "locale=de")
        #expect(api.url("share/files")?.path == "/api/projects/1/notebook/share/files")
    }

    @Test("the Format pop-up: the shared list's names, in order, and a choice is reported")
    func formatPopUp() {
        let i18n = I18n()
        let accessory = FormatAccessory(selected: .md, i18n: i18n)
        #expect(accessory.titles == NotebookFormat.allCases.map { i18n.t($0.nameKey) })
        #expect(accessory.selected == .md)
        var heard: NotebookFormat?
        accessory.onChange = { heard = $0 }
        accessory.choose(.docx)
        #expect(heard == .docx && accessory.selected == .docx)
        #expect(accessory.view.frame.width > 0 && accessory.view.frame.height > 0)
    }
}

extension Array {
    /// A reference to an array, for a closure to append to.
    final class Box { var value: [Element] = [] }
}
