import Foundation
import Testing
@testable import Bristlenose

/// The Finder-tag reader (`docs/design-finder-tags.md`, step 1). Scratch folders
/// sit inside the test host's container, so no security scope is involved here;
/// that question is answered by reading only under leases already open.
struct FinderTagsTests {
    private func scratchFolder() throws -> URL {
        let url = FileManager.default.temporaryDirectory
            .appendingPathComponent("BristlenoseTests-tags-\(UUID().uuidString)")
        try FileManager.default.createDirectory(at: url, withIntermediateDirectories: true)
        return url
    }

    private func writeRaw(_ entries: [Any], to url: URL) throws {
        let data = try PropertyListSerialization.data(fromPropertyList: entries,
                                                      format: .binary, options: 0)
        let result = data.withUnsafeBytes { bytes in
            setxattr(url.path, FinderTagReader.attributeName, bytes.baseAddress, data.count, 0, 0)
        }
        #expect(result == 0, "setxattr failed: errno \(errno)")
    }

    private func read(_ url: URL) throws -> [FinderTag] {
        try FinderTagReader.tags(atPath: url.path).get()
    }

    /// Launched with `-BristlenoseFinderTags YES` (the scheme's QA argument
    /// ticked), the argument domain answers for every defaults suite, so the
    /// default can't be observed: skipped then, not failed.
    @Test(.enabled(if: UserDefaults.standard.volatileDomain(forName: UserDefaults.argumentDomain)[
        BristlenoseFlags.finderTagsKey] == nil))
    func theFlagIsOffUnlessWrittenOn() {
        let suite = "bn-flag-\(UUID().uuidString)"
        let defaults = UserDefaults(suiteName: suite)!
        defer { defaults.removePersistentDomain(forName: suite) }
        #expect(BristlenoseFlags.finderTags(in: defaults) == false)
        defaults.set(true, forKey: BristlenoseFlags.finderTagsKey)
        #expect(BristlenoseFlags.finderTags(in: defaults) == true)
    }

    /// The system's own encoding, not ours: tags set through the system's API
    /// read back by name, in order.
    ///
    /// And a finding (8 Dec 2026, macOS 27): **from inside the sandboxed app the
    /// system writes standard tags with no colour.** The same `tagNamesKey`
    /// write from an unsandboxed process stores `"Red\n6"`, `"Project X\n0"`,
    /// `"Blue\n4"`; here every colour comes back 0. So setting colours (step 3)
    /// must write the attribute itself, as `"Name\nN"`. If this expectation goes
    /// red, the system has started colouring sandboxed writes: look again.
    @Test func readsWhatTheSystemWrites() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }
        // NSURL's setter: `URLResourceValues.tagNames` is settable only from macOS 26.
        try (url as NSURL).setResourceValue(["Red", "Project X", "Blue"], forKey: .tagNamesKey)

        let tags = try read(url)
        #expect(tags.map(\.name) == ["Red", "Project X", "Blue"])
        // CI builds the test host unsigned, so unsandboxed, and gets the colours
        // (macOS 26 runner, 11 Dec 2026): both halves of the finding hold.
        let sandboxed = ProcessInfo.processInfo.environment["APP_SANDBOX_CONTAINER_ID"] != nil
        #expect(tags.map(\.colour) == (sandboxed ? [0, 0, 0] : [6, 0, 4]))
    }

    @Test func aFolderWithNoTagsReadsAsNone() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }
        #expect(try read(url) == [])
    }

    /// A custom tag keeps the colour the researcher gave it: the reason we read
    /// the attribute rather than `tagNamesKey`, which gives names only.
    @Test func aCustomTagKeepsItsColour() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }
        try writeRaw(["Client: Acme\n3", "Round 2\n0"], to: url)
        #expect(try read(url) == [FinderTag(name: "Client: Acme", colour: 3),
                                  FinderTag(name: "Round 2", colour: 0)])
        // Only Finder's seven colours draw a dot.
        #expect([0, 1, 7, 8].map { FinderTag(name: "x", colour: $0).hasColour }
                == [false, true, true, false])
    }

    @Test func severalTagsKeepTheirStoredOrder() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }
        try writeRaw(["Orange\n7", "Green\n2", "Purple\n3", "Yellow\n5"], to: url)
        #expect(try read(url).map(\.colour) == [7, 2, 3, 5])
    }

    /// An entry Finder didn't write the usual way still reads: no newline, or
    /// a suffix that isn't a number, is all name and no colour; a non-string
    /// entry is skipped.
    @Test func oddEntriesReadAsColourlessNames() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }
        try writeRaw(["Plain", "Two\nlines", 42, "Red\n6"], to: url)
        #expect(try read(url) == [FinderTag(name: "Plain", colour: 0),
                                  FinderTag(name: "Two\nlines", colour: 0),
                                  FinderTag(name: "Red", colour: 6)])
    }

    @Test func anAttributeThatIsNotAListIsMalformed() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }
        let junk = Data("not a plist".utf8)
        _ = junk.withUnsafeBytes { bytes in
            setxattr(url.path, FinderTagReader.attributeName, bytes.baseAddress, junk.count, 0, 0)
        }
        #expect(FinderTagReader.tags(atPath: url.path) == .failure(.malformed))
    }

    /// A folder that isn't there is a failure, not "no tags": the caller must be
    /// able to tell "nothing to draw" from "couldn't look".
    @Test func aMissingFolderIsUnreadableNotEmpty() {
        let path = FileManager.default.temporaryDirectory
            .appendingPathComponent("BristlenoseTests-gone-\(UUID().uuidString)").path
        #expect(FinderTagReader.tags(atPath: path) == .failure(.unreadable(errno: ENOENT)))
    }

    /// A folder labelled the old way has its colour only in FinderInfo. The
    /// system reports a tag rebuilt from it, Finder draws it, and so do we;
    /// an empty tags list falls back the same way.
    @Test func aLegacyLabelReadsAsItsColour() throws {
        let url = try scratchFolder()
        defer { try? FileManager.default.removeItem(at: url) }
        var info = [UInt8](repeating: 0, count: 32)
        info[9] = 0x0C   // label 6, red
        _ = info.withUnsafeBytes { setxattr(url.path, "com.apple.FinderInfo", $0.baseAddress, 32, 0, 0) }
        #expect(try read(url) == [FinderTag(name: "Red", colour: 6)])
        try writeRaw([], to: url)
        #expect(try read(url) == [FinderTag(name: "Red", colour: 6)])
        try writeRaw(["Blue\n4"], to: url)
        #expect(try read(url) == [FinderTag(name: "Blue", colour: 4)], "the tags win when there are any")
    }
}
