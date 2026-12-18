import Foundation
import SQLite3
import Testing
@testable import Bristlenose

/// "Work on a copy of this project?" and what follows each answer, walked cell by cell
/// against `docs/mockups/beta-copy-flow-logic.html`: the screens are scripted, the copy
/// is real, in a temporary folder.
@MainActor
@Suite("Work on a Copy flow")
struct UpgradeCopyFlowTests {

    // MARK: - Scripted screens

    final class Screens: UpgradeCopyScreens {
        var answers: [UpgradeQuestionAnswer]
        var permissions: [URL?] = []
        var rooms: [NoRoomAnswer] = []
        var locations: [URL?] = []
        var retries: [Bool] = []
        var shown: [String] = []

        init(_ answers: [UpgradeQuestionAnswer]) { self.answers = answers }

        func ask(message: String) async -> UpgradeQuestionAnswer {
            shown.append("ask"); return answers.removeFirst()
        }
        func askPermission(for folder: URL) async -> URL? {
            shown.append("permission:\(folder.lastPathComponent)"); return permissions.removeFirst()
        }
        func noRoom(needed: Int64, available: Int64) async -> NoRoomAnswer {
            shown.append("noRoom"); return rooms.removeFirst()
        }
        var refusing: URL?
        func chooseLocation(message: String, name: String, near folder: URL,
                            refusingInside original: URL) async -> URL? {
            refusing = original
            shown.append("save:\(name):\(message)"); return locations.removeFirst()
        }
        func couldNotCopy(name: String, cause: String) async -> Bool {
            shown.append("failed:\(cause)"); return retries.removeFirst()
        }
    }

    // MARK: - A host on a temporary folder

    class Host: UpgradeCopyHost {
        var probes: [String: [WriteProbe]] = [:]
        var room: (URL) -> Int64? = { _ in nil }
        var copyFails: [ProjectCopy.Failure] = []
        var events: [String] = []
        var rows: [UUID] = []
        var journal: ProjectCopyJournal?
        var isCopying = false
        var journalFails = false

        func questionMessage(for original: Project) -> String { "question" }
        var noRoomMessage: String { "no room" }
        var noRoomOnDiskMessage: String { "no room on disk" }
        func cannotWriteMessage(_ s: String) -> String { s + " + choose" }
        func causeSentence(_ f: ProjectCopy.Failure) -> String {
            switch f {
            case .recordingNotOnThisMac: return "not on this Mac"
            case .beingAnalysed: return "being analysed"
            case .system(let s): return s
            case .noRoom, .cancelled: return ""
            }
        }
        var alreadyCopyingSentence: String { "already copying" }

        func freeFolderName(for name: String, in parent: URL) -> String {
            ProjectCopy.copyName(of: name, one: "{{name}} copy", numbered: "{{name}} copy {{n}}") {
                FileManager.default.fileExists(atPath: parent.appendingPathComponent($0).path)
            }
        }
        func probeWrite(in folder: URL) -> WriteProbe {
            var queue = probes[folder.lastPathComponent] ?? []
            guard !queue.isEmpty else { return .ok }
            let next = queue.removeFirst()
            probes[folder.lastPathComponent] = queue
            return next
        }
        func keepGrant(for folder: URL) { events.append("grant:\(folder.lastPathComponent)") }
        func isBeingAnalysed(_ source: URL) -> Bool { false }
        func plan(source: URL) async throws -> [ProjectCopy.Entry] { try ProjectCopy.plan(source: source) }
        func checkRoom(_ e: [ProjectCopy.Entry], source: URL, destinationParent: URL) throws {
            try ProjectCopy.checkRoom(e, source: source, destinationParent: destinationParent, available: room)
        }
        func addCopyRow(of original: Project, id: UUID, stagingPath: String) -> Project {
            #expect(journal?.rowID == id, "the journal names the row before the row exists")
            let row = Project(id: id, name: original.name + " copy", path: stagingPath)
            rows.append(row.id)
            events.append("row")
            return row
        }
        func removeCopyRow(_ id: UUID) { rows.removeAll { $0 == id }; events.append("row removed") }
        func runCopy(_ entries: [ProjectCopy.Entry], from source: URL, into staging: URL,
                     row: Project) async throws {
            #expect(journal?.staging == staging.path, "the journal names the staging folder first")
            if !copyFails.isEmpty { throw copyFails.removeFirst() }
            try ProjectCopy.copy(entries, from: source, into: staging)
        }
        func writeJournal(_ j: ProjectCopyJournal) throws {
            if journalFails { throw CocoaError(.fileWriteNoPermission) }
            #expect(!FileManager.default.fileExists(atPath: j.staging), "the journal comes before the folder")
            journal = j
        }
        func clearJournal() { journal = nil }
        func copyIsReady(_ row: Project, at destination: URL) { events.append("open:\(destination.lastPathComponent)") }
        func updateOriginal(_ original: Project) { events.append("update") }
    }

