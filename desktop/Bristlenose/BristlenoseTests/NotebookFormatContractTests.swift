import AppKit
import Foundation
import Testing

@testable import Bristlenose

/// The notebook's outputs, native side, against the shared contract fixture
/// (`tests/fixtures/notebook-formats-contract.json`). The page's
/// `notebookFormats.test.ts` holds its list to the same file, and pytest the
/// server's routes: a format, route, type or label changed on one side only
/// fails that side's suite. The File menu and the Export popover send each
/// format's raw value, so the ids here are the ones the page reads.
@Suite("Notebook format contract")
struct NotebookFormatContractTests {

    nonisolated private static let fixtureURL = URL(fileURLWithPath: #filePath)
        .deletingLastPathComponent()   // BristlenoseTests
        .deletingLastPathComponent()   // Bristlenose
        .deletingLastPathComponent()   // desktop
        .deletingLastPathComponent()   // repo root
        .appendingPathComponent("tests/fixtures/notebook-formats-contract.json")

    private func contract() throws -> [String: Any] {
        let data = try Data(contentsOf: Self.fixtureURL)
        return try #require(try JSONSerialization.jsonObject(with: data) as? [String: Any])
    }

    @Test func theFormatsAreTheContractsInItsOrder() throws {
        let c = try contract()
        let namespace = try #require(c["namespace"] as? String)
        let formats = try #require(c["formats"] as? [[String: String]])
        #expect(NotebookFormat.allCases.map(\.rawValue) == formats.map { $0["id"] ?? "" })
        for entry in formats {
            let f = try #require(NotebookFormat(rawValue: entry["id"] ?? ""), "no NotebookFormat \(entry["id"] ?? "")")
            #expect(f.door.rawValue == entry["door"])
            #expect(f.route == entry["route"])
            #expect(f.fileExtension == entry["extension"])
            #expect(f.mime == entry["mime"])
            #expect(f.typeIdentifier == entry["uti"])
            #expect(f.labelKey == "\(namespace).\(entry["label"] ?? "")")
            #expect(f.headingKey == "\(namespace).\(entry["heading"] ?? "")")
            #expect(f.nameKey == "\(namespace).\(entry["name"] ?? "")")
        }
    }

    @Test func saveAsOffersTheSaveAsFormatsInOrder() throws {
        let formats = try #require(try contract()["formats"] as? [[String: String]])
        let saveAs = formats.filter { $0["door"] == "saveAs" }.map { $0["id"] ?? "" }
        #expect(NotebookFormat.saveAs.map(\.rawValue) == saveAs)
    }

    @Test func aCopyWritesTheContractsPasteboardTypesInOrder() throws {
        let clipboard = try #require(try contract()["clipboard"] as? [[String: String]])
        #expect(NotebookFormat.clipboard.map(\.rawValue) == clipboard.map { $0["uti"] ?? "" })
    }
}
