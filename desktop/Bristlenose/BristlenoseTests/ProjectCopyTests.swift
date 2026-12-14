import Foundation
import SQLite3
import Testing
@testable import Bristlenose

/// The Work on a Copy engine (`ProjectCopy`): the original is never written, and nothing
/// half-made ever looks like a project (`docs/mockups/beta-copy-flow-logic.html`).
@Suite("Project copy before an upgrade")
struct ProjectCopyTests {

    private func scratch() throws -> URL {
        let dir = FileManager.default.temporaryDirectory
            .appendingPathComponent("bn-copy-\(UUID().uuidString)", isDirectory: true)
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    /// A project folder: a recording, a study database with a row in its write-ahead log,
    /// a marker, a live run's pid file and the OS's litter.
    private func project(in root: URL, name: String = "Interviews") throws -> URL {
        let fm = FileManager.default
        let p = root.appendingPathComponent(name, isDirectory: true)
        let state = p.appendingPathComponent("bristlenose-output/.bristlenose", isDirectory: true)
        try fm.createDirectory(at: state, withIntermediateDirectories: true)
        try Data("video".utf8).write(to: p.appendingPathComponent("p1.mp4"))
        try Data().write(to: p.appendingPathComponent(".DS_Store"))
        try Data("{}".utf8).write(to: state.appendingPathComponent("run.pid"))
        try """
        {"schema": 1, "study_id": "11111111-1111-1111-1111-111111111111", "minted_at": "2026-12-01T00:00:00+00:00", "minted_by": "serve", "copied_from": null}
        """.write(to: StudyMarker.url(forFolder: p), atomically: true, encoding: .utf8)
        var db: OpaquePointer?
        sqlite3_open(state.appendingPathComponent("bristlenose.db").path, &db)
        sqlite3_exec(db, "pragma journal_mode=wal; pragma wal_autocheckpoint=0;"
                     + "create table quotes(t text); insert into quotes values('kept');", nil, nil, nil)
        // Left open on purpose: the row lives only in the -wal file until a checkpoint.
        handles.all.append(db)
        return p
    }

    private final class Handles { var all: [OpaquePointer?] = [] }
    private let handles = Handles()

    private func rows(_ db: URL) -> [String] {
        var h: OpaquePointer?
        defer { sqlite3_close(h) }
        guard sqlite3_open_v2(db.path, &h, SQLITE_OPEN_READONLY, nil) == SQLITE_OK else { return [] }
        var st: OpaquePointer?
        defer { sqlite3_finalize(st) }
        sqlite3_prepare_v2(h, "select t from quotes", -1, &st, nil)
        var out: [String] = []
        while sqlite3_step(st) == SQLITE_ROW { out.append(String(cString: sqlite3_column_text(st, 0))) }
        return out
    }

    @Test func namesFollowFinder() {
        let taken: Set<String> = ["Interviews copy", "Interviews copy 2"]
        let en = (one: "{{name}} copy", numbered: "{{name}} copy {{n}}")
        #expect(ProjectCopy.copyName(of: "Interviews", one: en.one, numbered: en.numbered,
                                     taken: { _ in false }) == "Interviews copy")
        #expect(ProjectCopy.copyName(of: "Interviews", one: en.one, numbered: en.numbered,
                                     taken: taken.contains) == "Interviews copy 3")
        // Apple's Russian puts the word first for one copy and after the name for more.
        #expect(ProjectCopy.copyName(of: "Интервью", one: "Копия {{name}}",
                                     numbered: "{{name}} — копия {{n}}",
                                     taken: { $0 == "Копия Интервью" }) == "Интервью — копия 2")
    }

    @Test func copiesEverythingButTheLiveRunAndTheLitter() throws {
        let root = try scratch()
        defer { try? FileManager.default.removeItem(at: root); handles.all.forEach { sqlite3_close($0) } }
        let source = try project(in: root)
        let entries = try ProjectCopy.plan(source: source, isDataless: { _ in false })
        let names = entries.map(\.relative)
        #expect(names.contains("p1.mp4"))
        #expect(names.contains(ProjectCopy.databaseRelative))
        #expect(!names.contains(".DS_Store"))
        #expect(!names.contains("bristlenose-output/.bristlenose/run.pid"))
        #expect(!names.contains { $0.hasSuffix("-wal") || $0.hasSuffix("-shm") })
        #expect(entries.first { $0.relative == ProjectCopy.databaseRelative }?.kind == .database)

        let destination = root.appendingPathComponent("Interviews copy", isDirectory: true)
        let staging = ProjectCopy.stagingURL(for: destination)
        try ProjectCopy.copy(entries, from: source, into: staging, isDataless: { _ in false })
        let id = try ProjectCopy.finish(
            staging: staging, destination: destination,
            originalStudyID: "11111111-1111-1111-1111-111111111111")

        #expect(!FileManager.default.fileExists(atPath: staging.path))
        #expect(FileManager.default.fileExists(atPath: destination.appendingPathComponent("p1.mp4").path))
        // The row that was only in the original's write-ahead log is in the copy.
        #expect(rows(destination.appendingPathComponent(ProjectCopy.databaseRelative)) == ["kept"])
        // Its own study id, saying where it came from; the original keeps its own.
        #expect(id != nil && StudyMarker.read(folder: destination) == id)
        #expect(StudyMarker.copiedFrom(folder: destination) == "11111111-1111-1111-1111-111111111111")
        #expect(StudyMarker.read(folder: source) == "11111111-1111-1111-1111-111111111111")
    }

    @Test func aCancelledCopyLeavesNothing() throws {
        let root = try scratch()
        defer { try? FileManager.default.removeItem(at: root); handles.all.forEach { sqlite3_close($0) } }
        let source = try project(in: root)
        let entries = try ProjectCopy.plan(source: source, isDataless: { _ in false })
        let staging = ProjectCopy.stagingURL(for: root.appendingPathComponent("Interviews copy"))
        var calls = 0
        #expect(throws: ProjectCopy.Failure.cancelled) {
            try ProjectCopy.copy(entries, from: source, into: staging, isDataless: { _ in false },
                                 isCancelled: { calls += 1; return calls > 2 })
        }
        #expect(!FileManager.default.fileExists(atPath: staging.path))
        let left = try FileManager.default.contentsOfDirectory(atPath: root.path)
        #expect(left == ["Interviews"])
    }

    @Test func aFileThatNeverArrivesIsTheApprovedCause() throws {
        let root = try scratch()
        defer { try? FileManager.default.removeItem(at: root); handles.all.forEach { sqlite3_close($0) } }
        let source = try project(in: root)
        let recording = source.appendingPathComponent("p1.mp4")
        let entries = try ProjectCopy.plan(source: source, isDataless: { $0 == recording })
        #expect(entries.first { $0.relative == "p1.mp4" }?.notHere == true)
        let staging = ProjectCopy.stagingURL(for: root.appendingPathComponent("Interviews copy"))
        // A real file reads at once; what is pinned is the mapping of "the read didn't come
        // back" to the cause, through the bound.
        #expect(ProjectCopy.withinLimit(0.05, { Thread.sleep(forTimeInterval: 1); return true }) == nil)
        #expect(ProjectCopy.withinLimit(1, { true }) == true)
        try ProjectCopy.copy(entries, from: source, into: staging, isDataless: { $0 == recording })
        #expect(FileManager.default.fileExists(atPath: staging.appendingPathComponent("p1.mp4").path))
    }

    @Test func spaceCountsWhatACloneCannotSave() {
        let e: [ProjectCopy.Entry] = [
            .init(relative: "a.mp4", kind: .file, size: 1_000, notHere: false),
            .init(relative: "b.mp4", kind: .file, size: 500, notHere: true),
            .init(relative: ProjectCopy.databaseRelative, kind: .database, size: 10, notHere: false),
            .init(relative: "d", kind: .directory, size: 0, notHere: false),
        ]
        #expect(ProjectCopy.bytesNeeded(e, clones: true) == 500 + 20)
        #expect(ProjectCopy.bytesNeeded(e, clones: false) == 1_000 + 500 + 20)
    }

    /// Walk, 14 Dec 2026: a study on an HFS+ disk with 121 MB free passed the check for a
    /// 318 MB copy beside it, because one volume was taken to mean a clone.
    @Test func besideTheOriginalOnADiskThatCannotCloneCountsEveryByte() throws {
        let root = try scratch()
        defer { try? FileManager.default.removeItem(at: root); handles.all.forEach { sqlite3_close($0) } }
        let source = try project(in: root)
        let entries = try ProjectCopy.plan(source: source, isDataless: { _ in false })
        let enoughForAClone = ProjectCopy.bytesNeeded(entries, clones: true)
        #expect(enoughForAClone < ProjectCopy.bytesNeeded(entries, clones: false))
        // The same room, on one volume: enough where the volume clones, short where it can't.
        try ProjectCopy.checkRoom(entries, source: source, destinationParent: root,
                                  available: { _ in enoughForAClone }, volumeClones: { _ in true })
        #expect(throws: ProjectCopy.Failure.self) {
            try ProjectCopy.checkRoom(entries, source: source, destinationParent: root,
                                      available: { _ in enoughForAClone }, volumeClones: { _ in false })
        }
    }

    /// The same walk: the disk filled partway through, and Try Again filled it again.
    @Test func aDiskThatFillsWhileCopyingIsNoRoomAndLeavesNothing() throws {
        let root = try scratch()
        defer { try? FileManager.default.removeItem(at: root); handles.all.forEach { sqlite3_close($0) } }
        let source = try project(in: root)
        let entries = try ProjectCopy.plan(source: source, isDataless: { _ in false })
        let staging = root.appendingPathComponent(".Interviews copy.bristlenose-copy", isDirectory: true)
        let full = NSError(domain: NSCocoaErrorDomain, code: CocoaError.fileWriteOutOfSpace.rawValue,
                           userInfo: [NSUnderlyingErrorKey: NSError(domain: NSPOSIXErrorDomain, code: Int(ENOSPC))])
        do {
            try ProjectCopy.copy(entries, from: source, into: staging, isDataless: { _ in false },
                                 available: { _ in 7 }, copyItem: { _, _ in throw full })
            Issue.record("a full disk must stop the copy")
        } catch let failure as ProjectCopy.Failure {
            #expect(failure == .noRoom(needed: ProjectCopy.bytesNeeded(entries, clones: false), available: 7))
        }
        #expect(!FileManager.default.fileExists(atPath: staging.path), "nothing half-made is left")
        // ENOSPC alone, or beneath another error, is the same case; any other error is not.
        #expect(ProjectCopy.isOutOfSpace(NSError(domain: NSPOSIXErrorDomain, code: Int(ENOSPC))))
        #expect(ProjectCopy.isOutOfSpace(NSError(domain: "x", code: 1,
            userInfo: [NSUnderlyingErrorKey: NSError(domain: NSPOSIXErrorDomain, code: Int(ENOSPC))])))
        #expect(!ProjectCopy.isOutOfSpace(CocoaError(.fileWriteNoPermission)))
    }

    @Test func noRoomIsCheckedBeforeAnythingIsWritten() throws {
        let root = try scratch()
        defer { try? FileManager.default.removeItem(at: root); handles.all.forEach { sqlite3_close($0) } }
        let source = try project(in: root)
        let entries = try ProjectCopy.plan(source: source, isDataless: { _ in false })
        #expect(throws: ProjectCopy.Failure.self) {
            try ProjectCopy.checkRoom(entries, source: source, destinationParent: root, available: { _ in 0 })
        }
        #expect(try FileManager.default.contentsOfDirectory(atPath: root.path) == ["Interviews"])
    }

    @Test func aJournalWhoseDiskIsAwayIsKeptForTheNextLaunch() throws {
        let root = try scratch()
        defer { try? FileManager.default.removeItem(at: root) }
        let journalURL = root.appendingPathComponent("project-copy.json")
        let away = URL(fileURLWithPath: "/Volumes/bn-not-mounted-\(UUID().uuidString)/Interviews copy")
        let row = UUID()
        try ProjectCopyJournal.write(.init(staging: away.path, rowID: row), to: journalURL)
        #expect(ProjectCopyJournal.recover(at: journalURL) == nil)
        #expect(ProjectCopyJournal.read(at: journalURL)?.rowID == row)
    }

    @Test func cancelDuringTheLastFileStillCancels() throws {
        let root = try scratch()
        defer { try? FileManager.default.removeItem(at: root) }
        let source = try project(in: root)
        let entries = try ProjectCopy.plan(source: source, isDataless: { _ in false })
        let staging = root.appendingPathComponent(".Interviews copy.bristlenose-copy", isDirectory: true)
        var copied = 0
        // Cancel arrives once every entry has been copied, as it would during the last file.
        #expect(throws: ProjectCopy.Failure.cancelled) {
            try ProjectCopy.copy(entries, from: source, into: staging,
                                 isCancelled: { copied >= entries.count },
                                 progress: { _ in copied += 1 })
        }
        #expect(!FileManager.default.fileExists(atPath: staging.path))
    }

    @Test func aJournalLeftByACrashRemovesOnlyTheStagingFolder() throws {
        let root = try scratch()
        defer { try? FileManager.default.removeItem(at: root) }
        let journalURL = root.appendingPathComponent("project-copy.json")
        let staging = root.appendingPathComponent(".Interviews copy.bristlenose-copy", isDirectory: true)
        try FileManager.default.createDirectory(at: staging, withIntermediateDirectories: true)
        let row = UUID()
        try ProjectCopyJournal.write(.init(staging: staging.path, rowID: row), to: journalURL)
        #expect(ProjectCopyJournal.recover(at: journalURL) == row)
        #expect(!FileManager.default.fileExists(atPath: staging.path))
        #expect(!FileManager.default.fileExists(atPath: journalURL.path))

        // A journal pointing at anything else never removes it.
        let work = root.appendingPathComponent("Interviews", isDirectory: true)
        try FileManager.default.createDirectory(at: work, withIntermediateDirectories: true)
        try ProjectCopyJournal.write(.init(staging: work.path, rowID: row), to: journalURL)
        ProjectCopyJournal.recover(at: journalURL)
        #expect(FileManager.default.fileExists(atPath: work.path))

        // A copy made in a place the save panel chose carries the unfinished marker instead.
        let chosen = root.appendingPathComponent("Elsewhere", isDirectory: true)
        try FileManager.default.createDirectory(at: chosen, withIntermediateDirectories: true)
        try Data().write(to: chosen.appendingPathComponent(ProjectCopy.unfinishedMarker))
        try ProjectCopyJournal.write(.init(staging: chosen.path, rowID: row), to: journalURL)
        ProjectCopyJournal.recover(at: journalURL)
        #expect(!FileManager.default.fileExists(atPath: chosen.path))
    }
}