    private func scratch() throws -> URL {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("bn-flow-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    private func original(in root: URL) throws -> Project {
        let p = root.appendingPathComponent("Interviews", isDirectory: true)
        try FileManager.default.createDirectory(
            at: p.appendingPathComponent("bristlenose-output/.bristlenose"), withIntermediateDirectories: true)
        try Data("video".utf8).write(to: p.appendingPathComponent("p1.mp4"))
        try """
        {"schema": 1, "study_id": "22222222-2222-2222-2222-222222222222", "minted_at": "2026-12-01T00:00:00+00:00", "minted_by": "serve", "copied_from": null}
        """.write(to: StudyMarker.url(forFolder: p), atomically: true, encoding: .utf8)
        // The database is what a clone cannot save, so it is what "no room" is about.
        var db: OpaquePointer?
        sqlite3_open(p.appendingPathComponent(ProjectCopy.databaseRelative).path, &db)
        sqlite3_exec(db, "create table quotes(t text); insert into quotes values('kept');", nil, nil, nil)
        sqlite3_close(db)
        return Project(id: UUID(), name: "Interviews", path: p.path)
    }

    private func listing(_ dir: URL) -> [String] {
        ((try? FileManager.default.contentsOfDirectory(atPath: dir.path)) ?? []).sorted()
    }

    // MARK: - ASK

    @Test func cancelChangesNothing() async throws {
        let root = try scratch()
        let host = Host()
        let outcome = await UpgradeCopyFlow(screens: Screens([.cancel]), host: host)
            .run(original: try original(in: root))
        #expect(outcome == .closed)
        #expect(host.events.isEmpty)
        #expect(listing(root) == ["Interviews"])
    }

    @Test func updateOpensTheOriginalWithTheAnswer() async throws {
        let host = Host()
        let outcome = await UpgradeCopyFlow(screens: Screens([.update]), host: host)
            .run(original: try original(in: try scratch()))
        #expect(outcome == .updated)
        #expect(host.events == ["update"])
    }

    // MARK: - SPACE → COPY → OPEN

    @Test func aCopyGoesBesideTheOriginalAndOpens() async throws {
        let root = try scratch()
        let host = Host()
        let outcome = await UpgradeCopyFlow(screens: Screens([.copy]), host: host)
            .run(original: try original(in: root))
        let dest = root.appendingPathComponent("Interviews copy")
        guard case .copied(_, let destination) = outcome else {
            Issue.record("expected a copy, got \(outcome)"); return
        }
        #expect(destination.lastPathComponent == "Interviews copy")
        #expect(listing(root) == ["Interviews", "Interviews copy"], "no staging folder left")
        #expect(FileManager.default.fileExists(atPath: dest.appendingPathComponent("p1.mp4").path))
        #expect(StudyMarker.read(folder: dest) != "22222222-2222-2222-2222-222222222222")
        #expect(StudyMarker.read(folder: root.appendingPathComponent("Interviews"))
                == "22222222-2222-2222-2222-222222222222")
        #expect(host.events == ["row", "open:Interviews copy"])
        #expect(host.journal == nil)
    }

