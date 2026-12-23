import Foundation
import Testing
@testable import Bristlenose

/// A study entering the sidebar keeps the name it was given; a copy, and a
/// folder that was never analysed, take the folder's (docs/design-project-name.md
/// §4, docs/design-project-identity.md §9).
@Suite("StudyName and the Locate name search")
struct StudyNameTests {

    private static func folder(named name: String) throws -> URL {
        let root = FileManager.default.temporaryDirectory
            .appendingPathComponent("BristlenoseTests-\(UUID().uuidString)")
        let folder = root.appendingPathComponent(name, isDirectory: true)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        return folder
    }

    private static func store(_ name: String, in folder: URL) throws {
        let url = StudyName.metadataURL(forFolder: folder)
        try FileManager.default.createDirectory(
            at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        try JSONSerialization.data(withJSONObject: ["project_name": name]).write(to: url)
    }

    @Test func anAnalysedStudyKeepsItsName() throws {
        let folder = try Self.folder(named: "interviews")
        defer { try? FileManager.default.removeItem(at: folder.deletingLastPathComponent()) }
        try Self.store("Opholdsstue renamed", in: folder)

        #expect(StudyName.forNewRow(folder: folder) == "Opholdsstue renamed")
    }

    @Test func aCopyTakesItsFoldersName() throws {
        let folder = try Self.folder(named: "Talismanic copy")
        defer { try? FileManager.default.removeItem(at: folder.deletingLastPathComponent()) }
        try Self.store("Talismanic", in: folder)
        try StudyMarker.remint(folder: folder, copiedFrom: UUID().uuidString.lowercased())

        #expect(StudyName.forNewRow(folder: folder) == "Talismanic copy")
    }

    @Test func aFolderWithNoStoredNameTakesItsOwn() throws {
        let folder = try Self.folder(named: "Round 2")
        defer { try? FileManager.default.removeItem(at: folder.deletingLastPathComponent()) }
        #expect(StudyName.forNewRow(folder: folder) == "Round 2")

        try Self.store("   ", in: folder)
        #expect(StudyName.forNewRow(folder: folder) == "Round 2")
    }

    /// Finder's "Q1/Q2 interviews" is "Q1:Q2 interviews" on disk; the row
    /// takes the name Finder shows, not the colon.
    @Test func aSlashInTheFoldersNameIsShownAsASlash() throws {
        let folder = try Self.folder(named: "Q1:Q2 interviews")
        defer { try? FileManager.default.removeItem(at: folder.deletingLastPathComponent()) }
        #expect(folder.lastPathComponent == "Q1:Q2 interviews")
        #expect(FileManager.default.displayName(atPath: folder.path) == "Q1/Q2 interviews")

        #expect(StudyName.ofFolder(folder) == "Q1/Q2 interviews")
        #expect(StudyName.forNewRow(folder: folder) == "Q1/Q2 interviews")
    }

    @Test func locateSearchesTheFoldersNameThenTheRows() {
        #expect(LocateFlow.nameSearchTerms(name: "Opholdsstue renamed", lastSeenPath: "/s/Opholdsstue")
            == ["Opholdsstue", "Opholdsstue renamed"])
        #expect(LocateFlow.nameSearchTerms(name: "interviews", lastSeenPath: "/s/Interviews") == ["Interviews"])
        #expect(LocateFlow.nameSearchTerms(name: "X", lastSeenPath: "") == ["X"])
    }
}
