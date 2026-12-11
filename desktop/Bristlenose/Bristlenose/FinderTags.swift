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

    /// The folder's tags in stored order. No attribute → the legacy label, if
    /// any, else `[]`.
    static func tags(atPath path: String) -> Result<[FinderTag], ReadError> {
        let size = getxattr(path, attributeName, nil, 0, 0, 0)
        if size < 0 {
            let code = errno
            return code == ENOATTR ? .success(legacyTag(atPath: path)) : .failure(.unreadable(errno: code))
        }
        if size == 0 { return .success(legacyTag(atPath: path)) }
        var buffer = [UInt8](repeating: 0, count: size)
        let read = getxattr(path, attributeName, &buffer, size, 0, 0)
        if read < 0 {
            let code = errno
            return code == ENOATTR ? .success(legacyTag(atPath: path)) : .failure(.unreadable(errno: code))
        }
        guard let tags = parse(plist: Data(buffer.prefix(read))) else { return .failure(.malformed) }
        return .success(tags.isEmpty ? legacyTag(atPath: path) : tags)
    }

    /// English names by colour number, for a tag the system rebuilds from the
    /// legacy label. The system's own name for it would need AppKit off the
    /// main thread; an English standard name draws the right colour anyway.
    static let legacyNames = ["", "Gray", "Green", "Purple", "Blue", "Yellow", "Red", "Orange"]

    /// A folder labelled the old way carries its colour only in
    /// `com.apple.FinderInfo` (the finder flags' 0x000E, byte 9). With the tags
    /// attribute absent or empty, the system reports a tag rebuilt from that
    /// label, and Finder draws it (measured 10 Dec 2026, macOS 27), so we do too.
    static func legacyTag(atPath path: String) -> [FinderTag] {
        var info = [UInt8](repeating: 0, count: 32)
        guard getxattr(path, "com.apple.FinderInfo", &info, 32, 0, 0) >= 10 else { return [] }
        let label = Int((info[9] >> 1) & 7)
        return label == 0 ? [] : [FinderTag(name: legacyNames[label], colour: label)]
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

/// Reads many folders' tags at once, each on a thread of its own, waiting at
/// most `timeout` for the lot. A folder on a share that has stopped answering
/// (a sleeping NAS) can park its `getxattr` in the kernel for a minute; it
/// must not hold up every other project's tags, nor park a new thread on each
/// activation. So a folder that hasn't answered in time is left out of the
/// result (the caller keeps its last tags), and while that read is still stuck
/// the folder is not read again: one parked thread per dead share, as
/// `BoundedFileCheck` does for `stat`.
enum FinderTagReadPool {
    typealias Read = @Sendable (String) -> Result<[FinderTag], FinderTagReader.ReadError>

    private final class State: @unchecked Sendable {
        let lock = NSLock()
        var inFlight: Set<String> = []
        var results: [UUID: Result<[FinderTag], FinderTagReader.ReadError>] = [:]
    }
    private static let stuck = State()
    private static let queue = DispatchQueue(label: "app.bristlenose.finder-tags",
                                             qos: .utility, attributes: .concurrent)

    /// The paths a read is still waiting on. For tests.
    static var pathsInFlight: Set<String> { stuck.lock.withLock { stuck.inFlight } }

    static func read(_ targets: [(UUID, String)], timeout: TimeInterval,
                     using read: @escaping Read) async -> [UUID: Result<[FinderTag], FinderTagReader.ReadError>] {
        await withCheckedContinuation { continuation in
            queue.async {
                let group = DispatchGroup()
                let mine = State()
                for (id, path) in targets {
                    let started = stuck.lock.withLock { stuck.inFlight.insert(path).inserted }
                    guard started else { continue }
                    group.enter()
                    queue.async {
                        let result = read(path)
                        stuck.lock.withLock { _ = stuck.inFlight.remove(path) }
                        mine.lock.withLock { mine.results[id] = result }
                        group.leave()
                    }
                }
                _ = group.wait(timeout: .now() + timeout)
                continuation.resume(returning: mine.lock.withLock { mine.results })
            }
        }
    }
}