    /// The owner's walk, 18 Dec 2026: the copy asked "Work on a copy of this project?"
    /// again, because the start that opened it had lost the app's answer. The answer now
    /// travels in the copy, naming its output folder where it ends up, never the staging
    /// folder it was made in; the original gets none.
    @Test func theCopyCarriesTheAnswerNamingWhereItEndsUp() async throws {
        let root = try scratch()
        let host = Host()
        _ = await UpgradeCopyFlow(screens: Screens([.copy]), host: host)
            .run(original: try original(in: root))
        let output = ProjectCopy.outputFolder
        let mark = root.appendingPathComponent("Interviews copy/\(output)/\(ProjectCopy.upgradeCopyMarker)")
        let written = try String(contentsOf: mark, encoding: .utf8)
            .trimmingCharacters(in: .whitespacesAndNewlines)
        #expect(written == root.appendingPathComponent("Interviews copy/\(output)").path)
        #expect(!FileManager.default.fileExists(atPath: root.appendingPathComponent(
            "Interviews/\(output)/\(ProjectCopy.upgradeCopyMarker)").path))
    }

    @Test func aCopyInAPlaceChosenCarriesTheAnswerForThatPlace() async throws {
        let root = try scratch()
        let other = try scratch()
        let host = Host()
        host.room = { $0.path == root.path ? 0 : nil }
        let screens = Screens([.copy])
        screens.rooms = [.elsewhere]
        screens.locations = [other.appendingPathComponent("Elsewhere")]
        _ = await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root))
        let output = other.appendingPathComponent("Elsewhere/\(ProjectCopy.outputFolder)")
        let written = try String(
            contentsOf: output.appendingPathComponent(ProjectCopy.upgradeCopyMarker), encoding: .utf8)
        #expect(written.trimmingCharacters(in: .whitespacesAndNewlines) == output.path)
    }

    /// Codex's review, 18 Dec 2026: an output folder that is a link (kept on another disk,
    /// say) was copied as the link, so the copy shared the original's database, the mark
    /// landed in the original, and updating "the copy" updated the original.
    @Test func anOutputFolderThatIsALinkIsCopiedNotLinked() async throws {
        let root = try scratch()
        let fm = FileManager.default
        let original = try original(in: root)
        let output = URL(fileURLWithPath: original.path).appendingPathComponent(ProjectCopy.outputFolder)
        let elsewhere = root.appendingPathComponent("output kept elsewhere", isDirectory: true)
        try fm.moveItem(at: output, to: elsewhere)
        try fm.createSymbolicLink(at: output, withDestinationURL: elsewhere)

        let outcome = await UpgradeCopyFlow(screens: Screens([.copy]), host: Host()).run(original: original)
        guard case .copied(_, let destination) = outcome else {
            Issue.record("expected a copy, got \(outcome)"); return
        }
        let copied = destination.appendingPathComponent(ProjectCopy.outputFolder)
        #expect((try copied.resourceValues(forKeys: [.isSymbolicLinkKey])).isSymbolicLink != true,
                "the copy's output folder is its own")
        let copiedDB = destination.appendingPathComponent(ProjectCopy.databaseRelative)
        #expect(fm.fileExists(atPath: copiedDB.path))
        #expect(ScanSelection.realPath(copiedDB.path)
                != ScanSelection.realPath(elsewhere.appendingPathComponent(".bristlenose/bristlenose.db").path))
        #expect(!fm.fileExists(atPath: elsewhere.appendingPathComponent(ProjectCopy.upgradeCopyMarker).path),
                "no answer lands in the original")
        #expect(fm.fileExists(atPath: copied.appendingPathComponent(ProjectCopy.upgradeCopyMarker).path))
    }

    @Test func aStudyNeverAnalysedGetsNoMark() throws {
        let root = try scratch()
        let bare = root.appendingPathComponent("Bare", isDirectory: true)
        try FileManager.default.createDirectory(at: bare, withIntermediateDirectories: true)
        #expect(ProjectCopy.markAnsweredForUpgrade(copyAt: bare, finalPlace: bare) == nil)
        #expect(listing(bare).isEmpty)
    }

    // MARK: - PERM

    @Test func noGrantAsksOnceThenCopies() async throws {
        let root = try scratch()
        let host = Host()
        host.probes[root.lastPathComponent] = [.noPermission("no permission")]
        let screens = Screens([.copy])
        screens.permissions = [root]
        let outcome = await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root))
        #expect(screens.shown == ["ask", "permission:\(root.lastPathComponent)"])
        #expect(host.events.first == "grant:\(root.lastPathComponent)")
        if case .copied = outcome {} else { Issue.record("expected a copy, got \(outcome)") }
    }

    @Test func cancellingThePermissionGoesBackToTheQuestion() async throws {
        let root = try scratch()
        let host = Host()
        host.probes[root.lastPathComponent] = [.noPermission("no permission")]
        let screens = Screens([.copy, .cancel])
        screens.permissions = [nil]
        let outcome = await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root))
        #expect(outcome == .closed)
        #expect(screens.shown == ["ask", "permission:\(root.lastPathComponent)", "ask"])
        #expect(listing(root) == ["Interviews"])
    }

    // MARK: - ROOM and WHERE

    @Test func noRoomThenCancellingThePanelReturnsToTheChoice() async throws {
        let root = try scratch()
        let host = Host()
        host.room = { _ in 0 }
        let screens = Screens([.copy])
        screens.rooms = [.elsewhere, .cancel]
        screens.locations = [nil]
        let outcome = await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root))
        #expect(outcome == .closed)
        #expect(screens.shown == ["ask", "noRoom", "save:Interviews copy:no room", "noRoom"])
        #expect(listing(root) == ["Interviews"], "nothing was written")
    }

    /// The save panel grants the one place chosen, not the folder around it (App Sandbox),
    /// so the copy is made in that place and nothing is written beside it.
    @Test func noRoomThenAnotherLocationCopiesIntoThePlaceChosen() async throws {
        let root = try scratch()
        let other = try scratch()
        let host = Host()
        host.room = { $0.path == root.path ? 0 : nil }
        let screens = Screens([.copy])
        screens.rooms = [.elsewhere]
        screens.locations = [other.appendingPathComponent("Elsewhere")]
        let outcome = await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root))
        let dest = other.appendingPathComponent("Elsewhere")
        #expect(outcome == .copied(row: host.rows[0], destination: dest))
        #expect(listing(other) == ["Elsewhere"], "nothing beside the place chosen")
        #expect(listing(root) == ["Interviews"])
        #expect(listing(dest).contains("p1.mp4"))
        #expect(!listing(dest).contains(ProjectCopy.unfinishedMarker))
        #expect(StudyMarker.read(folder: dest) != "22222222-2222-2222-2222-222222222222")
    }

    /// A place chosen in the panel with no room either: the panel comes back saying so about
    /// that disk, not about the original's (owner, 15 Dec 2026).
    @Test func noRoomOnTheChosenDiskSaysSo() async throws {
        let root = try scratch()
        let other = try scratch()
        let host = Host()
        host.room = { _ in 0 }
        let screens = Screens([.copy])
        screens.rooms = [.elsewhere, .elsewhere, .cancel]
        screens.locations = [other.appendingPathComponent("Elsewhere"), nil]
        #expect(await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root)) == .closed)
        #expect(screens.shown == ["ask", "noRoom", "save:Interviews copy:no room", "noRoom",
                                  "save:Elsewhere:no room on disk", "noRoom"])
        #expect(listing(other).isEmpty, "nothing was written")
    }

    @Test func aChosenNameThatExistsIsNeverReplaced() async throws {
        let root = try scratch()
        let other = try scratch()
        let theirs = other.appendingPathComponent("Elsewhere")
        try FileManager.default.createDirectory(at: theirs, withIntermediateDirectories: false)
        try Data("theirs".utf8).write(to: theirs.appendingPathComponent("notes.txt"))
        let host = Host()
        host.room = { $0.path == root.path ? 0 : nil }
        let screens = Screens([.copy])
        screens.rooms = [.elsewhere, .cancel]
        screens.locations = [theirs, nil]
        #expect(await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root)) == .closed)
        #expect(listing(theirs) == ["notes.txt"])
        #expect(screens.shown.filter { $0.hasPrefix("save:") }.count == 2, "the save panel again")
        #expect(screens.shown.last == "noRoom", "Cancel there goes back to the choice it came from")
        #expect(host.journal == nil)
    }

    @Test func aSecondCopyWaitsWithoutTouchingTheFirst() async throws {
        let root = try scratch()
        let host = Host()
        host.isCopying = true
        let first = ProjectCopyJournal(staging: "/elsewhere/.A copy.bristlenose-copy", rowID: UUID())
        host.journal = first
        let screens = Screens([.copy])
        screens.retries = [false]
        #expect(await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root)) == .closed)
        #expect(screens.shown.last == "failed:already copying")
        #expect(host.journal == first)
        #expect(host.rows.isEmpty)
        #expect(listing(root) == ["Interviews"])
    }

    @Test func aJournalThatCannotBeWrittenStopsBeforeTheDisk() async throws {
        let root = try scratch()
        let host = Host()
        host.journalFails = true
        let screens = Screens([.copy])
        screens.retries = [false]
        #expect(await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root)) == .closed)
        #expect(host.rows.isEmpty)
        #expect(listing(root) == ["Interviews"])
    }

    /// Walk, 14 Dec 2026: the disk filled partway, and "Couldn't copy" with Try Again sent
    /// the copy back to the same full disk, in a loop. Running out is the no-room case.
    @Test func runningOutOfSpaceWhileCopyingOffersAnotherPlaceNotARetry() async throws {
        let root = try scratch()
        let host = Host()
        host.copyFails = [.noRoom(needed: 318, available: 121)]
        let screens = Screens([.copy])
        screens.rooms = [.cancel]
        #expect(await UpgradeCopyFlow(screens: screens, host: host)
            .run(original: try original(in: root)) == .closed)
        #expect(screens.shown == ["ask", "noRoom"])
        #expect(host.rows.isEmpty && host.journal == nil)
        #expect(try FileManager.default.contentsOfDirectory(atPath: root.path) == ["Interviews"])
    }

    @Test func aPlaceInsideTheOriginalBringsThePanelBack() async throws {
        let root = try scratch()
        let host = Host()
        let source = try original(in: root)
        let screens = Screens([.copy])
        host.room = { _ in 0 }
        screens.rooms = [.elsewhere]
        let inside = URL(fileURLWithPath: source.path).appendingPathComponent("Interviews copy")
        screens.locations = [inside, nil]
        screens.rooms.append(.cancel)
        #expect(await UpgradeCopyFlow(screens: screens, host: host).run(original: source) == .closed)
        #expect(screens.shown == ["ask", "noRoom", "save:Interviews copy:no room",
                                  "save:Interviews copy:no room", "noRoom"])
        #expect(screens.refusing?.standardizedFileURL.path == URL(fileURLWithPath: source.path).standardizedFileURL.path,
                "the panel is told what to refuse")
        #expect(!FileManager.default.fileExists(atPath: inside.path))
        #expect(host.rows.isEmpty && host.journal == nil)
    }

    @Test func noRoomThenUpdateUpdatesTheOriginal() async throws {
        let host = Host()
        host.room = { _ in 0 }
        let screens = Screens([.copy])
        screens.rooms = [.update]
        #expect(await UpgradeCopyFlow(screens: screens, host: host)
            .run(original: try original(in: try scratch())) == .updated)
        #expect(host.events == ["update"])
    }

    @Test func aFolderThatCannotBeWrittenOffersTheSavePanelWithTheSystemsSentence() async throws {
        let root = try scratch()
        let host = Host()
        host.probes[root.lastPathComponent] = [.refused("The volume is read only.")]
        let screens = Screens([.copy, .cancel])
        screens.locations = [nil]
        _ = await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root))
        #expect(screens.shown == ["ask", "save:Interviews copy:The volume is read only. + choose", "ask"])
    }

    @Test func aChosenPlaceThatCannotBeWrittenIsCouldNotCopy() async throws {
        let root = try scratch()
        let other = try scratch()
        try FileManager.default.setAttributes([.posixPermissions: 0o555], ofItemAtPath: other.path)
        defer { try? FileManager.default.setAttributes([.posixPermissions: 0o755], ofItemAtPath: other.path) }
        let host = Host()
        host.room = { $0.path == root.path ? 0 : nil }
        let screens = Screens([.copy])
        screens.rooms = [.elsewhere]
        screens.locations = [other.appendingPathComponent("Elsewhere")]
        screens.retries = [false]
        #expect(await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root)) == .closed)
        #expect(screens.shown.last?.hasPrefix("failed:") == true)
        #expect(host.journal == nil)
        #expect(listing(other).isEmpty)
    }

    // MARK: - FAIL and CXL

    @Test func aFailedCopyLeavesNothingAndTryAgainCopies() async throws {
        let root = try scratch()
        let host = Host()
        host.copyFails = [.recordingNotOnThisMac]
        let screens = Screens([.copy])
        screens.retries = [true]
        let outcome = await UpgradeCopyFlow(screens: screens, host: host).run(original: try original(in: root))
        #expect(screens.shown == ["ask", "failed:not on this Mac"])
        #expect(host.events == ["row", "row removed", "row", "open:Interviews copy"])
        if case .copied = outcome {} else { Issue.record("expected a copy, got \(outcome)") }
        #expect(listing(root) == ["Interviews", "Interviews copy"])
    }

    @Test func aCancelledCopyLeavesTheSidebarAndDiskAsBefore() async throws {
        let root = try scratch()
        let host = Host()
        host.copyFails = [.cancelled]
        let outcome = await UpgradeCopyFlow(screens: Screens([.copy]), host: host)
            .run(original: try original(in: root))
        #expect(outcome == .closed)
        #expect(host.rows.isEmpty)
        #expect(host.journal == nil)
        #expect(listing(root) == ["Interviews"])
    }

    @Test func nothingStartsOnAFolderWhileItIsBeingCopied() async throws {
        let root = try scratch()
        final class Watching: Host {
            var seen: [Bool] = []
            override func runCopy(_ entries: [ProjectCopy.Entry], from source: URL, into staging: URL,
                                  row: Project) async throws {
                seen.append(ProjectCopy.isBeingMade(staging.path))
                seen.append(ProjectCopy.isBeingMade(staging.deletingLastPathComponent()
                    .appendingPathComponent("Interviews copy").path))
                try await super.runCopy(entries, from: source, into: staging, row: row)
            }
        }
        let host = Watching()
        _ = await UpgradeCopyFlow(screens: Screens([.copy]), host: host).run(original: try original(in: root))
        #expect(host.seen == [true, true])
        #expect(!ProjectCopy.isBeingMade(root.appendingPathComponent("Interviews copy").path),
                "released once the copy is in place")
    }

    // MARK: - Words

    @Test func theQuestionNamesTheBuild() {
        let i18n = I18n()
        let beta = UpgradeCopyText.question(name: "Interviews", i18n: i18n, channel: .developerID,
                                            version: "0.52.3", build: "abc1234")
        #expect(beta == "This 0.52 beta will update “Interviews”, and earlier versions of Bristlenose won’t open it after that. A copy leaves the original as it is.")
        let dev = UpgradeCopyText.question(name: "Interviews", i18n: i18n, channel: .debug,
                                           version: "0.52.3", build: "abc1234")
        #expect(dev.hasPrefix("This development build (0.52.3, build abc1234) will update “Interviews”"))
    }
}

