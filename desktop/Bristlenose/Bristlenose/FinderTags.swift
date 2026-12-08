import Foundation

/// One macOS Finder tag on a folder: its name and Finder's colour number
/// (`docs/design-finder-tags.md`). The researcher's label; nothing in
/// Bristlenose gives it meaning.
struct FinderTag: Equatable, Hashable, Sendable {
    let name: String
    /// Finder's colour number: 0 none, 1 grey, 2 green, 3 purple, 4 blue,
    /// 5 yellow, 6 red, 7 orange. Kept as read, so a value outside 0…7 survives.
    let colour: Int

    /// A colourless tag (0, or a number Finder doesn't draw) gets no dot; its
    /// name still goes in the tooltip and the VoiceOver label.
    var hasColour: Bool { (1...7).contains(colour) }
}

/// Reads a folder's Finder tags straight from the extended attribute Finder
/// keeps them in. Read the attribute, not `URLResourceKey.tagNamesKey`: that
/// gives names only, so a custom tag's colour would be lost.
///
/// No security scope is started here, ever: callers read only paths whose
/// access is already open (the design doc's § Reading says why).
enum FinderTagReader {
    static let attributeName = "com.apple.metadata:_kMDItemUserTags"

    enum ReadError: Error, Equatable {
        /// `getxattr` failed for a reason other than "no tags" (gone, no access, …).
        case unreadable(errno: Int32)
        /// The attribute is there but is not a property list of strings.
        case malformed
    }

    /// The folder's tags in stored order. No attribute → `[]`.
    static func tags(atPath path: String) -> Result<[FinderTag], ReadError> {
        let size = getxattr(path, attributeName, nil, 0, 0, 0)
        if size < 0 {
            let code = errno
            return code == ENOATTR ? .success([]) : .failure(.unreadable(errno: code))
        }
        if size == 0 { return .success([]) }
        var buffer = [UInt8](repeating: 0, count: size)
        let read = getxattr(path, attributeName, &buffer, size, 0, 0)
        if read < 0 {
            let code = errno
            return code == ENOATTR ? .success([]) : .failure(.unreadable(errno: code))
        }
        guard let tags = parse(plist: Data(buffer.prefix(read))) else { return .failure(.malformed) }
        return .success(tags)
    }

    /// The attribute's value: a property list holding an array of `"Name\nN"`.
    /// An entry that is not a string is skipped (it can't be drawn or named).
    static func parse(plist data: Data) -> [FinderTag]? {
        guard let object = try? PropertyListSerialization.propertyList(from: data, format: nil),
              let entries = object as? [Any] else { return nil }
        return entries.compactMap { ($0 as? String).map(parse(entry:)) }
    }

    /// `"Name\nN"` → name and colour. No newline, or a suffix that isn't a
    /// number, means the whole string is the name and the tag has no colour.
    static func parse(entry: String) -> FinderTag {
        guard let newline = entry.lastIndex(of: "\n"),
              let colour = Int(entry[entry.index(after: newline)...]) else {
            return FinderTag(name: entry, colour: 0)
        }
        return FinderTag(name: String(entry[..<newline]), colour: colour)
    }
}
