import Foundation
import Testing
@testable import Bristlenose

/// The write path for Finder tags (`docs/design-finder-tags.md`, step 3): read,
/// change, write, carry over what we don't understand, keep the legacy label in
/// step.
@Suite("Finder tag writer")
struct FinderTagWriterTests {
    let standard = FinderTagColour.standardNames(fileLabels: [])

    @Test func applyingAColourAddsItsNameAtTheEnd() {
        let after = FinderTagWriter.toggled(["Work\n0"], colour: 6, on: true,
                                            standard: standard, labelName: "Red")
        #expect(after as? [String] == ["Work\n0", "Red\n6"])
    }

    @Test func applyingAnAppliedColourChangesNothing() {
        // iCloud's rewrite to 1 still names red: Finder draws it red, so it is applied.
        let before: [Any] = ["red\n1"]
        let after = FinderTagWriter.toggled(before, colour: 6, on: true,
                                            standard: standard, labelName: "Red")
        #expect(after as? [String] == ["red\n1"])
    }

    @Test func takingOffAColourNeverDeletesACustomTagOfThatColour() {
        let before: [Any] = ["Urgent\n6", "Red\n6", "Blue\n4", "Grey\n1"]
        let after = FinderTagWriter.toggled(before, colour: 6, on: false,
                                            standard: standard, labelName: "Red")
        #expect(after as? [String] == ["Urgent\n6", "Blue\n4", "Grey\n1"])
        #expect(FinderTagWriter.appliedColours(before, standard: standard) == [6, 4, 1])
    }

    @Test func anEntryWeDontUnderstandIsCarriedOverInPlace() {
        let odd: [Any] = ["Red\n6", 42, ["nested"], "Blue\n4"]
        let after = FinderTagWriter.toggled(odd, colour: 6, on: false,
                                            standard: standard, labelName: "Red")
        #expect((after as NSArray).isEqual(to: [42, ["nested"], "Blue\n4"]))
    }

    @Test func theLegacyLabelIsTheLastColouredTag() {
        #expect(FinderTagWriter.legacyLabel(["Blue\n4", "Red\n6"], standard: standard) == 6)
        #expect(FinderTagWriter.legacyLabel(["Red\n6", "Work\n0"], standard: standard) == 6)
        #expect(FinderTagWriter.legacyLabel(["Work\n0"], standard: standard) == 0)
        #expect(FinderTagWriter.legacyLabel([], standard: standard) == 0)
    }

    @Test func onlyTheLabelBitsOfFinderInfoChange() {
        var info = [UInt8](repeating: 0, count: 32)
        info[0] = 0x12; info[8] = 0x40; info[9] = 0x01 | 0x0C   // other flags + red
        let blue = FinderTagWriter.finderInfo(info, label: 4)
        let otherFlagPlusBlue: UInt8 = 0x01 | 0x08
        #expect(blue?[9] == otherFlagPlusBlue)
        #expect(blue?[0] == 0x12 && blue?[8] == 0x40)
        // Nothing else set: the attribute goes, as the system removes it.
        var only = [UInt8](repeating: 0, count: 32); only[9] = 0x0C
        #expect(FinderTagWriter.finderInfo(only, label: 0) == nil)
        #expect(FinderTagWriter.finderInfo(nil, label: 0) == nil)
        #expect(FinderTagWriter.finderInfo(nil, label: 6)?[9] == 0x0C)
    }

    // MARK: On disk

    private func scratchFolder() throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("finder-tag-writer-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    private func systemTags(_ url: URL) -> (names: [String], label: Int) {
        var url = url
        url.removeAllCachedResourceValues()
        let values = try? url.resourceValues(forKeys: [.tagNamesKey, .labelNumberKey])
        return (values?.tagNames ?? [], values?.labelNumber ?? 0)
    }

    @Test func aWriteIsWhatTheSystemReadsBack() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }

        let first = FinderTagWriter.setColour(6, on: true, atPath: url.path,
                                              standard: standard, labelName: "Red")
        // The entries before the write, for undo: none.
        #expect((try? first.get())??.before.entries.count == 0)
        FinderTagWriter.setColour(4, on: true, atPath: url.path, standard: standard, labelName: "Blue")
        #expect(systemTags(url).names == ["Red", "Blue"])
        #expect(systemTags(url).label == 4)
        #expect(try FinderTagReader.tags(atPath: url.path).get()
                == [FinderTag(name: "Red", colour: 6), FinderTag(name: "Blue", colour: 4)])
    }

    @Test func takingOffTheLastColourLeavesNoLabelBehind() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }
        // A folder labelled the old way: FinderInfo red, no tags attribute.
        // The system reports a Red tag rebuilt from the label alone.
        var info = [UInt8](repeating: 0, count: 32); info[9] = 0x0C
        _ = info.withUnsafeBytes {
            setxattr(url.path, FinderTagWriter.finderInfoName, $0.baseAddress, 32, 0, 0)
        }
        FinderTagWriter.setColour(6, on: true, atPath: url.path, standard: standard, labelName: "Red")
        FinderTagWriter.setColour(6, on: false, atPath: url.path, standard: standard, labelName: "Red")
        #expect(systemTags(url).names == [])
        #expect(systemTags(url).label == 0)
    }

    /// A folder labelled the old way, on a German Mac: adding blue keeps the
    /// red the system rebuilds from the label, named as the system names it.
    @Test func aLegacyLabelBecomesATagInTheSystemsLanguage() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }
        var info = [UInt8](repeating: 0, count: 32); info[9] = 0x0C
        _ = info.withUnsafeBytes {
            setxattr(url.path, FinderTagWriter.finderInfoName, $0.baseAddress, 32, 0, 0)
        }
        let german = ["Ohne", "Grau", "Grün", "Lila", "Blau", "Gelb", "Rot", "Orange"]
        let standard = FinderTagColour.standardNames(fileLabels: german)
        FinderTagWriter.setColour(4, on: true, atPath: url.path, standard: standard,
                                  labelName: "Blau", labelNames: german)
        guard case .success(let entries) = FinderTagWriter.rawEntries(atPath: url.path) else {
            Issue.record("unreadable"); return
        }
        #expect(entries as? [String] == ["Rot\n6", "Blau\n4"])
        #expect(systemTags(url).label == 4)
    }

    @Test func undoPutsTheExactEntriesBack() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }
        FinderTagWriter.setColour(5, on: true, atPath: url.path, standard: standard, labelName: "Yellow")
        FinderTagWriter.setColour(6, on: true, atPath: url.path, standard: standard, labelName: "Red")
        let change = try #require(try FinderTagWriter.setColour(
            5, on: false, atPath: url.path, standard: standard, labelName: "Yellow").get())
        #expect(FinderTagWriter.write(change.before.entries, atPath: url.path, standard: standard) == nil)
        #expect(systemTags(url).names == ["Yellow", "Red"])
        #expect(systemTags(url).label == 6)
    }

    @Test func aMalformedAttributeIsNeverOverwritten() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }
        let junk = Data("not a plist".utf8)
        _ = junk.withUnsafeBytes {
            setxattr(url.path, FinderTagReader.attributeName, $0.baseAddress, junk.count, 0, 0)
        }
        let result = FinderTagWriter.setColour(6, on: true, atPath: url.path,
                                               standard: standard, labelName: "Red")
        #expect(result.map { _ in true } == .failure(.malformed))
        var buffer = [UInt8](repeating: 0, count: 64)
        let read = getxattr(url.path, FinderTagReader.attributeName, &buffer, 64, 0, 0)
        #expect(Data(buffer.prefix(max(0, read))) == junk)
    }
}