/// Cancel at the question puts the window back where it was (owner, 14 Dec 2026).
@Suite("Cancel goes back where you were")
struct UpgradeCancelReturnTests {
    let reading = UUID(), asked = UUID(), gone = UUID(), folder = UUID(), other = UUID()

    private func back(_ before: Set<SidebarSelection>, projects: Set<UUID>,
                      folders: Set<UUID> = [], needsUpdating: Set<UUID> = [])
        -> Set<SidebarSelection> {
        UpgradeCancelReturn.selection(before: before, asked: asked, projects: projects,
                                      folders: folders, needsUpdating: needsUpdating)
    }

    @Test func backToWhatWasSelectedBefore() {
        #expect(back([.project(reading)], projects: [reading, asked]) == [.project(reading)])
    }

    /// Never the study that asked, which would only ask again: a window restored at launch on
    /// the old study has nothing before it, and lands on no selection.
    @Test func neverTheStudyThatAsked() {
        #expect(back([.project(asked)], projects: [asked]).isEmpty)
    }

    @Test func notWhatHasLeftTheSidebar() {
        #expect(back([.project(reading), .project(gone), .folder(folder)],
                     projects: [reading, asked], folders: [folder])
                == [.project(reading), .folder(folder)])
        #expect(back([.folder(UUID())], projects: [asked], folders: [folder]).isEmpty)
    }

    /// Two old studies, one selected after the other before the first had asked: going back
    /// to the first would ask at once, and Cancel there would come back here (review, 14 Dec).
    @Test func notAnotherStudyWaitingToBeUpdated() {
        #expect(back([.project(other)], projects: [other, asked],
                     needsUpdating: [other, asked]).isEmpty)
    }

    /// After a long copy fails or is cancelled, the window moves only if the researcher is
    /// still with the study: not if they chose another row while it ran.
    @Test func onlyWhileStillWithTheStudy() {
        let copyRow = UUID()
        let projects: Set<UUID> = [asked, reading]
        #expect(UpgradeCancelReturn.stillWith(asked: asked, selection: [.project(asked)],
                                              projects: projects))
        #expect(UpgradeCancelReturn.stillWith(asked: asked, selection: [.project(copyRow)],
                                              projects: projects), "the copy's row has gone")
        #expect(UpgradeCancelReturn.stillWith(asked: asked, selection: [], projects: projects))
        #expect(!UpgradeCancelReturn.stillWith(asked: asked, selection: [.project(reading)],
                                               projects: projects))
        #expect(!UpgradeCancelReturn.stillWith(asked: asked, selection: [.folder(folder)],
                                               projects: projects))
    }

    /// The question's handler may run before or after the selection's own in one update:
    /// both orders give the selection before the study that asked.
    @Test func theSelectionBeforeWhicheverHandlerRunsFirst() {
        let recorded = UpgradeCancelReturn.Change(from: [.project(reading)], to: [.project(asked)])
        #expect(recorded.before(current: [.project(asked)]) == [.project(reading)])
        let notYet = UpgradeCancelReturn.Change(from: [], to: [.project(reading)])
        #expect(notYet.before(current: [.project(asked)]) == [.project(reading)])
        #expect(UpgradeCancelReturn.Change().before(current: [.project(asked)]).isEmpty,
                "restored at launch: nothing before")
    }
}

/// The save panel refuses a place inside the original with the owner's reason (15 Dec 2026),
/// and lets everything else through, including a sibling whose name starts the same.
@MainActor
@Suite("A copy never goes inside the original")
struct InsideOriginalRefusalTests {
    let original = URL(fileURLWithPath: "/Users/r/Studies/Interviews")

    @Test func insideIsRefusedWithTheReason() {
        let refusal = InsideOriginalRefusal(original: original, reason: "the reason")
        for place in ["/Users/r/Studies/Interviews", "/Users/r/Studies/Interviews/Interviews copy",
                      "/Users/r/Studies/Interviews/bristlenose-output/x"] {
            do {
                try refusal.panel(NSObject(), validate: URL(fileURLWithPath: place))
                Issue.record("\(place) should be refused")
            } catch {
                #expect(error.localizedDescription == "the reason")
            }
        }
    }

    /// The original held through a symlink, the panel answering with the real path.
    @Test func insideThroughASymlinkIsRefused() throws {
        let fm = FileManager.default
        let root = fm.temporaryDirectory.appendingPathComponent("inside-link-\(UUID().uuidString)")
        let real = root.appendingPathComponent("CloudStorage/Studies/Interviews")
        try fm.createDirectory(at: real, withIntermediateDirectories: true)
        defer { try? fm.removeItem(at: root) }
        let link = root.appendingPathComponent("Dropbox")
        try fm.createSymbolicLink(at: link, withDestinationURL: root.appendingPathComponent("CloudStorage"))
        let viaLink = link.appendingPathComponent("Studies/Interviews")
        let realCopy = URL(fileURLWithPath: ScanSelection.realPath(real.path)).appendingPathComponent("Interviews copy")
        #expect(CopyPlace.isInside(realCopy, original: viaLink))
        #expect(CopyPlace.isInside(viaLink.appendingPathComponent("Interviews copy"),
                                   original: URL(fileURLWithPath: ScanSelection.realPath(real.path))))
        #expect(!CopyPlace.isInside(URL(fileURLWithPath: ScanSelection.realPath(root.path))
            .appendingPathComponent("CloudStorage/Studies/Interviews copy"), original: viaLink))
    }

    @Test func outsideIsAllowed() throws {
        let refusal = InsideOriginalRefusal(original: original, reason: "the reason")
        try refusal.panel(NSObject(), validate: URL(fileURLWithPath: "/Users/r/Studies/Interviews copy"))
        try refusal.panel(NSObject(), validate: URL(fileURLWithPath: "/Volumes/Iona/Interviews"))
    }
}
